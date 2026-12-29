"""Part exports from immutable scene meshes. No CAD or slicer runtime."""

import json
import math
import re
import struct
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from history import identifier, require


def subtract(a, b):
    return tuple(x - y for x, y in zip(a, b))


def normal(a, b, c):
    x, y, z = subtract(b, a)
    u, v, w = subtract(c, a)
    return y * w - z * v, z * u - x * w, x * v - y * u


def mesh(name, faces, yaw):
    # Each CAD face has its own index space. Join only exact shared vertices.
    indices, triangles, edges = {}, [], set()
    for _, coords, ids in faces.values():
        local = {}
        for index in set(ids):
            i = index * 3
            point = tuple(coords[i : i + 3])
            local[index] = indices.setdefault(point, len(indices))
        for i in range(0, len(ids), 3):
            a, b, c = (local[j] for j in ids[i : i + 3])
            triangles.append((a, b, c))
            for edge in ((a, b), (b, c), (c, a)):
                require(
                    edge not in edges, f"{name} has overlapping or inconsistent edges."
                )
                edges.add(edge)
    require(
        all((b, a) in edges for a, b in edges),
        f"{name} has an open mesh. Check the source geometry.",
    )
    angle = math.radians(yaw)
    co, si = math.cos(angle), math.sin(angle)
    points = [(x * co - y * si, x * si + y * co, z) for x, y, z in indices]
    low = tuple(min(p[i] for p in points) for i in range(3))
    points = [subtract(p, low) for p in points]
    volume = 0
    for tri in triangles:
        a, b, c = (points[i] for i in tri)
        n = normal(a, b, c)
        require(any(n), f"{name} has a collapsed triangle.")
        volume += math.sumprod(a, n)
    require(volume > 0, f"{name} has inverted faces or zero volume.")
    return points, triangles


def write_stl(out, points, triangles):
    out.write(struct.pack("<80sI", b"Model View - mm", len(triangles)))
    # Binary STL stores float32 coordinates. Verify the actual encoded triangles.
    vertex = struct.Struct("<3f")
    points = [vertex.unpack(vertex.pack(*p)) for p in points]
    require(
        len(set(points)) == len(points),
        "Distinct vertices merge at STL precision. Try 3MF.",
    )
    for tri in triangles:
        a, b, c = (points[i] for i in tri)
        n = normal(a, b, c)
        length = math.hypot(*n)
        require(length > 0, "A triangle collapses at STL precision. Try 3MF.")
        out.write(struct.pack("<12fH", *(v / length for v in n), *a, *b, *c, 0))


