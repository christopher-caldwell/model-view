"""Example single-file model. Run with the adapter directory on PYTHONPATH."""

from build123d import Axis, Box, Cylinder, Pos, GeomType, fillet
from export_scene import export_scene, bearing_features
import sys

bore_radius = 11
base = Box(92, 68, 10)
base = fillet(base.edges().filter_by(Axis.Z), 10)
housing = base + Pos(0, 0, 10) * Cylinder(25, 12) - Cylinder(16, 60)
for x in (-34, 34):
    for y in (-22, 22):
        housing = housing - Pos(x, y) * Cylinder(4, 20)
bushing = (
    Pos(0, 0, 6) * Cylinder(16, 22)
    + Pos(0, 0, 18) * Cylinder(20, 4)
    - Cylinder(bore_radius, 50)
)
parts = {"housing": housing, "bushing": bushing}


def name_face(key, face):
    if key == "bushing" and face.geom_type == GeomType.CYLINDER:
        return {bore_radius: "bore", 16: "barrel", 20: "rim"}[round(face.radius, 5)]


if __name__ == "__main__":
    export_scene(parts, sys.argv[1], name_face=name_face, features=bearing_features)
