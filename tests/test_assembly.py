from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from io import BytesIO
import json
from assembly import compose, transform
from examples.box import box
from history import Store
from importing import ingest_many
from printing import mesh, write_stl, export, preflight


class AssemblyTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.store = Store(tmp.name)
        self.addCleanup(self.store.db.close)
        data = BytesIO()
        write_stl(data, *mesh("block", box()["shapes"]["box"], 0))
        self.model = ingest_many(
            self.store, None, [("block.stl", data.getvalue())] * 2
        )["model"]
        self.changes = {
            "2-block": dict(
                rotationDeg=[90, 0, 0],
                anchorMm=[0, 0, 10],
                target="1-block",
                targetMm=[0, 0, 10],
            ),
            "1-block": dict(originMm=[0, 0, 0]),
        }

    def apply(self, base=1, **kw):
        return compose(self.store, self.model, base, self.changes, **kw)

    def test_history_isolation(self):
        s, m = self.store, self.model
        before = s.version(m, 1)
        preview = self.apply(preview=True)
        self.assertEqual(preview["parts"]["2-block"]["world"]["minMm"], [0, 0, 10])
        self.assertEqual(s.status(m)["head"], 1)
        self.assertEqual(self.apply()["edit"], 2)
        self.assertEqual(self.apply(2)["edit"], 2)
        self.assertEqual(s.version(m, 2)["mesh"], before["mesh"])
        self.assertEqual(s.version(m, 2)["source"], before["source"])
        self.assertEqual(s.original(m, 2), s.original(m, 1))
        self.assertEqual(preflight(s, m, 2)["parts"], preflight(s, m, 1)["parts"])

        def extract(v):
            return Path(
                export(s, m, v, "stl", ["2-block"], self.out)["path"]
            ).read_bytes()

        self.assertEqual(extract(1), extract(2))
        self.assertEqual(s.move(m, 2, "undo"), 1)
        self.assertNotIn("assembly", s.scene(m, 1))
        self.assertEqual(s.move(m, 1, "redo"), 2)
        self.assertEqual(compose(s, m, 2, None)["edit"], 3)
        self.assertNotIn("assembly", s.scene(m, 3))
        self.assertEqual(s.restore(m, 3, 2), 4)
        self.assertEqual(s.scene(m, 4), s.scene(m, 2))
        self.assertEqual(s.status(m)["published"], [])
        with self.assertRaises(ValueError):
            self.apply(2)

    def test_annotations(self):
        self.apply()
        pick = dict(
            ref=self.model + "/2/2-block",
            shape="2-block",
            localMm=[0, 24, 10],
            right=[1, 0, 0],
            towardViewer=[0, 0, 1],
            assemblyMm=[0, 0, 34],
            layout="assembly",
        )

        def packet():
            return self.store.packet(self.model, 2, [pick])["picks"][0]

        self.assertEqual(packet()["sourceMm"], [50, 24, 10])
        pick["layout"] = "source"
        with self.assertRaises(ValueError):
            packet()
        pick["assemblyMm"] = [50, 24, 10]
        self.assertAlmostEqual(packet()["assembledMm"][2], 34)
        self.assertAlmostEqual(packet()["assembledMm"][1], 0)

    def test_bad_changes(self):
        for bad in (
            {"missing": {"originMm": [0] * 3}},
            {"1-block": {"rotationDeg": [0, 0, None]}},
            {"1-block": {"scale": 2}},
            {"1-block": {"originMm": [0, 0, float("nan")]}},
            {"1-block": self.changes["2-block"]},
        ):
            with self.assertRaises(ValueError):
                compose(self.store, self.model, 1, bad)
        self.assertEqual(self.store.status(self.model)["head"], 1)

    def test_xyz_order_and_partial_update(self):
        point = transform(
            dict(originMm=[10, 20, 30], rotationDeg=[90, 90, 90]), [1, 2, 3]
        )
        for value, expected in zip(point, [13, 22, 29]):
            self.assertAlmostEqual(value, expected)
        self.apply()
        compose(self.store, self.model, 2, {"1-block": dict(originMm=[0, 1, 2])})
        self.assertEqual(
            self.store.placements(self.model, 2)["2-block"],
            self.store.placements(self.model, 3)["2-block"],
        )

    def test_geometry_edits_keep_stable_placements(self):
        self.apply()
        store, model = self.store, self.model
        scene = json.loads(store.read(store.version(model, 2)["mesh"]))
        store.save(
            model, 2, "Edited", "New source", b"updated", json.dumps(scene).encode()
        )
        self.assertEqual(store.placements(model, 2), store.placements(model, 3))
        scene["instances"]["new"] = scene["instances"].pop("1-block")
        with self.assertRaisesRegex(ValueError, "identities changed"):
            store.save(
                model, 3, "Renamed", "Change", b"new", json.dumps(scene).encode()
            )
        self.assertEqual(store.status(model)["head"], 3)
