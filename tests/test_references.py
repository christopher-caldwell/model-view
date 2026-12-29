from unittest import TestCase
from tempfile import TemporaryDirectory
from pathlib import Path
import json
import numpy as np
from PIL import Image
from references import compare, prepare, project, dump, solve


class ReferenceTest(TestCase):
    def test_fit_and_compare(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "photos"
            for i in range(3):
                Image.new("RGB", (800, 600), "white").save(root / f"{i}.png")
            prepare(sorted(root.glob("*.png")), folder)
            manifest = folder / "landmarks.json"
            data = json.loads(manifest.read_text())
            points = {
                str(i): [x, y, z]
                for i, (x, y, z) in enumerate(
                    ((x, y, z) for x in (-26, 26) for y in (-20, 20) for z in (-12, 12))
                )
            }
            points["hub"] = [0, 0, 0]
            data.update(pointsMm=points, adjust=["hub"])
            true = np.array(list(points.values()), float)
            true[-1, 2] = 4
            for v, angle in zip(data["views"].values(), [-0.7, 0.1, 0.7]):
                c = np.array([0.1, angle, 0.12, 1, 3, 150, 760])
                v["pixels"] = dict(zip(points, project(true, c, v["size"]).tolist()))
            dump(manifest, data)

            def geometry(z):
                path = root / f"mesh{z}.json"
                dump(
                    path,
                    {
                        "instances": {
                            "part": {"shape": "part", "origin": [0, 0, 0], "yaw": 0}
                        },
                        "features": {
                            "part": {"patch": {"label": "Top", "faces": ["top"]}}
                        },
                        "shapes": {
                            "part": {
                                "top": [
                                    "PLANE",
                                    [-20, -10, 0, 20, -10, 0, 0, 0, z],
                                    [0, 1, 2],
                                ]
                            }
                        },
                    },
                )
                return path

            before = compare(
                folder, geometry(0), root / "before", focus=["part", "patch"]
            )
            lock = root / "before/report.json"
            report = json.loads(lock.read_text())
            self.assertAlmostEqual(report["proposedPointsMm"]["hub"][2], 4, delta=0.15)
            changed = root / "changes.json"
            dump(changed, {"hub": [0, 0, 4]})
            after = compare(folder, geometry(4), root / "after", lock, changed)
            self.assertLess(after["rmsPx"], before["rmsPx"] / 5)
            self.assertEqual(
                report["views"]["view01"]["camera"],
                json.loads((root / "after/report.json").read_text())["views"]["view01"][
                    "camera"
                ],
            )
            self.assertTrue((root / "after/view01.jpg").is_file())
            with Image.open(root / "after/view01-compare.jpg") as im:
                self.assertEqual(im.size, (1600, 634))
            result = json.loads((root / "after/report.json").read_text())
            self.assertEqual(result["baselineMeshHash"], report["meshHash"])
            self.assertLess(result["views"]["view01"]["changePx"], 0)
            self.assertIn("worseViews", result)
            self.assertEqual(result["focus"], ["part", "patch"])
            self.assertIn("Magenta", (root / "after/review.html").read_text())
            self.assertIn("view01-detail.jpg", (root / "after/review.html").read_text())
            self.assertTrue((root / "after/view01-detail.jpg").is_file())
            with self.assertRaises(ValueError):
                compare(
                    folder, geometry(0), root / "missing", focus=["part", "missing"]
                )
            self.assertIn(
                "view01-compare.jpg", (root / "after/review.html").read_text()
            )
            manifest.write_text(manifest.read_text() + " ")
            with self.assertRaises(ValueError):
                compare(folder, geometry(4), root / "invalid", lock, changed)

    def test_occlusion(self):
        from references import visible_samples

        camera = np.array([0.0, 0.0, 0.0, 0.0, 0.0, 10.0, 100.0])
        surface = np.array([[[-2, -2, 0], [2, -2, 0], [0, 2, 0]]], float)
        edges = np.array([[[-0.5, 0, 1], [0.5, 0, 1]]], float)
        self.assertEqual(len(visible_samples(surface, edges, camera, [100, 100])), 0)
        edges[:, :, 2] = 0
        self.assertGreater(len(visible_samples(surface, edges, camera, [100, 100])), 10)

    def test_degenerate(self):
        with self.assertRaises(ValueError):
            solve(np.zeros((6, 3)), np.zeros((6, 2)), [100, 100], 80)
