"""Optional local evidence. The browser can only read this model's saved edit."""
import base64
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from history import require


def location(store, model, edit, kind):
    require(type(edit) is int and edit > 0 and kind in ("stress", "photos"), "Invalid review")
    key = store.version(model, edit)["mesh"]
    return store.folder / "Reviews" / model / f"{edit}-{key}-{kind}.json"


def save(store, model, edit, kind, report):
    path = location(store, model, edit, kind)
    raw = json.dumps(report, allow_nan=False, separators=(",", ":")).encode()
    require(len(raw) <= 24 << 20, "Review exceeds 24 MiB")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix("." + uuid4().hex)
    try:
        tmp.write_bytes(raw)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def photos(store, model, edit, report):
    def read(path, limit):
        path = Path(path).resolve(strict=True)
        require(not any(k == ".env" or k.startswith(".env.") for k in path.parts)
                and path.is_file() and path.stat().st_size <= limit, "Invalid review file")
        return path.read_bytes()

    report = Path(report)
    data = json.loads(read(report, 2 << 20))
    scene_bytes = (json.dumps(store.scene(model, edit), ensure_ascii=False) + "\n").encode()
    require(data["meshHash"] == hashlib.sha256(scene_bytes).hexdigest(),
            "Use the unmodified scene output from this edit for the overlay.")
    views = []
    remaining = 16 << 20
    for name, view in data["views"].items():
        require(name.startswith("view") and name[4:].isdigit(), "Invalid view name")
        image = read(report.parent / (name + ".jpg"), remaining)
        require(image.startswith(b"\xff\xd8") and hashlib.sha256(image).hexdigest() == view["overlayHash"],
                "Overlay changed since comparison")
        remaining -= len(image)
        views.append(dict(name=name, image=base64.b64encode(image).decode(),
                          change=view.get("changePx")))
    require(views, "No views")
    save(store, model, edit, "photos", views)
    return dict(edit=edit, views=len(views))
