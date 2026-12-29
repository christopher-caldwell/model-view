"""Local reference preparation, pose fitting and fixed-camera CAD comparisons."""

import argparse, io, json, zipfile, os
from pathlib import Path
import numpy as np
import cv2 as cv
from PIL import Image, ImageOps, ImageDraw
from scipy.optimize import least_squares
import pillow_heif

pillow_heif.register_heif_opener()


def safe(path):
    p = Path(path).expanduser().resolve()
    if any(x == ".env" or x.startswith(".env.") for x in p.parts):
        raise ValueError("Invalid input")
    return p


def images(paths):
    for path in paths:
        p = safe(path)
        if p.suffix.lower() == ".zip":
            with zipfile.ZipFile(p) as z:
                for f in sorted(z.infolist(), key=lambda i: i.filename):
                    a = Path(f.filename)
                    if any(n.startswith((".", "__MACOSX")) for n in a.parts):
                        continue
                    if (
                        a.suffix.lower()
                        in (".jpg", ".jpeg", ".png", ".heic", ".webp", ".heif")
                        and f.file_size < 64 * 1024**2
                    ):
                        yield a.name, io.BytesIO(z.read(f))
        else:
            yield p.name, p


def prepare(paths, out):
    out.mkdir(parents=True, exist_ok=False)
    views = {}
    tiles = []
    for i, (name, src) in enumerate(images(paths)):
        if i >= 64:
            raise ValueError("Use at most 64 views per set")
        with Image.open(src) as im:
            if im.width * im.height > 64000000:
                raise ValueError("Oversized image")
            focal = im.getexif().get_ifd(34665).get(41989)
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((1600, 1600))
            k = f"view{i + 1:02}"
            im.save(out / (k + ".jpg"), quality=94)
            views[k] = dict(
                original=name,
                size=im.size,
                focalPx=round(max(im.size) * (float(focal) / 36 if focal else 0.95), 2),
                pixels={},
            )
            im.thumbnail((210, 150))
            tile = Image.new("RGB", (220, 176), "white")
            tile.paste(im, ((220 - im.width) // 2, 0))
            ImageDraw.Draw(tile).text((7, 152), k + "  " + name[:21], fill="black")
            tiles.append(tile)
    if not tiles:
        raise ValueError("No supported photos")
    sheet = Image.new("RGB", (880, 176 * ((len(tiles) + 3) // 4)), "white")
    for i, t in enumerate(tiles):
        sheet.paste(t, (i % 4 * 220, i // 4 * 176))
    sheet.save(out / "views.jpg", quality=92)
    dump(out / "landmarks.json", dict(pointsMm={}, views=views))
    return dict(
        folder=str(out),
        images=len(tiles),
        next="Inspect views.jpg and add named pointsMm and corresponding pixels to landmarks.json. Leave unused views empty.",
    )


def dump(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def camera_matrix(size, f):
    w, h = size
    return np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1.0]], float)


def project(points, c, size):
    q = points @ cv.Rodrigues(c[:3])[0].T + c[3:6]
    if np.any(q[:, 2] <= 0):
        raise ValueError(
            "Geometry behind camera. Check scale and landmark correspondences."
        )
    return q[:, :2] * c[6] / q[:, 2, None] + np.array(size) / 2


def solve(x, u, size, f):
    if len(x) < 6 or np.linalg.matrix_rank(x - x.mean(0)) < 3:
        raise ValueError("Supply 6+ distributed non-coplanar landmarks per view")
    if not np.isfinite(f) or f <= 0:
        raise ValueError("Invalid focal length")
    ok, r, t, inliers = cv.solvePnPRansac(
        x,
        u,
        camera_matrix(size, f),
        None,
        iterationsCount=1500,
        reprojectionError=max(size) * 0.04,
        flags=cv.SOLVEPNP_EPNP,
    )
    if not ok or inliers is None or len(inliers) < 5:
        raise ValueError(
            "Pose unreliable. Check pixels, focal length and left/right labels."
        )

    def residual(p):
        uv = cv.projectPoints(x, p[:3], p[3:6], camera_matrix(size, p[6]), None)[
            0
        ].reshape(-1, 2)
        return np.r_[((uv - u) / 4).ravel(), (p[6] - f) / (0.05 * f)]

    result = least_squares(
        residual,
        np.r_[r.ravel(), t.ravel(), f],
        loss="soft_l1",
        bounds=([-np.inf] * 6 + [f * 0.65], [np.inf] * 6 + [1.5 * f]),
    )
    if not result.success:
        raise ValueError("Pose fit did not converge")
    return result.x


def triangles(path):
    if path.suffix.lower() == ".stl":
        if path.stat().st_size > 100000000:
            raise ValueError("Use a smaller mesh")
        with path.open("rb") as src:
            src.seek(80)
            count = int.from_bytes(src.read(4), "little")
        if path.stat().st_size != 84 + count * 50:
            raise ValueError("Expected binary STL")
        return np.fromfile(path, dtype="<3f4,(3,3)<f4,<u2", offset=84)["f1"].astype(
            float
        )
    from history import validate

    scene = json.loads(path.read_text())
    validate(scene)
    result = []
    from assembly import placement, rotation

    for name, inst in scene["instances"].items():
        pose = placement(scene, name)
        rot = np.array(rotation(pose["rotationDeg"]))
        for _, vertices, indices in scene["shapes"][inst["shape"]].values():
            v = np.asarray(vertices).reshape(-1, 3) @ rot.T + pose["originMm"]
            result.append(v[np.asarray(indices).reshape(-1, 3)])
    return np.concatenate(result)


def feature_edges(path, focus):
    """Return CAD patch boundaries without triangulation diagonals or seam duplicates."""
    if path.suffix.lower() == ".stl":
        raise ValueError("Feature overlays require Model View JSON")
    from analysis_tools import patches, pose
    from sections import enrich
    from history import validate

    scene = json.loads(path.read_text())
    validate(scene)
    if "features" in scene:
        enrich(scene)
    part, feature = focus
    try:
        matrix = pose(scene, part)
        data = list(patches(scene, part, feature))
    except KeyError as exc:
        raise ValueError(
            "Check the selected instance and feature in both edits"
        ) from exc
    edges = set()
    for _, vertices, indices in data:
        boundary = set()
        for face in indices:
            a, b, c = (tuple(vertices[i]) for i in face)
            for x, y in ((a, b), (b, c), (c, a)):
                if x != y:
                    boundary.symmetric_difference_update([(min(x, y), max(x, y))])
        edges.update(boundary)
    if not edges:
        raise ValueError("This selection has no distinct face boundaries")
    return np.asarray(sorted(edges)) @ matrix[:, :3].T + matrix[:, 3]


def visible_samples(tri, edges, c, size):
    """Test sub-pixel boundary samples against perspective-correct triangle depth."""
    from scipy.spatial import cKDTree

    rotation = cv.Rodrigues(c[:3])[0]

    def screen(points):
        uv = project(points.reshape(-1, 3), c, size)
        z = points.reshape(-1, 3) @ rotation[2] + c[5]
        return np.column_stack((uv, 1 / z)).reshape(points.shape)

    lines = screen(edges)
    spans = np.linalg.norm(lines[:, 0, :2] - lines[:, 1, :2], axis=1)
    n = np.maximum(1, np.ceil(spans * 2))
    if n.sum() > 2_000_000:
        raise ValueError("Select a smaller feature for the overlay")
    points = np.concatenate(
        [np.linspace(a, b, int(k) + 1) for (a, b), k in zip(lines, n)]
    )
    points = points[((points[:, :2] >= 0) & (points[:, :2] < size)).all(axis=1)]
    if not len(points):
        return points[:, :2]
    tree = cKDTree(points[:, :2])
    visible = np.ones(len(points), bool)
    triangles = screen(tri)
    lo = triangles[:, :, :2].min(1)
    hi = triangles[:, :, :2].max(1)
    relevant = ((lo <= points[:, :2].max(0)) & (hi >= points[:, :2].min(0))).all(axis=1)
    relevant &= triangles[:, :, 2].max(1) > points[:, 2].min() * (1 + 1e-8)
    for i in np.flatnonzero(relevant):
        a, b, d = triangles[i]
        v, w = b - a, d - a
        det = v[0] * w[1] - w[0] * v[1]
        if abs(det) < 1e-10:
            continue
        idx = tree.query_ball_point(
            (lo[i] + hi[i]) / 2, max(hi[i] - lo[i]) / 2 + 1e-6, p=np.inf
        )
        if not idx:
            continue
        idx = np.array(idx)
        delta = points[idx] - a
        u = (delta[:, 0] * w[1] - delta[:, 1] * w[0]) / det
        t = (delta[:, 1] * v[0] - delta[:, 0] * v[1]) / det
        inside = (u >= -1e-8) & (t >= -1e-8) & (u + t <= 1 + 1e-8)
        closer = u * v[2] + t * w[2] - delta[:, 2] > points[idx, 2] * 1e-8
        visible[idx[inside & closer]] = False
    return points[visible, :2]


def overlay(photo, tri, c, size, u, pred, path, edges=None):
    pix = (
        np.rint(project(tri.reshape(-1, 3), c, size)).astype("int32").reshape(-1, 3, 2)
    )
    mask = np.zeros(size[::-1], np.uint8)
    for face in pix:
        cv.fillConvexPoly(mask, face, 255)
    img = cv.imread(str(photo))
    if img is None or list(img.shape[1::-1]) != size:
        raise ValueError("Image size changed")
    contours = cv.findContours(mask, cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE)[0]
    cv.drawContours(img, contours, -1, (24, 38, 245), 2, cv.LINE_AA)
    if edges is not None:
        samples = visible_samples(tri, edges, c, size)
        for point in np.unique(np.rint(samples).astype("int32"), axis=0):
            cv.circle(img, tuple(point), 1, (185, 25, 195), -1, cv.LINE_AA)
    for a, b in zip(u, pred):
        p, q = [tuple(np.rint(z).astype(int)) for z in (a, b)]
        cv.line(img, p, q, (0, 230, 255), 2)
        cv.circle(img, p, 5, (240, 240, 30), -1)
        cv.circle(img, q, 4, (24, 38, 245), -1)
    if not cv.imwrite(str(path), img):
        raise OSError("Cannot save overlay")


def suggestions(points, observations):
    result = {}
    for name, obs in observations.items():
        if len(obs) < 2:
            continue
        rays = []
        for c, size, uv in obs:
            d = cv.Rodrigues(c[:3])[0].T @ np.r_[(uv - np.array(size) / 2) / c[6], 1.0]
            rays.append(d / np.linalg.norm(d))
        angle = np.degrees(
            np.arccos(np.clip(np.min(np.abs(np.array(rays) @ np.array(rays).T)), 0, 1))
        )
        if angle < 10:
            continue
        x = np.array(points[name], float)

        def err(p):
            return np.concatenate(
                [project(p[None], c, size)[0] - uv for c, size, uv in obs]
            )

        fit = least_squares(err, x, loss="soft_l1", f_scale=4)
        if fit.success:
            result[name] = dict(
                views=len(obs),
                angleDeg=round(float(angle), 1),
                estimatedDeltaMm=(fit.x - x).round(2).tolist(),
                residualPx=round(
                    float(
                        np.sqrt(np.mean(np.sum(err(fit.x).reshape(-1, 2) ** 2, axis=1)))
                    ),
                    2,
                ),
            )
    return result


def bundle(points, views, adjust):
    """Fit shared landmark corrections and camera poses with fixed scale anchors."""
    names = list(adjust)
    if len(set(names)) != len(names) or not set(names) <= points.keys():
        raise ValueError("Check adjustable point names")
    cams = []
    records = []
    counts = dict.fromkeys(names, 0)
    for key, v in views.items():
        if not v["pixels"]:
            continue
        labels = list(v["pixels"])
        x = np.array([points[k] for k in labels], float)
        u = np.array(list(v["pixels"].values()), float)
        fixed = x[[k not in names for k in labels]]
        if len(fixed) < 4 or np.linalg.matrix_rank(fixed - fixed.mean(0)) < 2:
            raise ValueError("Keep four spread-out anchor points fixed in " + key)
        for n in names:
            counts[n] += n in labels
        cams.append(solve(x, u, v["size"], v["focalPx"]))
        records.append((key, labels, v, u))
    if any(n < 2 for n in counts.values()):
        raise ValueError("Each adjustable point needs at least two views")
    initial = np.array([points[k] for k in names], float)

    def decode(p):
        return p[: len(cams) * 7].reshape(-1, 7), dict(
            zip(names, p[len(cams) * 7 :].reshape(-1, 3))
        )

    def residual(p):
        cameras, xyz = decode(p)
        r = [(np.array(list(xyz.values())) - initial).ravel() / 5]
        for c, (_, labels, v, u) in zip(cameras, records):
            x = np.array([xyz.get(n, points[n]) for n in labels])
            pred = cv.projectPoints(
                x, c[:3], c[3:6], camera_matrix(v["size"], c[6]), None
            )[0]
            r.extend(
                [
                    (pred.reshape(-1, 2) - u).ravel() / 4,
                    [np.log(c[6] / v["focalPx"]) / 0.08],
                ]
            )
        return np.concatenate(r)

    p = np.r_[np.ravel(cams), initial.ravel()]
    lo = np.full_like(p, -np.inf)
    hi = np.full_like(p, np.inf)
    for i, (_, _, v, _) in enumerate(records):
        lo[i * 7 + 6] = v["focalPx"] * 0.65
        hi[i * 7 + 6] = v["focalPx"] * 1.5
    result = least_squares(residual, p, bounds=(lo, hi), loss="soft_l1", max_nfev=300)
    if not result.success:
        raise ValueError("Shared fit did not converge")
    cameras, xyz = decode(result.x)
    return {row[0]: c for row, c in zip(records, cameras)}, {
        k: v.round(3).tolist() for k, v in xyz.items()
    }


def review_page(out, report):
    """Local, script-free review. View IDs are validated before use."""
    from html import escape

    cards = []
    for k, view in report["views"].items():
        if "comparison" not in view:
            continue
        delta = view.get("changePx")
        score = "Outline only" if delta is None else f"{delta:+.2f} px"
        color = "worse" if delta is not None and delta > 0 else ""
        detail = (
            f'<img loading="lazy" src="{view["detail"]}" alt="Before, reference and candidate detail">'
            if "detail" in view
            else ""
        )
        cards.append(
            f'<article><h2>{k}<span class="{color}">{score}</span></h2>{detail}'
            f'<a href="{view["comparison"]}"><img loading="lazy" src="{view["comparison"]}" alt="{k} before and candidate"></a></article>'
        )
    if not cards:
        return
    score = "Outline comparison"
    if "changePx" in report:
        score = f"Landmark RMS {report['rmsPx']:.2f} px ({report['changePx']:+.2f} px)"
    warnings = "".join(f"<li>{escape(w)}</li>" for w in report["warnings"])
    style = """body{background:#f3f6f8;color:#172635;font:16px/1.5 system-ui;max-width:1320px;margin:4vw auto;padding:0 3vw}
    article{background:white;border-radius:16px;margin:2em 0;overflow:hidden}h2{font-size:16px;padding:0 16px}span{float:right;color:#126959}
    .worse{color:#a0430c}img{display:block;width:100%}li{color:#78491f}h1{margin-bottom:0}"""
    (out / "review.html").write_text(
        '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>Reference comparison</title><style>"
        + style
        + "</style><h1>Reference comparison</h1><strong>"
        + score
        + "</strong><p>Each pair uses the same camera. Red outlines show projected geometry. Cyan marks the photo landmarks. "
        "Yellow lines show the misses. Positive changes mean greater error. Select a pair for full resolution.</p><ul>"
        + warnings
        + "</ul>"
        + "".join(cards)
    )
    report["review"] = "review.html"


def compare(folder, mesh, out, lock=None, updated=None, focus=None):
    import hashlib, re

    manifest = safe(folder / "landmarks.json")
    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    data = json.loads(manifest.read_text())
    points = data["pointsMm"]
    prior = json.loads(lock.read_text()) if lock else None
    if prior and prior["referenceHash"] != digest:
        raise ValueError("References changed. Refit the baseline.")
    if updated:
        if not prior:
            raise ValueError("Updated points require a locked baseline")
        changes = json.loads(updated.read_text())
        observed = {n for v in data["views"].values() for n in v["pixels"]}
        if not changes or not changes.keys() <= observed:
            raise ValueError("Specify updated coordinates for observed landmarks")
        points = {**points, **changes}
    tri = triangles(mesh)
    report = dict(
        referenceHash=digest,
        meshHash=hashlib.sha256(mesh.read_bytes()).hexdigest(),
        views={},
        warnings=[],
    )
    if prior:
        focus = prior.get("focus")
    edges = feature_edges(mesh, focus) if focus else None
    if focus:
        report["focus"] = list(focus)
        report["warnings"].append(
            f"Magenta traces {focus[0]} / {focus[1]} where visible in the model. Landmark scores do not measure this outline."
        )
    obs = {}
    errors = []
    fitted = {}
    if not prior and data.get("adjust"):
        fitted, report["proposedPointsMm"] = bundle(
            points, data["views"], data["adjust"]
        )
        report["warnings"].append(
            "Shared fit used fixed model anchors. Proposed points are estimates, not measured CAD."
        )

    for k, v in data["views"].items():
        if not v["pixels"]:
            continue
        if not re.fullmatch("view[0-9]+", k):
            raise ValueError("Invalid view ID")
        imagePath = safe(folder / (k + ".jpg"))
        imageHash = hashlib.sha256(imagePath.read_bytes()).hexdigest()
        if prior and prior["views"][k]["imageHash"] != imageHash:
            raise ValueError("Photo changed. Refit the baseline.")
        names = list(v["pixels"])
        size = v["size"]
        u = np.array(list(v["pixels"].values()), float)
        x = np.array([points[n] for n in names], float)
        if (
            x.shape != (len(names), 3)
            or u.shape != (len(names), 2)
            or not np.isfinite(x).all()
            or not np.isfinite(u).all()
            or (u < 0).any()
            or (u >= size).any()
        ):
            raise ValueError("Check XYZ points and image pixels for " + k)
        c = (
            np.array(prior["views"][k]["camera"])
            if prior
            else fitted[k]
            if fitted
            else solve(x, u, size, v["focalPx"])
        )
        pred = project(x, c, size)
        e = np.linalg.norm(pred - u, axis=1)
        errors.extend(e)
        if max(e) > max(size) * 0.015:
            report["warnings"].append(
                k + " has a large miss. Inspect labels and silhouette before editing."
            )
        for n, uv in zip(names, u):
            obs.setdefault(n, []).append((c, size, uv))
        report["views"][k] = dict(
            imageHash=imageHash,
            camera=c.tolist(),
            rmsPx=float(np.sqrt(np.mean(e**2))),
            missesPx={names[i]: round(float(e[i]), 2) for i in np.argsort(-e)},
        )
        out.mkdir(exist_ok=True, parents=True)
        overlay(
            safe(folder / (k + ".jpg")),
            tri,
            c,
            size,
            u,
            pred,
            out / (k + ".jpg"),
            edges,
        )
        item = report["views"][k]
        if edges is not None:
            projection = project(edges.reshape(-1, 3), c, size)
            item["focusBoundsPx"] = [
                projection.min(0).tolist(),
                projection.max(0).tolist(),
            ]
        item["overlayHash"] = hashlib.sha256(
            (out / (k + ".jpg")).read_bytes()
        ).hexdigest()
        if prior:
            base = prior["views"][k]
            previous = safe(lock.parent / (k + ".jpg"))
            if updated:
                item["changePx"] = round(item["rmsPx"] - base["rmsPx"], 3)
            if not previous.is_file() or hashlib.sha256(
                previous.read_bytes()
            ).hexdigest() != base.get("overlayHash"):
                report["warnings"].append(
                    k
                    + " baseline overlay missing or unverified. Refit for paired review."
                )
                continue
            if focus:
                bounds = np.array([item["focusBoundsPx"], base["focusBoundsPx"]])
                lo, hi = bounds[:, 0].min(0), bounds[:, 1].max(0)
                pad = np.maximum(16, (hi - lo) * 0.45)
                left, top = np.maximum(0, np.floor(lo - pad)).astype(int)
                right, bottom = np.minimum(size, np.ceil(hi + pad)).astype(int)
                if right > left and bottom > top:
                    ratio = min(460 / (right - left), 380 / (bottom - top))
                    w, h = (
                        max(1, round((right - left) * ratio)),
                        max(1, round((bottom - top) * ratio)),
                    )
                    detail = Image.new("RGB", (3 * w, h + 34), "#172635")
                    pen = ImageDraw.Draw(detail)
                    for idx, (path, title) in enumerate(
                        [
                            (previous, "Before"),
                            (imagePath, "Reference"),
                            (out / (k + ".jpg"), "Candidate"),
                        ]
                    ):
                        with Image.open(path) as img:
                            tile = img.crop((left, top, right, bottom)).resize(
                                (w, h), Image.Resampling.LANCZOS
                            )
                        detail.paste(tile, (idx * w, 34))
                        pen.text((idx * w + 10, 7), title, fill="white", font_size=16)
                    item["detail"] = k + "-detail.jpg"
                    detail.save(out / item["detail"], quality=95)
                else:
                    report["warnings"].append(
                        k + " selected feature is outside the image."
                    )
            board = Image.new("RGB", (size[0] * 2, size[1] + 34), "#172635")
            draw = ImageDraw.Draw(board)
            for i, (image, title, score) in enumerate(
                [
                    (previous, "Before", base["rmsPx"]),
                    (out / (k + ".jpg"), "Candidate", item["rmsPx"]),
                ]
            ):
                with Image.open(image) as src:
                    board.paste(src, (i * size[0], 34))
                text = (
                    f"{title}   {score:.2f} px landmark RMS"
                    if updated
                    else title + "   Outline comparison"
                )
                draw.text((12 + i * size[0], 8), text, fill="white", font_size=15)
            item["comparison"] = k + "-compare.jpg"
            board.save(out / item["comparison"], quality=94)
    if not errors:
        raise ValueError("No labeled views in landmarks.json")
    report["rmsPx"] = round(float(np.sqrt(np.mean(np.square(errors)))), 2)
    if prior:
        report["baselineMeshHash"] = prior["meshHash"]
        if updated:
            report["changePx"] = round(report["rmsPx"] - prior["rmsPx"], 2)
            report["worseViews"] = [
                k for k, v in report["views"].items() if v["changePx"] > 0
            ]
        if not updated:
            report["warnings"].append(
                "Geometry overlay only. Supply updated points to score a revision."
            )
    else:
        report["suggestions"] = suggestions(points, obs)
        report["warnings"].append(
            "Model-relative estimates only. Check scale, fit and independent views. Do not apply offsets automatically."
        )
    if "proposedPointsMm" in report:
        dump(out / "proposed-points.json", report["proposedPointsMm"])
    review_page(out, report)
    dump(out / "report.json", report)
    return dict(
        report=str(out / "report.json"),
        views=len(report["views"]),
        rmsPx=report["rmsPx"],
        warnings=report["warnings"],
    )


def main():
    os.umask(0o077)
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="action", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("folder", type=safe)
    p.add_argument("photos", nargs="+")
    for name in ["fit", "compare"]:
        p = sub.add_parser(name)
        for k in ["folder", "mesh", "out"]:
            p.add_argument(k, type=safe)
        if name == "fit":
            p.add_argument("--highlight", nargs=2, metavar=("INSTANCE", "FEATURE"))
        if name == "compare":
            p.add_argument("--lock", type=safe, required=True)
            p.add_argument("--points", type=safe)
    args = ap.parse_args()
    if args.action == "prepare":
        result = prepare(args.photos, args.folder)
    else:
        if args.out.exists():
            ap.error("Select a fresh output folder to preserve previous results")
        result = compare(
            args.folder,
            args.mesh,
            args.out,
            getattr(args, "lock", None),
            getattr(args, "points", None),
            getattr(args, "highlight", None),
        )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
