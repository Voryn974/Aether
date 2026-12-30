# Aether changelog

This file tracks user-visible changes and known issues. Both editions include each change unless a section names an edition. In the app, open **Getting started → What’s new** to read the notes for your installation.

## 1.0.0 · Release candidate 2

### Before installing

- These changes are under review on the 1.0 release branch. The published prerelease is **v1.0.0-rc.1**. Choose **0.7.0** for the stable version. Back up each workspace before testing an upgrade.

### Added

- A new uninstaller shows what Aether stored on your computer, how much space it uses and what you can remove. Your saved data stays unless you select it and confirm a second time. Open it from **Installed apps** in Windows or **Privacy & keys → Uninstall** on any system. See [uninstall](docs/uninstall.md).
- Windows Setup has a cleaner look that matches the app. The folder, desktop shortcut and Install button are on one page. If the Microsoft runtime for local models is missing, the last page says so.
- Your AI provider keys now stay on this device until you delete them. Adding a key in **Privacy & keys** saves it in Windows Credential Manager, macOS Keychain or Linux Secret Service, and Aether reconnects it when you turn on Cloud APIs. Keys saved in earlier versions reconnect too. Aether still starts with Cloud APIs off and asks before every request. Turn off **Keep keys on this device** for keys that last one session. Inbox credentials still stay in memory only. See [Privacy & keys](docs/privacy.md#keep-keys-on-this-device).
- **Getting started → Updates** finds, downloads and verifies a newer version of your edition. Windows Setup and the Linux portable folder then open the new version for you. On a Mac you drag the app to Applications, and the Debian package needs one terminal command. Aether contacts GitHub only when you ask, or once a day if you turn that on. See [updates](docs/updates.md).
- In Model library, choose **Context and answer length** for a downloaded chat model. Pick a context of up to 32,768 tokens where the model supports it, and answers of up to 4,096. The defaults stay at 2,048 and 512. Memory estimates, prompt limits, chat history, Committee and the chat speed check follow your choice.
- Getting started and the command-line version now identify the exact candidate. Windows Setup shows the prerelease version in Installed apps.
- In Assistant, **Cloud context** lets a cloud model follow up on its own earlier replies in the open chat. It is off by default. When you turn it on, the review shows every earlier message in full before you approve each send. It also works in chats reopened from saved history, except for questions you edited during a cloud review. See [Privacy & keys](docs/privacy.md#earlier-messages-in-assistant).
- Both candidate and stable release checklists include the downloadable changelog in the SHA-256 list and the GitHub build attestation.
- In Assistant, a notice marks a reply that a model cut off at its length limit. It covers OpenAI, Claude, Gemini, llama.cpp, Ollama and LM Studio, and stays with chats saved in a protected profile. If a model reaches the limit before writing any answer, the error says so.
- Committee, Agents, Inbox, Obsidian, Market desk and Voice show the same notice. Copied or saved Market desk replies and reports say which replies were cut off. Project transfers carry the notice in a form earlier versions can still open.
- Choose **Customize menu** beside the Aether name to pick which pages the menu shows and drag them into the order you want. Arrow buttons do the same from the keyboard. The choice is saved for each profile, and hidden pages still open from Search.
<!-- full:start -->
- In Full, briefings and Journal answers show the notice. If a meal plan or another drafted list is cut off, Aether explains why it could not be used and returns you to the request.
- In Full, customize the narrow daily menu and the Assistant sidebar separately. You can add Projects, Agents, Inbox, Obsidian, Market desk and Usage to the daily menu. Its standard buttons now all fit on shorter windows.
<!-- full:end -->

### Fixed

- On Windows, a model download could finish and then be rejected as changed, even though every byte was right. Reading Obsidian notes and importing models used the same faulty comparison. They now compare details Windows reports consistently and still check the contents.
- In Create studio, a VAE from a different model family is now blocked before rendering, on this device and in ComfyUI. SD and SDXL decoders share the same layout, so a wrong one used to load and could ruin the image without an error. Your prompt and settings stay in place. A VAE whose family is not stated is labeled Unknown and stays usable.
- If Aether is forced to close while it installs a finished download, the file returns to **Paused downloads** the next time you open the library. Choose **Verify and install** to check it without downloading it again. Before, the model was missing from the library and could not be downloaded again.
- The managed chat server no longer keeps copies of earlier prompts in RAM. They could use up to 8 GiB beyond the memory estimate.
- If free memory drops after you approve a Committee round, Aether now asks whether to run the downloaded models one at a time. The round previously ended with an error on each of those models.
- In Inbox, a suggestion that arrives while you type no longer moves the cursor out of your draft. A refresh also keeps a message whose reply is still being written, so the suggestion is not lost.
- A saved chat that this version cannot read, such as one from an unknown provider, no longer stops its protected profile from opening. The chat’s data stays in the profile, and **Profiles** shows how many chats are affected.
- An interrupted restore or a failed write could leave a profile in the picker that would not open, and its name could not be reused. A failed backup could leave an incomplete file behind. A profile now appears only once it is complete, and a failed backup removes its partial file.
- If the disk is full, unlocking a profile now says to check free space. It used to say the profile was open in another window.
- **Clear paper journal** removes only the entries you reviewed. If another Aether window adds, closes or deletes a paper trade while the dialog is open, nothing is cleared, the list refreshes and Aether asks again. Two windows saving at the same moment also no longer overwrite each other’s entries.
<!-- full:start -->
- In Full, a quick entry such as “Gym every Monday at 6pm” now opens a repeating event with the right title. It used to propose a single event named “Gym every”. Phrases the calendar cannot save, such as “every weekday”, now ask for a change.
- In Full, a focus timer now survives a profile lock. The automatic lock used to erase it after 15 minutes without input, before any preset timer could finish. A timer that ends behind the lock is recorded when you unlock.
- In Full, filling in a manual food entry no longer moves the cursor back to an empty food name.
- In Workouts, the confirmation for a saved progression appears right away. It could previously arrive late and replace a warning in the next plan you opened.
- In Full, correcting the date or servings of a logged meal keeps the calories and nutrients you logged, even if you later changed its meal plan. Previously, saving the correction replaced them with the plan’s new values. Choose **Use the meal plan’s current values** when you want the update.
- In Full, transferring a workout again after renaming it or changing its activity type now shows a possible match to review. It was previously offered as a new workout, for both encrypted phone transfers and CSV files.
<!-- full:end -->
- In Assistant, choosing a replacement attachment immediately retires the previous file. Sending waits for the new file to finish loading. A failed or canceled read leaves the message editable.
- In Market desk, text you redacted in a review stays redacted when you change the research team, close and reopen the review, retry or stop. The original question or excerpts could previously return and be sent to the new provider after a fresh approval. The chart discussion now lets you redact the question and notes once for all roles, and a redaction made in one role’s exact preview carries over to the next.

### Known issues

- Windows Setup is unsigned. macOS uses ad-hoc signing and lacks Apple notarization. See the verification guide for remaining device checks.
- Closing Aether while it writes a backup can leave an incomplete `.aether` file. **Check backup** rejects it. Save the backup again under a new name.

## 1.0.0 · Release candidate 1

### Before installing

- **v1.0.0-rc.1 · 2026-12-30** is the first 1.0 prerelease. Choose **0.7.0** for the stable version.
- Save a backup of each protected profile. Close Aether and copy your Standard workspace to a private location before upgrading.
- Choose Base or Full for your computer from the prerelease assets. Compare the installer’s SHA-256 checksum with the list for this tag. The downloads also include a copy of this changelog.
- Debian packages use version `1.0.0~rc.1` so APT will recognize stable `1.0.0` as an upgrade.

### Added

- Press **F6** or **Shift+F6** to move between visible panes. In Assistant, jump from the message box to the conversation and back. A brief announcement reports reply status without reading the prompt or answer aloud.
- In Agents, choose **Read draft** to jump to a finished response. The task, expanded prompt and keyboard selection stay in place while the agent works.
- Choose **Restore → Check backup** in the locked profile picker. Enter the original password and choose a local backup to check the archive and profile settings. You stay on the lock screen. Checking a backup creates no new profile.

### Fixed

- Stop now discards a text reply that arrives after cancellation, including when the model had already finished. That late reply stays out of saved history.
- Privacy switches and provider controls keep keyboard focus. Changing an unrelated switch preserves a partly entered key. Older status replies can no longer overwrite a newer permission change. Expired permission reviews close automatically.
<!-- full:start -->
- In Full, **Erase planner** names the affected workspace. If you opened Today while an erase was finishing, the page now refreshes when the erase completes.
<!-- full:end -->
- Voice rechecks microphone permission between turns and before passing audio or returning text. If the operating system reports a change, Aether stops and discards pending speech. The recording status announces each change once.
- Restore checks for unsupported lock and history settings before it creates a new profile. It reopens the file even after a successful backup check.

### Known issues

- Windows Setup is unsigned and the Mac app lacks Apple notarization. Keep your operating system’s protections enabled.
- On the hosted Intel Mac, both editions opened without taking focus after Apple’s icon service stalled. Foreground launch from Finder and local model runs on Apple silicon still need device testing.
- Some systems report a microphone interruption only after capture stops delivering audio. Audio already sent to a recognizer cannot be recalled.
- Checking a backup does not validate every individual record or guarantee that the destination has enough space. To test recovery, restore to a separate profile and inspect the result.

## 0.7.0 · 2026-12-29

### Added

- Added a Linux accessibility check for project notes, private Activity notes and focus after moving a draft. The developer tool runs on a separate virtual display and is excluded from downloads.
- Full now lets you enter a phone transfer key first if you need to switch phone apps to move the file. The desktop clears this masked field on dismissal, lock, review or expiry. Check sleep dates before importing overlapping records.
- In Agents, select part of a task or draft and choose **Save to project**. Review an editable note in an existing project or create one first. Your private Activity notes stay in Agents, and the open chat keeps its draft and references.
- Full desktop builds on GitHub now check the Android companion’s export logic on Linux and build the iOS companion for the simulator on macOS. Both checks use sample data. The phone apps remain separate source projects.
- In Full, open **Insights → Sources** to review a protected health transfer from a phone. Compare incoming workouts and recovery readings with the current planner, skip duplicates and approve individual updates.
- Full’s optional Android and iOS companion projects let you select individual workout and recovery rows and save one protected file. Use the separate, temporary key on the phone to open it on your computer. Plain CSV is still available. The companion projects are supplied as source.
- Transfer a single project between Base and Full using an encrypted file. Select individual notes, snapshots, memories and retained conversations, review the contents before saving and decide how to handle conflicts on the receiving device. A transfer never starts a model, changes a connected account or carries over permissions.

### Fixed

- Opening another page during **Clear session** could briefly show an old draft or leave a blank page. Aether now opens the last page you chose after clearing. If a reset fails, you can retry from **Privacy & keys**. A delayed device refresh can no longer make a stopped model appear ready.
- **Check render speed** now opens on the first click even while the hardware list refreshes. You can close the device scan and retry without waiting for the previous results.
- Saving or canceling a private Activity note now brings its button back into view, even when a task finishes during the edit. If the note stops matching your search, focus returns to the search field.
- Linux launchers now use a single menu category to avoid duplicate entries on some desktops.
- A chat now stays in its new project after a quick reply, even if you close the move dialog during a slow save. Other chats remain usable. Moving a chat away and back or changing one-time references cancels pending cloud approval without losing the draft.
- Typing during a slow project save or planner update could make the desktop wait for storage. Routine cleanup now retries later. Idle locking, permission resets and approval deadlines still apply.
- A Standard session now warns you that closing or clearing it removes projects, notes, memories and Studio presets. Export each project first to keep selected records. Save chat text and General memories separately.
- Closing one phone preview and starting another in Full no longer lets an older request invalidate the newer review. The phone guides explain when to move the file and what to do if the key is lost.
- When saving a project or note, the approved fields stay read-only until the write completes. A failed save restores editing and focus without losing your work.
- The Windows installer check now verifies a second launch after reinstalling the same version on a disposable GitHub runner. Local builds still only compile Setup. The offline guide includes the project transfer steps.
- The phone guides clarify when to clear a transfer key and how protected recovery merges differ from CSV imports. Added a developer check for upgrades and restores that uses disposable profiles and local revisions.
- After adding a project, keyboard focus follows the selected project. An earlier transfer finishing in the background preserves your newer selection and draft.
- Importing a project skips identical copies, including a repeated import of a conflicting note you previously kept. Changing the project contents, locking a profile or changing chat retention requires a fresh review.

### Known issues

- Standard is session-only for projects, memories and chats. Use a protected profile to keep projects and enable conversation saving separately to retain completed chat turns. Unsent drafts stay in the current session. Exports do not synchronize later edits.
- The optional phone projects are source-only. They require their own builds, permissions and a manual file transfer. Aether has no direct watch pairing. Review sleep dates when combining data from different sources.
- Windows Setup is unsigned. The Mac app uses an ad-hoc signature without notarization. Physical device and screen reader checks remain open. See [verification](docs/verification.md#remaining-platform-checks).

## 0.6.0 · 2026-12-29

### Added

- Full lets you rearrange Today, check your daily briefing offline or ask a model with calendar titles hidden by default. Calendar flags overlapping events and offers editable time suggestions. Build a weekly workout progression, calculate overnight sleep and compare recovery across equal periods.
- Full adds a week builder with local recipe rotation or a reviewed AI draft. Choose meal slots and servings, check nutrition and preferences, edit individual dishes and undo an unchanged batch. The grocery list deducts suitable pantry stock. A purchase becomes pantry stock only after review.
- In Committee, rate replies, give each model a weight and leave private feedback. The review board links exact passages to your claims, marks disagreements and keeps source checks separate from the vote. Select the participants and role instructions for up to three debate passes.
- Committee now shows a cost breakdown per request. Set different input and output rates for each model, review edited prompts and check each round against the limit you chose.

### Fixed

- Desktop builds now copy only the published guides and screenshots. Package checks reject profile exports, planner database files and saved Studio settings. The guide inventory check ignores untracked notes in a development checkout.
- Installation guidance distinguishes unencrypted Standard data from protected profiles and explains what stays on disk after an update or uninstall.
- The backup dialog in both editions now explains that an encrypted backup includes the whole profile, including any Studio prompts saved in presets and Full planner records.
- In Full, reopening a completed calendar event checks for new conflicts. Workout comparisons use consecutive 28-day periods. Recovery compares equal periods of up to 30 days and leaves out missing readings.
- Full tracks already logged meals outside the displayed week so Calendar and Meal plan both recognize them. Conflicting or changed dishes block a stale save or undo.
- Committee locks the model roster, spending limits and rate editor during approval. A late review cannot replace another open dialog or reuse an outdated price estimate.

### Known issues

- Committee ratings, member weights, claims and feedback belong to the current round. **New round**, clearing the session or closing the app removes them. An exact quote confirms what a model wrote. Verify the underlying facts independently.
- Price estimates use the rates you enter. Providers may charge for additional usage. Nutrition, training and recovery figures are estimates. Review generated plans against your needs.
- Windows Setup is unsigned. The universal Mac app uses an ad-hoc signature without Apple notarization. Native screen reader speech, Apple silicon and wearable hardware remain device checks. See [installation and verification](docs/install.md).

## 0.5.0 · 2026-12-29

### Added

- In Create studio, queue up to six local image batches, pause after a take, reorder waiting work and review unfinished images before retrying. Each batch keeps an independent copy of the approved settings and inputs. Search the session gallery, mark favorites and compare two images side by side or with the wipe slider. Named presets save optional prompts in a protected profile or stay in the current session.
- In Create studio, edit a starting image with a brush, extend its canvas, draw a pose, layer up to three ControlNet guides and time LoRA effects. Finish a picture with smoothing, sharpening or upscaling even without a prompt. These controls use local ComfyUI.
- Model library now estimates which local models fit, checks missing components and shows storage use, model dependencies and duplicate files. Benchmark chat speed locally with a fixed prompt, compare timings and unload the active model when ready. Follow the checks in Activity.

### Fixed

- Moving a saved chat leaves a newer editor open. Activity search now includes visible role instructions. After you change an agent’s assignment or model, the Canvas shows the current task and the agent labels the prior response **Earlier draft** with its original model.
- Fast drags on the Agents canvas move the card to the release point, even if the pointer skips a frame.
- Full keeps the planner editor open until the selected date is ready. Starting another workout draft immediately after saving works again, and the water confirmation reflects the amount you submitted.
- When creating a protected profile in Base, the copy option now explains how to bring existing Standard planner records across using Full.
- Keyboard navigation now keeps the selected agent visible, follows the project or chat after an edit, and returns to the sidebar after expanding it. Find Compare from search on a narrow screen. A late local model scan no longer changes a more recent selection.
- If you switch projects while a deletion or a dismissed editor is still saving, your new selection and its chats stay visible.
- Reopening the same chat from Projects retains one-turn references. Changing a failed agent’s task now clears the previous error while keeping the last successful reply.
- If an engine download fails during a desktop build because of a temporary network error or interrupted transfer, the builder tries twice more. Certificate errors and checksum mismatches still stop the build.
- Studio pauses at the gallery limit instead of discarding unsaved outputs. Stop now requests cancellation once, and applying image settings asks before replacing a custom workflow.
- Stopped Committee and Market desk runs release pending permissions. Committee freezes the roster and budget during review. In Full, leaving a planning editor prevents a late approval from reopening it, even on a quick return. Failed submissions now discard unused permissions across the workspace.
- Sending text to a Studio image draft now explains when Finish only has hidden the prompt. The existing picture and draft stay intact.
- Removing a model now requires a fresh review if another copy or a managed dependency changed after confirmation opened. Running models and other active model operations are protected.

### Known issues

- Hardware fit and timing estimates depend on other running applications, drivers and model settings. ComfyUI, its nodes and any local service manage their own devices, files, network access and cancellation.
- Media, favorites and unfinished jobs stay in this session. Save finished images before clearing, locking or closing the workspace. A saved preset does not contain your reference image, adapter files or model weights.

## 0.4.0 · 2026-12-29

### Added

- The Chats section in Projects now shows the models that replied and offers Move to project on each row. A response finishing in the background updates the list without reopening the chat.
- Agents → Activity shows the current task, model, progress, elapsed time and private notes for each role. Search across workspaces, stop a role, or check the header clock without navigating away. The session keeps up to 40 recent outcomes. Notes never enter prompts.
- Privacy & keys lets you block cloud access by feature, examine external destinations, review edits and suggested redactions before a send, and optionally keep AI keys in your OS credential store. Saved keys require explicit loading. The app still starts with external permissions off.
- Select **Use in…** to review text from a reply, a project, an unsent draft or a planning entry before using it elsewhere. Protect existing drafts by appending to them or explicitly confirming a replacement. Each destination still asks for its own approvals.
- Use local dictation, hands-free conversation or a wake phrase in Assistant. Microphone use requires a separate local recognition server and explicit consent. Voice conversations require one local model and never take pending project references.
- Press Ctrl or Command + K to search chats, projects and local commands. Inbox and vault search are opt-in. Ctrl or Command + Shift + Space opens a floating Assistant with the current draft. Windows users can opt into a global shortcut for this session.
- Create a project and start chats from its page or the folder next to New chat. Move any conversation with its draft to an existing or new project, or back to General. Projects support an optional default model, approved memories, notes and file snapshots. Review which references go into each typed prompt.
- Fine-tune colors, contrast, type size, line height, page width, spacing, corners, motion and backdrop effects in Appearance. Preview changes, undo or redo, save up to eight themes and exchange small theme files without sharing your wallpaper.
- Use Profiles to create an encrypted local workspace, change its password, lock on inactivity, save an encrypted backup or restore a separate copy. Standard remains available. Lock immediately with Ctrl or Command + L.
- In a protected profile, turn on optional Assistant chat history. Keep completed questions and replies for a day, week, month, 90 days, year or until deleted. Saved conversations retain the model icons and reply counts.

### Fixed

- Linux builds and Debian packages now request the multimedia libraries required by local voice controls. The clean Ubuntu runner detected these dependencies before publication.
- Stopping a Studio request or changing tools during a delayed cloud approval now releases the unused permission.
- The desktop builder includes and checks both native profile dependencies. An early Linux package could not open because a required runtime module was missing.
- Deleting a conversation while you browse Projects now keeps the heading, notes and chat list together. Moving a chat from a project returns keyboard focus to the project list.
- Watching an approved agent during a delayed approval now lets the job continue. Explicit Stop still releases the unused approval. Activity distinguishes failed and partial batch results.
- When a reviewed draft opens Inbox or another full-size destination from the floating Assistant, Aether now restores the workspace and unpins the window. A late writing approval also leaves newer dialogs alone.
- Draft names now track edits in search results, chat rows and the accessible names of sidebar controls.
- Protected profile backups and retention changes remove expired saved turns first. The planner restores habits before checks, including a check moved to a newer habit.

### Known issues

- Profile names are visible when locked. Standard data, downloads, exports, earlier backups and external apps have separate storage. Keep your password safe. Aether cannot recover it.

## 0.3.1 · 2026-12-29

### Added

- Assistant stacks model icons beside each chat. Select the stack to see the provider, exact model name, local or cloud status and reply count. Drafts and failed requests receive no model credit.
- GitHub release staging now requests signed attestations for the eight desktop downloads, two edition-specific source ZIPs and the checksum list. The installation guide explains how to verify the signer and source commit. Windows and Mac publisher checks are unchanged.
- Model library → Installed lists paused downloads. Review the original revision and remaining size to resume a supported file. Discard works offline. File sets reuse saved progress after review.
- Model library → Hardware and Create studio can run a local image check with an installed checkpoint. Compare timings for the same model and size on available CPUs and GPUs, then apply a device and resolution in Studio. The check discards its image.

### Fixed

- Stopping a transfer during the final checksum check preserves the complete file for a later **Verify and install**. A failed checksum still discards the file.
- The Mac packaging check records whether the app gained focus. If Apple’s IconServices stalls during activation, it tries one more foreground launch with Qt Fusion. It requires the same diagnostic evidence before checking a visible, unfocused window.
- Installer checks now catch missing executable permissions on macOS and Linux. The packager checks that the expected files are complete and nonempty before moving them into the download folder.

### Known issues

- If a file host cannot serve the exact remaining bytes, Aether keeps the partial file. Discard it in Installed to approve a fresh download.
- A render check confirms that the selected backend produced a valid image. Actual GPU utilization depends on the hardware, drivers, engine and offload settings.
- Windows Setup still lacks a publisher signature. The Mac app lacks Apple notarization. A GitHub attestation verifies the download separately from operating system checks.

## 0.3.0 · 2026-12-29

### Added

- Install Base or Full using Windows Setup, a universal macOS disk image, a Debian package or a portable Linux archive. The installers keep personal data separate from the install directory.
- Open Tips or press F1 for steps that follow the active page, model, file set or generation mode. The Assistant model picker includes the same panel. The README shares its steps and folder guide.
- Use Model library → File sets to choose one of nine starters. Check required and optional files, publishers, sizes, licenses and destinations. Stop and retry to fetch only the files still missing.
- SD Turbo and SDXL Turbo have separate 512 × 512, two-step presets. Z-Image Turbo pairs its three files with a nine-step ComfyUI starter. Switching profiles keeps your previous settings.
- Use Import checkpoint to copy a trusted, complete SD 1.x, SD 2.x or SDXL SafeTensors model into the managed library.
- Search public image LoRAs by keyword or browse an exact repository. Aether shows the search term before sending it to Hugging Face.
- Added ComfyUI presets for the verified all-in-one FLUX.1 Schnell and Dev FP8 checkpoints. The library omits their transformer-only variants.
- Added local image-to-image rendering through ComfyUI and the bundled image engine. Aether strips camera metadata and previews the starting image before submission.
- Added up to three weighted LoRAs, an optional VAE, sampler and scheduler choices, CLIP skip, VAE tiling and a dedicated LoRA browser for public Hugging Face downloads.
- Added model family checks before rendering. Known checkpoint and adapter conflicts are blocked. Unknown combinations need a fresh acknowledgment.
- Added local LoRA training through ComfyUI with dataset review, rank, steps, learning rate, precision and seed controls.
- Added GPU selection, independent encoder and decoder device choices, memory targets, offloading and advanced compute controls.
- Added Simple and Advanced Studio views with aspect and quality presets, editable wildcard lists, and up to six variations per run. A result can become the next starting image.
- Added an offline **What’s new** view in Getting started and a model-library guide to connecting local ComfyUI.
- Added a manual desktop build check that inspects each edition and starts its chat engine, image engine and desktop app with outside access turned off in the app.

### Changed

- The desktop checks exercise F1 and Escape with native keyboard events across the model picker, Appearance, four window modes and seven window widths.
- Choose ComfyUI Standard on port 8188 or Desktop on port 8000. A change of service clears incompatible cached selections. The download shortcuts now also cover compatible VAEs, sound and video components.
- Release staging accepts matching successful builds of the same commit, checks the archive contents and SHA-256 digests, and keeps publication separate.
- Windows and Linux builds now contain a Vulkan image engine alongside the CPU engine. The Apple silicon build uses a combined Metal and CPU engine.

### Fixed

- A slow macOS startup diagnostic could time out while resolving symbols and hide the application's actual result. The packaging check now samples less frequently, waits longer for symbols and preserves the original result. It retries without focus only when the main thread waits for a synchronous reply from IconServices during window activation.
- The optional end-to-end image check now selects On-device image after exercising ComfyUI. Studio keeps your chosen provider when you open another model.
- File set instructions now distinguish publisher names from the saved paths on your device. Sound uses local ComfyUI. For cloud narration, choose Speech.
- Fixed a narrow-window layout issue when Assistant shared space with Tips. Switching between Hardware and File sets through Tips keeps selected optional files.
- Windows Setup checks the Microsoft Visual C++ v14 x64 runtime and offers official instructions if components are missing. Hardware now identifies affected local engines. Use version 14.44 or later.
- Fixed an installer compilation error caused by the Windows prerequisite message.
- A custom image workflow could disagree with the checkpoint named in the review. Aether now rejects conflicting checkpoint selections.
- A changed graphics device at an existing backend slot now needs a new selection. CPU-only jobs skip the GPU probe.
- Improved adapter detection for mixed repositories and individually tagged LoRA downloads. Local imports are staged before they appear in the library.
- Build checks now inspect compressed Python modules for bundled tests. Linux checks also exercise Qt through an X11 display.
- The macOS app now keeps its user guides after installation, and the packaging log shows the correct app path.
- The Ubuntu build machine was missing graphics libraries that Qt needs to start. The native build now installs the EGL, OpenGL and X11 dependencies before packaging.
- Source downloads previously included the development test suites. The export now leaves out desktop and phone test cases, fixtures and the Android test runner. A full Git clone still includes the tests for contributors.

### Known issues

- Windows Setup is unsigned. The universal Mac application is ad-hoc signed and lacks Apple notarization. Your operating system may block the app.
- The Intel macOS runner sometimes stalled while activating the window. The verification fallback opens an unfocused window. Normal activation on a physical Mac still needs verification.
- Intel Macs require separate inference services. Bundled Mac engines require Apple silicon and the image engine requires macOS 26 or later. GPU support depends on hardware, drivers and available memory.
- Model compatibility checks catch known conflicts. File names, family matches and memory estimates cannot guarantee a successful render. ComfyUI requires a separate trusted installation.
- ComfyUI can keep inputs, history and outputs. Clear those in the service if needed. Stopping a queued training job does not interrupt an already running trainer.

## 0.2.0 · 2026-12-29

First public source preview.

### Added

- Local and cloud chat, model downloads with hardware estimates, per-model effort settings, global response instructions and network controls.
- Create studio for still images, speech and optional video and audio services.
- Committee review, custom agent teams, a connected inbox with assisted drafting, an Obsidian graph and session usage estimates.
- Market desk with six research roles, review before data retrieval and a paper trading journal. AI-generated market information may be inaccurate and cannot be taken as financial advice.
- Appearance settings for themes, backgrounds and window transparency.
<!-- full:start -->
- **Full** adds Today, a calendar, habits, focus, meals, nutrition label scanning, water and workout tracking, wearable export imports, insights and journaling.
<!-- full:end -->

### Known issues

- The preview has no publisher signature. Platform security software may block startup.
- Hardware estimates cannot guarantee that a model will fit in memory. Image generation on CPU can take minutes.
- Window transparency depends on the operating system and compositor. External providers require separate accounts or local installations.
