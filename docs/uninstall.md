# Uninstall Aether

The uninstaller lists what Aether stored on your computer and how much space it uses. **Your saved data stays unless you select it.** Deleting it needs a second confirmation and cannot be undone.

## Open the uninstaller

| Installation | How to open it | How the app is removed |
| --- | --- | --- |
| Windows Setup | **Installed apps → Aether Base** or **Aether Full → Uninstall** | Windows removes the program and its shortcuts |
| Mac app | **Privacy & keys → Uninstall** in Aether | The app moves to the Trash |
| Linux portable folder | **Privacy & keys → Uninstall** in Aether | The folder moves to the trash. If it also holds other files, it stays and you delete the app yourself |
| Linux Debian package | **Privacy & keys → Uninstall**, or the app icon’s menu | You run the `apt` command it shows, with your administrator password |

You can also start the program with `--uninstall`. Close Aether first, including the other edition if you want to delete saved data. **Save a backup in Profiles before you delete a protected profile.**

## What you can delete

| Choice | Contents | At first |
| --- | --- | --- |
| Leftover update files | Installers this edition downloaded | Selected |
| Settings | Appearance, custom instructions, model groups and update choices | Kept |
| Standard workspace records | Paper trades and the unencrypted planner database | Kept |
| Protected profiles | Encrypted profiles and the chats saved in them | Kept |
| Saved API keys | Cloud keys in Windows Credential Manager, macOS Keychain or Linux Secret Service, and your **Keep keys on this device** choice | Kept |
| Downloaded models | Models, checkpoints and paused downloads | Kept |
| Models you added yourself | Imported checkpoints, LoRAs and VAEs, and anything you placed in the model library | Kept |

Only choices with something to delete appear. **See every file** shows the full list. Aether Base and Aether Full share this data, so anything you delete is gone from both. The uninstaller says so when it finds the other edition.

## What it never deletes

- Obsidian vaults, exported images and reports, backups and transfers you saved, and a model folder you chose with `--models`.
- Files in `~/.aether` that Aether does not recognize. They are listed under **Always kept**.
- Anything behind a link. If the data folder, or a folder inside it, points to another place, the uninstaller leaves it alone.
- A file that changed after you reviewed the list. The uninstaller tells you and keeps it.

Deleting a saved key from this computer does not revoke it. Revoke it with the provider if you no longer need it. On Mac and Linux, a key saved for a profile you already deleted cannot be found this way. Remove it in Keychain Access or your keyring app, where its name starts with “Aether”. Deleted files are removed normally and are not overwritten, so use full-disk encryption if others can access the drive.

Your **Keep keys on this device** choice stays for as long as a saved key does. Without it, Aether would start saving new keys again. If no key is saved, it goes with Settings.

## If something goes wrong

If a file is open in another program, the uninstaller names it, and you can try again, uninstall anyway or keep the app. If the uninstaller window cannot open on Windows, the standard Windows uninstaller appears after about 30 seconds. It removes only the app and keeps all your data. Silent removal, updates and reinstalls also keep all your data.
