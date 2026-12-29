from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import ZipFile
import json
import struct

from examples.box import box
from history import Store
from printing import export


class TestExport(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / "exports"
        self.store = Store(temp.name)
        self.addCleanup(self.store.db.close)
        self.model = self.store.bind(str(uuid4()))
        self.scene = box()
        self.scene["instances"].update(
            rotated=dict(shape="box", yaw=90, origin=[20, 40, -8]),
            reference=dict(shape="box", yaw=0, origin=[0, 0, 0], printable=False),
        )
        self.save(0)

    def save(self, base):
        self.store.save(
            self.model,
            base,
            "../Block",
            "Test",
            b"never execute this",
            json.dumps(self.scene).encode(),
        )

    def write(self, fmt="3mf", parts=None, edit=1):
        result = export(self.store, self.model, edit, fmt, parts, self.out)
        return Path(result["path"])

    def test_earlier_edit_and_repeated_parts(self):
        self.scene["instances"].pop("rotated")
        self.save(1)
        self.store.publish(self.model, 2, "Current")
        before = self.store.status(self.model)
        path = self.write()
        self.assertEqual(path.parent, self.out.resolve())
        with ZipFile(path) as z:
            self.assertIsNone(z.testzip())
            rel = ElementTree.fromstring(z.read("_rels/.rels"))[0]
            root = ElementTree.fromstring(z.read(rel.get("Target").lstrip("/")))
        self.assertEqual(root.get("unit"), "millimeter")
        objects, build = root
        self.assertEqual([o.get("name") for o in objects], ["block", "rotated"])
        self.assertEqual(
            [o.get("id") for o in objects], [i.get("objectid") for i in build]
        )
        self.assertEqual(float(build[1].get("transform").split()[9]), 45)
        for obj, extents in zip(objects, [(40, 24, 10), (24, 40, 10)]):
            vertices, triangles = obj[0]
            self.assertEqual((len(vertices), len(triangles)), (8, 12))
            for axis, size in zip("xyz", extents):
                values = [float(v.get(axis)) for v in vertices]
                self.assertEqual(min(values), 0)
                self.assertAlmostEqual(max(values), size)
        self.assertNotEqual(path, self.write())
        self.assertEqual(self.store.status(self.model), before)

    def test_stl_and_zip(self):
        single = self.write("stl", ["rotated"])
        data = single.read_bytes()
        self.assertEqual(struct.unpack_from("<I", data, 80)[0], 12)
        self.assertEqual(len(data), 84 + 50 * 12)
        with ZipFile(self.write("stl")) as z:
            self.assertEqual(z.namelist(), ["001-block.stl", "002-rotated.stl"])
            self.assertEqual(z.read("002-rotated.stl"), data)

    def test_reject_invalid_requests_without_files(self):
        for parts in ([], ["reference"], ["missing"], ["block", "block"]):
            with self.assertRaises(ValueError):
                self.write(parts=parts)
        self.scene["shapes"]["box"].pop("top")
        self.scene["features"]["box"]["body"]["faces"].remove("top")
        self.save(1)
        for fmt in ("stl", "3mf"):
            with self.assertRaisesRegex(ValueError, "open mesh"):
                self.write(fmt, edit=2)
        self.assertFalse(list(self.out.iterdir()))
