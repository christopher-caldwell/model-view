# Handoff prompt for Smaller Talk annotation integration

Continue Model View development in the regular Smaller Talk app. Start from
Model View branch `experiments/inspection` (implementation through `3c2abd3`).
Keep the default viewer quiet. Preserve the existing Python engine, local storage,
agent instructions and separate Smaller Talk adapter. Use synthetic fixtures.
Do not work on personal designs, migrate old data or publish a release.

## Established baseline

Smaller Talk v0.9.4 points to `aac94bf`. It includes opt-in chat IDs, opening
a panel before sending the first project message, and bidirectional resizing.
An isolated native test with local playback preserved the chat ID through the
first send and panel reopen. The divider narrowed again from the composer
minimum. The sent message still displayed the machine reference.

The release lacks Preview's editable draft annotations, readable transcript
rendering, numbered pins and click-to-review synchronization. Investigate the
existing Smaller Talk branch `feat/model-view-annotations` (observed at
`c17cbf9`) before writing new code. Check current ownership, status and any
newer commits. Preserve concurrent work. The branch is separate from the
release. Do not assume its presence means the integration works.

## First slice — reproduce the actual registration

Use an isolated Smaller Talk data directory and a different project folder.
Generate the standard chat-bound registration with `smaller-talk/setup.py`.
Capture a real draft event from the registered panel for a synthetic face.
Trace `backend/model.py`, `smaller-talk/panel.py` and the host's
`crates/desktop/src/shell/model_notes.rs`.

The adapter writes snapshots under the configured store, normally
`ModelView/ChatHistory/Selections` in app data. It emits an absolute path
when the snapshot is outside the project. At the observed host commit the
parser matches a literal relative `History/Selections/` prefix and the editor
resolves it below the project. Test that mismatch before changing anything.
A simulated host using a project-relative fixture alone cannot catch it.

## Second slice — restore the annotation contract

Use the existing implementation where possible. Keep snapshot access bound
to the trusted registered store and the correct chat and model. Never follow
arbitrary paths from transcript text. Preserve the complete agent reference.
Editing must create a new snapshot with unchanged geometry and leave previous
snapshots intact. Cover unpublished edits and published versions, multiline
comments, missing and stale selections, and cross-chat isolation. Keep raw paths
and instructions out of human-facing draft and transcript views.

## Final acceptance

Use native control on an isolated candidate with a local playback provider.
Open a new project chat before sending, attach two different face comments,
edit one, cancel another edit and remove a note. Confirm pin ordering, review
on click, unchanged composer text, readable sent comments and the exact
selection received by playback. Reopen and switch between two chats in one
project. Verify resizing in both directions and no extra default controls.

Run focused host tests and the Model View panel suite. Report separately what
passed in the adapter, in the native candidate and in the installed release.
Record remaining release dependencies. Keep changes on reviewable branches.
