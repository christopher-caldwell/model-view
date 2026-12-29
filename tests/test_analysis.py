import unittest
from copy import deepcopy

import numpy as np

from analysis_tools import clearance, diameter, measure, verify
from elasticity import solve
from sections import enrich


def block():
    pts = [[x, y, z] for x in (0, 20) for y in (0, 4) for z in (0, 5)]
    quads = {
        "left": [0, 1, 3, 2],
        "right": [4, 6, 7, 5],
        "bottom": [0, 2, 6, 4],
        "top": [1, 5, 7, 3],
        "front": [0, 4, 5, 1],
        "back": [2, 3, 7, 6],
    }
    faces = {
        k: ["PLANE", sum([pts[i] for i in q], []), [0, 1, 2, 0, 2, 3]]
        for k, q in quads.items()
    }
    return dict(
        shapes={"box": faces},
        instances={
            k: dict(shape="box", origin=[x, 0, 0], yaw=0)
            for k, x in [("a", 0), ("b", 22)]
        },
        features={"box": {"body": dict(label="Bar", faces=list(faces))}},
    )


class Checks(unittest.TestCase):
    def test_remote(self):
        s = block()
        self.assertEqual(measure(s, "b")["minMm"], [22, 0, 0])
        other = deepcopy(s)
        other["instances"]["b"]["yaw"] = 90
        checks = [
            {"part": "b", "metric": "xMm", "expected": 4, "tolerance": 0.001},
            {"part": "a", "metric": "unchanged"},
        ]
        self.assertTrue(verify(s, other, checks)["passed"])
        self.assertFalse(verify(s, s, checks)["passed"])
        other["instances"]["a"]["origin"][2] = 1
        self.assertFalse(verify(s, other, checks)["passed"])

    def test_cylinder(self):
        theta = np.arange(32) * np.pi / 16
        v = np.array([[x, 3 * np.cos(t), 3 * np.sin(t)] for t in theta for x in [0, 5]])
        i = np.array([[j, j + 1, (j + 2) % 64] for j in range(0, 64, 2)])
        self.assertAlmostEqual(diameter(v, i), 6)

    def test_assembly_pose_and_overlap(self):
        from assembly import resolve

        scene = block()
        scene["assembly"] = resolve(
            scene, {"b": dict(originMm=[21, 5, 0], rotationDeg=[90, 0, 0])}
        )
        self.assertAlmostEqual(measure(scene, "b")["yMm"], 5)
        self.assertAlmostEqual(measure(scene, "b")["zMm"], 4)
        result = clearance(scene, "a", "b", visual=True)["closestSample"]
        self.assertAlmostEqual(result["surfaceGapMm"], 1)
        self.assertEqual(len(result["nearestMm"]), 2)
        scene["assembly"]["b"]["originMm"][0] = 19
        result = clearance(scene, "a", "b", visual=True)["closestSample"]
        self.assertAlmostEqual(result["overlapMm3"], 16)
        self.assertGreater(len(result["intersection"]["indices"]), 0)

    def test_clearance(self):
        s = block()
        self.assertAlmostEqual(
            clearance(s, "a", "b")["closestSample"]["surfaceGapMm"], 2
        )
        s["instances"]["b"]["origin"][0] = 19
        self.assertAlmostEqual(
            clearance(s, "a", "b")["largestSampledOverlap"]["overlapMm3"], 20
        )
        s["instances"]["b"]["origin"][0] = 21
        s["motion"] = {"b": dict(axis=[0, 0, 1], pivot=[0, 0, 0], rpm=60)}
        self.assertGreater(
            clearance(s, "a", "b", 1, 9)["largestSampledOverlap"]["overlapMm3"], 0
        )
        del s["shapes"]["box"]["right"]
        self.assertIn("unknown", clearance(s, "a", "b")["interference"])

    def test_tension_pressure(self):
        s = block()
        spec = dict(
            fixedFaces=["left"],
            loadedFaces=["right"],
            youngMPa=2000,
            poisson=0,
            targetElements=300,
            forceN=[200, 0, 0],
        )
        for n in (300, 900):
            spec["targetElements"] = n
            r = solve(s, "a", spec)
            self.assertAlmostEqual(r["maxVonMisesMPa"], 10, places=5)
            self.assertAlmostEqual(r["maxDisplacementMm"], 0.1, places=6)
            self.assertAlmostEqual(r["reactionN"][0], -200)
        del spec["forceN"]
        spec["pressureMPa"] = 10
        r = solve(s, "a", spec)
        self.assertAlmostEqual(r["reactionN"][0], 200)
        self.assertAlmostEqual(r["maxVonMisesMPa"], 10, places=5)
        spec["loadedFaces"] = ["left"]
        with self.assertRaises(ValueError):
            solve(s, "a", spec)

    def test_shells(self):
        s = block()
        faces = s["shapes"]["box"]
        for k, (kind, v, i) in list(faces.items()):
            faces["other-" + k] = [kind, [x + 50 for x in v], i]
        s["features"]["box"]["body"]["faces"] = list(faces)
        g = enrich(s)["features"]["box"]
        self.assertEqual(len(g), 3)
        self.assertEqual(len(g["inferred-1"]["faces"]), 6)
        self.assertEqual(enrich(s)["features"]["box"], g)

class ScrewTest(unittest.TestCase):
    def test_thread_and_first_contact(self):
        from history import validate_motion
        from analysis_tools import pose
        s = block()
        drive = dict(axis=[2,0,0], pivot=[0,2,2.5], angleDeg=-720, seconds=2, pitchMm=2)
        s["motion"] = {"b": drive}
        validate_motion(s["motion"], s["instances"])
        np.testing.assert_allclose(pose(s, "b", 2)[:,3], [18,0,0], atol=1e-8)
        sweep = clearance(s,"a","b",2,41)
        self.assertAlmostEqual(sweep["firstOverlapSec"],1.05)
        self.assertAlmostEqual(sweep["previousSampleSec"],1)
        drive["pitchMm"] = 0
        with self.assertRaises(ValueError):
            validate_motion(s["motion"], s["instances"])
