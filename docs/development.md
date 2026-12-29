# Development and testing

The default CLI uses the Python standard library. Build the web assets once with `npm ci && npm run build`. Rebuild after changes to the viewer. The generated bundle is ignored by Git.

## Full prerelease check

From a trusted checkout with Node.js 22, npm, Python 3.12+, uv and Google Chrome installed, run the following from the repository root.

```sh
python3 smaller-talk/setup.py --prepare-only
npm run test:prerelease
```

Setup builds the viewer and prepares Python 3.12 runtimes with pinned packages. The test first uses the command returned by `doctor` to generate an example. It then runs Python discovery, CLI analysis checks, motion tests and six Chrome suites serially. They exercise standalone inspection, button states, project selection, chat-bound annotations, assemblies and temporary inspection tools. All use synthetic fixtures. The optional Studio test below runs separately. Continuous integration runs these same prerelease commands on Linux. Native macOS menu, draft persistence and divider behavior need a separate Smaller Talk test.

The [panel guide](../smaller-talk/README.md) includes checks for an installed manifest. For viewer-only edits, run `npm run build` and reload. Reopen the panel for Python edits. To refresh the CAD pins deliberately, use `uv pip compile --python 3.12 --universal --no-annotate --no-header backend/cad-requirements.in -o backend/cad-requirements.txt` and rerun the full check.

## CAD example

Use a separate environment for the build123d producer. The following commands assume a POSIX shell at the repository root.

```sh
python3.12 -m venv .venv-cad
.venv-cad/bin/python -m pip install build123d==0.13.0
mkdir -p output
PYTHONPATH=backend .venv-cad/bin/python examples/bearing_mount.py output/mount.json
```

Use the save command in the [quick start](../README.md) with the matching source and scene paths. Other producers can supply the same scene format.

## Optional analysis

```sh
python3.12 -m venv .venv-analysis
.venv-analysis/bin/python -m pip install -r backend/reference-requirements.txt
export MODEL_VIEW_ANALYSIS_PYTHON="$PWD/.venv-analysis/bin/python"
```

The CLI uses this interpreter for `references` and `analyze`. It falls back to the CLI interpreter when the variable is unset. Native wheels depend on the platform. The [agent guide](agent.md) describes inputs, assumptions and limits.

## Test commands

```sh
npm test
npm run test:viewer
PYTHONPATH=backend "$MODEL_VIEW_ANALYSIS_PYTHON" -m unittest discover -s tests
PYTHONPATH=backend "$MODEL_VIEW_ANALYSIS_PYTHON" tests/check_installed.py backend/model.py
CAD="$PWD/.venv-cad/bin/python" npm run test:panel
```

The first command runs the standard-library history and surface tests and the JavaScript motion check. Both browser tests use a locally installed Google Chrome through Playwright. The independent viewer test opens a disposable store and checks that annotation and mutation endpoints are blocked. The panel test uses a simulated host, disposable designs and the real CAD exporter. It needs the CAD environment and writes screenshots under `output/tests`. No live AI account or desktop host is required for the tests.

## Bambu Studio round trip

On a Mac with Bambu Studio and compatible saved presets, run `MODEL_VIEW_TEST_BAMBU=1 PYTHONPATH=backend python3 -m unittest tests.test_bambu`. This creates two boxes in a temporary directory, exports a project and asks Studio to reopen and save it with no profile overrides. The test compares object names, plate assignments and preset IDs. It never slices or sends a job.

## Assembly regression

Run `CAD="$PWD/.venv-cad/bin/python" MODEL_VIEW_ANALYSIS_PYTHON="$PWD/.venv-analysis/bin/python" npm run test:assembly`. The test generates three STL fixtures in `output/tests/assembly`, imports them in a disposable panel, matches the axle and roller to the bracket, tests both layouts, and deliberately moves the axle 1 mm to produce a visible overlap. It checks the annotation coordinates, live updates, history and playback. No user model or provider is needed.
