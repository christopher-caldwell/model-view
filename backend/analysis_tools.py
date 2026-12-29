"""On-demand local checks. Only mesh data is loaded, never model code."""

import argparse
import hashlib
import json
import math
import sqlite3
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from history import Store, require, validate
from sections import enrich


def read(path):
    path = Path(path).resolve()
    require(
        not any(x == ".env" or x.startswith(".env.") for x in path.parts),
        "Invalid input",
    )
    return json.loads(path.read_text())


def load(store, model, source):
    if source.isdecimal():
        return store.scene(model, int(source))
    scene = read(source)
    validate(scene)
    return enrich(scene) if "features" in scene else scene


def pose(scene, part, t=0):
    from assembly import placement, rotation as matrix

    inst = placement(scene, part)
    rotation = np.array(matrix(inst["rotationDeg"]))
    origin = np.asarray(inst["originMm"], float)
    drive = scene.get("motion", {}).get(part)
    if t and drive:
        axis = np.array(drive["axis"])
        if "travelMm" in drive:
            fraction = 1 - abs((t / drive["seconds"]) % 2 - 1)
            origin = origin + rotation @ (axis / np.linalg.norm(axis)) * fraction * drive["travelMm"]
            return np.column_stack((rotation, origin))
        if "angleDeg" in drive:
            angle = math.radians(drive["angleDeg"]) * (1 - abs((t / drive["seconds"]) % 2 - 1))
        else:
            angle = 2 * np.pi * t * drive["rpm"] / 60
        spin = Rotation.from_rotvec(axis / np.linalg.norm(axis) * angle).as_matrix()
        origin = origin + rotation @ (np.eye(3) - spin) @ drive["pivot"]
        if "pitchMm" in drive:
            origin += rotation @ (axis / np.linalg.norm(axis)) * drive["pitchMm"] * angle / math.tau
        rotation = rotation @ spin
    return np.column_stack((rotation, origin))


def patches(scene, part, feature=None, face=None):
    require(not (feature and face), "Choose one scope")
    shape = scene["instances"][part]["shape"]
    faces = scene["shapes"][shape]
    keys = (
        scene["features"][shape][feature]["faces"]
        if feature
        else [face]
        if face
        else faces
    )
    for key in keys:
        kind, v, i = faces[key]
        yield (
            kind,
            np.asarray(v, dtype=float).reshape(-1, 3),
            np.asarray(i).reshape(-1, 3),
        )


def diameter(vertices, indices):
    # Cylinder normals span its cross-section. Fit an independent circle to the mesh.
    tri = vertices[indices]
    normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    _, sv, axes = np.linalg.svd(normals, full_matrices=False)
    if len(sv) < 3 or sv[1] < 1e-6 or sv[2] > sv[1] * 0.001:
        return None
    xy = (vertices - vertices.mean(axis=0)) @ axes[:2].T
    a = np.column_stack((2 * xy, np.ones(len(xy))))
    if np.linalg.cond(a) > 1e6:
        return None
    center = np.linalg.lstsq(a, (xy**2).sum(axis=1), rcond=None)[0][:2]
    r = np.linalg.norm(xy - center, axis=1)
    if np.ptp(r) > 0.001:
        return None
    return float(2 * np.mean(r))


def measure(scene, part, feature=None, face=None):
    matrix = pose(scene, part)
    data = list(patches(scene, part, feature, face))
    pts = np.concatenate([v[np.unique(i)] for _, v, i in data])
    world = pts @ matrix[:, :3].T + matrix[:, 3]
    lo, hi = world.min(axis=0), world.max(axis=0)
    result = dict(zip(("xMm", "yMm", "zMm"), (hi - lo).tolist(), strict=False))
    result.update(
        minMm=lo.tolist(),
        maxMm=hi.tolist(),
        frame="assembly rest pose",
        faces=len(data),
    )
    if len(data) == 1 and data[0][0] == "CYLINDER":
        d = diameter(*data[0][1:])
        if d is not None:
            result["diameterMm"] = d
    return result


def signature(scene, part, feature=None, face=None):
    m = pose(scene, part)
    triangles = []
    for _, v, i in patches(scene, part, feature, face):
        world = v @ m[:, :3].T + m[:, 3]
        triangles.extend(tuple(sorted(map(tuple, t))) for t in world[i])
    return sorted(triangles)


