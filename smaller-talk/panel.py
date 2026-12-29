"""Smaller Talk protocol v1. Start one local viewer per chat."""

import argparse
import hashlib
import html
from uuid import uuid4
import json
import os
from pathlib import Path
import sys
import threading
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from model import serve
from history import Store


def send(message):
    print(json.dumps(message, ensure_ascii=False), flush=True)


def mac_choose_mesh():
    # WKWebView hosts may omit the HTML file-input delegate.
    script = """
    ObjC.import('AppKit')
    const app = $.NSApplication.sharedApplication
    app.setActivationPolicy($.NSApplicationActivationPolicyAccessory)
    const picker = $.NSOpenPanel.openPanel
    picker.title = 'Import STL or 3MF'
    picker.allowedFileTypes = ['stl', '3mf']
    picker.allowsMultipleSelection = true
    app.activateIgnoringOtherApps(true)
    let paths = []
    if (picker.runModal === $.NSModalResponseOK) {
        const urls = picker.URLs
        for (let i = 0; i < urls.count; i++) {
            paths.push(ObjC.unwrap(urls.objectAtIndex(i).path))
        }
    }
    JSON.stringify(paths)
    """
    try:
        result = subprocess.run(
            ["/usr/bin/osascript", "-l", "JavaScript", "-e", script],
            capture_output=True,
            text=True,
            timeout=180,
            check=True,
        )
    except subprocess.SubprocessError as err:
        raise ValueError("File chooser unavailable. Try again or drop a file.") from err
    return [Path(name) for name in json.loads(result.stdout)]


class Panel:
    choose_mesh = staticmethod(mac_choose_mesh) if sys.platform == "darwin" else None

    def __init__(self, project):
        self.project = Path(project).resolve()
        self.marks = (0, [], None, 0)

    def ready(self, url, shutdown):
        send(dict(type="ready", url=url))

        def listen():
            try:
                for line in sys.stdin:
                    try:
                        event = json.loads(line)
                        if event.get("type") != "marks":
                            continue
                        keys, review, g = (
                            event["keys"],
                            event.get("review"),
                            event["generation"],
                        )
                        if not isinstance(keys, list) or type(g) != int:
                            continue
                        if review is not None and not (
                            isinstance(review, list)
                            and len(review) == 2
                            and type(review[1]) == int
                        ):
                            continue
                        self.marks = (self.marks[0] + 1, keys, review, g)
                    except (ValueError, KeyError, TypeError, AttributeError):
                        continue
            finally:
                shutdown()

        threading.Thread(target=listen, daemon=True).start()

    def draft(self, snapshot, heading, comment):
        try:
            location = snapshot.relative_to(self.project)
        except ValueError:
            location = snapshot
        text = f'{heading}. Read the local model context at "{location}" and follow its guide.'
        if comment:
            text += "\nComment: " + comment
            summary = " ".join(comment.split())
            heading = (
                (summary[:47] + "…" if len(summary) > 48 else summary)
                + " · "
                + heading[:105]
            )
        if len(text.encode()) > 8192:
            raise ValueError("Annotation too long")
        send(dict(type="draft", title=heading, text=text))


class Catalog:
    """Manual selection for hosts that only provide a project directory."""

    def __init__(self, store):
        self.store = store
        self.name = None
        store.db.execute(
            "CREATE TABLE IF NOT EXISTS panel_designs(name TEXT PRIMARY KEY COLLATE NOCASE, model TEXT UNIQUE NOT NULL)"
        )

    def page(self, token):
        buttons = "".join(
            f'<button type="button" data-id="{html.escape(row["model"])}">{html.escape(row["name"])}</button>'
            for row in self.store.db.execute(
                "SELECT * FROM panel_designs ORDER BY name"
            )
        )
        return (
            Path(__file__)
            .with_name("choose.html")
            .read_text()
            .replace("SESSION_TOKEN", token)
            .replace("DESIGN_BUTTONS", buttons)
            .encode()
        )

    def script(self):
        return Path(__file__).with_name("choose.js").read_bytes()

    def choose(self, data):
        if not isinstance(data, dict):
            raise ValueError("Choose a design")
        db = self.store.db
        if set(data) == {"name"} and isinstance(data["name"], str):
            name = data["name"].strip()
            if not (1 <= len(name) <= 64 and name.isprintable()):
                raise ValueError("Enter a design name up to 64 characters.")
            model = str(uuid4())
            with db:
                if not db.execute(
                    "INSERT OR IGNORE INTO panel_designs VALUES(?,?)", (name, model)
                ).rowcount:
                    raise ValueError(
                        "That name is in use. Reopen the design or choose a different name."
                    )
                db.execute("INSERT INTO bindings VALUES(?,?)", (str(uuid4()), model))
        elif set(data) == {"id"} and isinstance(data["id"], str):
            row = db.execute(
                "SELECT name,model FROM panel_designs WHERE model=?", (data["id"],)
            ).fetchone()
            if not row:
                raise ValueError("Unknown project design.")
            name, model = row
        else:
            raise ValueError("Choose an existing design or enter a new name.")
        self.name = name
        return model


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", required=True, type=Path)
    parser.add_argument("--project-picker", action="store_true")
    args = parser.parse_args()
    event = json.loads(sys.stdin.readline())
    if (
        event.get("type") != "open"
        or event.get("protocol") != 1
        or not event.get("project")
    ):
        raise ValueError("Open Model View from a chat with a stable UUID.")
    panel = Panel(event["project"])
    if args.project_picker:
        key = hashlib.sha256(os.fsencode(panel.project)).hexdigest()
        store = Store(args.store / "projects" / key)
        panel.catalog = Catalog(store)
        serve(store, None, panel)
    else:
        if not event.get("chat"):
            raise ValueError("This host needs the --project-picker adapter option.")
        store = Store(args.store)
        serve(store, store.bind(event["chat"]), panel)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, TypeError, OSError) as error:
        send(dict(type="error", text=str(error)[:200]))
        sys.exit(1)
