"""Read-only, edit-local mesh regions. No CAD reconstruction or model imports."""

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from history import require, vector


def regions(tri, normals):
    # Weld identical positions within one source patch. Stop at open, non-manifold
    # and sharp edges. Never join across a vertex or a different source object.
    _, ids = np.unique(tri.reshape(-1, 3), axis=0, return_inverse=True)
    ids = ids.reshape(-1, 3)
    edges = np.stack((ids, np.roll(ids, -1, axis=1)), axis=2).reshape(-1, 2)
    edges.sort(axis=1)
    keys = edges[:, 0].astype(np.int64) * (3 * len(tri)) + edges[:, 1]
    order = keys.argsort()
    starts = np.flatnonzero(np.diff(np.r_[-1, keys[order], -1]))
    pairs = starts[:-1][np.diff(starts) == 2]
    a, b = order[pairs] // 3, order[pairs + 1] // 3
    smooth = (normals[a] * normals[b]).sum(axis=1) >= np.cos(np.deg2rad(20))
    graph = coo_matrix(
        (np.ones(smooth.sum(), dtype=bool), (a[smooth], b[smooth])),
        shape=(len(tri), len(tri)),
    )
    return connected_components(graph, directed=False)[1]


def hits(tri, normals, point):
    # Coordinates in panel snapshots are rounded to 5 decimal places.
    eps = 0.00002
    candidates = np.flatnonzero(
        np.all((point >= tri.min(1) - eps) & (point <= tri.max(1) + eps), axis=1)
    )
    t, n = tri[candidates], normals[candidates]
    edges = np.roll(t, -1, axis=1) - t
    delta = point - t
    signed = (np.cross(edges, delta) * n[:, None, :]).sum(2)
    inside = (signed >= -eps * np.linalg.norm(edges, axis=2)).all(1)
    near = abs((delta[:, 0] * n).sum(1)) <= eps
    return candidates[inside & near]


def describe(t, n, pose):
    pts = t.reshape(-1, 3)
    center = pts.mean(0)
    relative = pts - center
    rot, offset = pose[:, :3], pose[:, 3]

    def rounded(v):
        return np.round(v, 6).tolist()

    if np.min(n @ n[0]) > 0.999999 and np.max(abs(relative @ n[0])) < 1e-4:
        # A region's center can lie in a hole. Return a point on its largest triangle.
        cross = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        center = t[np.argmax(np.linalg.norm(cross, axis=1))].mean(0)
        return dict(
            kind="plane",
            localPointMm=rounded(center),
            localNormal=rounded(n[0]),
            restNormal=rounded(rot @ n[0]),
            restPointMm=rounded(rot @ center + offset),
        )
    if len(n) < 18:
        return dict(kind="other")
    values, basis = np.linalg.eigh(n.T @ n)
    if values[1] < 0.2 * len(n) or values[0] > 1e-8 * values[1]:
        return dict(kind="other")
    axis = basis[:, 0]
    if axis[np.argmax(abs(axis))] < 0:
        axis = -axis
    xy = relative @ basis[:, 1:]
    matrix = np.column_stack((2 * xy, np.ones(len(xy))))
    c = np.linalg.lstsq(matrix, (xy * xy).sum(1), rcond=None)[0][:2]
    radial = xy - c
    radii = np.linalg.norm(radial, axis=1)
    r = radii.mean()
    if r < 1e-5 or np.ptp(radii) > min(0.001, r * 0.0001):
        return dict(kind="other")
    angles = np.sort(np.arctan2(radial[:, 1], radial[:, 0]))
    if np.diff(np.r_[angles, angles[0] + 2 * np.pi]).max() > np.deg2rad(20.01):
        return dict(kind="other")
    alignment = (radial.reshape(-1, 3, 2).mean(1) * (n @ basis[:, 1:])).sum(1) / r
    if not (np.all(alignment > 0.97) or np.all(alignment < -0.97)):
        return dict(kind="other")
    z = relative @ axis
    origin = center + basis[:, 1:] @ c + axis * ((z.min() + z.max()) / 2)
    span = np.ptp(z)
    if span < 1e-5 or np.max(np.minimum(z - z.min(), z.max() - z)) > 0.0001:
        return dict(kind="other")
    # Require two complete ring boundaries, with no missing wall triangles.
    _, idx = np.unique(pts, axis=0, return_inverse=True)
    idx = idx.reshape(-1, 3)
    edges = np.stack((idx, np.roll(idx, -1, axis=1)), axis=2).reshape(-1, 2)
    unique, count = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    boundary = unique[count == 1]
    levels = np.bincount(idx.ravel(), weights=(z > 0).astype(float)) > 0
    if (
        np.any(count > 2)
        or not len(boundary)
        or np.any(levels[boundary[:, 0]] != levels[boundary[:, 1]])
        or not np.all(np.bincount(boundary.ravel(), minlength=len(levels)) == 2)
    ):
        return dict(kind="other")
    return dict(
        kind="cylinder",
        winding="inward" if alignment[0] < 0 else "outward",
        diameterMm=rounded(2 * r),
        spanMm=rounded(span),
        localCenterMm=rounded(origin),
        localAxis=rounded(axis),
        restCenterMm=rounded(rot @ origin + offset),
        restAxis=rounded(rot @ axis),
        maxRadialErrorMm=rounded(np.max(abs(radii - r))),
    )


def inspect(scene, part, pose, at=None, face=None, limit=12):
    require(part in scene["instances"], "Unknown part")
    require(at is None or vector(at), "Expected a finite local point")
    require(1 <= limit <= 100, "Limit must be 1 to 100")
    faces = scene["shapes"][scene["instances"][part]["shape"]]
    require(face is None or face in faces, "Unknown face")
    rows = []
    skipped = total = 0
    for name, (_, coords, indices) in faces.items():
        if face is not None and name != face:
            continue
        tri = np.asarray(coords, float).reshape(-1, 3)[
            np.asarray(indices).reshape(-1, 3)
        ]
        cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        sizes = np.linalg.norm(cross, axis=1)
        valid = np.flatnonzero(sizes > 1e-12)
        skipped += len(tri) - len(valid)
        if not len(valid):
            continue
        tri = tri[valid]
        normals = cross[valid] / sizes[valid, None]
        matches = hits(tri, normals, np.asarray(at)) if at is not None else None
        if matches is not None and not len(matches):
            continue
        labels = regions(tri, normals)
        area = np.bincount(labels, weights=sizes[valid] / 2)
        candidates = (
            np.unique(labels[matches]) if matches is not None else np.arange(len(area))
        )
        total += len(candidates)
        order = labels.argsort(kind="stable")
        ends = np.r_[0, np.cumsum(np.bincount(labels))]
        for label in candidates[np.argsort(-area[candidates], kind="stable")[:limit]]:
            group = order[ends[label] : ends[label + 1]]
            rows.append(
                dict(
                    face=name,
                    firstTriangle=int(valid[group[0]]),
                    triangles=len(group),
                    areaMm2=round(float(area[label]), 6),
                    **describe(tri[group], normals[group], pose),
                )
            )
        rows.sort(key=lambda row: -row["areaMm2"])
        del rows[limit:]
    return dict(
        part=part,
        regions=rows,
        count=total,
        omitted=total - len(rows),
        degenerateTriangles=skipped,
        match=(
            "inventory"
            if at is None
            else "off mesh"
            if not total
            else "unique"
            if total == 1
            else "ambiguous"
        ),
        method="Inferred mesh patches at rest. Winding follows triangle order. No CAD feature or fit implied.",
    )
