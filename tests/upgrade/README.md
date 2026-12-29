# Optional local upgrade rehearsal

Run this developer check from a trusted, complete local Aether checkout. It needs Git, the usual Python desktop environment including PySide6 and PyNaCl, and a non-root Linux account with user and network namespaces enabled. No downloads, API keys, accounts or installed models are needed.

Choose five local tags, branches or commit IDs. Replace the shell variables below with the revisions to test. The final `--candidate` is optional and can point at a newer build.

```sh
python -I -B tests/upgrade/run.py \
  --legacy "$STANDARD_REF" --profiles "$PROFILES_REF" \
  --studio "$STUDIO_REF" --planner "$PLANNER_REF" \
  --transfer "$TRANSFER_REF" --candidate HEAD
```

| Ref | Expected features |
| --- | --- |
| Legacy | 0.3.1 Standard settings and Full SQLite planner |
| Profiles | 0.4 encrypted profiles, saved chats and scoped projects |
| Studio | 0.5 saved image presets |
| Planner | 0.6 meal preferences, pantry and Today layout |
| Transfer | 0.7 encrypted single-project exchange |

Use only trusted Aether revisions. The runner executes their code. It reads local Git objects, stages the Python modules using each ref’s edition rules and runs one worker at a time inside Aether’s Linux network sandbox. It stops if isolation fails or a revision is missing. Use `--repo PATH` when running outside the checkout.

A pass covers direct and staged upgrades, saved chats, Studio presets, linked meals, recovery and pantry records, and Base and Full edits to copies of the same profile. The latest revision opens selected project files from the transfer revision in the opposite edition. It restores and reopens each backup with a fresh profile ID, including the oldest backup alongside a newer copy with a changed password. Incomplete backups and wrong passwords must leave that newer copy intact.

All data is synthetic. Temporary profiles, passwords and test backups are discarded after the run. Keep the printed commit IDs with the result.

For release sign-off, separately test native installer replacement and rollback, file dialogs, password-manager and keyring integration, shortcuts and real model runtimes on each supported platform. Restore a backup made before upgrading when checking an older version. Never use a personal profile for the rehearsal.
