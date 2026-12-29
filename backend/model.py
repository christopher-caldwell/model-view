#!/usr/bin/env python3
"""Local agent tool. Model scripts run separately and explicitly, never on panel open."""

from pathlib import Path
import subprocess
import hashlib, sys, json, argparse, secrets, webbrowser, shlex, os
from http.server import HTTPServer, BaseHTTPRequestHandler
from importing import ingest, ingest_many, MAX_FILE, MAX_FILES
from urllib.parse import unquote
import bambu
from printing import export, preflight
from history import Store, require, surface_labels, vector, identifier

HERE = Path(__file__).resolve().parent
VIEWER = HERE.parent / "viewer"
EXPORTS = Path.home() / "Downloads" / "Model View"
DEFAULT = Path.home() / ".model-view"


def send(msg):
    print(json.dumps(msg, ensure_ascii=False), flush=True)


def doctor():
    """Probe optional tools only on demand, without opening a design."""
    cad = os.environ.get("MODEL_VIEW_CAD_PYTHON") or str(
        HERE.parent / ".venv-mv-cad/bin/python"
    )
    analysis = os.environ.get("MODEL_VIEW_ANALYSIS_PYTHON") or sys.executable

    def probe(python, check):
        try:
            result = subprocess.run(
                [python, "-I", "-c", check], capture_output=True, timeout=120
            )
            return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    return dict(
        viewer=(VIEWER / "app.js").is_file(),
        analysis=probe(analysis, "import numpy, scipy.sparse, fcl, manifold3d, meshpy.tet"),
        references=probe(analysis, "import cv2, pillow_heif, PIL.Image, scipy.optimize"),
        cad=probe(cad, "from build123d import Box; assert Box(1,1,1).is_valid"),
        cadCommand=shlex.join(["env", "PYTHONPATH=" + str(HERE), cad]),
        example=str(HERE.parent / "examples/bearing_mount.py"),
        guide=str(HERE.parent / "docs/agent.md"),
    )


def resolve_mark(store, model, key, number):
    # Only replay a local selection against its own immutable mesh.
    try:
        require(
            isinstance(key, str)
            and len(key) == 24
            and all(c in "0123456789abcdef" for c in key),
            "Bad key",
        )
        path = store.folder / "Selections" / (key + ".json")
        require(
            not path.parent.is_symlink()
            and not path.is_symlink()
            and path.is_file()
            and path.stat().st_size <= 262144,
            "Bad file",
        )
        raw = path.read_bytes()
        # Older preview edits may have random IDs. Validate against the bound mesh.
        packet = json.loads(raw)
        v = packet.get("edit", packet.get("version"))
        require(
            packet["model"] == model
            and type(v) == int
            and packet["mesh"] == store.version(model, v)["mesh"],
            "Wrong edit",
        )
        fields = {
            "ref",
            "scope",
            "shape",
            "surface",
            "feature",
            "layout",
            "localMm",
            "assemblyMm",
            "right",
            "towardViewer",
        }
        picks = [{k: x for k, x in p.items() if k in fields} for p in packet["picks"]]
        store.packet(model, v, picks)
        return dict(
            key=key,
            number=number,
            edit=v,
            picks=picks,
            comment=packet.get("comment", ""),
        )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        OverflowError,
    ):
        return None


def import_paths(store, model, paths):
    if isinstance(paths, Path):
        paths = [paths]
    require(0 < len(paths) <= MAX_FILES, "Choose up to 32 files.")
    files = []
    remaining = MAX_FILE
    for path in paths:
        p = path.resolve(strict=True)
        require(
            not any(x == ".env" or x.startswith(".env.") for x in p.parts)
            and p.suffix.lower() in (".stl", ".3mf")
            and p.is_file()
            and p.stat().st_size <= remaining,
            "Choose STL or 3MF files totaling at most 32 MiB.",
        )
        with p.open("rb") as f:
            raw = f.read(remaining + 1)
        remaining -= len(raw)
        require(remaining >= 0, "Combined files exceed 32 MiB.")
        files.append((p.name, raw))
    return ingest_many(store, model, files)


