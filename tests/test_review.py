from numpy import allclose as np_close
import json
import tempfile
from pathlib import Path
from copy import deepcopy
from unittest import TestCase
from uuid import uuid4

from tests.test_analysis import block
from analysis_tools import clearance, pose
from history import Store, validate_motion
from comparison import difference
from elasticity import solve
from reviews import photos


class Tools(TestCase):
    def test_placed_volumes_and_open_surfaces(self):
        a = block()
        b = deepcopy(a)
        b["instances"]["b"]["origin"][0] += 2
        result = difference(a, b)
        self.assertEqual(result["unchanged"], 1)
        for side in ("removed", "added"):
            self.assertAlmostEqual(result[side][0]["volumeMm3"], 40)
            self.assertEqual(result[side][0]["part"], "b")
        del b["shapes"]["box"]["left"]
        self.assertEqual(difference(a, b)["skipped"], ["a", "b"])

    def test_slide_sweep(self):
        s = block()
        s["motion"] = {"b": dict(axis=[-2, 0, 0], travelMm=4, seconds=2)}
        validate_motion(s["motion"], s["instances"])
        self.assertEqual(pose(s, "b", 2)[0, 3], 18)
        self.assertEqual(pose(s, "b", 4)[0, 3], 22)
        self.assertAlmostEqual(clearance(s, "a", "b", 4, 5)["largestSampledOverlap"]["overlapMm3"], 40)
        s["motion"]["b"]["seconds"] = 0
        with self.assertRaises(ValueError):
            validate_motion(s["motion"], s["instances"])

    def test_stress_field_and_labels(self):
        spec = dict(fixedFaces=["left"], loadedFaces=["right"], youngMPa=2000,
                    poisson=0, targetElements=120, forceN=[200, 0, 0])
        s = solve(block(), "a", spec, visual=True)["surface"]
        self.assertEqual(set(s["labels"]), {1, 2, 3})
        self.assertEqual(len(s["stress"]), len(s["indices"]))
        self.assertTrue(all(abs(v-10)<1e-5 for v in s["stress"]))
        self.assertAlmostEqual(max(v[0] for v in s["displacements"]), .1)

    def test_stale_photos(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(root)
            self.addCleanup(store.db.close)
            m = store.bind(str(uuid4()))
            store.save(m, 0, "Pair", "Test", b"fixture", json.dumps(block()).encode())
            path = Path(root) / "report.json"
            path.write_text(json.dumps(dict(meshHash="outdated")))
            with self.assertRaisesRegex(ValueError, "unmodified"):
                photos(store, m, 1, path)

    def test_hinge_and_selected_pose(self):
        s = block()
        s["motion"] = {"b": dict(axis=[0, 0, 1], pivot=[0, 0, 0], angleDeg=90, seconds=2)}
        validate_motion(s["motion"], s["instances"])
        self.assertAlmostEqual(pose(s, "b", 2)[1, 0], 1)
        self.assertTrue(np_close(pose(s, "b", 4), pose(s, "b", 0)))
        hit = clearance(s, "a", "b", at=2, visual=True)["closestSample"]
        self.assertGreater(hit["overlapMm3"], 0)
        self.assertIn("intersection", hit)
        self.assertEqual(hit["timeSec"], 2)
