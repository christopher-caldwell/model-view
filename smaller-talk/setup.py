"""Prepare this checkout and register it as a local Smaller Talk panel."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = Path.home() / "Library/Application Support/SmallerTalk"


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def runtime(kind, requirements):
    folder = ROOT / (".venv-mv-" + kind)
    python = folder / "bin/python"
    if not folder.exists():
        run("uv", "venv", "--python", "3.12", folder)
    if folder.is_symlink() or not (folder / "pyvenv.cfg").is_file():
        raise ValueError(f"Expected a dedicated virtual environment at {folder}")
    run("uv", "pip", "sync", "--python", python, ROOT / "backend" / requirements)
    run("uv", "pip", "check", "--python", python)
    return python


def manifest(data, chat):
    config = json.loads((ROOT / "smaller-talk" / (
        "model-view.example.json" if chat else "release.example.json"
    )).read_text())
    config["command"] = str(ROOT / ".venv-mv-analysis/bin/python")
    config["args"][0] = str(ROOT / "smaller-talk/panel.py")
    config["args"][-1] = str(data / "ModelView" / ("ChatHistory" if chat else "History"))
    return config


def register(path, config, replace=False):
    if path.is_symlink():
        raise ValueError("Refusing to replace a symlinked registration")
    if path.exists():
        current = json.loads(path.read_text())
        if current == config:
            return "Already registered"
        if not replace:
            raise ValueError("Registration differs. Review it before using --replace.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w") as file:
        tmp = Path(file.name)
        try:
            json.dump(config, file, indent=2)
            file.write("\n")
            file.close()
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    if json.loads(path.read_text()) != config:
        raise ValueError("Registration verification failed")
    return "Registered"


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--chat-id", action="store_true", default=True, help="Bind one design per chat (default, Smaller Talk 0.9.4+)")
    mode.add_argument("--project-picker", dest="chat_id", action="store_false", help="Choose a design manually on folder-only hosts")
    parser.add_argument("--prepare-only", action="store_true", help="Build and check without registering a panel")
    parser.add_argument("--replace", action="store_true", help="Replace a different Model View registration")
    return parser.parse_args(argv)


def main():
    args = arguments()
    if sys.platform != "darwin" and args.data_dir == DEFAULT and not args.prepare_only:
        raise ValueError("Specify the Smaller Talk data directory with --data-dir")
    os.umask(0o077)
    run("npm", "ci", "--no-audit", "--no-fund")
    run("npm", "run", "build")
    runtime("cad", "cad-requirements.txt")
    python = runtime("analysis", "reference-requirements.txt")
    run(python, "backend/model.py", "doctor", "--strict")
    if not args.prepare_only:
        data = args.data_dir.expanduser().resolve()
        path = data / "panels/model-view.json"
        print(register(path, manifest(data, args.chat_id), args.replace), path)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
