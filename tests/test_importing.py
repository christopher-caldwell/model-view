import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from examples.box import box
from history import Store
from importing import ingest, ingest_many
from printing import export, mesh, preflight, write_3mf, write_stl


class TestImport(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(tmp.name)
        self.addCleanup(self.store.db.close)
        self.dest = Path(tmp.name)
        self.block = mesh("block", box()["shapes"]["box"], 0)

    def test_duplicate_names_and_original(self):
        data = io.BytesIO()
        write_3mf(data, [("block", self.block)] * 2)
        raw = data.getvalue()
        result = ingest(self.store, None, "pair.3mf", raw)
        model = result["model"]
        self.assertEqual(result["triangles"], 24)
        instances = self.store.scene(model, 1)["instances"]
        self.assertEqual(list(instances), ["block", "block-2"])
        self.assertNotEqual(
            instances["block"]["origin"], instances["block-2"]["origin"]
        )
        with self.assertRaises(ValueError):
            ingest(self.store, model, "duplicate.3mf", raw)
        receipt = export(self.store, model, 1, "original", None, self.dest)
        self.assertEqual(Path(receipt["path"]).read_bytes(), raw)
        self.assertEqual(self.store.cursor(model)[0], 1)

    def test_binary_and_ascii(self):
        data = io.BytesIO()
        write_stl(data, *self.block)
        model = ingest(self.store, None, "block.stl", data.getvalue())["model"]
        report = preflight(self.store, model, 1)["parts"][0]
        self.assertEqual(report["bedContactMm2"], 960)
        self.assertEqual(report["steepAreaMm2"], 0)
        raw = b"solid open\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid"
        model = ingest(self.store, None, "sheet.stl", raw)["model"]
        self.assertIn("open mesh", preflight(self.store, model, 1)["parts"][0]["issue"])
        self.assertEqual(self.store.original(model, 1), raw)

    def test_raised_surface_and_plate_metadata(self):
        data = io.BytesIO()
        write_3mf(data, [("test", self.block)])
        with ZipFile(data, "a") as z:
            z.writestr(
                "Metadata/model_settings.config",
                '<config><plate/><plate><model_instance><metadata key="object_id" value="1"/></model_instance></plate></config>',
            )
        model = ingest(self.store, None, "test.3mf", data.getvalue())["model"]
        scene = self.store.scene(model, 1)
        self.assertEqual(scene["instances"]["test"]["plate"], 2)
        face = scene["shapes"]["test"]["mesh-1"]
        offset = len(face[1]) // 3
        face[1] += [x + (15 if i % 3 == 2 else 0) for i, x in enumerate(face[1])]
        face[2] += [i + offset for i in face[2]]
        self.store.save(
            model,
            1,
            "Pair",
            "Raised",
            self.store.read(self.store.version(model, 1)["source"]),
            json.dumps(scene).encode(),
        )
        self.assertIsNone(self.store.imported(model, 2))
        self.assertEqual(
            preflight(self.store, model, 2)["parts"][0]["steepAreaMm2"], 960
        )
        self.store.restore(model, 2, 1)
        self.assertEqual(self.store.original(model, 3), data.getvalue())

    def test_invalid_input(self):
        data = io.BytesIO()
        with ZipFile(data, "w") as z:
            z.writestr("3D/3dmodel.model", "<!DOCTYPE x><model/>")
        for name, raw in [
            ("empty.stl", b"solid"),
            ("bad.3mf", b"bad"),
            ("bad.3mf", data.getvalue()),
        ]:
            with self.assertRaises(ValueError):
                ingest(self.store, None, name, raw)
        self.assertEqual(
            self.store.db.execute("SELECT count(*) FROM versions").fetchone()[0], 0
        )

    def test_batch_duplicate_plate_ids_and_exact_recovery(self):
        data = io.BytesIO()
        write_3mf(data, [("part", self.block)] * 2)
        with ZipFile(data, "a") as z:
            z.writestr(
                "Metadata/model_settings.config",
                '<config><plate/><plate><model_instance><metadata key="object_id" value="1"/></model_instance></plate></config>',
            )
        raw = data.getvalue()
        stl = io.BytesIO()
        write_stl(stl, *self.block)
        batch = [("same.3mf", raw)] * 2 + [("part.stl", stl.getvalue())]
        result = ingest_many(self.store, None, batch)
        model = result["model"]
        self.assertEqual(
            (result["files"], result["parts"], result["plates"]), (3, 5, 2)
        )
        self.assertNotIn("sources", result)
        scene = self.store.scene(model, 1)
        instances = scene["instances"]
        self.assertEqual(len(set(tuple(v["origin"]) for v in instances.values())), 5)
        self.assertEqual(instances["1-part"]["plate"], 1)
        self.assertEqual(instances["2-part"]["plate"], 2)
        manifest = json.loads(self.store.read(self.store.version(model, 1)["source"]))
        self.assertEqual(manifest["sources"][1]["plates"], {"2": 2})
        with ZipFile(io.BytesIO(self.store.original(model, 1))) as z:
            self.assertEqual(
                [z.read(n) for n in z.namelist()], [raw, raw, stl.getvalue()]
            )
        self.assertEqual(len(self.store.status(model)["edits"]), 1)
        self.assertEqual(self.store.status(model)["published"], [])

    def test_batch_rejects_partial_import(self):
        data = io.BytesIO()
        write_stl(data, *self.block)
        with self.assertRaisesRegex(ValueError, "File 2"):
            ingest_many(
                self.store, None, [("ok.stl", data.getvalue()), ("broken.3mf", b"bad")]
            )
        self.assertEqual(
            self.store.db.execute("SELECT count(*) FROM versions").fetchone()[0], 0
        )

    def test_repeated_instances_after_placement_restore_and_reimport(self):
        from assembly import compose

        buf = io.BytesIO()
        write_3mf(buf, [("pivot_pin.1", self.block)])
        archive = io.BytesIO()
        with ZipFile(buf) as source, ZipFile(archive, "w") as out:
            for entry in source.namelist():
                data = source.read(entry)
                if entry == "3D/3dmodel.model":
                    data = data.replace(
                        b"</build>",
                        b'<item objectid="1" transform="-1 0 0 0 1 0 0 0 1 100 0 0"/>'
                        b'<item objectid="1" printable="0" transform="1 0 0 0 1 0 0 0 1 150 0 0"/></build>',
                    )
                out.writestr(entry, data)
            out.writestr("Metadata/model_settings.config", "<config>" + "".join(
                f'<plate><model_instance><metadata key="object_id" value="1"/>'
                f'<metadata key="instance_id" value="{i}"/></model_instance></plate>'
                for i in range(3)
            ) + "</config>")
        raw = archive.getvalue()
        s = self.store
        m = ingest(s, None, "pins.3mf", raw)["model"]
        first = s.scene(m, 1)
        ids = ["pivot_pin.1", "pivot_pin.1-2", "pivot_pin.1-3"]
        self.assertEqual(list(first["instances"]), ids)
        self.assertEqual([first["instances"][key]["plate"] for key in ids], [1, 2, 3])
        self.assertFalse(first["instances"][ids[2]]["printable"])
        compose(s, m, 1, {ids[1]: dict(originMm=[0, 20, 30], rotationDeg=[90, 0, 0])})
        s.restore(m, 2, 1)
        for edit in [2, 3]:
            current = s.scene(m, edit)
            for key in ("instances", "shapes"):
                self.assertEqual(current[key], first[key])
            self.assertEqual(s.original(m, edit), raw)
            result = export(s, m, edit, "3mf", None, self.dest)
            self.assertEqual(result["parts"], ids[:2])
            copied = ingest(s, None, "copy.3mf", Path(result["path"]).read_bytes())
            copy = s.scene(copied["model"], 1)
            self.assertEqual(list(copy["instances"]), ids[:2])
            for key in ids[:2]:
                self.assertEqual(mesh(key, copy["shapes"][key], 0), mesh(key, first["shapes"][key], 0))
        self.assertEqual(s.status(m)["head"], 3)
