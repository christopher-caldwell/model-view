# Integrating a modeling agent

An integration can use the CLI on its own. A chat panel is optional.

## Design identity and storage

Run `python3 backend/model.py --store STORE init` once and keep the returned `model` UUID. Pass `init --id UUID` to reuse a stable host conversation or project UUID. The same ID in the same store returns the same design. Use an absolute store path when multiple processes work from different directories. The default is `~/.model-view`.

Use the following prefix for subsequent commands. Replace STORE and MODEL with your values.

```sh
python3 backend/model.py --store STORE --model MODEL history
```

| Command after the prefix | Result |
| --- | --- |
| `doctor` | Probe the viewer and optional CAD, reference and analysis runtimes without opening a store. Use `--strict` to fail if any are unavailable. |
| `import FILE [FILE ...]` | Import STL or 3MF locally into an empty design |
| `original N --output FILE` | Recover a source file or the batch ZIP for an imported edit |
| `preflight N` | Screen mesh integrity, bed contact and steep surfaces |
| `history` | Current edit in `head`, previous edits and published milestones |
| `layout N` | Compact pose inventory and bounds |
| `compose --base N --file poses.json [--preview]` | [Resolve rigid placements](assembly.md) without modifying part geometry |
| `source N` | Stored model source as text |
| `scene N` | Scene JSON for edit N, including applicable playback and inferred sections |
| `save --base N --source design.py --scene scene.json --title "Bracket" --note "Raise lip"` | Save source and scene together against the current head |
| `undo --base N` or `redo --base N` | Move the history cursor |
| `restore M --base N` | Create a new edit using the contents of edit M |
| `publish --base N --label "First fit"` | Assign a local milestone to the current edit |
| `export N --format stl --part housing --output-dir output` | Save just the housing from edit N and return a JSON receipt |
| `open --no-browser` | Serve the inspection viewer and print its loopback URL |

Start with head zero. Generate the source and matching mesh outside the viewer, validate the result, then save both. Read back the returned edit. A stale base fails. Read history again and reconcile the change before retrying. Never infer the current head from the largest edit number. Local publication does not upload anything.

Keep the SQLite database and its companion directories together. Treat the store as private. Use a consistent SQLite backup or stop all writers before copying it.

## Exporting parts

Use `export N --format 3mf` or `export N --format stl` with the same model prefix. Repeat `--part ID` for a subset. Omitting it includes every printable instance, including repeated copies. Set `"printable": false` on an instance for reference items such as cards inside a holder. The viewer still displays those items. Export works on whole instances, independent of visibility, feature selection and playback.

The CLI accepts `--output-dir DIR`. The default and viewer destination is `~/Downloads/Model View`. Use a local filesystem with hard links. Existing filenames get a numeric suffix. The receipt gives the absolute path, file name, edit, instance IDs and total triangle count. Export reads the exact saved mesh without executing the source, publishing a milestone or changing history.

The [3MF Core](https://3mf.io/spec/core-v1-3-0/) package stores one named object per instance. Each keeps its yaw and moves to Z zero. The layout uses 5 mm gaps and starts a new row after 200 mm. This is a starting layout with no printer-specific bounds. Binary STLs use individual local origins and millimeter coordinates. Choose millimeters on import if prompted, since STL lacks units. Multiple STLs arrive in a ZIP.

Export checks exact shared edges, winding, degenerate triangles and positive total signed volume. It rejects more than one million triangles per request. Fix open seams in the producer. These checks cannot rule out self-intersections, floating shells, poor fit or unsupported overhangs. Review the result in a slicer. Neither format includes printer settings, support decisions or toolpaths.

### Bambu Studio projects on macOS

Use `export N --format bambu` for a native project. The engine invokes the installed CLI at `/Applications/BambuStudio.app` in a temporary directory. It asks Studio to arrange the objects with automatic orientation disabled. It checks the resulting printer, nozzle, plate, process, filament, object names and plate assignments before exposing the file. Native exports carry a `-Bambu` suffix. A failure leaves the standard formats available.

The viewer reads the saved machine, per-machine plate, process and first filament preset from Bambu Studio's local configuration. These describe slicer settings. They cannot confirm physical hardware, nozzle installation or loaded spools. This preview supports one filament and bundled single-nozzle BBL presets with explicit compatibility lists. Custom presets require choosing a bundled alternative. Plate choices still need review against the physical printer and material.

With complete compatible settings, the first suggested format is Bambu Studio 3MF. Successful viewer exports remember the format and retain the most recent native profile in `~/.model-view/printing.json`, shared across local designs. Expand the summary and choose **Use Bambu Studio settings** to return to the detected presets. Saving the next native project remembers the change.

Run `python3 backend/model.py printer` to see the detected and preferred settings, or add `--list` to include compatible choices. For an explicit preference change, pass `printer --set profile.json` with a JSON object containing exactly the four string fields from `profile` (`machine`, `plate`, `process`, `filament`). CLI exports use these preferences without changing them. Model View does not slice, send jobs or change Bambu Studio preferences.

## Geometry contract

[The box example](../examples/box.py) is an executable reference. Each shape is a map of face IDs to a surface kind, flat XYZ coordinates in millimeters and flat zero-based triangle indices. Each instance places a named shape with a local Z rotation in degrees followed by a translation in millimeters. Instances can share geometry.

Every newly saved shape needs a nonempty feature map. Each feature has a readable label and a list of actual face IDs. A parent includes all faces in its children. Keep logical IDs stable when rebuilding. Raw face indices can change between exports. Optional motion describes a local pivot, axis and signed rpm for each rotating instance.

The engine validates structure and references. It cannot prove that submitted source reproduces a supplied mesh. Check that correspondence in the producer. Never execute a script merely to open a design.

## Connecting a viewer host

For a Python host, add the repository's backend directory to the import path. Create a `history.Store`, call `store.bind(project_uuid)` and pass the result to `model.serve(store, model_id, adapter)`. This is a blocking loopback server. The adapter provides three things.

- `ready(url, shutdown)` opens the view and arranges for shutdown from another thread when the host disconnects.
- `draft(snapshot, heading, comment)` receives the local snapshot path, a display heading and optional user comment. Attach it to an unsent draft. Give the agent the snapshot reference separately from the visible label.
- `marks` returns a tuple of change serial, ordered snapshot keys, optional review pair and generation. Use `(0, [], None, 0)` if the host has no draft synchronization. Increment the serial when marks change. The review pair contains the snapshot key and display number.

The snapshot records the model, edit, mesh digest, tool prefix, guide path and picks. A pick contains a placed instance reference, scope, anchor surface, local and assembly coordinates, and camera axes. A feature also includes its face set and ancestry. Resolve the snapshot against its pinned edit before comparing with the current design. Read the [agent instructions](agent.md) for edit semantics.

The default hostless server disables draft and mutation endpoints. The embedded server is designed for a trusted local host. Never expose it to a network or forward its session token. Use a local CLI or a trusted bridge for remote agents. Validate any command paths against your installation before executing them.
