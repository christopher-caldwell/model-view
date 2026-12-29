"""Smaller Talk protocol v1. Start one local viewer per chat."""

import argparse
import json
import os
from pathlib import Path
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from model import serve
from history import Store


def send(message):
    print(json.dumps(message, ensure_ascii=False), flush=True)


class Panel:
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


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", required=True, type=Path)
    args = parser.parse_args()
    event = json.loads(sys.stdin.readline())
    if (
        event.get("type") != "open"
        or event.get("protocol") != 1
        or not event.get("chat")
    ):
        raise ValueError("Open Model View from a chat with a stable UUID.")
    store = Store(args.store)
    serve(store, store.bind(event["chat"]), Panel(event["project"]))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, TypeError, OSError) as error:
        send(dict(type="error", text=str(error)[:200]))
        sys.exit(1)
