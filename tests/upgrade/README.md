# Optional local upgrade rehearsal

Run this developer check from a trusted, complete local Aether checkout. It needs Git, the usual Python desktop environment including PySide6 and PyNaCl, and a non-root Linux account with user and network namespaces enabled. No downloads, API keys, accounts or installed models are needed.

Choose five local tags, branches or commit IDs. Replace the shell variables below with the revisions to test. For the 1.0 rehearsal use `v0.3.1`, `v0.4.0`, `v0.5.0`, `v0.6.0` and `v0.7.0` respectively and point `--candidate` to the new commit. Omit the optional final arguments to stop at the transfer revision.

```sh
python -I -B tests/upgrade/run.py \
  --legacy "$STANDARD_REF" --profiles "$PROFILES_REF" \
  --studio "$STUDIO_REF" --planner "$PLANNER_REF" \
  --transfer "$TRANSFER_REF" --prerelease v1.0.0-rc.1 --candidate HEAD
```

| Ref | Expected features |
| --- | --- |
| Legacy | 0.3.1 Standard settings and Full SQLite planner |
| Profiles | 0.4 encrypted profiles, saved chats and scoped projects |
| Studio | 0.5 saved image presets |
| Planner | 0.6 meal preferences, pantry and Today layout |
| Transfer | 0.7 encrypted single-project exchange |
| Prerelease (optional) | A published 1.0 candidate, upgraded to the next one |
| Candidate (optional) | 1.0 read-only backup checks and a separate rollback rehearsal |

To check 0.3.0 and 0.2.0 separately, repeat the run with `--legacy v0.3.0`, then with `--legacy 851e967`. Version 0.2.0 has no tag, so use its release commit. Both kept only Standard data. The run copies it into a new protected profile, both directly in the candidate and through each later release.

Use only trusted Aether revisions. The runner executes their code. It reads local Git objects, stages the Python modules using each ref’s edition rules and runs one worker at a time inside Aether’s Linux network sandbox. It stops if isolation fails or a revision is missing. Use `--repo PATH` when running outside the checkout.

A pass covers direct and staged upgrades, saved chats, Studio presets, linked meals, recovery and pantry records, and Base and Full edits to copies of the same profile. The latest revision opens selected project files from the transfer revision in the opposite edition. It restores and reopens each backup with a fresh profile ID, including the oldest backup alongside a newer copy with a changed password. Incomplete backups and wrong passwords must leave that newer copy intact.

For both editions, 1.x must verify all backups with the locked picker before restoring them. It checks the original password against each archive, rejects truncated copies and tries a later password against the oldest backup. The result may contain only the verification flag. The picker state must stay unchanged. The runner reports when a historical release lacks this action.

With `--candidate`, the candidate edits its own restored copy of the 0.7 profile. A separate 0.7 process restores the original 0.7 backup under another temporary home. The same check repeats for the prerelease if you include one. Both processes then reopen their respective profiles. The checks confirm that only the candidate copy holds the newer edits and that the saved archive is byte-for-byte unchanged. This tests recovery from an older backup. It does not run older code against a profile written by a newer app.

All data is synthetic. Temporary profiles, passwords and test backups are discarded after the run. Keep the printed commit IDs with the result.

For release sign-off, separately test native installer replacement and rollback, file dialogs, password-manager and keyring integration, shortcuts and real model runtimes on each supported platform. Restore a backup made before upgrading when checking an older version. Never use a personal profile for the rehearsal.
