# Smaller Talk panel

This optional adapter opens a design by project folder or by chat UUID. It communicates over newline-delimited JSON on standard input and output. The engine and viewer run without this directory.

## Smaller Talk 0.9.3

Build the viewer with `npm ci && npm run build`. Copy [the release manifest](release.example.json) to `panels/model-view.json` in the Smaller Talk data folder. Substitute absolute paths to Python, this checkout’s panel.py and a private store. Use a Python environment with the analysis dependencies for optional measurements. Restart Smaller Talk once after changing the manifest.

In an **existing saved chat in a project with a folder**, choose **Pane layout → Open Model View**. A new chat must have its first message saved before 0.9.3 enables an ordinary panel. Enter a design name and select **Create**, or select an existing name. Choose **Import STL or 3MF** to load local files directly or **Add model to draft** to give the agent context.

The release sends the project path only. The picker keeps a separate local store per resolved folder path. Chats sharing that folder see the same list. Moving a folder changes its lookup key. Reload keeps the same design. Close and reopen the pane to choose again. The adapter leaves the chat extension slot free. Draft notes can be removed and recreated. Editing a saved attachment, synchronized pins and automatic per-chat selection require host support. Preview designs remain in their own store.

For development, rebuild the viewer with `npm run build` and reload the pane. Close and reopen the pane after Python changes. Restart Smaller Talk only when changing registration. No Preview installation is needed for this workflow.

From the checkout root, run `npm run test:release` with Chrome installed. To check a trusted local registration on macOS, run the following.

```sh
npm run build
npm run test:release -- "$HOME/Library/Application Support/SmallerTalk/panels/model-view.json"
```

The test checks that the manifest points to this checkout and launches its configured Python with a temporary store. It simulates the release host in Chrome, checks the served bundle against the build, saves a test edit, attaches a comment, reopens the design and checks folder isolation. It cannot verify the native menu, composer or divider. For those, use a disposable project in the actual target build. Verify the panel opens, the draft receives a note and the divider moves both ways after reaching the composer minimum width. On hosts supporting new project drafts, also check opening before the first message and keeping the same design after sending.

## Preview registration

For a host supporting `include_chat_id`, use [the chat-bound manifest](model-view.example.json) instead. Give it a separate store. Restart after changing the manifest.

## Start a design in Preview

Expand the sidebar and click **+** beside the project name (**New chat in this project**). The global **New chat** button creates a draft outside a project, where Smaller Talk disables the panel. Choose **Pane layout → Open Model View**. No first message is required in the preview.

- For a new design, choose **Add model to draft** and describe the design in the composer.
- Choose **Import STL or 3MF** in the empty panel and select all files for this design together. This uses the local importer without a provider call.

Hover to preview a part, click to annotate and use the dropdown to narrow the target. Shift-click groups points. Enter adds the note to the draft. Sending is a separate action.

## Protocol

The host starts the registered command and sends an initial message such as the following.

```json
{"type":"open","protocol":1,"project":"/path/to/project","chat":"00000000-0000-4000-8000-000000000001"}
```

The adapter returns a `ready` event with a loopback URL. Load that URL in the pane. A `draft` event contains a human-readable title and agent text pointing at an immutable local snapshot. Display the comment and target in the composer. Keep the machine reference available to the agent. The adapter never submits a chat message.

For numbered pins, send a `marks` event with ordered `keys` (snapshot filenames without the JSON suffix), `review` (null or a key and number pair) and integer `generation`. Close stdin to stop the server. See [smoke.cjs](smoke.cjs) for an executable host example and [development](../docs/development.md) for the test command.
