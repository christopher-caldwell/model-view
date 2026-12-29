"""Bounded mesh import. Never execute model source, G-code or archive content."""

import zlib
import hashlib
import io
import json
import math
from pathlib import Path
import re
import struct
from xml.etree import ElementTree as ET
from zipfile import ZipFile, BadZipFile
from uuid import uuid4

from history import require, identifier, validate

MAX_FILES = 32
MAX_FILE = 32 << 20
MAX_TRI = 400000
IDENTITY = (1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0)
UNITS = dict(
    micron=0.001, millimeter=1, centimeter=10, inch=25.4, foot=304.8, meter=1000
)


def key_for(label, existing):
    # Keep valid exported IDs intact, including dots and underscores.
    stem = label if identifier(label) else (
        re.sub("[^a-zA-Z0-9]+", "-", label).strip("-")[:60] or "Part"
    )
    if not identifier(stem):
        stem = "Part-" + stem
    key = stem
    i = 1
    while key in existing:
        i += 1
        suffix = f"-{i}"
        key = stem[:72 - len(suffix)] + suffix
    return key


def stl(raw):
    vertices, indices = {}, []

    def add(point):
        require(len(indices) < 3 * MAX_TRI, "Too many triangles.")
        indices.append(vertices.setdefault(point, len(vertices)))

    if len(raw) >= 84 and 84 + 50 * struct.unpack_from("<I", raw, 80)[0] == len(raw):
        for values in struct.iter_unpack("<12x9f2x", memoryview(raw)[84:]):
            for i in (0, 3, 6):
                add(values[i : i + 3])
    else:
        lines = iter(
            line.strip().lower().split() for line in io.BytesIO(raw) if line.strip()
        )
        require(next(lines, [])[:1] == [b"solid"], "Expected a binary or ASCII STL.")
        for line in lines:
            if line[0] == b"endsolid":
                require(next(lines, None) is None, "Import one STL solid at a time.")
                break
            require(
                line[:2] == [b"facet", b"normal"]
                and next(lines, []) == [b"outer", b"loop"],
                "Malformed STL facet.",
            )
            for _ in range(3):
                v = next(lines, [])
                require(len(v) == 4 and v[0] == b"vertex", "Malformed STL vertex.")
                add(tuple(map(float, v[1:])))
            require(
                next(lines, []) == [b"endloop"] and next(lines, []) == [b"endfacet"],
                "Incomplete STL facet.",
            )
        else:
            raise ValueError("Incomplete STL.")
    require(indices, "Empty STL.")
    return ["MESH", [x for p in vertices for x in p], indices]


def matrix(node):
    if "transform" not in node.attrib:
        return IDENTITY
    t = tuple(map(float, node.get("transform").split()))
    require(len(t) == 12 and all(math.isfinite(x) for x in t), "Invalid 3MF transform.")
    return t


def point(t, p):
    return tuple(
        p[0] * t[i] + p[1] * t[i + 3] + p[2] * t[i + 6] + t[i + 9] for i in range(3)
    )


def compose(parent, child):
    linear = parent[:9] + (0, 0, 0)
    return sum((point(linear, child[i : i + 3]) for i in (0, 3, 6)), ()) + point(
        parent, child[9:]
    )


def reflected(t):
    a, b, c, d, e, f, g, h, i = t[:9]
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    require(det != 0, "Singular 3MF transform.")
    return det < 0


