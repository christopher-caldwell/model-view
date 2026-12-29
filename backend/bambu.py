"""Local macOS Bambu Studio integration. Only use bundled, compatible presets."""

from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from xml.etree import ElementTree
from zipfile import ZipFile, BadZipFile

from history import require

APP = Path("/Applications/BambuStudio.app/Contents")
STUDIO = APP / "MacOS/BambuStudio"
ROOT = APP / "Resources/profiles/BBL"
CONFIG = Path.home() / "Library/Application Support/BambuStudio/BambuStudio.conf"
PREFS = Path.home() / ".model-view/printing.json"
PLATES = [
    "Textured PEI Plate",
    "High Temp Plate",
    "Cool Plate",
    "Engineering Plate",
    "Supertack Plate",
]


def read(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (ValueError, OSError):
        return {}


@lru_cache(maxsize=1)
def catalog():
    machines, files = {}, {}
    for kind in ("machine", "process", "filament"):
        for path in sorted((ROOT / kind).glob("*.json")):
            item = read(path)
            name = item.get("name")
            if item.get("instantiation") != "true" or not name:
                continue
            if kind == "machine":
                nozzle = item.get("nozzle_diameter", [])
                if len(nozzle) != 1 or not item.get("printer_model"):
                    continue
                machines[name] = dict(
                    nozzle=nozzle[0],
                    model=item["printer_model"],
                    default=item.get("default_print_profile"),
                    process=[],
                    filament=[],
                )
            else:
                for machine in item.get("compatible_printers", []):
                    if machine in machines:
                        machines[machine][kind].append(name)
            files[kind, name] = path
    return {k: v for k, v in machines.items() if v["process"] and v["filament"]}, files


def detect():
    config = read(CONFIG)
    presets = config.get("presets") or {}
    if not isinstance(presets, dict):
        return {}
    machine = presets.get("machine")
    plates = config.get("user_bed_type_list")
    if not isinstance(machine, str) or not isinstance(plates, dict):
        return {}
    filaments = presets.get("filaments") or []
    return dict(
        machine=machine,
        plate=plates.get(machine),
        process=presets.get("process"),
        filament=filaments[0] if isinstance(filaments, list) and filaments else None,
    )


def valid(profile, machines):
    if not isinstance(profile, dict) or set(profile) != {
        "machine",
        "plate",
        "process",
        "filament",
    }:
        return False
    if not all(isinstance(x, str) for x in profile.values()):
        return False
    m = machines.get(profile["machine"])
    return bool(
        m
        and profile["plate"] in PLATES
        and all(profile[k] in m[k] for k in ("process", "filament"))
    )


def settings():
    saved = read(PREFS)
    machines = catalog()[0] if STUDIO.is_file() else {}
    detected = detect() if machines else {}
    profile = saved.get("profile") or detected
    ready = valid(profile, machines)
    fmt = saved.get("format", "bambu" if ready else "3mf")
    if fmt not in ("stl", "3mf", "bambu") or (fmt == "bambu" and not ready):
        fmt = "3mf"
    return dict(
        format=fmt, profile=profile, detected=detected, machines=machines, plates=PLATES
    )


def remember(fmt, profile):
    require(fmt in ("bambu", "stl", "3mf"), "Unknown format.")
    if fmt == "bambu":
        require(valid(profile, catalog()[0]), "Select compatible Bambu presets.")
    else:
        profile = read(PREFS).get("profile")
    PREFS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=PREFS.parent, delete=False) as f:
        json.dump(dict(format=fmt, profile=profile), f)
    Path(f.name).replace(PREFS)


def resolve_preset(path, stack=()):
    """Studio's CLI accepts partial JSON without resolving preset inheritance."""
    require(path not in stack and len(stack) < 20, "Circular Bambu preset.")
    item = read(path)
    require(item, "Missing Bambu preset dependency.")
    result = {}
    parents = ([item["inherits"]] if item.get("inherits") else []) + item.get(
        "include", []
    )
    for name in parents:
        require(Path(name).name == name, "Invalid preset dependency.")
        result.update(resolve_preset(path.parent / (name + ".json"), (*stack, path)))
    result.update(item)
    for key in ("include", "inherits"):
        result.pop(key, None)
    return result


def materialize(profile, folder):
    files = catalog()[1]
    result = []
    for kind in ("machine", "process", "filament"):
        preset = resolve_preset(files[kind, profile[kind]])
        path = Path(folder) / (kind + ".json")
        path.write_text(json.dumps(preset))
        result.append(path)
    return result


