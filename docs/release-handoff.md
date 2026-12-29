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

## Candidate verification on 2026-12-29

Smaller Talk candidate `88e795c` on `fix/registered-model-annotations` builds
on the annotation branch at `c17cbf9`. The original parser rejected a real
unpublished rim-face draft from the default setup registration. Its absolute
ChatHistory path was outside the synthetic project. The regression suite now
keeps the project and store separate.

The isolated macOS debug candidate used a fresh app profile, the standard
chat registration and a local Codex protocol playback fixture. A test-only
window driver sent native mouse and keyboard events. WKWebView scripting
selected the face scope, filled the comment and clicked Attach after each
native canvas hit. No provider account or personal design was used.

- Opened the panel before first send. Attached the rim top and outer rim
  wall, edited the first, canceled the second edit, removed the second note,
  published edit 1 as v1, reattached the wall and edited it. The pins changed
  from 1 and 2 to 1 and back to 1 and 2. The composer stayed unchanged.
- Playback input equaled the stored user message. Both snapshot IDs matched
  their SHA-256 prefixes. The draft face-5 and published rim packets each
  matched the original JSON except for the comment, including coordinates,
  mesh, tool and guide. The transcript showed numbered comments without paths.
- Draft and transcript clicks highlighted the intended faces. Panel width
  changed from 470 to 504 to 361 CSS pixels. A second chat in the same project
  opened blank with a different model. Returning to the first chat and
  clicking its sent note reopened the model. Review also worked after a
  candidate relaunch. The default toolbar was unchanged.
- The host passed 11 shell panel tests, two additional Model View tests and
  ten local-panel integration tests. Model View passed the history and setup
  tests, blank-panel controls, project picker and the panel smoke suite.

The installed 0.9.4 app was left running and was not retested. Shipping still
requires review and release of the host annotation branch with the registered
store fix. Keep the chat-bound registration. Older random-ID preview edits
can be reviewed but must be reattached for further editing. No migration,
merge, packaging or release was performed.