def write_3mf(out, parts):
    with ZipFile(out, "w", ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>""",
        )
        z.writestr(
            "_rels/.rels",
            """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel" Target="/3D/3dmodel.model"/></Relationships>""",
        )
        with z.open("3D/3dmodel.model", "w") as f:

            def emit(line):
                f.write(line.encode("ascii"))

            emit(
                '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>'
            )
            build = []
            x = y = row = 0
            for i, (name, (points, triangles)) in enumerate(parts, 1):
                width, depth = (max(p[k] for p in points) for k in (0, 1))
                if x and x + width > 200:
                    x, y, row = 0, y + row + 5, 0
                # Instance IDs are restricted to ASCII letters, numbers, dot, dash and underscore.
                emit(f'<object id="{i}" type="model" name="{name}"><mesh><vertices>')
                for a, b, c in points:
                    emit(f'<vertex x="{a}" y="{b}" z="{c}"/>')
                emit("</vertices><triangles>")
                for a, b, c in triangles:
                    emit(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>')
                emit("</triangles></mesh></object>")
                build.append(
                    f'<item objectid="{i}" transform="1 0 0 0 1 0 0 0 1 {x} {y} 0"/>'
                )
                x += width + 5
                row = max(row, depth)
            emit("</resources><build>" + "".join(build) + "</build></model>")


def export(store, model, edit, fmt, requested, folder, profile=None, *, checked=None):
    require(type(edit) is int and edit > 0, "Choose a saved edit.")
    require(
        fmt in ("original", "3mf", "stl", "bambu"), "Choose a supported export format."
    )
    version = store.version(model, edit)
    scene = json.loads(store.read(version["mesh"]))
    items = {k: v for k, v in scene["instances"].items() if v.get("printable", True)}
    original = store.original(model, edit) if fmt == "original" else None
    names = list(items) if requested is None or original else requested
    require(
        original
        or isinstance(names, list)
        and names
        and all(identifier(n) and n in items for n in names)
        and len(set(names)) == len(names),
        "Choose one or more distinct printable parts.",
    )
    count = sum(
        len(face[2]) // 3
        for n in names
        for face in scene["shapes"][items[n]["shape"]].values()
    )
    require(
        count <= 1000000, "Export fewer parts at once (one million triangles maximum)."
    )
    parts = (
        (n, mesh(n, scene["shapes"][items[n]["shape"]], items[n]["yaw"])) for n in names
    )
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", version["title"]).strip("-") or "model"
    base = f"{stem}-edit-{edit}"
    suffix = "3mf" if fmt in ("3mf", "bambu") else "zip" if len(names) > 1 else "stl"
    if original:
        suffix = json.loads(store.read(version["source"]))["format"]
        base += "-original"
    elif len(names) == 1:
        base += "-" + names[0]
    if fmt == "bambu":
        base += "-Bambu"
    folder = Path(folder).expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    # Only expose complete files. A hard link also prevents overwriting another export.
    with tempfile.NamedTemporaryFile(dir=folder) as out:
        if original:
            out.write(original)
        elif fmt == "bambu" and checked is not None:
            project, saved = checked
            require((edit, names, profile) == (saved["edit"], saved["parts"], saved["profile"]),
                    "Parts or settings changed. Test the layout again.")
            out.write(project)
        elif fmt == "bambu":
            from bambu import convert

            profile = convert(out, parts, names, profile, write_3mf)
        elif fmt == "3mf":
            write_3mf(out, parts)
        elif suffix == "stl":
            write_stl(out, *next(parts)[1])
        else:
            with ZipFile(out, "w", ZIP_DEFLATED) as z:
                for i, (name, data) in enumerate(parts, 1):
                    with z.open(f"{i:03}-{name}.stl", "w") as stream:
                        write_stl(stream, *data)
        out.flush()
        for i in range(10000):
            path = folder / (base + (f"-{i + 1}" if i else "") + "." + suffix)
            try:
                path.hardlink_to(out.name)
                break
            except FileExistsError:
                continue
        else:
            raise ValueError("Too many exports with the same name.")
    receipt = dict(
        path=str(path), file=path.name, edit=edit, parts=names, triangles=count
    )
    if fmt == "bambu":
        receipt["profile"] = profile
    return receipt


def preflight(store, model, edit, requested=None):
    """Screen the same upright, bed-normalized geometry used by mesh export."""
    require(type(edit) is int and edit > 0, "Choose a saved edit.")
    scene = store.scene(model, edit)
    items = {k: v for k, v in scene["instances"].items() if v.get("printable", True)}
    names = list(items) if requested is None else requested
    require(
        isinstance(names, list)
        and names
        and all(identifier(k) and k in items for k in names)
        and len(set(names)) == len(names),
        "Choose distinct printable parts.",
    )
    reports = []
    budget = 1000000
    for name in names:
        item = items[name]
        faces = scene["shapes"][item["shape"]]
        budget -= sum(len(face[2]) // 3 for face in faces.values())
        require(budget >= 0, "Check fewer parts at once.")
        try:
            points, triangles = mesh(name, faces, item["yaw"])
        except ValueError as error:
            reports.append(dict(part=name, issue=str(error)))
            continue
        # Compare the six bed-facing directions without changing the export.
        sides = [(axis, sign) for axis in range(3) for sign in (-1, 1)]
        high = [max(p[axis] for p in points) for axis in range(3)]
        score = {side: [0., 0.] for side in sides}
        for tri in triangles:
            a, b, c = (points[i] for i in tri)
            x, y, z = normal(a, b, c)
            normal_xyz = (x, y, z)
            area = math.hypot(x, y, z) / 2
            for axis, sign in sides:
                bed = high[axis] if sign == 1 else 0
                stats = score[axis, sign]
                if max(abs(p[axis]-bed) for p in (a,b,c)) <= 1e-6:
                    stats[1] += abs(normal_xyz[axis]) / 2
                elif sign * normal_xyz[axis] > math.sqrt(2) * area + 1e-10:
                    stats[0] += area
        steep, contact = score[2, -1]
        report = dict(part=name, bedContactMm2=contact, steepAreaMm2=steep)
        candidates = [(area, -flat, axis, sign) for (axis, sign), (area, flat) in score.items()
                      if flat > 0 and area < steep - 1e-6]
        if candidates:
            area, _, axis, sign = min(candidates)
            report.update(alternative=("+" if sign > 0 else "−") + "XYZ"[axis],
                          alternativeSteepMm2=area)
        reports.append(report)
    return dict(
        edit=edit,
        parts=reports,
        limits="Geometry only. Downward surfaces steeper than 45° from vertical may bridge or rest on other geometry. No slicing or support changes.",
    )
