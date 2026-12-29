"""Display names derived from feature membership and local mesh geometry."""

from collections import Counter
import math
import re


def wall_side(vertices, triangles):
    # Signed distance from an interior average point to the oriented tangent
    # planes distinguishes convex and concave walls, including tilted axes.
    n = len(vertices) // 3
    center = [sum(vertices[i::3]) / n for i in range(3)]
    signed = area = 0.0
    step = max(1, len(triangles) // (3 * 64)) * 3
    for i in range(0, len(triangles), step):
        a, b, c = (vertices[3 * j : 3 * j + 3] for j in triangles[i : i + 3])
        u = [x - y for x, y in zip(b, a)]
        v = [x - y for x, y in zip(c, a)]
        normal = [u[j] * v[k] - u[k] * v[j] for j, k in ((1, 2), (2, 0), (0, 1))]
        signed += sum(w * (x - y) for w, x, y in zip(normal, a, center))
        area += math.hypot(*normal)
    if abs(signed) < 1e-6 * area or not area:
        return "Curved"
    return "Outer" if signed > 0 else "Inner"


def surface_labels(scene, shape):
    faces = scene["shapes"][shape]
    groups = scene.get("features", {}).get(shape, {})
    boxes = {
        key: [(min(v[i::3]), max(v[i::3])) for i in range(3)]
        for key, (_, v, _) in faces.items()
    }

    def bounds(keys):
        return [
            (min(boxes[k][i][0] for k in keys), max(boxes[k][i][1] for k in keys))
            for i in range(3)
        ]

    limits = {None: bounds(faces)}
    owner = {}
    explicit = {}
    for key, group in sorted(
        groups.items(), key=lambda pair: len(pair[1]["faces"]), reverse=True
    ):
        limits[key] = bounds(group["faces"])
        for face in group["faces"]:
            owner[face] = key
        explicit.update(group.get("surfaceLabels", {}))

    def describe(key):
        if key in explicit:
            return explicit[key]
        group = groups.get(owner.get(key), {})
        if len(group.get("faces", [])) == 1:
            return group["label"] + " surface"
        prefix = group.get("label", "").strip()
        component = re.sub(r"[_.-]+", " ", shape).strip()
        if prefix.lower().startswith(component.lower() + " "):
            prefix = prefix[len(component) + 1 :]
        if prefix.lower() == component.lower():
            prefix = ""
        kind, vertices, triangles = faces[key]
        if kind == "CYLINDER":
            side = wall_side(vertices, triangles)
            return " ".join(filter(None, (side, prefix.lower(), "wall")))
        description = {
            "PLANE": "Flat face",
            "CONE": "Tapered wall",
            "SPHERE": "Spherical face",
            "TORUS": "Rounded face",
        }.get(kind, "Surface")
        if kind == "PLANE":
            axes = (
                ("Left face", "Right face"),
                ("Front face", "Back face"),
                ("Bottom face", "Top face"),
            )
            for axis, (lo, hi) in enumerate(boxes[key]):
                if hi - lo > 1e-6:
                    continue
                low, high = limits[owner.get(key)][axis]
                if high - low > 1e-6 and lo == low:
                    description = axes[axis][0]
                elif high - low > 1e-6 and hi == high:
                    description = axes[axis][1]
                elif axis == 2:
                    description = "Horizontal face"
                break
        return (
            prefix.capitalize() + " " + description.lower() if prefix else description
        )

    labels = {key: describe(key) for key in faces}
    counts = Counter(labels.values())
    positions = {}
    for key, label in labels.items():
        if counts[label] > 1:
            positions.setdefault(label, []).append(key)
    split = {}
    for label, keys in positions.items():
        for i in range(3):
            coords = [sum(boxes[k][i]) / 2 for k in keys]
            if max(coords) - min(coords) > 1e-5:
                split[label, i] = (min(coords) + max(coords)) / 2
    used = set()
    for key, label in labels.items():
        candidate = label
        if counts[label] > 1:
            # Local positions give repeated faces a useful, order-independent cue.
            directions = []
            for axis, words in enumerate(
                (("left", "right"), ("front", "rear"), ("lower", "upper"))
            ):
                if (label, axis) not in split:
                    continue
                delta = sum(boxes[key][axis]) / 2 - split[label, axis]
                if abs(delta) > 1e-5:
                    directions.append(words[int(delta > 0)])
            if directions:
                candidate = label + " — " + " ".join(directions)
        name = candidate
        index = 2
        while name in used:
            name = f"{candidate} #{index}"
            index += 1
        used.add(name)
        labels[key] = name
    return labels
