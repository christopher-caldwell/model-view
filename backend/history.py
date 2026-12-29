"""Immutable source + render data. Reading history never executes model code."""

import hashlib, json, math, re, sqlite3, zlib
from pathlib import Path
from uuid import UUID, uuid4
from surface_names import surface_labels


def require(ok, message):
    if not ok:
        raise ValueError(message)


def finite(n):
    return type(n) in (int, float) and abs(n) < 1e9 and math.isfinite(n)


def vector(v):
    return isinstance(v, list) and len(v) == 3 and all(map(finite, v))


def identifier(name):
    return (
        isinstance(name, str)
        and name not in ("constructor", "__proto__", "prototype")
        and re.fullmatch(r"[A-Za-z0-9_.-]{1,72}", name)
    )


def validate_motion(motion, instances):
    require(
        isinstance(motion, dict) and 0 < len(motion) <= 256,
        "Expected moving instance IDs",
    )
    for name, spec in motion.items():
        if isinstance(spec, dict) and "angleDeg" in spec:
            pitch = spec.get("pitchMm", 0)
            require("pitchMm" not in spec or finite(pitch) and 0 < abs(pitch) <= 100,
                    "Use a signed screw advance in mm per turn")
            require(name in instances and set(spec) - {"pitchMm"} == {"axis", "pivot", "angleDeg", "seconds"}
                    and vector(spec["axis"]) and math.hypot(*spec["axis"]) > 1e-9 and vector(spec["pivot"])
                    and finite(spec["angleDeg"]) and 0 < abs(spec["angleDeg"]) <= (36000 if pitch else 360)
                    and finite(spec["seconds"]) and .1 <= spec["seconds"] <= 600,
                    "Invalid hinge axis, pivot, angle or duration")
            continue
        if isinstance(spec, dict) and "travelMm" in spec:
            require(name in instances and set(spec) == {"axis", "travelMm", "seconds"}
                    and vector(spec["axis"]) and math.hypot(*spec["axis"]) > 1e-9
                    and finite(spec["travelMm"]) and 0 < spec["travelMm"] <= 10000
                    and finite(spec["seconds"]) and .1 <= spec["seconds"] <= 600,
                    "Invalid slide axis, travel or duration")
            continue
        require(
            name in instances
            and isinstance(spec, dict)
            and set(spec) == {"axis", "pivot", "rpm"},
            "Invalid rotor or unknown instance",
        )
        require(
            vector(spec["axis"])
            and math.hypot(*spec["axis"]) > 1e-9
            and vector(spec["pivot"]),
            "Invalid local rotation axis or pivot",
        )
        require(
            finite(spec["rpm"]) and 0 < abs(spec["rpm"]) <= 300,
            "Use a visible playback rate up to 300 rpm",
        )


