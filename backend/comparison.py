"""Compare placed solids by instance ID, in millimetres."""
import math
from history import require


def difference(before, after, source=False):
    from analysis_tools import geometry, pose

    def layout(scene):
        return {k: v for k, v in scene.items() if k != "assembly"} if source else scene

    a, b = layout(before), layout(after)
    result = dict(added=[], removed=[], skipped=[], unchanged=0)
    remaining = 140000

    def solid(scene, name):
        if name not in scene["instances"]:
            return None
        shape = geometry(scene, name)[1]
        require(shape is not None, "Open surface")
        return shape.transform(pose(scene, name))

    for name in sorted(a["instances"].keys() | b["instances"].keys()):
        if name in a["instances"] and name in b["instances"]:
            old, new = (s["shapes"][s["instances"][name]["shape"]] for s in (a, b))
            if old == new and (pose(a, name) == pose(b, name)).all():
                result["unchanged"] += 1
                continue
        try:
            left, right = solid(a, name), solid(b, name)
            changes = []
            for key, x, y in (("added", right, left), ("removed", left, right)):
                if x is None:
                    continue
                diff = x if y is None else x - y
                volume = diff.volume()
                require(math.isfinite(volume) and volume >= -1e-8, "Invalid difference")
                if volume <= 1e-8:
                    continue
                require(diff.num_tri() <= remaining, "Large difference")
                mesh = diff.to_mesh64()
                remaining -= diff.num_tri()
                changes.append((key, dict(part=name, volumeMm3=volume,
                    points=mesh.vert_properties[:, :3].flatten().tolist(),
                    indices=mesh.tri_verts.flatten().tolist())))
            for key, region in changes:
                result[key].append(region)
            if not changes:
                result["unchanged"] += 1
        except (ValueError, RuntimeError):
            result["skipped"].append(name)
    return result
