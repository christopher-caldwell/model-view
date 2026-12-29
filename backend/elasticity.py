"""Small-strain, isotropic linear tetrahedra. Loads use part-local coordinates."""

import warnings

import manifold3d as md
import numpy as np
from meshpy import tet
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import MatrixRankWarning, spsolve

from history import finite, require, vector


def solve(scene, part, spec, *, visual=False):
    shape = scene["instances"][part]["shape"]
    faces = scene["shapes"][shape]
    E, nu = spec["youngMPa"], spec["poisson"]
    require(
        finite(E) and E > 0 and finite(nu) and -1 < nu < 0.49,
        "Invalid elastic constants",
    )
    fixed, loaded = spec["fixedFaces"], spec["loadedFaces"]
    require(
        all(
            isinstance(x, list) and x and set(x) <= faces.keys()
            for x in (fixed, loaded)
        )
        and set(fixed).isdisjoint(loaded),
        "Select distinct support and load faces on this part",
    )
    mode = "pressureMPa" if "pressureMPa" in spec else "forceN"
    require(
        set(spec)
        == {"fixedFaces", "loadedFaces", "youngMPa", "poisson", "targetElements", mode},
        "Choose one load and supply material and resolution",
    )
    if mode == "forceN":
        require(
            vector(spec[mode]) and any(spec[mode]), "Supply a nonzero total force in N"
        )
    else:
        require(
            finite(spec[mode]) and spec[mode] > 0, "Expected positive inward pressure"
        )
    count = spec["targetElements"]
    require(
        type(count) == int and 50 <= count <= 6000, "Use 50 to 6000 target elements"
    )
    triangles, markers = [], []
    for key, (_, v, i) in faces.items():
        triangles.append(np.array(v, float).reshape(-1, 3)[np.array(i).reshape(-1, 3)])
        markers.extend(
            [2 if key in fixed else 3 if key in loaded else 1] * (len(i) // 3)
        )
    require(len(markers) <= 5000, "Use a coarser surface mesh for structural screening")
    xyz, ids = np.unique(
        np.concatenate(triangles).reshape(-1, 3), axis=0, return_inverse=True
    )
    ids = ids.reshape(-1, 3)
    try:
        solid = md.Manifold(md.Mesh64(xyz, ids.astype(np.uint64)))
    except md.ManifoldError as e:
        raise ValueError("Requires a closed oriented mesh") from e
    volume = solid.volume()
    require(
        volume > 0 and len(solid.decompose()) == 1,
        "Use one connected solid without enclosed cavities",
    )
    info = tet.MeshInfo()
    info.set_points(xyz.tolist())
    info.set_facets(ids.tolist(), markers)
    grid = tet.build(info, options=tet.Options("pq1.6S3500"), max_volume=volume / count)
    x = np.asarray(grid.points)
    cells = np.asarray(grid.elements)
    require(0 < len(cells) <= 32000 and len(x) <= 5500, "Mesh outside solver limits")
    boundary = np.asarray(grid.faces)
    labels = np.asarray(grid.face_markers)
    clamps = np.unique(boundary[labels == 2])
    loads = boundary[labels == 3]
    require(len(clamps) >= 3 and len(loads) > 0, "Missing support or load region")
    edge = x[cells[:, 1:]] - x[cells[:, :1]]
    vol = np.abs(np.linalg.det(edge)) / 6
    require(
        np.all(vol > 0) and np.isclose(vol.sum(), volume, rtol=1e-5, atol=0),
        "Volume mismatch or degenerate tetrahedra",
    )
    # Each row of gradients is the local derivative of the four shape functions.
    grad = np.linalg.inv(edge) @ np.column_stack((-np.ones(3), np.eye(3)))
    B = np.zeros((len(cells), 6, 12))
    for j in range(3):
        B[:, j, j::3] = grad[:, j]
    for k, (i, j) in enumerate(((0, 1), (1, 2), (2, 0)), 3):
        B[:, k, i::3] = grad[:, j]
        B[:, k, j::3] = grad[:, i]
    mu = E / (2 * (1 + nu))
    C = np.eye(6) * mu
    C[:3, :3] = 2 * mu * (np.eye(3) + nu / (1 - 2 * nu))
    local = B.transpose(0, 2, 1) @ C @ B * vol[:, None, None]
    dofs = (3 * cells[:, :, None] + np.arange(3)).reshape(-1, 12)
    rows, cols = np.broadcast_arrays(dofs[:, :, None], dofs[:, None, :])
    K = coo_matrix(
        (local.ravel(), (rows.ravel(), cols.ravel())), shape=(x.size, x.size)
    ).tocsr()
    # Orient boundary normals using the adjacent tetrahedron's opposite node.
    a, b, c = x[loads].transpose(1, 0, 2)
    area = np.cross(b - a, c - a) / 2
    sizes = np.linalg.norm(area, axis=1)
    require(sizes.min() > 0, "Degenerate load surface")
    if mode == "pressureMPa":
        opposite = {
            tuple(sorted(np.delete(cell, j))): cell[j]
            for cell in cells
            for j in range(4)
        }
        inner = x[[opposite[tuple(sorted(f))] for f in loads]]
        area[np.sum(area * (inner - a), axis=1) < 0] *= -1
        force = area * spec[mode]
    else:
        force = sizes[:, None] / sizes.sum() * spec[mode]
    rhs = np.zeros_like(x)
    for j in range(3):
        np.add.at(rhs, loads[:, j], force / 3)
    free = np.ones_like(x, dtype=bool)
    free[clamps] = False
    free = free.ravel()
    u = np.zeros(x.size)
    with warnings.catch_warnings():
        warnings.simplefilter("error", MatrixRankWarning)
        u[free] = spsolve(K[free][:, free], rhs.ravel()[free])
    residual = (K @ u - rhs.ravel()).reshape(-1, 3)
    require(
        np.linalg.norm(residual.ravel()[free]) < 1e-6 * np.linalg.norm(rhs),
        "Force equilibrium failed",
    )
    stress = (C @ B @ u[dofs][..., None])[:, :, 0]
    normal = stress[:, :3]
    vm = np.sqrt(
        0.5 * np.sum((normal - np.roll(normal, 1, axis=1)) ** 2, axis=1)
        + 3 * np.sum(stress[:, 3:] ** 2, axis=1)
    )
    displacement = np.linalg.norm(u.reshape(-1, 3), axis=1)
    surface = {}
    if visual:
        # Stress is constant per tetrahedron. Retain the element behind each boundary triangle.
        owner = {tuple(sorted(f)): i for i, f in enumerate(boundary)}
        values = np.full(len(boundary), np.nan)
        for index, cell in enumerate(cells):
            for j in range(4):
                k = owner.get(tuple(sorted((*cell[:j], *cell[j+1:]))))
                if k is not None:
                    values[k] = vm[index]
        require(np.isfinite(values).all(), "Missing boundary stress")
        surface["surface"] = dict(points=x.tolist(), indices=boundary.tolist(),
                                  stress=values.tolist(), displacements=u.reshape(-1, 3).tolist(),
                                  labels=labels.tolist())
    return dict(
        **surface,
        method="Linear static tetrahedra, fixed support, isotropic material",
        inputs=spec,
        part=part,
        nodes=len(x),
        elements=len(cells),
        loadAreaMm2=float(sizes.sum()),
        netForceN=force.sum(axis=0).tolist(),
        reactionN=residual[clamps].sum(axis=0).tolist(),
        maxDisplacementMm=float(displacement.max()),
        maxVonMisesMPa=float(vm.max()),
        peakLocalMm=x[cells[vm.argmax()]].mean(axis=0).tolist(),
        warning="Screening only. Check mesh convergence, local stress concentrations, material and support assumptions. No failure or safety rating.",
    )