def parse_project(z, scene):
    require(
        len(z.infolist()) <= 4096 and len(z.namelist()) == len(set(z.namelist())),
        "Invalid or oversized archive.",
    )
    remaining = 64 << 20

    def xml(name):
        nonlocal remaining
        require(
            name in z.namelist() and name.endswith((".model", ".config", ".rels")),
            "Missing 3MF model.",
        )
        remaining -= z.getinfo(name).file_size
        require(remaining >= 0, "Expanded project is too large.")
        data = z.read(name)
        require(
            b"\0" not in data and b"<!" not in data.replace(b"<!--", b""),
            "Unsupported XML declarations.",
        )
        return ET.fromstring(data)

    main = "3D/3dmodel.model"
    if "_rels/.rels" in z.namelist():
        for rel in xml("_rels/.rels"):
            if rel.get("Type", "").endswith("/3dmodel"):
                main = rel.attrib["Target"].lstrip("/")
                break
    names = {}
    plates = {}
    if "Metadata/model_settings.config" in z.namelist():
        meta = xml("Metadata/model_settings.config")
        for index, plate in enumerate(meta.findall("plate"), 1):
            for instance in plate.findall("model_instance"):
                values = {
                    m.get("key"): m.get("value") for m in instance.findall("metadata")
                }
                plates[values.get("object_id"), values.get("instance_id", "0")] = index
        for obj in meta.findall("object"):
            n = obj.find("metadata[@key='name']")
            if n is not None:
                names[obj.get("id")] = n.get("value")
            require(
                all(
                    p.get("subtype", "normal_part") == "normal_part"
                    for p in obj.findall("part")
                ),
                "This project has modifiers or negative volumes. Export its printable mesh first.",
            )
    docs = {}

    def document(path):
        if path not in docs:
            root = xml(path)
            scale = UNITS.get(root.get("unit", "millimeter"))
            require(scale, "Unsupported 3MF units.")
            objects = root.findall("./{*}resources/{*}object")
            table = {o.attrib["id"]: o for o in objects}
            require(len(table) == len(objects), "Duplicate 3MF object ID.")
            docs[path] = (scale, table, root)
        return docs[path]

    scale, objects, root = document(main)
    budget = MAX_TRI
    nodes = 0

    def visit(path, oid, t, faces, depth):
        nonlocal budget, nodes
        nodes += 1
        require(depth < 32 and nodes <= 10000, "Too many nested 3MF components.")
        units, table, _ = document(path)
        require(units == scale and oid in table, "Invalid or mixed-unit component.")
        obj = table[oid]
        mesh = obj.find("{*}mesh")
        if mesh is None:
            components = obj.findall("./{*}components/{*}component")
            require(components, "Missing component geometry.")
            for c in components:
                target = next(
                    (v for k, v in c.attrib.items() if k.endswith("}path")), path
                )
                visit(
                    target.lstrip("/"),
                    c.attrib["objectid"],
                    compose(t, matrix(c)),
                    faces,
                    depth + 1,
                )
            return
        vs = mesh.findall("./{*}vertices/{*}vertex")
        ts = mesh.findall("./{*}triangles/{*}triangle")
        budget -= len(ts)
        require(
            vs and ts and budget >= 0 and len(vs) <= 3 * len(ts),
            "Empty or excessive mesh.",
        )
        coords = []
        reverse = reflected(t)
        for v in vs:
            p = tuple(float(v.attrib[k]) for k in "xyz")
            coords.extend(x * scale for x in point(t, p))
        order = ("v1", "v3", "v2") if reverse else ("v1", "v2", "v3")
        ids = [int(tri.attrib[k]) for tri in ts for k in order]
        faces[f"mesh-{len(faces) + 1}"] = ["MESH", coords, ids]

    occurrences = {}
    for item in root.findall("./{*}build/{*}item"):
        oid = item.attrib["objectid"]
        obj = objects[oid]
        key = key_for(
            names.get(oid) or obj.get("name") or f"Part {oid}", scene["instances"]
        )
        t = matrix(item)
        faces = {}
        visit(main, oid, t[:9] + (0, 0, 0), faces, 0)
        scene["shapes"][key] = faces
        scene["instances"][key] = dict(
            shape=key,
            origin=[x * scale for x in t[9:]],
            yaw=0,
            printable=item.get("printable", "1").lower() not in ("0", "false"),
        )
        occurrence = occurrences.get(oid, 0)
        occurrences[oid] = occurrence + 1
        plate = plates.get((oid, str(occurrence)))
        if plate:
            scene["instances"][key]["plate"] = plate
    require(scene["instances"], "This 3MF has no build geometry.")


def decode(filename, raw):
    require(0 < len(raw) <= MAX_FILE, "Choose a file up to 32 MiB.")
    path = Path(filename)
    fmt = path.suffix.lower()
    require(
        fmt in (".3mf", ".stl") and not path.name.startswith(".env."),
        "Choose an STL or 3MF file.",
    )
    title = " ".join(path.stem.split())[:64]
    scene = dict(shapes={}, instances={}, features={})
    try:
        if fmt == ".stl":
            key = key_for(title, {})
            scene["shapes"][key] = {"mesh-1": stl(raw)}
            scene["instances"][key] = dict(shape=key, origin=[0, 0, 0], yaw=0)
        else:
            with ZipFile(io.BytesIO(raw)) as z:
                parse_project(z, scene)
    except (
        zlib.error,
        BadZipFile,
        ET.ParseError,
        RuntimeError,
        KeyError,
        LookupError,
        OverflowError,
        struct.error,
    ) as err:
        raise ValueError(
            "Cannot read this mesh. Choose an unencrypted STL or 3MF with model data."
        ) from err
    for key, faces in scene["shapes"].items():
        scene["features"][key] = {
            "body": dict(label=key[:64].replace("-", " "), faces=list(faces))
        }
    triangles = sum(
        len(f[2]) // 3 for faces in scene["shapes"].values() for f in faces.values()
    )
    digest = hashlib.sha256(raw).hexdigest()
    info = dict(
        kind="mesh-import",
        format=fmt[1:],
        sha256=digest,
        units="mm",
        parts=len(scene["instances"]),
        triangles=triangles,
        plates=len(
            {item["plate"] for item in scene["instances"].values() if "plate" in item}
        ),
    )
    validate(scene)
    return title, scene, info