def verify(before, after, rules):
    require(isinstance(rules, list) and rules, "Supply at least one explicit check")
    checks = []
    for rule in rules:
        scope = {k: rule[k] for k in ("part", "feature", "face") if k in rule}
        require(
            "part" in scope
            and not set(rule) - set(scope) - {"metric", "expected", "tolerance"},
            "Invalid rule",
        )
        metric = rule["metric"]
        if metric == "unchanged":
            require(
                set(rule) == set(scope) | {"metric"}, "Unchanged is an exact mesh check"
            )
            ok = signature(before, **scope) == signature(after, **scope)
            checks.append(dict(**rule, passed=ok))
        else:
            require(
                metric in ("xMm", "yMm", "zMm", "diameterMm"), "Unsupported measurement"
            )
            expected, tol = rule["expected"], rule["tolerance"]
            require(
                all(
                    type(x) in (float, int) and math.isfinite(x) and x >= 0
                    for x in (expected, tol)
                ),
                "Invalid target or tolerance",
            )
            old = measure(before, **scope)[metric]
            new = measure(after, **scope)[metric]
            checks.append(
                dict(**rule, before=old, actual=new, passed=abs(new - expected) <= tol)
            )
    return dict(passed=all(x["passed"] for x in checks), checks=checks)


def digest(scene):
    return hashlib.sha256(
        json.dumps(scene, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def geometry(scene, part):
    import fcl
    import manifold3d as md

    tri = np.concatenate([v[i] for _, v, i in patches(scene, part)])
    vertices, indices = np.unique(tri.reshape(-1, 3), axis=0, return_inverse=True)
    indices = indices.reshape(-1, 3)
    require(len(vertices) > 2, "No surface geometry")
    model = fcl.BVHModel()
    model.beginModel(len(indices), len(vertices))
    model.addSubModel(vertices, indices.astype(np.int32))
    model.endModel()
    try:
        solid = md.Manifold(md.Mesh64(vertices, indices.astype(np.uint64)))
        if solid.volume() <= 0:
            solid = None
    except md.ManifoldError:
        solid = None
    drive = scene.get("motion", {}).get(part)
    speed = 0
    if drive:
        axis = np.array(drive["axis"])
        if "travelMm" in drive:
            return model, solid, drive["travelMm"] / drive["seconds"]
        radial = np.cross(vertices - drive["pivot"], axis / np.linalg.norm(axis))
        speed = (
            math.hypot(float(np.max(np.linalg.norm(radial, axis=1))), drive.get("pitchMm", 0) / math.tau)
            * (abs(math.radians(drive["angleDeg"])) / drive["seconds"]
               if "angleDeg" in drive else abs(drive["rpm"]) * math.pi / 30)
        )
    return model, solid, speed


def clearance(scene, a, b, seconds=0, samples=1, *, visual=False, at=0):
    import fcl

    require(a != b, "Select two distinct instances")
    require(
        math.isfinite(seconds) and seconds >= 0 and 1 <= samples <= 2001,
        "Invalid sweep",
    )
    require(
        (seconds == 0 and samples == 1) or (seconds > 0 and samples >= 2),
        "Specify both duration and sample count",
    )
    require(not visual or not seconds, "Visual checks require a static pose.")
    require(0 <= at <= 1e7 and not (at and seconds), "Choose one pose or a sweep")
    left, right = geometry(scene, a), geometry(scene, b)
    solids = left[1] is not None and right[1] is not None
    require(not seconds or left[2] + right[2] > 0, "No moving part in pair")
    rows = []
    for t in np.linspace(at, at + seconds, samples):
        transforms = [pose(scene, p, float(t)) for p in (a, b)]
        objects = [
            fcl.CollisionObject(g[0], fcl.Transform(m[:, :3].copy(), m[:, 3].copy()))
            for g, m in zip((left, right), transforms, strict=False)
        ]
        detail = fcl.DistanceResult()
        gap = fcl.distance(
            *objects, fcl.DistanceRequest(enable_nearest_points=visual), detail
        )
        require(math.isfinite(gap), "Distance calculation failed")
        row = dict(timeSec=float(t), surfaceGapMm=max(0.0, float(gap)))
        if visual and gap > 0:
            points = np.asarray(detail.nearest_points)
            if (
                points.shape == (2, 3)
                and np.isfinite(points).all()
                and math.isclose(
                    np.linalg.norm(points[0] - points[1]), gap, abs_tol=1e-5
                )
            ):
                row["nearestMm"] = points.tolist()
        if solids:
            x, y = [
                g[1].transform(m)
                for g, m in zip((left, right), transforms, strict=False)
            ]
            intersection = x ^ y
            volume = intersection.volume()
            if visual and volume > 1e-8 and intersection.num_tri() <= 30000:
                mesh = intersection.to_mesh64()
                row["intersection"] = dict(
                    points=mesh.vert_properties[:, :3].flatten().tolist(),
                    indices=mesh.tri_verts.flatten().tolist(),
                )
            require(math.isfinite(volume) and volume >= -1e-8, "Invalid intersection")
            row["overlapMm3"] = max(0.0, volume)
        rows.append(row)
    nearest = min(rows, key=lambda r: r["surfaceGapMm"])
    result = dict(
        parts=[a, b],
        samples=samples,
        durationSec=seconds,
        closestSample=nearest,
        surfaceGapLowerBoundMm=max(
            0.0,
            nearest["surfaceGapMm"]
            - (left[2] + right[2]) * seconds / (2 * max(1, samples - 1)),
        ),
        warning="Mesh approximation. Sampled poses can miss interference. No manufacturing allowance included.",
    )
    if solids:
        worst = max(rows, key=lambda r: r["overlapMm3"])
        result["largestSampledOverlap"] = worst
        for i, row in enumerate(rows):
            if row["overlapMm3"] > 1e-8:
                result["firstOverlapSec"] = row["timeSec"]
                result["previousSampleSec"] = rows[i-1]["timeSec"] if i else None
                break
        result["interference"] = (
            "overlap" if worst["overlapMm3"] > 1e-8 else "no sampled volume overlap"
        )
    else:
        result["interference"] = (
            "unknown: open or invalid solid mesh, surface distance only"
        )
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--store", type=Path, required=True)
    p.add_argument("--model", required=True)
    sub = p.add_subparsers(dest="action", required=True)
    diff = sub.add_parser("compare")
    diff.add_argument("scene")
    diff.add_argument("candidate")
    diff.add_argument("--source", action="store_true")
    r = sub.add_parser("regions")
    r.add_argument("scene")
    r.add_argument("part")
    r.add_argument("--at", nargs=3, type=float)
    r.add_argument("--face")
    r.add_argument("--limit", type=int, default=12)
    v = sub.add_parser("verify")
    v.add_argument("scene")
    v.add_argument("candidate")
    v.add_argument("rules")
    m = sub.add_parser("measure")
    m.add_argument("scene")
    m.add_argument("part")
    m.add_argument("--feature")
    m.add_argument("--face")
    c = sub.add_parser("clearance")
    c.add_argument("scene")
    c.add_argument("first")
    c.add_argument("second")
    c.add_argument("--visual", action="store_true")
    c.add_argument("--at", type=float, default=0)
    c.add_argument("--seconds", type=float, default=0)
    c.add_argument("--samples", type=int, default=1)
    f = sub.add_parser("stress")
    f.add_argument("scene")
    f.add_argument("part")
    f.add_argument("spec")
    f.add_argument("--visual", action="store_true")
    a = p.parse_args()
    store = Store.__new__(Store)
    store.folder = a.store.resolve()
    store.db = sqlite3.connect(
        (store.folder / "models.sqlite3").as_uri() + "?mode=ro", uri=True
    )
    store.db.row_factory = sqlite3.Row
    scene = load(store, a.model, a.scene)
    if a.action == "compare":
        from comparison import difference
        result = difference(scene, load(store, a.model, a.candidate), a.source)
    elif a.action == "regions":
        from regions import inspect

        require(a.part in scene["instances"], "Unknown part")
        result = inspect(scene, a.part, pose(scene, a.part), a.at, a.face, a.limit)
    elif a.action == "stress":
        from elasticity import solve

        require(not a.visual or a.scene.isdecimal(), "Use a saved edit for a visual study")
        result = solve(scene, a.part, read(a.spec), visual=a.visual)
        if a.visual:
            from reviews import save
            save(store, a.model, int(a.scene), "stress", result)
            result.pop("surface")
            result["viewer"] = "View tools → Stress"
    elif a.action == "clearance":
        result = clearance(
            scene, a.first, a.second, a.seconds, a.samples, visual=a.visual, at=a.at
        )
    elif a.action == "verify":
        candidate = load(store, a.model, a.candidate)
        result = verify(scene, candidate, read(a.rules))
        result["candidateDigest"] = digest(candidate)
    elif a.action == "measure":
        result = measure(scene, a.part, a.feature, a.face)
    result.update(sceneDigest=digest(scene), source=a.scene, model=a.model)
    result.setdefault("method", "Tessellated mesh estimate")
    print(json.dumps(result, allow_nan=False))
    if result.get("passed") is False:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, TypeError, OSError, sqlite3.Error) as e:
        raise SystemExit(f"Cannot evaluate check: {e}") from e
