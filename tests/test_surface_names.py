import unittest
from surface_names import surface_labels
from math import sin, cos, pi


class SurfaceNames(unittest.TestCase):
    def test_rotated_tube_with_opaque_ids(self):
        # Arbitrary model on the X axis with two concentric cylindrical walls.
        def cylinder(radius, reverse):
            vertices = []
            triangles = []
            for n in range(16):
                for x in (37, 49):
                    vertices.extend(
                        [x, 8 + radius * cos(n * pi / 8), -5 + radius * sin(n * pi / 8)]
                    )
                a = n * 2
                b = (a + 2) % 32
                triangles.extend([a, b, a + 1, b, b + 1, a + 1])
            return ["CYLINDER", vertices, triangles[::-1] if reverse else triangles]

        def cap(x):
            return ["PLANE", [x, 8, 0, x, 8, -10, x, 13, -5], [0, 1, 2]]

        faces = {
            "a7": cap(49),
            "r9": cylinder(3, True),
            "z2": cap(37),
            "t4": cylinder(5, False),
        }
        group = {"label": "Valve flange", "faces": list(faces)}
        scene = {"shapes": {"valve": faces}, "features": {"valve": {"piece": group}}}
        self.assertEqual(
            surface_labels(scene, "valve"),
            {
                "a7": "Flange right face",
                "z2": "Flange left face",
                "r9": "Inner flange wall",
                "t4": "Outer flange wall",
            },
        )
        group["surfaceLabels"] = {"a7": "Gasket seat"}
        self.assertEqual(surface_labels(scene, "valve")["a7"], "Gasket seat")

    def test_unmapped_repeated_surfaces(self):
        faces = {
            str(i): ["PLANE", [x, 0, 2, x + 1, 0, 2, x, 1, 2], [0, 1, 2]]
            for i, x in enumerate([2, 5, 6, 7])
        }
        labels = surface_labels({"shapes": {"panel": faces}}, "panel")
        self.assertEqual(len(set(labels.values())), 4)
        self.assertIn("left", labels["0"])
        self.assertIn("right", labels["3"])