def verify(path, profile, machine, names):
    with ZipFile(path) as z:
        project = json.loads(z.read("Metadata/project_settings.config"))
        objects = ElementTree.fromstring(z.read("Metadata/model_settings.config"))
    expected = dict(
        printer_settings_id=profile["machine"],
        printer_model=machine["model"],
        nozzle_diameter=[machine["nozzle"]],
        curr_bed_type=profile["plate"],
        print_settings_id=profile["process"],
        filament_settings_id=[profile["filament"]],
    )
    files = catalog()[1]
    for kind, fields in (
        (
            "machine",
            [
                "printable_area",
                "printable_height",
                "bed_exclude_area",
                "machine_start_gcode",
                "machine_end_gcode",
            ],
        ),
        ("process", ["layer_height", "wall_loops", "sparse_infill_density"]),
        ("filament", ["nozzle_temperature", "textured_plate_temp"]),
    ):
        resolved = resolve_preset(files[kind, profile[kind]])
        for field in fields:
            if field in resolved:
                expected[field] = resolved[field]
    for key, value in expected.items():
        require(
            project.get(key) == value,
            f"Bambu Studio changed {key}. Check your presets.",
        )
    actual = [m.get("value") for m in objects.findall("./object/metadata[@key='name']")]
    require(Counter(actual) == Counter(names), "Bambu Studio changed the part list.")
    placed = [
        m.get("value")
        for m in objects.findall("./plate/model_instance/metadata[@key='object_id']")
    ]
    require(
        Counter(placed) == Counter(o.get("id") for o in objects.findall("object")),
        "Some parts could not be placed. Try fewer parts.",
    )


def convert(out, parts, names, profile, writer):
    require(STUDIO.is_file(), "Install Bambu Studio to export a native project.")
    machines, files = catalog()
    if profile is None:
        profile = settings()["profile"]
    require(
        valid(profile, machines),
        "Choose a printer, plate, process and filament in export settings.",
    )
    with tempfile.TemporaryDirectory(prefix="model-view-") as tmp:
        machine, process, filament = materialize(profile, tmp)
        source, result = Path(tmp) / "parts.3mf", Path(tmp) / "project.3mf"
        with source.open("wb") as f:
            writer(f, parts)
        try:
            subprocess.run(
                [
                    str(STUDIO),
                    "--load-settings",
                    f"{machine};{process}",
                    "--load-filaments",
                    str(filament),
                    "--curr-bed-type",
                    profile["plate"],
                    "--arrange",
                    "1",
                    "--orient",
                    "0",
                    "--export-3mf",
                    str(result),
                    str(source),
                ],
                cwd=tmp,
                check=True,
                timeout=90,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            verify(result, profile, machines[profile["machine"]], names)
        except (
            OSError,
            subprocess.SubprocessError,
            BadZipFile,
            KeyError,
            ElementTree.ParseError,
        ) as exc:
            raise ValueError(
                "Bambu Studio could not create a verified project. Check the presets or use standard 3MF."
            ) from exc
        with result.open("rb") as f:
            shutil.copyfileobj(f, out)
    return profile


def slice_check(store, model, edit, requested=None, profile=None, *, retain=None):
    """Slice only a fresh native export. Never open supplied projects or transmit G-code."""
    from printing import export, preflight

    with tempfile.TemporaryDirectory(prefix="mv-slice-") as tmp:
        saved = export(store, model, edit, "bambu", requested, tmp, profile)
        project = Path(saved["path"]).read_bytes() if retain else None
        out = Path(tmp) / "sliced.3mf"
        try:
            subprocess.run([str(STUDIO), "--slice", "0", "--outputdir", tmp,
                            "--export-3mf", out.name, saved["file"]], cwd=tmp,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=120, check=True)
            with ZipFile(out) as z:
                info = ElementTree.fromstring(z.read("Metadata/slice_info.config"))
                plates, names = [], []
                for plate in info.findall("plate"):
                    values = {e.attrib["key"]: e.attrib["value"] for e in plate.findall("metadata")}
                    index = int(values["index"])
                    require(values["outside"] == "false" and
                            z.getinfo(f"Metadata/plate_{index}.gcode").file_size > 0,
                            "Missing toolpath or part outside build area.")
                    members = []
                    for item in plate.findall("object"):
                        require(item.get("skipped") == "false", "Slicer skipped a part.")
                        members.append(item.attrib["name"])
                    names.extend(members)
                    plates.append(dict(plate=index, parts=members, seconds=int(values["prediction"]),
                                       grams=float(values["weight"]), supports=values["support_used"] == "true"))
                require(plates and Counter(names) == Counter(saved["parts"]), "Sliced part list changed.")
                report = preflight(store, model, edit, requested)
                result = dict(plates=plates, edit=edit, parts=names, geometry=report,
                              profile=saved["profile"],
                              limits="Slice estimates. Support use is plate-wide. Geometry hints use the original orientation.")
                if retain:
                    result["checked"] = retain(project, saved)
                return result
        except (OSError, KeyError, BadZipFile, ElementTree.ParseError, subprocess.SubprocessError) as err:
            raise ValueError("Studio could not verify this slice. Check the project in Studio.") from err
