# Feature reviews

Each entry describes a focused coding-agent review and its evidence. Device limitations stay open until tested. For published builds, see [verification](../docs/verification.md).

| Feature | Review and corrections | Checks still needed |
| --- | --- | --- |
| 0.3.1 model download recovery | Reviewer reproduced loss of a complete partial file during interrupted verification. Rechecked all bytes after the fix in `f85e031`. The release suite also covers stale revisions and invalid partial files. | More devices and large downloads on interrupted networks. |
| 0.4 profiles and saved chats | Fixed expired chats reappearing on longer retention or backup, failed first-write cleanup, reserved labels, reassigned habit checks and stale responses or save dialogs crossing a lock. Verified 18 temporary-data tests and the desktop create, restore, lock and switch flow. | Independent device checks for file dialogs and window composition. |
| 0.4 quick access | Review found the previous draft title could linger in the sidebar and search. Editing, clearing, parking and reopening a draft now have search and real desktop regression coverage. | Integrated review and Windows global shortcut on a physical machine. |
| 0.4 themes | Verified classic appearance migration, contrast across 588 combinations, undo, preset export and import, and compact layouts. Unified the name comparison for the editor and the save path. | Native desktop compositors vary. Confirm transparency on your OS. |
| 0.4 projects | Rechecked model defaults, moving an inactive chat without losing drafts, a rejected save, stale project IDs and explicit one-turn references. Reserved General and fixed two asynchronous test assumptions. | Recheck cross-feature draft and voice behavior after integration. |
| 0.4 chat moves | Closed a race that let a delayed project save replace a newer dialog. Real Qt checks confirmed project membership after lock, unlock and restoring an encrypted backup. | Verify combined search and draft actions after integration. |
| 0.4 search integration | The floating window returned to its full size on automatic lock, and the picker replaced the old workspace. Reopened chats and projects were searchable. Searches skipped raw file contents. | Global shortcut registration requires Windows. |
| 0.4 voice | Reviewed the fixed loopback recognition service, consent, synthetic microphone input and cancellation. Voice requests exclude pending project references and stay outside saved chat history. | Real microphones, native permission prompts and speakers require device checks. |
| 0.4 linked actions | Desktop tests covered appending, replacing, failed navigation and offline workflow transfers. Project and chat regressions passed. | Combined review of approvals and cross-page handoffs is in progress. |
