# Profiles and saved conversations

Aether starts in **Standard** on a new installation. It keeps chats in memory and uses local files for preferences. Full also keeps a local planner database. Create a protected profile for password-based encryption of the information inside that profile.

## Create a protected workspace

1. Before leaving Standard, [export individual projects](project-transfer.md) with the notes, snapshots and project memories you want to keep. Save drafts, chat text and General memories separately. Open **Profiles** in either sidebar, choose **Create, restore or switch** and confirm closing this session.
2. Choose **Create**. Choose a name you are comfortable showing on the lock screen. Use a unique password between 12 and 256 characters and repeat it. Store a copy in a safe password manager. Aether has no recovery service.
3. Leave **Copy from Standard** unchecked for an empty profile. Checking it copies current preferences, instructions, Committee groups and the paper journal. Full also copies planner records. Standard keeps the originals unencrypted. Copying excludes API keys, chats, projects, approved memories, Studio presets and account connections. You can open an exported project after creating the profile.
4. Choose **Create & open**. The next time you start Aether, select your profile and enter its password. Standard is independently accessible to anyone with access to your desktop.

**Upgrading from Full** — To bring existing Standard planner records into a protected profile, create the profile in **Full** and check **Copy from Standard**. Base leaves those records in Standard. If you already created an empty profile in Base, you can still make a separate copy from Standard in Full. The profiles stay separate. Opening an existing protected Full profile in Base preserves its saved planner records.

## Lock and switch

- In a **protected profile**, press **Ctrl + L** or **Command + L** to lock immediately. The app closes the session, stops its managed work, clears unsaved drafts and returns to the picker. The host can request cancellation of work already dispatched. Other applications and external providers can still finish processing a request.
- In a protected profile, select **Profiles → Lock or switch** to review the warning first. You can choose automatic lock after 1, 5, 15, 30 or 60 minutes without interaction. Default is 15 minutes. The app checks every 15 seconds. Background jobs do not keep the profile unlocked. In Full, a running focus timer keeps counting. Only its length and end time stay in memory, and the lock screen does not show them.<!-- full:start --> [Reminders](planner.md#reminders) can still tell you that one is due, without naming the event. Only their due times stay in memory until you open a workspace.<!-- full:end -->
- In **Standard**, open **Profiles → Create, restore or switch** to change workspaces. The profile lock shortcut is unavailable. Use your operating system’s screen lock before stepping away.
- A switch uses the same installed model library. External permissions start off. An existing offline or isolated lock carries over.
- **Clear session** removes in-memory information. Standard loses its projects, saved note text, snapshots, approved memories, Studio presets and chats. A protected profile keeps its stored projects, approved memories and retained chats. Use the removal controls for each type of saved information.
- While clearing, Aether hides the conversation list and pauses search. If you choose another page, only the last page you select opens after the reset. If clearing fails, review the current settings in **Privacy & keys** and choose **Clear session** again. Some records or permissions may already have been removed.

## Keep or delete chats

1. In a protected profile open **Profiles**. Check **Save new Assistant conversations**, choose a retention period and select **Apply settings**. The default is off. Turning it on starts with the next typed turn.
2. Submit a message in Assistant. Completed answers save the visible question, reply text and model attribution. For cloud replies, Aether also records whether you approved the question exactly as written, for [Cloud context](privacy.md#earlier-messages-in-assistant). It does not save the edited copy. Open a saved chat from the sidebar after unlocking. Live drafts, failed answers and the attachment or reference bodies are omitted. A model may quote part of a reference in its answer.
3. Use the delete control next to one conversation, or **Profiles → Erase saved chats** to remove them all from disk. Clear the session or lock to remove open conversations from view.
4. Turning off saving keeps old records hidden after the next unlock. A shorter retention period immediately prunes older turns. Expiration is checked when opening, reading, saving, changing retention and backing up. It is based on each saved turn. It does not modify a backup you previously saved.

A profile can hold up to 256 saved chats with 512 turns per conversation and 16 MiB of history in total. Older turns will remain until their configured expiration. When the history is full, delete a chat or shorten retention before saving more.

If this version cannot read a saved chat, for example because it came from a provider the app no longer includes, the profile still opens. **Profiles** shows how many chats are affected. Their data stays in the profile and its backups, and a version that can read them shows them again. They count toward the limits above. Retention still removes their expired turns when the dates are readable, and **Erase saved chats** removes them too.

## Back up and restore

For just one project, choose **Profiles → Go to Projects**. [Project transfers](project-transfer.md) use a separate password and `.aetherproject` file. You can review the selected items before adding them to a workspace. Use **Restore** below for complete profile backups.

- Use **Profiles → Save backup**. Select a new local filename ending in `.aether`. Aether refuses to replace an existing file. Keep a copy somewhere safe and separate. Both editions back up the whole protected profile. That includes Studio presets and any prompts saved in them. A backup made in Base also contains any planner records previously saved in this profile using Full.
- To check a backup first, choose **Restore** on the locked picker. Leave **New profile name** blank, enter the original **Backup password**, select **Check backup** and choose your local `.aether` file. Aether authenticates the archive, checks the document structure and validates the lock and chat retention settings. It stays locked and creates no profile. The check does not test each individual record or whether the destination has enough free space.
- To restore, enter a new profile name and the original password, select **Choose backup & restore** and choose the file. Aether checks the file again. The existing profile and backup stay unchanged. A new ID and salt keep the restored copy separate.
- Changing a password protects future writes and backups. Existing backups still use the password from when you created them.
- Reconnect accounts and reselect local folders as needed. Model files, runtime outputs and files stored in an external vault stay separate. One window can edit a given profile at a time.

## Scope of protection

The native host saves a private, authenticated archive under `~/.aether/profiles`. Each profile uses a random salt, libsodium Argon2id with a 64 MiB memory cost and three passes, and XChaCha20-Poly1305 through PyNaCl. The header includes an ID and visible label. Each change replaces the complete file, up to 64 MiB. A large wallpaper or a project with many references increases write time.

This protects saved contents on disk. While open, Aether must hold information in memory. Use an OS account lock and disk encryption to protect temporary OS storage, clipboard contents and other applications. Keep exported files and old backups private. Do not use an untrusted remote folder for the profile directory.
