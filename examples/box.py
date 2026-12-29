"""A minimal example of the scene contract. No external dependencies."""

import json
import sys
from pathlib import Path


def box(length=40, width=24, height=10):
    corners = [[x, y, z] for x in (0, length) for y in (0, width) for z in (0, height)]
    panels = {
        "left": [0, 1, 3, 2],
        "right": [4, 6, 7, 5],
        "bottom": [0, 2, 6, 4],
        "top": [1, 5, 7, 3],
        "front": [0, 4, 5, 1],
        "back": [2, 3, 7, 6],
    }
    faces = {
        key: ["PLANE", [n for i in order for n in corners[i]], [0, 1, 2, 0, 2, 3]]
        for key, order in panels.items()
    }
    return {
        "shapes": {"box": faces},
        "instances": {"block": {"shape": "box", "origin": [0, 0, 0], "yaw": 0}},
        "features": {
            "box": {
                "body": {"label": "Body", "faces": list(faces)},
                "sides": {
                    "label": "Side walls",
                    "parent": "body",
                    "faces": ["left", "right", "front", "back"],
                },
            }
        },
    }


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(json.dumps(box()))