def ingest(store, model, filename, raw):
    return ingest_many(store, model, [(filename, raw)])


def combine(files):
    """Keep source poses within each file and translate groups for inspection."""
    scene = dict(shapes={}, instances={}, features={})
    sources, plate_ids = [], {}
    triangles = 0
    cursor = 0
    archive = io.BytesIO()
    with ZipFile(archive, "w") as z:
        for number, (filename, raw) in enumerate(files, 1):
            try:
                title, source, meta = decode(filename, raw)
            except ValueError as err:
                raise ValueError(f"File {number} ({filename[:40]}): {err}") from err
            triangles += meta["triangles"]
            require(triangles <= MAX_TRI, "Combined mesh exceeds 400,000 triangles.")
            require(len(scene["instances"]) + meta["parts"] <= 2000, "Too many parts.")
            low, high = [math.inf] * 2, [-math.inf] * 2
            for key, item in source["instances"].items():
                for _, coords, _ in source["shapes"][key].values():
                    for axis in (0, 1):
                        values = coords[axis::3]
                        low[axis] = min(low[axis], min(values) + item["origin"][axis])
                        high[axis] = max(high[axis], max(values) + item["origin"][axis])
            offset = [cursor - low[0], -low[1], 0]
            cursor += high[0] - low[0] + 10
            mapping = {}
            for key, item in source["instances"].items():
                name = key_for(f"{number}-{key}", scene["instances"])
                mapping[name] = key
                item["shape"] = name
                item["origin"] = [a + b for a, b in zip(item["origin"], offset)]
                if "plate" in item:
                    pair = (number, item["plate"])
                    item["plate"] = plate_ids.setdefault(pair, len(plate_ids) + 1)
                scene["instances"][name] = item
                for field in ("shapes", "features"):
                    scene[field][name] = source[field][key]
            safe = re.sub(r"[^A-Za-z0-9._-]+", "-", title) or "model"
            entry = f"{number:02d}-{safe}.{meta['format']}"
            z.writestr(entry, raw)
            sources.append(
                dict(
                    name=Path(filename).name,
                    archiveEntry=entry,
                    sha256=meta["sha256"],
                    offsetMm=offset,
                    instances=mapping,
                    plates={v: k[1] for k, v in plate_ids.items() if k[0] == number},
                )
            )
    raw = archive.getvalue()
    info = dict(
        kind="mesh-import",
        format="zip",
        sha256=hashlib.sha256(raw).hexdigest(),
        units="mm",
        parts=len(scene["instances"]),
        triangles=triangles,
        plates=len(plate_ids),
        files=len(files),
        sources=sources,
    )
    return f"Imported set ({len(files)} files)", scene, info, raw


def ingest_many(store, model, files):
    require(
        0 < len(files) <= MAX_FILES and sum(len(raw) for _, raw in files) <= MAX_FILE,
        "Choose up to 32 files totaling at most 32 MiB.",
    )
    if model:
        store.check(model, 0)
    if len(files) == 1:
        filename, raw = files[0]
        title, scene, info = decode(filename, raw)
        label = info["format"].upper()
    else:
        title, scene, info, raw = combine(files)
        label = f"{len(files)} files"
    data = json.dumps(scene, separators=(",", ":"), allow_nan=False).encode()
    if not model:
        model = store.bind(str(uuid4()))
    edit = store.save(
        model,
        0,
        title,
        f"Imported {label} · {info['parts']} part"
        + ("s" if info["parts"] != 1 else ""),
        json.dumps(info).encode(),
        data,
        original=raw,
    )
    info.pop("sources", None)
    return dict(model=model, edit=edit, **info)
