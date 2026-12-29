"""Run the clean-install checks serially against disposable designs."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv-mv-analysis/bin/python"
CAD = ROOT / ".venv-mv-cad/bin/python"


def run(*args, capture=False):
    return subprocess.run(
        args, cwd=ROOT, check=True, text=True,
        stdout=subprocess.PIPE if capture else None,
    ).stdout


def main():
    os.environ.update(
        PATH=str(PYTHON.parent) + os.pathsep + os.environ["PATH"],
        MODEL_VIEW_ANALYSIS_PYTHON=str(PYTHON),
        MODEL_VIEW_CAD_PYTHON=str(CAD),
        CAD=str(CAD),
    )
    os.environ.pop("MODEL_VIEW_LAUNCHER", None)
    os.environ.pop("MODEL_VIEW_TEST_BAMBU", None)
    with tempfile.TemporaryDirectory() as tmp:
        tool = [PYTHON, "backend/model.py", "--store", tmp]
        report = json.loads(run(*tool, "doctor", "--strict", capture=True))
        assert not list(Path(tmp).iterdir()), "Doctor created a store"
        scene = Path(tmp) / "example.json"
        run(*shlex.split(report["cadCommand"]), report["example"], scene)
        assert "bushing" in json.loads(scene.read_text())["instances"]
    os.environ["PYTHONPATH"] = str(ROOT / "backend")
    run(PYTHON, "-m", "unittest", "discover", "-s", "tests")
    run(PYTHON, "tests/check_installed.py", "backend/model.py")
    del os.environ["PYTHONPATH"]
    run("node", "tests/test_motion.mjs")
    for suite in ("viewer", "buttons", "release", "panel", "assembly", "review"):
        run("npm", "run", "test:" + suite)


if __name__ == "__main__":
    main()
