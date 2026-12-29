"""Adapter for trusted, single-file build123d sources. No model is imported by the viewer."""

from pathlib import Path
import json


def export_scene(
    parts, path, *, instances=None, name_face=None, features=None, motion=None
):
    if instances is None:
        instances = {k: dict(shape=k, origin=[0, 0, 0], yaw=0) for k in parts}
    shapes = {}
    for key, solid in parts.items():
        if not solid.is_valid:
            raise ValueError("Invalid shape " + key)
        faces = {}
        for i, face in enumerate(solid.faces()):
            name = (name_face(key, face) if name_face else None) or f"face-{i}"
            if name in faces:
                raise ValueError("Duplicate face " + name)
            verts, tris = face.tessellate(0.08, 0.2)
            faces[name] = [
                face.geom_type.name,
                [round(c, 5) for p in verts for c in p],
                [i for tri in tris for i in tri],
            ]
        shapes[key] = faces
    scene = dict(shapes=shapes, instances=instances)
    if motion is not None:
        from history import validate_motion

        validate_motion(motion, instances)
        scene["motion"] = motion
    if features is not None:
        scene["features"] = features(shapes) if callable(features) else features
    Path(path).write_text(json.dumps(scene, allow_nan=False, separators=(",", ":")))


# These three immutable example meshes predate feature maps. Only apply this
# adapter to exact matches, never to a design with a similar name.
def legacy_features(digest, scene):
    if digest not in {
        "ec1d559d21c3a1068566dce107035f09cdb0e3d3b3d3da9a60cf2fcc2902d1d7",
        "023d29787fe30b83258515a40e1bcf23a4448bbdf8527aba6aa9ff58f859a128",
        "2770f3fb41a391e1e6b5d3f4168bc05b0dbca19cf9916853a1492f1cc4865073",
    }:
        return {}
    return bearing_features(scene["shapes"])


def bearing_features(shapes):
    """Identify this example's features from the final CAD surfaces, regardless of enumeration."""
    housing, bushing = {}, {}

    def group(dest, key, label, faces, parent=None, **extra):
        dest[key] = dict(label=label, faces=faces, **extra)
        if parent:
            dest[key]["parent"] = parent

    def bounds(v, i):
        return min(v[i::3]), max(v[i::3])

    plate, holes = [], []
    for key, (kind, v, _) in shapes["housing"].items():
        lo, hi = bounds(v, 2)
        x0, x1 = bounds(v, 0)
        y0, y1 = bounds(v, 1)
        if hi > 5.001:
            if kind == "PLANE":
                lip = key
            elif lo < 0:
                inner = key
            else:
                outer = key
        elif kind == "CYLINDER" and x1 - x0 < 9:
            corner = ("front" if y1 < 0 else "rear") + ("-left" if x1 < 0 else "-right")
            group(
                housing,
                corner,
                corner.replace("-", " ").capitalize() + " hole",
                [key],
                "holes",
                diameterMm=8,
            )
            holes.append(key)
        else:
            plate.append(key)
    group(housing, "plate", "Base plate", plate + holes, thicknessMm=10)
    group(housing, "holes", "Mounting holes", holes, "plate", diameterMm=8)
    group(
        housing,
        "collar",
        "Raised collar",
        [lip, outer, inner],
        heightMm=round(max(shapes["housing"][lip][1][2::3]) - 5, 5),
        outerDiameterMm=50,
        innerDiameterMm=32,
        sharedSurface=inner,
        constraint="The inner wall continues through the plate. The collar starts at Z = 5 mm. Preserve the plate unless requested.",
    )
    group(housing, "lip", "Top lip", [lip], "collar")
    group(housing, "wall", "Outer wall", [outer], "collar")
    group(housing, "seat", "Bearing seat", [inner], "collar")
    rim = ["rim"]
    barrel = ["barrel"]
    for key, (kind, v, _) in shapes["bushing"].items():
        if kind == "PLANE":
            (rim if min(v[2::3]) > 0 else barrel).append(key)
    group(bushing, "rim", "Bushing rim", rim)
    group(bushing, "barrel", "Bushing barrel", barrel)
    group(
        bushing,
        "bore",
        "Through bore",
        ["bore"],
        diameterMm=round(2 * max(shapes["bushing"]["bore"][1][::3]), 5),
    )
    return dict(housing=housing, bushing=bushing)


def spin(rpm, axis=(0, 0, 1), pivot=(0, 0, 0)):
    return dict(rpm=rpm, axis=list(axis), pivot=list(pivot))


def gear_pair(driver, follower, teeth, rpm=12, axis=(0, 0, 1)):
    if len(teeth) != 2 or any(type(n) != int or n < 1 for n in teeth):
        raise ValueError("Expected driver and follower tooth counts")
    if driver == follower:
        raise ValueError("Use distinct instances")
    return {driver: spin(rpm, axis), follower: spin(-rpm * teeth[0] / teeth[1], axis)}