def validate(scene):
    require(
        isinstance(scene, dict)
        and (set(scene) - {"motion", "assembly"})
        in ({"instances", "shapes"}, {"instances", "shapes", "features"}),
        "Expected instances and shapes",
    )
    shapes, instances = scene["shapes"], scene["instances"]
    require(
        isinstance(shapes, dict)
        and isinstance(instances, dict)
        and 0 < len(instances) <= 2000,
        "Empty or excessive assembly",
    )
    for name, faces in shapes.items():
        require(identifier(name) and isinstance(faces, dict) and faces, "Invalid shape")
        for key, (kind, vertices, indices) in faces.items():
            require(identifier(key) and identifier(kind), "Invalid face")
            require(
                isinstance(vertices, list)
                and len(vertices) >= 9
                and len(vertices) % 3 == 0
                and all(map(finite, vertices)),
                "Bad vertices",
            )
            require(
                isinstance(indices, list)
                and indices
                and len(indices) % 3 == 0
                and all(type(i) == int and 0 <= 3 * i < len(vertices) for i in indices),
                "Bad triangle indices",
            )
    groups = scene.get("features", {})
    require(
        isinstance(groups, dict) and groups.keys() <= shapes.keys(),
        "Unknown feature shape",
    )
    for shape, features in groups.items():
        require(
            isinstance(features, dict) and 0 < len(features) <= 2000,
            "Invalid feature map",
        )
        for key, f in features.items():
            require(identifier(key) and isinstance(f, dict), "Invalid feature key")
            label = f.get("label")
            require(
                isinstance(label, str)
                and label.isprintable()
                and 0 < len(label.strip()) <= 64,
                "Invalid feature name",
            )
            members = f.get("faces")
            require(
                isinstance(members, list)
                and members
                and all(identifier(x) for x in members)
                and len(set(members)) == len(members)
                and set(members) <= shapes[shape].keys(),
                "Unknown feature surface",
            )
            labels = f.get("surfaceLabels", {})
            require(
                isinstance(labels, dict)
                and labels.keys() <= set(members)
                and all(
                    isinstance(t, str) and t.isprintable() and 0 < len(t.strip()) <= 64
                    for t in labels.values()
                ),
                "Invalid surface names",
            )
            seen = {key}
            parent = f.get("parent")
            while parent is not None:
                require(
                    identifier(parent)
                    and parent in features
                    and parent not in seen
                    and len(seen) < 12,
                    "Invalid feature hierarchy",
                )
                seen.add(parent)
                node = features[parent]
                require(
                    isinstance(node, dict)
                    and isinstance(node.get("faces"), list)
                    and set(members) <= set(node["faces"]),
                    "Parent must include child surfaces",
                )
                parent = node.get("parent")
    if "assembly" in scene:
        from assembly import validate_assembly

        validate_assembly(scene["assembly"], instances)
    if "motion" in scene:
        validate_motion(scene["motion"], instances)
    total = 0
    for key, part in instances.items():
        require(
            identifier(key) and isinstance(part, dict) and part.get("shape") in shapes,
            "Unknown part",
        )
        require(vector(part.get("origin")) and finite(part.get("yaw")), "Invalid pose")
        require(type(part.get("printable", True)) is bool, "Invalid printable flag")
        require(
            "plate" not in part
            or type(part["plate"]) is int
            and 0 < part["plate"] <= 2000,
            "Invalid plate",
        )
        total += len(shapes[part["shape"]])
    require(total <= 30000, "Too many placed faces")


def unpack(data):
    raw = zlib.decompress(data[1])
    require(hashlib.sha256(raw).hexdigest() == data[0], "Corrupt object")
    return raw


