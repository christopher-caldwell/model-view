# Model View and Smaller Talk handoff

Use `feature/model-view` in both repositories. This checkout includes the inspection
experiments, the chat-bound installer and registered panel coverage through
`aa39662`. The [Smaller Talk branch](https://github.com/christopher-caldwell/smaller_talk/tree/feature/model-view)
includes the host fixes through `88e795c` and the
[Mac setup and review steps](https://github.com/christopher-caldwell/smaller_talk/blob/feature/model-view/docs/model-view-handoff.md).
No additional feature branches need to be merged into either checkout.

On a new Mac, follow the [panel setup guide](../smaller-talk/README.md) from this
checkout and test the paired host build with a disposable profile. Use chat
binding and a store outside the project. The installed 0.9.4 release supports
draft panels and resizing but lacks the annotation changes below.

## Regression checks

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

Smaller Talk candidate `88e795c` builds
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
