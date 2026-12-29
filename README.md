# Model View

Model View is a local 3D workspace for coding agents. An agent generates a model, the viewer displays it, and a connected chat can send a precise reference back to the agent. The agent can edit the design without guessing which face “this one” means.

The engine runs on Python and SQLite. The viewer uses Three.js. Any tool that can run local commands and read JSON can work with the same design. No account, hosted database or AI provider is required to run the example.

## Use with Smaller Talk on macOS

From a fresh checkout with Python 3.12+, Node.js 22, npm and uv installed, run `python3 smaller-talk/setup.py`. Restart Smaller Talk after registration. In Smaller Talk 0.9.5 or later, use **New chat in this project** beside a project with a folder, then **Pane layout → Open Model View**. Each chat gets its own design before the first message. Choose **Add model to draft** to start with an agent, or **Import STL or 3MF** to load files locally.

Click a part to add a note. Use the dropdown to narrow it to a feature or surface. Edit notes in the composer before sending. Click a numbered note in chat to review its original geometry without moving the camera.

The [panel guide](smaller-talk/README.md) covers updates, chat IDs and testing. The [development guide](docs/development.md) describes the full prerelease check. The independent viewer below needs neither the panel nor its modeling runtimes.

## Import an existing model

After building the viewer, run `python3 backend/model.py open` or open an empty Smaller Talk panel. Choose **Import STL or 3MF** or drop one or more files together. The equivalent agent command is `python3 backend/model.py import path/to/model.3mf path/to/second.stl`. Supply `--model ID` before `import` to target an existing blank design. The command returns a small JSON receipt and requires no CAD or AI runtime.

STL uses millimeters. A 3MF build item becomes a selectable instance. The viewer preserves its placement and reads Bambu plate assignments when available. Meshes lack the original CAD feature history. Import accepts up to 32 files totaling 32 MiB, 400,000 placed triangles and a 32 MiB decoded scene. Unsupported modifiers and negative volumes are rejected. The viewer ignores embedded scripts, slicer settings and colors. **Original file** returns the exact input bytes, including any embedded settings. For multiple files, **Original files (ZIP)** wraps each unchanged input in a numbered entry. Other formats create a fresh layout.

A batch creates one unpublished edit. A failed file rejects the whole batch. The viewer places each file beside the others for inspection and retains relative positions within it. Identical inputs remain separate. The source manifest records each translation, original instance ID and plate mapping. The gaps between files have no mechanical meaning.

For a new export, **Check geometry & overhangs** optionally screens the selected parts for mesh errors, flat bed contact and steep downward surfaces. It does not slice, change supports or save an edit.

## Inspect a model

For a closer look, open **View tools** for sections, exploded views and other [inspection tools](docs/inspection.md). Open the version badge to compare edits or undo changes. Publishing a milestone is optional. Solver results appear only when a review has been generated for that edit.

## Review an assembly

Ask the agent to position identified parts, or use the [assembly commands](docs/assembly.md). The viewer then offers **Assembly** and **Source layout**. The source geometry and exported orientations stay unchanged. In Smaller Talk, Shift-click two parts in Assembly and choose **Check fit** to inspect the static mesh gap or overlap. The optional analysis runtime is required for this check.

## Try it

Run these commands from the repository root in a POSIX shell. The example needs Python 3.12 or 3.13, Node.js 22 or newer, npm and a WebGL browser. It uses a plain Python box so you can try the whole data path without installing CAD libraries.

```sh
npm ci
npm run build
mkdir -p output
python3 examples/box.py output/box.json
MODEL=$(python3 backend/model.py --store output/demo init | python3 -c 'import json,sys; print(json.load(sys.stdin)["model"])')
python3 backend/model.py --store output/demo --model "$MODEL" save \
  --base 0 --source examples/box.py --scene output/box.json \
  --title "First block" --note "40 × 24 × 10 mm"
python3 backend/model.py --store output/demo --model "$MODEL" open
```

Drag to orbit, scroll to zoom, Shift-drag to pan and hover to identify a part. Stop the local server with Ctrl+C. Save the model ID to reopen it later. Running `init` without an ID starts another design.

## Export parts

Choose **Export parts** in the toolbar and check the parts you want from the displayed edit. The viewer saves to `~/Downloads/Model View`. On macOS, choose **Show in Finder** to select the saved file. A 3MF contains separate named objects. STL gives you one file per part, zipped together when you choose several. Both formats use millimeter coordinates.

On macOS with Bambu Studio installed, **Bambu Studio 3MF** creates an editable project. Expand the printer summary to change the nozzle, plate, process or filament. The viewer remembers your last successful export format and native settings. Standard 3MF and STL remain available.

You can also export the quick start example without opening the viewer.

```sh
python3 backend/model.py --store output/demo --model "$MODEL" export 1 --format 3mf --output-dir output
```

Check orientation, bed fit and supports in your slicer. See [export behavior and limits](docs/integration.md#exporting-parts).

## Connect an agent

The [integration guide](docs/integration.md) explains model IDs, edit history, geometry and annotation snapshots. The [agent guide](docs/agent.md) covers modeling, photo comparisons and optional engineering checks. The [Smaller Talk adapter](smaller-talk/README.md) is one example of connecting the viewer to a chat.

| Directory | Responsibility |
| --- | --- |
| [backend](backend/) | Local CLI, loopback server, validation, SQLite history and optional analysis |
| [viewer](viewer/) | Rendering, part identification and host-enabled annotation tools |
| [smaller-talk](smaller-talk/) | Optional panel adapter, registration example and integration test |
| [examples](examples/) | Minimal mesh producer and parametric build123d model |
| [tests](tests/) | Engine, motion and independent viewer checks |

## Scope and privacy

This is an early developer preview. The standalone viewer supports inspection and history browsing. A connected host enables annotation tools. The viewer never executes a model script on open. Review unfamiliar source before running it. Treat generated scripts as executable code and design files as private data. A connected agent may send context to its provider.

The optional analyses use approximations. Playback illustrates motion. A successful analysis does not certify a printable design or a safe load. Review and slice the project in your slicer before printing.

See [development and testing](docs/development.md) for setup, optional dependencies and verification.

## License

[MIT](LICENSE)
