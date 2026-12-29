# Smaller Talk panel

This optional adapter opens a design by project folder or by chat UUID. It communicates over newline-delimited JSON on standard input and output. The engine and viewer run without this directory.

## Install and update

Use a trusted local checkout. On macOS, install Python 3.12+, Node.js 22 with npm and uv. From the repository root run the following command for both installation and updates after pulling source changes.

```sh
python3 smaller-talk/setup.py
```

Setup installs locked JavaScript dependencies, builds the viewer and syncs two dedicated Python 3.12 environments in this checkout. Keep `.venv-mv-analysis` and `.venv-mv-cad` for this installer alone. Sync removes unrelated packages inside them. Setup verifies the tools before writing `~/Library/Application Support/SmallerTalk/panels/model-view.json` and checks the result. Keep the checkout in place.

- Restart Smaller Talk once after registration changes. Reopen the panel after runtime updates.
- Use `--data-dir PATH` for an isolated profile or `--prepare-only` to skip registration.
- A different registration requires an explicit `--replace` after review. This only replaces the Model View manifest.
- Chat binding is the default for Smaller Talk 0.9.4 and later. Switching from the folder picker starts a separate store without migrating existing designs.

## Smaller Talk 0.9.5 and later

Choose **New chat in this project** beside a project with a folder, then **Pane layout → Open Model View**. The global New chat button lacks project context. Choose **Add model to draft** or **Import STL or 3MF** before sending anything. The first send preserves the chat ID. Discarding the unsent draft retires its ID.

Click geometry to write a note. The composer lets you edit or remove each note separately. Numbered pins follow the draft order. Click a sent note to review the original selection. The agent receives the full snapshot reference while the transcript displays the comment. Copy and paste follow the focused field.

Smaller Talk 0.9.4 supports chat binding and resizing but lacks the annotation editor and synchronized pins.

For development, rebuild with `npm run build` and reload the pane. Close and reopen after Python changes. Restart Smaller Talk after changing registration. No Preview installation is needed.

## Optional folder picker

Use `--project-picker` for folder-only hosts. The following registration test applies only to this mode.

In an **existing saved chat in a project with a folder**, choose **Pane layout → Open Model View**. A new chat must have its first message saved before 0.9.3 enables an ordinary panel. Enter a design name and select **Create**, or select an existing name. Choose **Import STL or 3MF** to load local files directly or **Add model to draft** to give the agent context.

The release sends the project path only. The picker keeps a separate local store per resolved folder path. Chats sharing that folder see the same list. Moving a folder changes its lookup key. Reload keeps the same design. Close and reopen the pane to choose again. The adapter leaves the chat extension slot free. Draft notes can be removed and recreated. Editing a saved attachment, synchronized pins and automatic per-chat selection require host support. Preview designs remain in their own store.

From the checkout root, run `npm run test:release` with Chrome installed. To check a trusted local registration on macOS, run the following.

```sh
npm run build
npm run test:release -- "$HOME/Library/Application Support/SmallerTalk/panels/model-view.json"
```

The test checks that the manifest points to this checkout and launches its configured Python with a temporary store. It simulates the release host in Chrome, checks the served bundle against the build, saves a test edit, attaches a comment, reopens the design and checks folder isolation. It cannot verify the native menu, composer or divider. For those, use a disposable project in the actual target build. Verify the panel opens, the draft receives a note and the divider moves both ways after reaching the composer minimum width. On hosts supporting new project drafts, also check opening before the first message and keeping the same design after sending.

## Annotate

Hover to preview a part, click to annotate and use the dropdown to narrow the target. Shift-click groups points. Enter adds the note to the draft. Sending is a separate action.

## Protocol

The host starts the registered command and sends an initial message such as the following.

```json
{"type":"open","protocol":1,"project":"/path/to/project","chat":"00000000-0000-4000-8000-000000000001"}
```

The adapter returns a `ready` event with a loopback URL. Load that URL in the pane. A `draft` event contains a human-readable title and agent text pointing at an immutable local snapshot. Display the comment and target in the composer. Keep the machine reference available to the agent. The adapter never submits a chat message.

For numbered pins, send a `marks` event with ordered `keys` (snapshot filenames without the JSON suffix), `review` (null or a key and number pair) and integer `generation`. Close stdin to stop the server. See [smoke.cjs](smoke.cjs) for an executable host example and [development](../docs/development.md) for the test command.