def unpack_upload(raw):
    # One bounded UTF-8 JSON line followed by the unmodified file bytes.
    end = raw.find(b"\n", 0, 65536)
    require(end > 0, "Missing import manifest.")
    entries = json.loads(raw[:end])
    require(
        isinstance(entries, list) and 0 < len(entries) <= MAX_FILES,
        "Invalid file count.",
    )
    offset = end + 1
    files = []
    for name, size in entries:
        require(
            isinstance(name, str)
            and 0 < len(name) <= 255
            and Path(name).name == name
            and type(size) is int
            and 0 < size <= len(raw) - offset,
            "Invalid import entry.",
        )
        files.append((name, raw[offset : offset + size]))
        offset += size
    require(offset == len(raw), "Unexpected upload data.")
    return files


def check_pair(store, model, v, parts):
    require(
        type(v) is int
        and v > 0
        and isinstance(parts, list)
        and len(parts) == 2
        and all(isinstance(p, str) for p in parts)
        and parts[0] != parts[1],
        "Choose two different parts.",
    )
    scene = store.scene(model, v)
    require(
        "assembly" in scene and all(p in scene["instances"] for p in parts),
        "Choose parts in the assembled view.",
    )
    return run_check(store, model, "clearance", "--visual", "--", str(v), *parts)


def region_at(store, model, v, data):
    part, face, point = data.get("part"), data.get("face"), data.get("point")
    require(
        type(v) is int
        and v > 0
        and identifier(part)
        and identifier(face)
        and vector(point),
        "Select a mesh point.",
    )
    return run_check(
        store,
        model,
        "regions",
        "--face=" + face,
        "--at",
        *(f"{x:.10f}" for x in point),
        "--",
        str(v),
        part,
    )


