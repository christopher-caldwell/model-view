# Smaller Talk panel

This optional adapter binds a chat UUID to a local Model View design. It communicates over newline-delimited JSON on standard input and output. The engine and viewer run without this directory.

## Registration

Build the viewer using `npm ci && npm run build` from the repository root. The desktop host must support manual panels, protocol version 1, the `include_chat_id` option and draft attachments. Development used a modified Smaller Talk preview. Compatibility with other desktop releases has not been verified.

Copy [the example manifest](model-view.example.json) to the host profile's panels directory as `model-view.json`, substituting absolute paths for the Python interpreter, this adapter and a private store. Keep the checkout accessible to the agent. Use a separate store for tests. Restart the host to reload its registrations. No desktop executable or user profile is included.

## Start a design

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