class Store:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.folder / "models.sqlite3")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS bindings(chat TEXT PRIMARY KEY, model TEXT UNIQUE NOT NULL);
        CREATE TABLE IF NOT EXISTS objects(hash TEXT PRIMARY KEY, bytes BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS placements(model TEXT, edit INTEGER, poses TEXT NOT NULL, PRIMARY KEY(model,edit));
        CREATE TABLE IF NOT EXISTS imports(model TEXT, source TEXT, original TEXT, PRIMARY KEY(model, source));
        CREATE TABLE IF NOT EXISTS versions(model TEXT, v INTEGER, title TEXT, note TEXT,
        created TEXT DEFAULT CURRENT_TIMESTAMP, source TEXT, mesh TEXT, restored INTEGER,
        PRIMARY KEY(model,v));
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS milestones(model TEXT, number INTEGER, edit INTEGER, label TEXT,
          created TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(model,number), UNIQUE(model,edit));
        CREATE TABLE IF NOT EXISTS cursors(model TEXT PRIMARY KEY, head INTEGER, redo TEXT);
        CREATE TABLE IF NOT EXISTS ancestry(model TEXT, edit INTEGER, parent INTEGER, PRIMARY KEY(model,edit));
        INSERT OR IGNORE INTO milestones SELECT model,v,v,note,created FROM versions
          WHERE model NOT IN (SELECT model FROM cursors);
        INSERT OR IGNORE INTO ancestry SELECT model,v,v-1 FROM versions
          WHERE model NOT IN (SELECT model FROM cursors);
        INSERT OR IGNORE INTO cursors SELECT model,max(v),'[]' FROM versions GROUP BY model;
        COMMIT;
        """)

    def bind(self, chat):
        key = str(UUID(chat))
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO bindings VALUES(?,?)", (key, str(uuid4()))
            )
        return self.db.execute(
            "SELECT model FROM bindings WHERE chat=?", (key,)
        ).fetchone()[0]

    def history(self, model):
        return [
            dict(row)
            for row in self.db.execute(
                "SELECT v.*,a.parent FROM versions v JOIN ancestry a ON a.edit=v.v AND a.model=v.model WHERE v.model=? ORDER BY v.v DESC",
                (model,),
            )
        ]

    def version(self, model, v):
        row = self.db.execute(
            "SELECT * FROM versions WHERE model=? AND v=?", (model, v)
        ).fetchone()
        require(row, "Unknown version")
        return dict(row)

    def read(self, sha):
        return unpack(
            self.db.execute(
                "SELECT hash,bytes FROM objects WHERE hash=?", (sha,)
            ).fetchone()
        )

    def cursor(self, model):
        cur = self.db.execute(
            "SELECT head,redo FROM cursors WHERE model=?", (model,)
        ).fetchone()
        return (cur[0], json.loads(cur[1])) if cur else (0, [])

    def check(self, model, base):
        require(
            self.db.execute(
                "SELECT 1 FROM bindings WHERE model=?", (model,)
            ).fetchone(),
            "Unknown model",
        )
        head, redo = self.cursor(model)
        require(
            type(base) == int and head == base,
            "Model changed. Review the current edit first.",
        )
        return redo

    def status(self, model):
        with self.db:
            self.db.execute("BEGIN")
            head, redo = self.cursor(model)
            releases = [
                dict(r)
                for r in self.db.execute(
                    "SELECT * FROM milestones WHERE model=? ORDER BY number DESC",
                    (model,),
                )
            ]
            edits = self.history(model)
            parents = {r["v"]: r["parent"] for r in edits}
            numbers = {r["edit"]: r["number"] for r in releases}
            cursor = head
            while cursor and cursor not in numbers:
                cursor = parents[cursor]
            return dict(
                head=head,
                baseVersion=numbers.get(cursor),
                canUndo=head > 1,
                canRedo=bool(redo),
                published=releases,
                edits=edits,
            )

    def publish(self, model, base, label):
        require(
            isinstance(label, str)
            and label.isprintable()
            and 0 < len(label.strip()) <= 160,
            "Enter a version name",
        )
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.check(model, base)
            require(base > 0, "No design yet")
            existing = self.db.execute(
                "SELECT number FROM milestones WHERE model=? AND edit=?", (model, base)
            ).fetchone()
            if existing:
                return existing[0]
            n = self.db.execute(
                "SELECT coalesce(max(number),0)+1 FROM milestones WHERE model=?",
                (model,),
            ).fetchone()[0]
            self.db.execute(
                "INSERT INTO milestones(model,number,edit,label) VALUES(?,?,?,?)",
                (model, n, base, label.strip()),
            )
            return n

    def move(self, model, base, direction):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            redo = self.check(model, base)
            if direction == "undo":
                require(base > 1, "Nothing to undo")
                target = self.db.execute(
                    "SELECT parent FROM ancestry WHERE model=? AND edit=?",
                    (model, base),
                ).fetchone()[0]
                redo.append(base)
            else:
                require(direction == "redo" and redo, "Nothing to redo")
                target = redo.pop()
            self.db.execute(
                "UPDATE cursors SET head=?,redo=? WHERE model=?",
                (target, json.dumps(redo), model),
            )
            return target

    def save(
        self,
        model,
        base,
        title,
        note,
        source,
        mesh,
        restored=None,
        *,
        original=None,
        assembly=...,
    ):
        require(
            0 < len(source) <= 2**20 and 0 < len(mesh) <= 32 * 2**20,
            "Invalid source or mesh size",
        )
        require(source.decode().strip() and b"\0" not in source, "Expected text source")
        require(
            0 < len(title.strip()) <= 64
            and 0 < len(note.strip()) <= 160
            and all(c.isprintable() for c in title + note),
            "Invalid title or note",
        )
        scene = json.loads(mesh)
        validate(scene)
        if "assembly" in scene:
            require(assembly is ..., "Duplicate assembly.")
            assembly = scene.pop("assembly")
            mesh = json.dumps(scene, separators=(",", ":")).encode()
        elif assembly is ...:
            # Ordinary geometry saves retain placements for stable instance IDs.
            # A reset or restore explicitly supplies None to remove them.
            assembly = self.placements(model, base) if base else None
            if assembly is not None:
                old = json.loads(self.read(self.version(model, base)["mesh"]))[
                    "instances"
                ]
                require(
                    {k: i["shape"] for k, i in old.items()}
                    == {k: i["shape"] for k, i in scene["instances"].items()},
                    "Instance identities changed. Supply a complete assembly map or explicitly reset the layout.",
                )
        if assembly is not None:
            from assembly import validate_assembly

            validate_assembly(assembly, scene["instances"])
        if not restored:
            require(
                set(scene.get("features", {})) == set(scene["shapes"]),
                "Supply a feature map for every shape. See docs/agent.md.",
            )
        objects = [
            (hashlib.sha256(b).hexdigest(), zlib.compress(b)) for b in [source, mesh]
        ]
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.check(model, base)
            current = self.version(model, base) if base else None
            if (
                current
                and not restored
                and self.placements(model, base) == assembly
                and (current["source"], current["mesh"])
                == (objects[0][0], objects[1][0])
            ):
                return base
            head = self.db.execute(
                "SELECT coalesce(max(v),0) FROM versions WHERE model=?", (model,)
            ).fetchone()[0]
            if original is not None:
                digest = hashlib.sha256(original).hexdigest()
                objects.append((digest, zlib.compress(original, 1)))
                self.db.execute(
                    "INSERT INTO imports VALUES(?,?,?)", (model, objects[0][0], digest)
                )
            self.db.executemany("INSERT OR IGNORE INTO objects VALUES(?,?)", objects)
            self.db.execute(
                "INSERT INTO versions(model,v,title,note,source,mesh,restored) VALUES(?,?,?,?,?,?,?)",
                (model, head + 1, title, note, objects[0][0], objects[1][0], restored),
            )
            if assembly is not None:
                self.db.execute(
                    "INSERT INTO placements VALUES(?,?,?)",
                    (model, head + 1, json.dumps(assembly)),
                )
            self.db.execute(
                "INSERT INTO ancestry VALUES(?,?,?)", (model, head + 1, base)
            )
            self.db.execute(
                "INSERT OR REPLACE INTO cursors VALUES(?,?,'[]')", (model, head + 1)
            )
        return head + 1

    def placements(self, model, v):
        # A read-only analysis worker can open an older store before migration.
        if not self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='placements'"
        ).fetchone():
            return None
        row = self.db.execute(
            "SELECT poses FROM placements WHERE model=? AND edit=?", (model, v)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def imported(self, model, v):
        version = self.version(model, v)
        return self.db.execute(
            """SELECT original FROM imports JOIN versions USING(model,source)
            WHERE model=? AND v=1 AND source=? AND mesh=?""",
            (model, version["source"], version["mesh"]),
        ).fetchone()

    def original(self, model, v):
        row = self.imported(model, v)
        require(row, "This edit has no imported file.")
        return self.read(row[0])

    def restore(self, model, base, v):
        require(type(v) == int and 0 < v and v != base, "Select a different edit")
        row = self.version(model, v)
        return self.save(
            model,
            base,
            row["title"],
            ("Restored · " + row["note"])[:160],
            self.read(row["source"]),
            self.read(row["mesh"]),
            v,
            assembly=self.placements(model, v),
        )

    def motion_path(self, model, v):
        row = self.version(model, v)
        return self.folder / "Motion" / model / (row["mesh"] + ".json")

    def set_motion(self, model, v, spec):
        require(self.status(model)["head"] == v, "Current edit changed")
        scene = json.loads(self.read(self.version(model, v)["mesh"]))
        validate_motion(spec, scene["instances"])
        path = self.motion_path(model, v)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix("." + uuid4().hex)
        temp.write_text(json.dumps(spec, allow_nan=False))
        temp.replace(path)

    def scene(self, model, v):
        row = self.version(model, v)
        scene = json.loads(self.read(row["mesh"]))
        poses = self.placements(model, v)
        if poses is not None:
            scene["assembly"] = poses
        if "features" in scene:
            # Derive IDs from immutable source geometry, never playback overrides.
            from sections import enrich

            enrich(scene)
        path = self.motion_path(model, v)
        if path.is_file():
            spec = json.loads(path.read_text())
            validate_motion(spec, scene["instances"])
            scene["motion"] = spec
        if "features" not in scene:
            from export_scene import legacy_features

            scene["features"] = legacy_features(row["mesh"], scene)
        return scene

    def packet(self, model, v, picks):
        require(
            type(v) == int and isinstance(picks, list) and 0 < len(picks) <= 16,
            "Invalid picks",
        )
        row = self.version(model, v)
        scene = self.scene(model, v)
        picks = [dict(p) for p in picks]
        for pick in picks:
            require(
                set(pick) - {"scope", "feature", "surface", "layout"}
                == {"ref", "shape", "localMm", "assemblyMm", "right", "towardViewer"},
                "Unexpected fields",
            )
            mid, rev, p, *face = pick["ref"].split("/")
            require(
                mid == model and rev == str(v) and p in scene["instances"],
                "Wrong model or version",
            )
            item = scene["instances"][p]
            require(
                item["shape"] == pick["shape"]
                and (
                    not face
                    or len(face) == 1
                    and face[0] in scene["shapes"][item["shape"]]
                ),
                "Unknown surface",
            )
            scope = pick.get("scope", "face" if face else "part")
            surface = pick.get("surface", face[0] if face else None)
            groups = scene["features"].get(item["shape"], {})
            require(
                scope in ("face", "feature", "part", "assembly")
                and bool(face) == (scope == "face"),
                "Invalid scope",
            )
            require(
                surface in scene["shapes"][item["shape"]]
                if surface is not None
                else scope == "part",
                "Unknown hit",
            )
            if face:
                require(face[0] == surface, "Wrong surface")
                pick["surfaceLabel"] = surface_labels(scene, item["shape"])[surface]
            if scope == "feature":
                key = pick.get("feature")
                require(
                    key in groups and surface in groups[key]["faces"],
                    "Feature does not contain pick",
                )
                node = groups[key]
                pick["selection"] = dict(
                    id=key, **{k: val for k, val in node.items() if k != "id"}
                )
                pick["ancestors"] = []
                while node.get("parent"):
                    key = node["parent"]
                    node = groups[key]
                    pick["ancestors"].append(dict(id=key, label=node["label"]))
            elif scope == "assembly":
                pick["instances"] = list(scene["instances"])
            require(
                all(
                    vector(pick[k])
                    for k in ["localMm", "assemblyMm", "right", "towardViewer"]
                ),
                "Invalid pick",
            )
            from assembly import placement, transform

            layout = pick.get("layout", "assembly")
            require(layout in ("source", "assembly"), "Unknown layout.")
            pos = transform(placement(scene, p, layout), pick["localMm"])
            require(
                all(abs(a - b) < 0.002 for a, b in zip(pos, pick["assemblyMm"])),
                "Invalid transform",
            )
            if "assembly" in scene:
                pick["layout"] = layout
                pick["sourceMm"] = transform(
                    placement(scene, p, "source"), pick["localMm"]
                )
                pick["assembledMm"] = transform(placement(scene, p), pick["localMm"])
        return dict(model=model, version=v, edit=v, mesh=row["mesh"], picks=picks)
