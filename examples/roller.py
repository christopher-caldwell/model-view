"""Generate three separate test meshes and a placement file. No printer settings."""

import json
from pathlib import Path
import sys
from build123d import Box, Cylinder, Pos, Rot, export_stl


def generate(folder):
    folder.mkdir(parents=True, exist_ok=True)
    # Through holes share the X axis at y=0, z=24. Inside cheek separation 32 mm.
    bracket = Pos(0, 0, 2) * Box(42, 30, 4)
    for x in (-18.5, 18.5):
        bracket += Pos(x, 0, 18) * Box(5, 30, 30)
    bracket -= Pos(0, 0, 24) * Rot(0, 90, 0) * Cylinder(3.2, 60)
    roller = Cylinder(15, 30) - Cylinder(3.4, 34)
    axle = Cylinder(3, 44) + Pos(0, 0, -23) * Cylinder(5, 2)
    for name, solid in (("bracket", bracket), ("roller", roller), ("axle", axle)):
        if not solid.is_valid:
            raise ValueError(name)
        export_stl(
            solid, str(folder / (name + ".stl")), tolerance=0.01, angular_tolerance=0.10
        )
    # The roller and axle start upright in their STL files.
    joint = dict(
        rotationDeg=[0, 90, 0],
        anchorMm=[0, 0, 0],
        target="1-bracket",
        targetMm=[0, 0, 24],
    )
    changes = {
        "1-bracket": dict(originMm=[0, 0, 0]),
        "2-roller": joint,
        "3-axle": joint,
    }
    (folder / "placements.json").write_text(json.dumps(changes, indent=2))
    (folder / "motion.json").write_text(
        json.dumps({"2-roller": dict(axis=[0, 0, 1], pivot=[0, 0, 0], rpm=12)})
    )


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
