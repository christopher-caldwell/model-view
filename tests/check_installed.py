"""Exercise the preview CLI in a disposable model store."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json, subprocess, sys
from uuid import uuid4
from history import Store
from test_analysis import block


def run(tool):
    with TemporaryDirectory() as tmp:
        d = Path(tmp)
        store = Store(d)
        model = store.bind(str(uuid4()))
        s = block()
        store.save(model, 0, "Bar", "Inspection", b"fixture", json.dumps(s).encode())
        store.db.close()

        def put(name, data):
            f = d / name
            f.write_text(json.dumps(data))
            return str(f)

        def cli(*args, code=0):
            result = subprocess.run(
                [
                    sys.executable,
                    str(tool),
                    "--model",
                    model,
                    "--store",
                    tmp,
                    "analyze",
                    *args,
                ],
                capture_output=True,
                text=True,
            )
            assert result.returncode == code, (result.stdout, result.stderr)
            return json.loads(result.stdout)

        assert cli("measure", "1", "a")["xMm"] == 20
        assert cli("clearance", "1", "a", "b")["closestSample"]["surfaceGapMm"] == 2
        rules = put(
            "rules.json",
            [
                dict(part="b", metric="xMm", expected=4, tolerance=0.001),
                dict(part="a", metric="unchanged"),
            ],
        )
        assert not cli("verify", "1", "1", rules, code=1)["passed"]
        s["instances"]["b"]["yaw"] = 90
        assert cli("verify", "1", put("new.json", s), rules)["passed"]
        load = put(
            "load.json",
            dict(
                fixedFaces=["left"],
                loadedFaces=["right"],
                youngMPa=2000,
                poisson=0,
                targetElements=300,
                forceN=[200, 0, 0],
            ),
        )
        assert abs(cli("stress", "1", "a", load)["maxVonMisesMPa"] - 10) < 1e-6
        store = Store(d)
        assert len(store.history(model)) == 1 and store.cursor(model) == (1, [])
        store.db.close()
        print(
            "Installed measurements, clearance, failed and successful verification, stress and unchanged history passed"
        )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
