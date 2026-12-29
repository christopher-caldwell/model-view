from history import Store
from unittest import TestCase, main
from uuid import uuid4
from tempfile import TemporaryDirectory
from pathlib import Path
import json


class TestStore(TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.store = Store(d.name)
        self.addCleanup(self.store.db.close)
        self.chat = str(uuid4())
        self.a = self.store.bind(self.chat)
        self.b = self.store.bind(str(uuid4()))
        self.scene = {
            "features": {"fastener": {"cap": {"label": "Cap", "faces": ["top"]}}},
            "instances": {"nut": {"shape": "fastener", "origin": [1, 2, 3], "yaw": 90}},
            "shapes": {
                "fastener": {"top": ["PLANE", [0, 0, 0, 1, 0, 0, 0, 1, 0], [0, 1, 2]]}
            },
        }

    def pub(self, v=0, src=b"example"):
        return self.store.save(
            self.a, v, "Bracket", "edit", src, json.dumps(self.scene).encode()
        )

    def test_preview_motion(self):
        from export_scene import gear_pair, spin

        self.assertEqual(gear_pair("a", "b", [12, 24])["b"]["rpm"], -6)
        self.pub()
        m = {"nut": spin(10, axis=(1, 0, 0))}
        self.store.set_motion(self.a, 1, m)
        self.assertEqual(self.store.scene(self.a, 1)["motion"], m)
        self.assertEqual(len(self.store.history(self.a)), 1)
        for bad in [
            {"nut": spin(20, axis=(0, 0, 0))},
            {"missing": spin(1)},
            {"nut": spin(float("nan"))},
        ]:
            with self.assertRaises(ValueError):
                self.store.set_motion(self.a, 1, bad)
        self.scene["instances"]["nut"]["yaw"] = 45
        self.pub(1)
        self.assertNotIn("motion", self.store.scene(self.a, 2))
        with self.assertRaises(ValueError):
            self.store.set_motion(self.a, 1, m)
        self.scene["motion"] = m
        self.pub(2)
        self.assertEqual(self.store.scene(self.a, 3)["motion"], m)

    def test_independent(self):
        self.pub()
        self.assertEqual(self.store.bind(self.chat), self.a)
        self.assertEqual(self.store.history(self.b), [])
        with self.assertRaises(ValueError):
            self.store.restore(self.b, 1, 1)

    def test_restore_and_reopen(self):
        self.pub()
        self.pub(1, b"different")
        self.assertEqual(self.store.restore(self.a, 2, 1), 3)
        h = Store(self.store.folder)
        self.addCleanup(h.db.close)
        self.assertEqual(h.read(h.version(self.a, 3)["source"]), b"example")
        self.assertEqual(h.read(h.version(self.a, 2)["source"]), b"different")
        self.assertEqual(h.version(self.a, 3)["restored"], 1)

    def test_repeated_and_stale(self):
        self.pub()
        self.assertEqual(self.pub(1), 1)
        with self.assertRaises(ValueError):
            self.pub(0, b"late")
        self.assertEqual(len(self.store.history(self.a)), 1)

    def test_bad_mesh(self):
        self.pub()
        self.scene["shapes"]["fastener"]["top"][2][-1] = 10
        with self.assertRaises(ValueError):
            self.pub(1)
        self.assertEqual(len(self.store.history(self.a)), 1)

    def test_review_requires_the_bound_mesh_and_local_selection(self):
        from model import resolve_mark

        self.pub()
        pick = dict(
            ref=self.a + "/1/nut/top", shape="fastener",
            localMm=[1, 0, 0], assemblyMm=[1, 3, 3],
            right=[1, 0, 0], towardViewer=[0, 1, 0],
        )
        packet = self.store.packet(self.a, 1, [pick])
        key = "a" * 24
        folder = self.store.folder / "Selections"
        folder.mkdir()
        path = folder / (key + ".json")
        self.assertIsNone(resolve_mark(self.store, self.a, key, 1))
        path.write_text(json.dumps(packet))
        self.assertEqual(resolve_mark(self.store, self.a, key, 2)["number"], 2)
        self.assertIsNone(resolve_mark(self.store, self.b, key, 1))
        path.write_text(json.dumps(dict(packet, mesh="stale")))
        self.assertIsNone(resolve_mark(self.store, self.a, key, 1))
        path.write_text(json.dumps(packet))
        other = folder.rename(self.store.folder / "other")
        folder.symlink_to(other, target_is_directory=True)
        self.assertIsNone(resolve_mark(self.store, self.a, key, 1))

    def test_target(self):
        self.pub()
        p = dict(
            ref=self.a + "/1/nut/top",
            shape="fastener",
            localMm=[1, 0, 0],
            assemblyMm=[1, 3, 3],
            right=[1, 0, 0],
            towardViewer=[0, 1, 0],
        )
        self.store.packet(self.a, 1, [p])
        self.pub(1, b"new")
        for change in [
            dict(ref=self.b + "/1/nut/top"),
            dict(ref=self.a + "/2/nut/top"),
            dict(ref=self.a + "/1/nut/bad"),
            dict(assemblyMm=[1, 2, 3]),
        ]:
            with self.assertRaises(ValueError):
                self.store.packet(self.a, 1, [dict(p, **change)])
        self.store.packet(self.a, 1, [p])

    def test_corruption(self):
        self.pub()
        sha = self.store.version(self.a, 1)["source"]
        self.store.db.execute(
            "update objects set bytes=(select bytes from objects where hash!=? limit 1) where hash=?",
            (sha, sha),
        )
        with self.assertRaises(ValueError):
            self.store.read(sha)

    def test_branch_and_publish(self):
        s, m = self.store, self.a
        self.pub()
        self.assertEqual(s.status(m)["published"], [])
        self.assertEqual(s.publish(m, 1, "Original"), 1)
        self.pub(1, b"new")
        self.assertEqual(s.publish(m, 2, "Two"), 2)
        self.assertEqual(s.move(m, 2, "undo"), 1)
        other = Store(s.folder)
        self.addCleanup(other.db.close)
        self.assertEqual(other.move(m, 1, "redo"), 2)
        s.move(m, 2, "undo")
        self.assertEqual(self.pub(1, b"branch"), 3)
        with self.assertRaises(ValueError):
            s.move(m, 3, "redo")
        with self.assertRaises(ValueError):
            s.publish(m, 2, "Stale")
        self.assertEqual(s.status(m)["baseVersion"], 1)
        self.assertEqual(s.move(m, 3, "undo"), 1)
        self.assertEqual(s.restore(m, 1, 2), 4)
        self.assertEqual(s.move(m, 4, "undo"), 1)
        self.assertEqual(s.move(m, 1, "redo"), 4)
        self.assertEqual(len(s.status(m)["published"]), 2)
        self.assertEqual(s.publish(m, 4, "Final"), 3)
        self.assertEqual(s.publish(m, 4, "Final"), 3)
        self.assertEqual(len(s.history(m)), 4)

    def test_invalid_group(self):
        f = self.scene["features"]["fastener"]["cap"]
        f["parent"] = "cap"
        with self.assertRaises(ValueError):
            self.pub()
        del f["parent"]
        f["faces"] = ["missing"]
        with self.assertRaises(ValueError):
            self.pub()
        del self.scene["features"]
        with self.assertRaises(ValueError):
            self.pub()

    def test_feature_target(self):
        self.pub()
        pick = dict(
            ref=self.a + "/1/nut",
            shape="fastener",
            localMm=[1, 0, 0],
            assemblyMm=[1, 3, 3],
            right=[1, 0, 0],
            towardViewer=[0, 1, 0],
            scope="feature",
            feature="cap",
            surface="top",
        )
        snap = self.store.packet(self.a, 1, [pick])
        self.assertEqual(snap["picks"][0]["selection"]["label"], "Cap")
        with self.assertRaises(ValueError):
            self.store.packet(self.a, 1, [dict(pick, feature="other")])

    def test_400_edits(self):
        for i in range(400):
            self.pub(i, str(i).encode())
        s = Store(self.store.folder)
        self.addCleanup(s.db.close)
        self.assertEqual(s.status(self.a)["published"], [])
        self.assertEqual(s.publish(self.a, 400, "First"), 1)
        self.assertEqual(s.move(self.a, 400, "undo"), 399)
        self.assertEqual(s.move(self.a, 399, "redo"), 400)
        self.assertEqual(
            s.db.execute("select count(*) from objects").fetchone()[0], 401
        )


if __name__ == "__main__":
    main()
