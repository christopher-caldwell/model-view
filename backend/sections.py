"""Conservative, deterministic mesh sections for otherwise undivided parts."""

from math import atan2, hypot, pi


def components(faces, keys):
    # Join patches only along shared edges, never by proximity or a single tip.
    owner, parents = {}, {k: k for k in keys}

    def root(k):
        while parents[k] != k:
            parents[k] = parents[parents[k]]
            k = parents[k]
        return k

    for k in keys:
        _, v, indices = faces[k]
        points = [tuple(round(x, 5) for x in v[i : i + 3]) for i in range(0, len(v), 3)]
        edges = set()
        for i in range(0, len(indices), 3):
            a, b, c = (points[j] for j in indices[i : i + 3])
            for u, w in ((a, b), (b, c), (c, a)):
                edge = (min(u, w), max(u, w))
                if edge in edges:
                    edges.remove(edge)
                elif u != w:
                    edges.add(edge)
        for edge in edges:
            parents[root(k)] = root(owner.setdefault(edge, k))
    groups = {}
    for k in keys:
        groups.setdefault(root(k), []).append(k)
    return list(groups.values())


def radial(faces, spec, label):
    def unit(v):
        return [x / hypot(*v) for x in v]

    def cross(a, b):
        return [a[i - 2] * b[i - 1] - a[i - 1] * b[i - 2] for i in range(3)]

    def dot(a, b):
        return sum(x * y for x, y in zip(a, b, strict=False))

    axis = unit(spec["axis"])
    u = unit(cross(axis, [1, 0, 0] if abs(axis[0]) < 0.8 else [0, 1, 0]))
    w = cross(axis, u)
    coords = {}
    for key, (_, v, _) in faces.items():
        points = []
        for i in range(0, len(v), 3):
            p = [x - y for x, y in zip(v[i : i + 3], spec["pivot"], strict=False)]
            x, y = dot(p, u), dot(p, w)
            points.append((hypot(x, y), atan2(y, x), dot(p, axis)))
        coords[key] = points
    extent = {k: max(p)[0] for k, p in coords.items()}
    radius = max(extent.values())
    cylinders = [
        k
        for k, p in coords.items()
        if faces[k][0] == "CYLINDER"
        and 0.02 * radius < extent[k] < 0.55 * radius
        and extent[k] - min(p)[0] < 1e-4
    ]
    if not cylinders:
        return []
    hub = max(extent[k] for k in cylinders)
    arms = components(faces, [k for k in faces if extent[k] > hub + 1e-4])
    if not 2 <= len(arms) <= 16:
        return []
    step = 2 * pi / len(arms)
    angles = []
    for arm in arms:
        points = [p for k in arm for p in coords[k]]
        r, angle, _ = max(points)
        if r < 0.97 * radius or min(points)[0] > hub + 1e-4:
            return []
        if any(
            abs((a - angle + pi) % (2 * pi) - pi) > 0.48 * step for _, a, _ in points
        ):
            return []
        angles.append(angle % (2 * pi))
    order = sorted(range(len(arms)), key=angles.__getitem__)
    if any(
        abs((angles[j] - angles[i]) % (2 * pi) - step) > 0.06 * step
        for i, j in zip(order, order[1:] + order[:1], strict=False)
    ):
        return []
    name = (
        "Blade"
        if any(x in label.lower() for x in ("blade", "propeller", "impeller", "fan"))
        else "Arm"
    )
    core = [k for k in faces if extent[k] <= hub + 1e-4]
    result = [("Hub", core)]
    if "spinner" in label.lower():
        rim = [p[2] for k in cylinders if extent[k] == hub for p in coords[k]]
        cap = [
            k
            for k in core
            if min(p[2] for p in coords[k]) < min(rim) - 1e-4
            or max(p[2] for p in coords[k]) > max(rim) + 1e-4
        ]
        if cap:
            result = [("Hub", [k for k in core if k not in cap]), ("Spinner", cap)]
    return result + [(f"{name} {i + 1}", arms[j]) for i, j in enumerate(order)]


def enrich(scene):
    for shape, faces in scene["shapes"].items():
        groups = scene["features"].get(shape, {})
        if len(groups) != 1 or len(faces) < 2:
            continue
        parent, node = next(iter(groups.items()))
        if len(node["faces"]) != len(faces):
            continue
        drives = [
            spec
            for part, spec in scene.get("motion", {}).items()
            if "pivot" in spec and scene["instances"][part]["shape"] == shape
        ]
        sections = []
        if drives and all(
            (d["axis"], d["pivot"]) == (drives[0]["axis"], drives[0]["pivot"])
            for d in drives
        ):
            sections = radial(faces, drives[0], node["label"])
        if not sections:
            bodies = components(faces, list(faces))
            if 2 <= len(bodies) <= 32 and all(len(g) > 1 for g in bodies):
                sections = [(f"Shell {i + 1}", g) for i, g in enumerate(bodies)]
        for i, (label, members) in enumerate(sections):
            key = f"inferred-{i + 1}"
            if key == parent:
                key += "-child"
            groups[key] = dict(label=label, faces=members, parent=parent, inferred=True)
    return scene
