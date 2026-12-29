import unittest
import numpy as np
from regions import inspect
from analysis_tools import pose
from tests.test_analysis import block


def wall():
    angle = np.arange(32) * np.pi / 16
    points = [[3 * np.cos(t), 3 * np.sin(t), z] for t in angle for z in (-5, 5)]
    triangles = []
    for j in range(0, 64, 2):
        k = (j + 2) % 64
        triangles.extend([j, k, j + 1, k, k + 1, j + 1])
    scene = block()
    scene["shapes"]["box"] = {"mesh": ["MESH", np.ravel(points).tolist(), triangles]}
    scene["assembly"] = {"a": dict(originMm=[5, 6, 7], rotationDeg=[0, 90, 0])}
    return scene


class RegionTests(unittest.TestCase):
    def test_rotated(self):
        s = wall()
        result = inspect(s, "a", pose(s, "a"), [3, 0, 0])
        self.assertEqual(result["match"], "unique")
        row = result["regions"][0]
        self.assertEqual(row["diameterMm"], 6)
        self.assertEqual(row["spanMm"], 10)
        self.assertEqual(row["restAxis"], [1, 0, 0])
        self.assertEqual(row["restCenterMm"], [5, 6, 7])
        self.assertEqual(row["winding"], "outward")

    def test_open_wall_and_invalid(self):
        s = wall()
        mesh = s["shapes"]["box"]["mesh"]
        mesh[2] = mesh[2][3:] + [0, 0, 0]
        r = inspect(s, "a", pose(s, "a"))
        self.assertEqual(r["regions"][0]["kind"], "other")
        self.assertEqual(r["degenerateTriangles"], 1)
        with self.assertRaises(ValueError):
            inspect(s, "a", pose(s, "a"), [float("nan"), 0, 0])

    def test_shared_edge(self):
        s = block()
        p = pose(s, "a")
        self.assertEqual(inspect(s, "a", p, [0, 0, 1])["match"], "ambiguous")
        self.assertEqual(inspect(s, "a", p, [1, 1, 1])["match"], "off mesh")
        self.assertEqual(inspect(s, "a", p, limit=2)["omitted"], 4)
        r = inspect(s, "a", p, [0, 2, 2.5])
        self.assertEqual(r["match"], "unique")
        self.assertEqual(r["regions"][0]["areaMm2"], 20)