def run_check(store, model, *args):
    python = os.environ.get("MODEL_VIEW_ANALYSIS_PYTHON") or sys.executable
    try:
        task = subprocess.run(
            [
                python,
                str(HERE / "analysis_tools.py"),
                "--store",
                str(store.folder),
                "--model",
                model,
                *args,
            ],
            timeout=30,
            capture_output=True,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("The local geometry check could not finish.") from exc
    require(
        task.returncode == 0,
        "Check unavailable. Verify the analysis dependencies and mesh quality.",
    )
    return json.loads(task.stdout)


def serve(store, model, adapter=None, *, browser=True):
    if not (VIEWER / "app.js").is_file():
        raise ValueError("Run npm run build first")
    exports = {}
    checked = {}

    def retain(project, saved):
        key = secrets.token_hex(16)
        checked.clear()
        checked[key] = (project, saved)
        return key
    delivered = 0
    token = secrets.token_hex(24)

    def command():
        return shlex.join(
            [
                sys.executable,
                str(HERE / "model.py"),
                "--store",
                str(store.folder),
                "--model",
                model,
            ]
        )

    catalog = getattr(adapter, "catalog", None)
    require(model or catalog, "Missing model or design catalog")
    chooser = getattr(adapter, "choose_mesh", None)

    def context(v, picks, comment):
        require(
            isinstance(comment, str)
            and len(comment) <= 1200
            and all(c in "\n\t" or c.isprintable() or ord(c) > 159 for c in comment),
            "Invalid annotation",
        )
        comment = comment.strip()
        require(not comment or picks, "Select geometry for a comment")
        packet = (
            store.packet(model, v, picks)
            if picks
            else dict(model=model, version=v, picks=[])
        )
        state = store.status(model)
        head = state["head"]
        require(v or not head, "Select the current design")
        title = store.version(model, v)["title"] if v else "New model"
        release = next(
            (r["number"] for r in state["published"] if r["edit"] == v), None
        )
        label = "Model context"
        if len(picks) > 1:
            label = f"{len(picks)} points"
        elif picks:
            pick = picks[0]
            label = " · ".join(pick["ref"].split("/")[2:])
            if pick.get("scope") == "feature":
                label = packet["picks"][0]["selection"]["label"]
            if pick.get("scope") == "face":
                label = (
                    pick["ref"].split("/")[2]
                    + " · "
                    + packet["picks"][0]["surfaceLabel"]
                )
            if pick.get("scope") == "assembly":
                label = "Assembly"
        heading = (
            f"{title} · v{release} · {label}"
            if release
            else f"{label.replace(' · ', ' ')} · Draft"
            if v
            else title
        )[:150]
        if catalog:
            heading = (catalog.name + " · " + heading)[:150] if v else catalog.name
        packet.update(edit=v, publishedVersion=release)
        if comment:
            packet["comment"] = comment
        packet.update(
            currentAtCapture=head,
            tool=command(),
            guide=str(HERE.parent / "docs/agent.md"),
        )
        raw = json.dumps(packet, separators=(",", ":")).encode()
        folder = store.folder / "Selections"
        require(not folder.is_symlink(), "Invalid selection directory")
        folder.mkdir(exist_ok=True)
        snapshot = folder / (hashlib.sha256(raw).hexdigest()[:24] + ".json")
        try:
            with snapshot.open("xb") as file:
                file.write(raw)
        except FileExistsError:
            require(
                not snapshot.is_symlink()
                and snapshot.is_file()
                and snapshot.stat().st_size == len(raw)
                and snapshot.read_bytes() == raw,
                "Selection snapshot mismatch",
            )
        adapter.draft(snapshot, heading, comment)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, data, status=200, mime="application/json"):
            if not isinstance(data, bytes):
                data = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'",
            )
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.headers.get("Host") != host:
                return self.reply({}, 403)
            if model is None:
                if self.path == "/":
                    return self.reply(
                        catalog.page(token), mime="text/html; charset=utf-8"
                    )
                if self.path == "/choose.js":
                    return self.reply(catalog.script(), mime="text/javascript")
                return self.reply({}, 404)
            if self.path == "/":
                page = (
                    (VIEWER / "index.html").read_text().replace("SESSION_TOKEN", token)
                )
                return self.reply(page.encode(), mime="text/html; charset=utf-8")
            if self.path == "/app.js":
                return self.reply(
                    (VIEWER / "app.js").read_bytes(), mime="text/javascript"
                )
            self.reply({}, 404)

        def do_POST(self):
            nonlocal model, token
            if (
                self.headers.get("Host") != host
                or self.headers.get("Origin") != origin
                or self.headers.get("X-Panel") != token
            ):
                return self.reply({}, 403)
            try:
                length = int(self.headers.get("Content-Length", 0))
                if model is None:
                    require(
                        self.path == "/choose" and 0 < length <= 1024, "Choose a design"
                    )
                    model = catalog.choose(json.loads(self.rfile.read(length)))
                    token = secrets.token_hex(24)
                    return self.reply({"ok": True})
                if self.path == "/import-set":
                    require(0 < length <= MAX_FILE + 65536, "Invalid import size.")
                    raw = self.rfile.read(length)
                    require(len(raw) == length, "Incomplete upload.")
                    return self.reply(ingest_many(store, model, unpack_upload(raw)))
                if self.path == "/import":
                    require(0 < length <= MAX_FILE, "Choose a file up to 32 MiB.")
                    filename = unquote(self.headers.get("X-Filename", ""))
                    raw = self.rfile.read(length)
                    require(len(raw) == length, "Incomplete upload.")
                    return self.reply(ingest(store, model, filename, raw))
                limit = 160000 if self.path in ("/export", "/preflight") else 16384
                require(0 < length <= limit, "Bad request")
                data = json.loads(self.rfile.read(length))
                v = data.get("v")
                if adapter is None and self.path not in (
                    "/pose-check", "/travel-check",
                    "/reviews",
                    "/compare",
                    "/scene",
                    "/history",
                    "/export",
                    "/slice-check",
                    "/preflight",
                    "/printer",
                    "/reveal",
                ):
                    return self.reply({}, 403)
                if self.path in ("/pose-check", "/travel-check"):
                    at = data.get("at", 0)
                    require(type(v) is int and 0 < v < 2**31 and type(at) in (int, float)
                            and 0 <= at <= 1e7, "Invalid edit or time")
                    saved = store.scene(model, v)
                    pair = data.get("parts", list(saved["instances"]))
                    require(isinstance(pair, list) and len(pair) == 2 and pair[0] != pair[1]
                            and all(isinstance(p, str) and p in saved["instances"] for p in pair),
                            "Select two different parts.")
                    require(saved.get("motion") == data.get("motion")
                            and saved.get("motion"), "Motion has changed. Reopen the check.")
                    if self.path == "/travel-check":
                        drive = saved["motion"].get(pair[0])
                        require(drive, "Choose a moving part first.")
                        duration = drive["seconds"] if "seconds" in drive else 60 / abs(drive["rpm"])
                        return self.reply(run_check(store, model, "clearance", "--seconds", str(duration),
                                                    "--samples", "41", "--", str(v), *pair))
                    return self.reply(run_check(store, model, "clearance", "--visual", "--at",
                                                str(at), "--", str(v), *pair))
                if self.path == "/reviews":
                    from reviews import location
                    kind = data.get("kind")
                    if not kind:
                        return self.reply([k for k in ("stress", "photos") if location(store, model, v, k).is_file()])
                    path = location(store, model, v, kind)
                    require(path.is_file() and path.stat().st_size <= 24 << 20, "Review unavailable")
                    return self.reply(path.read_bytes())
                if self.path == "/compare":
                    before = data.get("before")
                    require(all(type(i) is int and 0 < i < 2**31 for i in (before, v)), "Choose saved edits.")
                    opts = ["--source"] if data.get("source") else []
                    return self.reply(run_check(store, model, "compare", str(before), str(v), *opts))
                if self.path == "/region-at":
                    return self.reply(region_at(store, model, v, data))
                if self.path == "/check-pair":
                    return self.reply(check_pair(store, model, v, data.get("parts")))
                if self.path == "/slice-check":
                    return self.reply(bambu.slice_check(store, model, v, data.get("parts"), data.get("profile"), retain=retain))
                if self.path == "/preflight":
                    return self.reply(preflight(store, model, v, data.get("parts")))
                if self.path == "/choose-mesh" and callable(chooser):
                    store.check(model, 0)
                    try:
                        path = chooser()
                        return self.reply(
                            import_paths(store, model, path) if path else {}
                        )
                    except OSError:
                        raise ValueError(
                            "Cannot open that file. Check file permissions."
                        )
                if self.path == "/printer":
                    return self.reply(bambu.settings())
                if self.path == "/export":
                    key = data.get("checked")
                    layout = checked.get(key) if isinstance(key, str) else None
                    require(key is None or (layout and data["format"] == "bambu"),
                            "This layout expired. Test the slice again.")
                    try:
                        result = export(
                            store,
                            model,
                            v,
                            data["format"],
                            data["parts"],
                            EXPORTS,
                            data.get("profile"), checked=layout,
                        )
                    except OSError:
                        return self.reply(
                            dict(
                                error="Could not save to Downloads. Check space and permissions."
                            ),
                            409,
                        )
                    key = None
                    if sys.platform == "darwin":
                        key = secrets.token_hex(16)
                        exports[key] = Path(result["path"])
                    try:
                        if data["format"] != "original":
                            bambu.remember(data["format"], result.get("profile"))
                    except OSError:
                        return self.reply(
                            dict(file=result["file"], reveal=key, preferenceError=True)
                        )
                    return self.reply(dict(file=result["file"], reveal=key))
                if self.path == "/reveal":
                    # Only reveal a file this viewer saved. Never accept a client path.
                    path = exports.get(data.get("key"))
                    require(path is not None, "This export is unavailable.")
                    require(
                        not path.is_symlink() and path.is_file(),
                        "This file was moved or deleted.",
                    )
                    try:
                        subprocess.run(
                            ["/usr/bin/open", "-R", str(path)],
                            check=True,
                            timeout=5,
                            stderr=subprocess.DEVNULL,
                        )
                    except (OSError, subprocess.SubprocessError):
                        return self.reply(dict(error="Could not open Finder."), 409)
                    return self.reply(dict(ok=True))
                if self.path == "/marks":
                    nonlocal delivered
                    serial, keys, review, generation = adapter.marks
                    if generation <= delivered:
                        review = None
                    if data.get("serial") == serial:
                        return self.reply(dict(serial=serial))
                    notes = [
                        resolve_mark(store, model, k, i) for i, k in enumerate(keys, 1)
                    ]
                    target = resolve_mark(store, model, *review) if review else None
                    self.reply(
                        dict(
                            serial=serial,
                            notes=list(filter(None, notes)),
                            generation=generation,
                            review=target,
                            missing=bool(review and not target),
                        )
                    )
                    delivered = generation
                    return
                if self.path == "/history":
                    status = store.status(model)
                    path = (
                        store.motion_path(model, status["head"])
                        if status["head"]
                        else None
                    )
                    stamp = (
                        str(path.stat().st_mtime_ns) if path and path.is_file() else ""
                    )
                    return self.reply(
                        dict(
                            model=model,
                            annotations=adapter is not None,
                            designName=catalog.name if catalog else None,
                            nativeImport=callable(chooser),
                            motionStamp=stamp,
                            **status,
                        )
                    )
                if self.path == "/scene":
                    scene = store.scene(model, v)
                    row = store.version(model, v)
                    if store.imported(model, v):
                        scene["importInfo"] = json.loads(store.read(row["source"]))
                    scene["surfaceLabels"] = {
                        shape: surface_labels(scene, shape) for shape in scene["shapes"]
                    }
                    return self.reply(scene)
                if self.path == "/publish":
                    return self.reply(
                        dict(number=store.publish(model, data["base"], data["label"]))
                    )
                if self.path in ("/undo", "/redo"):
                    return self.reply(
                        dict(v=store.move(model, data["base"], self.path[1:]))
                    )
                if self.path == "/restore":
                    return self.reply(dict(v=store.restore(model, data["base"], v)))
                if self.path == "/draft":
                    context(v, data["picks"], data.get("comment", ""))
                    return self.reply({"ok": True})
                self.reply({}, 404)
            except (ValueError, TypeError, KeyError, AttributeError, IndexError) as err:
                self.reply(dict(error=str(err)[:120]), 409)

    class Local(HTTPServer):
        def get_request(self):
            conn, addr = super().get_request()
            conn.settimeout(2)
            return conn, addr

    with Local(("127.0.0.1", 0), Handler) as server:
        host = "127.0.0.1:" + str(server.server_port)
        origin = "http://" + host
        if adapter is None:
            print(origin, flush=True)
            if browser:
                webbrowser.open(origin)
        else:
            adapter.ready(origin + "/", server.shutdown)
        server.serve_forever(0.1)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", type=Path, default=DEFAULT)
    parser.add_argument("--model")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("doctor", help="Check installed tools without opening a design").add_argument(
        "--strict", action="store_true", help="Fail if a modeling runtime is unavailable"
    )
    sub.add_parser("import").add_argument("file", type=Path, nargs="+")
    sub.add_parser(
        "layout", help="List local bounds and placement of each part"
    ).add_argument("version", type=int)
    assembly = sub.add_parser(
        "compose", help="Set assembly placements without changing source geometry"
    )
    assembly.add_argument("--base", required=True, type=int)
    mode = assembly.add_mutually_exclusive_group(required=True)
    mode.add_argument("--file", type=Path)
    mode.add_argument("--reset", action="store_true")
    assembly.add_argument("--preview", action="store_true")
    assembly.add_argument("--note", default="Updated assembly")
    slicer = sub.add_parser("slice-check")
    slicer.add_argument("version", type=int)
    slicer.add_argument("--part", action="append")
    check = sub.add_parser("preflight")
    check.add_argument("version", type=int)
    check.add_argument("--part", action="append")
    original = sub.add_parser("original")
    original.add_argument("version", type=int)
    original.add_argument("--output", type=Path, required=True)
    output = sub.add_parser("export", help="Save printable parts from one edit")
    output.add_argument("version", type=int)
    output.add_argument("--format", choices=["3mf", "stl", "bambu"], required=True)
    output.add_argument("--part", action="append")
    output.add_argument("--output-dir", type=Path, default=EXPORTS)
    printer = sub.add_parser(
        "printer", help="Inspect or save local printing preferences"
    )
    printer.add_argument(
        "--set", type=Path, help="JSON with machine, plate, process and filament"
    )
    printer.add_argument("--list", action="store_true")
    photos = sub.add_parser("show-photos")
    photos.add_argument("version", type=int)
    photos.add_argument("report", type=Path)
    sub.add_parser("history")
    sub.add_parser("init").add_argument(
        "--id", help="Stable project UUID for idempotent binding"
    )
    sub.add_parser("open").add_argument("--no-browser", action="store_true")
    for name in ["publish", "undo", "redo"]:
        command = sub.add_parser(name)
        command.add_argument("--base", type=int, required=True)
        if name == "publish":
            command.add_argument("--label", required=True)
    motion = sub.add_parser(
        "motion", help="Attach local playback metadata to the current geometry"
    )
    motion.add_argument("--base", required=True, type=int)
    motion.add_argument("--file", type=Path, required=True)
    refs = sub.add_parser(
        "references", help="Prepare photos, fit cameras or compare geometry"
    )
    refs.epilog = "prepare SET PHOTOS... | fit SET MESH OUTPUT | compare SET MESH OUTPUT --lock REPORT [--points CHANGES]. See docs/agent.md for landmarks."
    refs.add_argument("options", nargs=argparse.REMAINDER)
    analysis = sub.add_parser("analyze", help="Read-only geometry checks")
    analysis.add_argument("options", nargs=argparse.REMAINDER)
    pub = sub.add_parser("save")
    for key in ["title", "note", "source", "scene", "base"]:
        pub.add_argument("--" + key, required=True, type=int if key == "base" else str)
    for action in ["source", "scene", "restore"]:
        subp = sub.add_parser(action)
        subp.add_argument("version", type=int)
        if action == "restore":
            subp.add_argument("--base", required=True, type=int)
    args = parser.parse_args()
    if args.action == "doctor":
        report = doctor()
        send(report)
        if args.strict and not all(report[k] for k in ("viewer", "cad", "analysis", "references")):
            raise SystemExit(1)
        return
    if args.action == "printer":
        if args.set:
            bambu.remember("bambu", json.loads(args.set.read_text()))
        preferences = bambu.settings()
        if not args.list:
            preferences.pop("machines")
        return send(preferences)
    if args.action in ("references", "analyze"):
        script = HERE / (
            "references.py" if args.action == "references" else "analysis_tools.py"
        )
        if args.action == "analyze":
            if not args.model:
                parser.error("Use the attached model prefix")
            args.options = [
                "--store",
                str(args.store),
                "--model",
                args.model,
                *args.options,
            ]
        python = os.environ.get("MODEL_VIEW_ANALYSIS_PYTHON") or sys.executable
        os.execv(str(python), [str(python), str(script), *args.options])
    store = Store(args.store)
    model = args.model
    if args.action == "import":
        return send(import_paths(store, model, args.file))
    if args.action == "open" and model is None:
        from uuid import uuid4

        model = store.bind(str(uuid4()))
        print(f"Model ID {model}", file=sys.stderr)
    if args.action == "init":
        from uuid import uuid4

        key = args.id or str(uuid4())
        return send(dict(id=key, model=store.bind(key)))
    require(
        model
        and store.db.execute(
            "SELECT 1 FROM bindings WHERE model=?", (model,)
        ).fetchone(),
        "Use --model with an existing model ID",
    )
    if args.action == "show-photos":
        from reviews import photos
        return send(photos(store, model, args.version, args.report))
    if args.action == "layout":
        from assembly import inventory

        return send(inventory(store.scene(model, args.version)))
    if args.action == "compose":
        from assembly import compose

        changes = None
        if not args.reset:
            path = args.file.resolve(strict=True)
            require(
                path.is_file()
                and path.stat().st_size <= 2**20
                and not any(x == ".env" or x.startswith(".env.") for x in path.parts),
                "Invalid placement file",
            )
            changes = json.loads(path.read_text())
            require(isinstance(changes, dict), "Expected an object keyed by part ID.")
        return send(compose(store, model, args.base, changes, args.note, args.preview))
    if args.action == "slice-check":
        return send(bambu.slice_check(store, model, args.version, args.part))
    if args.action == "preflight":
        return send(preflight(store, model, args.version, args.part))
    if args.action == "original":
        raw = store.original(model, args.version)
        require(
            args.output.suffix.lower()
            == "."
            + json.loads(store.read(store.version(model, args.version)["source"]))[
                "format"
            ]
            and not args.output.name.startswith(".env."),
            "Match the original extension (.stl, .3mf or .zip for multiple files).",
        )
        with args.output.open("xb") as f:
            f.write(raw)
        return send(dict(path=str(args.output), sha256=hashlib.sha256(raw).hexdigest()))
    if args.action == "export":
        return send(
            export(store, model, args.version, args.format, args.part, args.output_dir)
        )
    if args.action == "motion":
        path = args.file.resolve(strict=True)
        require(
            path.is_file()
            and path.stat().st_size <= 65536
            and not any(x == ".env" or x.startswith(".env.") for x in path.parts),
            "Invalid motion file",
        )
        spec = json.loads(path.read_text())
        store.set_motion(model, args.base, spec)
        return send(
            dict(edit=args.base, motion=store.scene(model, args.base)["motion"])
        )
    if args.action == "open":
        return serve(store, model, browser=not args.no_browser)
    if args.action == "history":
        return send(store.status(model))
    if args.action == "publish":
        return send(
            dict(published=store.publish(model, args.base, args.label), edit=args.base)
        )
    if args.action in ("undo", "redo"):
        return send(dict(edit=store.move(model, args.base, args.action)))
    if args.action == "scene":
        return send(store.scene(model, args.version))
    if args.action == "save":

        def read_file(filename, limit):
            p = Path(filename).resolve(strict=True)
            require(
                p.is_file()
                and p.stat().st_size <= limit
                and not any(x == ".env" or x.startswith(".env.") for x in p.parts),
                "Invalid input path",
            )
            return p.read_bytes()

        version = store.save(
            model,
            args.base,
            args.title,
            args.note,
            read_file(args.source, 2**20),
            read_file(args.scene, 32 * 2**20),
        )
    elif args.action == "restore":
        version = store.restore(model, args.base, args.version)
    else:
        key = "mesh" if args.action == "scene" else "source"
        sys.stdout.buffer.write(store.read(store.version(model, args.version)[key]))
        return
    send(dict(model=model, edit=version))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError) as exc:
        sys.exit(str(exc))
