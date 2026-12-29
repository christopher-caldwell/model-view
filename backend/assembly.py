"""Rigid placements for immutable meshes. Angles are fixed-axis X, Y, then Z."""

import math
from history import require, vector


def source_pose(item):
    return dict(originMm=item["origin"], rotationDeg=[0, 0, item["yaw"]])


def placement(scene, part, layout="assembly"):
    if layout == "assembly" and "assembly" in scene:
        return scene["assembly"][part]
    return source_pose(scene["instances"][part])


def rotation(degrees):
    x, y, z = map(math.radians, degrees)
    a, b, c = map(math.cos, (x, y, z))
    d, e, f = map(math.sin, (x, y, z))
    return (
        (b * c, d * e * c - a * f, a * e * c + d * f),
        (b * f, d * e * f + a * c, a * e * f - d * c),
        (-e, d * b, a * b),
    )


def transform(pose, point):
    return [
        math.sumprod(row, point) + n
        for row, n in zip(rotation(pose["rotationDeg"]), pose["originMm"])
    ]


def validate_assembly(poses, items):
    require(
        isinstance(poses, dict) and poses.keys() == items.keys(),
        "Supply a placement for every instance.",
    )
    for part, pose in poses.items():
        require(
            isinstance(pose, dict)
            and set(pose) == {"originMm", "rotationDeg"}
            and vector(pose["originMm"])
            and vector(pose["rotationDeg"]),
            f"Invalid rigid placement for {part}.",
        )


def bounds(scene, part, pose):
    low, high = [math.inf] * 3, [-math.inf] * 3
    matrix = rotation(pose["rotationDeg"])
    for _, coords, indices in scene["shapes"][
        scene["instances"][part]["shape"]
    ].values():
        for i in set(indices):
            pt = coords[3 * i : 3 * i + 3]
            for k, row in enumerate(matrix):
                x = math.sumprod(row, pt) + pose["originMm"][k]
                low[k] = min(x, low[k])
                high[k] = max(x, high[k])
    return dict(minMm=low, maxMm=high)


def inventory(scene):
    parts = {}
    for name, item in scene["instances"].items():
        pose = placement(scene, name)
        parts[name] = dict(
            shape=item["shape"],
            plate=item.get("plate"),
            source=source_pose(item),
            local=bounds(scene, name, dict(originMm=[0] * 3, rotationDeg=[0] * 3)),
            pose=pose,
            world=bounds(scene, name, pose),
        )
    return dict(layout="assembly" if "assembly" in scene else "source", parts=parts)


def resolve(scene, changes):
    """Resolve explicit origins or point matches, independent of input order."""
    items = scene["instances"]
    require(
        isinstance(changes, dict) and changes and changes.keys() <= items.keys(),
        "Provide placements keyed by known instance IDs.",
    )
    poses = {k: placement(scene, k) for k in items if k not in changes}
    active = set()

    def visit(name):
        if name in poses:
            return poses[name]
        require(
            name not in active and len(active) < 128,
            "Cyclic or excessive placement chain.",
        )
        active.add(name)
        spec = changes[name]
        require(isinstance(spec, dict), "Expected a placement object.")
        angles = spec.get("rotationDeg", placement(scene, name)["rotationDeg"])
        require(vector(angles), "Expected XYZ angles in degrees.")
        keys = set(spec) - {"rotationDeg"}
        if keys == {"originMm"}:
            origin = spec["originMm"]
        elif keys == set() and "rotationDeg" in spec:
            origin = placement(scene, name)["originMm"]
        else:
            require(
                keys - {"offsetMm"} == {"anchorMm", "target", "targetMm"}
                and isinstance(spec["target"], str)
                and spec["target"] in items
                and all(
                    vector(spec.get(k, [0] * 3))
                    for k in ("anchorMm", "targetMm", "offsetMm")
                ),
                f"Invalid anchor match for {name}.",
            )
            target = transform(visit(spec["target"]), spec["targetMm"])
            rotated = transform(
                dict(originMm=[0] * 3, rotationDeg=angles), spec["anchorMm"]
            )
            origin = [
                a - b + c
                for a, b, c in zip(target, rotated, spec.get("offsetMm", [0] * 3))
            ]
        require(vector(origin), f"Invalid origin for {name}.")
        active.remove(name)
        poses[name] = dict(originMm=origin, rotationDeg=angles)
        return poses[name]

    for part in changes:
        visit(part)
    validate_assembly(poses, items)
    return {part: poses[part] for part in items}


def compose(store, model, base, changes, note="Updated assembly", preview=False):
    store.check(model, base)
    row = store.version(model, base)
    scene = store.scene(model, base)
    poses = resolve(scene, changes) if changes is not None else None
    changed = [
        p
        for p, item in scene["instances"].items()
        if placement(scene, p) != (poses[p] if poses else source_pose(item))
    ]
    if preview:
        if poses is None:
            scene.pop("assembly", None)
        else:
            scene["assembly"] = poses
        return dict(base=base, preview=True, changed=changed, **inventory(scene))
    if not changed and (poses is not None or "assembly" not in scene):
        return dict(edit=base, changed=[])
    edit = store.save(
        model,
        base,
        row["title"],
        note,
        store.read(row["source"]),
        store.read(row["mesh"]),
        assembly=poses,
    )
    return dict(edit=edit, changed=changed)
