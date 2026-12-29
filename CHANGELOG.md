# Aether changelog

This file tracks user-visible changes and known issues. Both editions include each change unless a section names an edition. **Unreleased** records changes on the main branch since the last release.

## Unreleased

### Added

- Search public image LoRAs by keyword or browse an exact repository. Aether shows the search term before sending it to Hugging Face.
- Added ComfyUI presets for the verified all-in-one FLUX.1 Schnell and Dev FP8 checkpoints. The library omits their transformer-only variants.
- Added local image-to-image rendering through ComfyUI and the bundled image engine. Aether strips camera metadata and previews the starting image before submission.
- Added up to three weighted LoRAs, an optional VAE, sampler and scheduler choices, CLIP skip, VAE tiling and a dedicated LoRA browser for public Hugging Face downloads.
- Added model family checks before rendering. Known checkpoint and adapter conflicts are blocked. Unknown combinations need a fresh acknowledgment.
- Added local LoRA training through ComfyUI with dataset review, rank, steps, learning rate, precision and seed controls.
- Added GPU selection, independent encoder and decoder device choices, memory targets, offloading and advanced compute controls.
- Added Simple and Advanced Studio views with aspect and quality presets, editable wildcard lists, and up to six variations per run. A result can become the next starting image.
- Added an offline **What’s new** view in Getting started and a model-library guide to connecting local ComfyUI.
- Added an opt-in universal desktop build for macOS. Intel Macs can connect to a local ComfyUI or other installed model server. Bundled Mac engines require Apple silicon.
- Added a manual desktop build check that inspects each edition and starts its chat engine, image engine and desktop app with outside access turned off in the app.
- Added packaging for a Windows Setup executable, an Apple silicon disk image, a Debian package and a portable Linux archive. Installers distinguish the editions and leave personal data outside the install folder.

### Changed

- Release staging accepts matching successful builds of the same commit, checks the archive contents and SHA-256 digests, and keeps publication separate.
- Windows and Linux builds now contain a Vulkan image engine alongside the CPU engine. The Apple silicon build uses a combined Metal and CPU engine.

### Fixed

- Windows Setup checks the Microsoft Visual C++ v14 x64 runtime and offers official instructions if components are missing. Hardware now identifies affected local engines. Use version 14.44 or later.
- Fixed an installer compilation error caused by the Windows prerequisite message.
- A custom image workflow could disagree with the checkpoint named in the review. Aether now rejects conflicting checkpoint selections.
- A changed graphics device at an existing backend slot now needs a new selection. CPU-only jobs skip the GPU probe.
- Improved adapter detection for mixed repositories and individually tagged LoRA downloads. Local imports are staged before they appear in the library.
- Build checks now inspect compressed Python modules for bundled tests. Linux checks also exercise Qt through an X11 display.
- The macOS app now keeps its user guides after installation, and the packaging log shows the correct app path.
- The Ubuntu build machine was missing graphics libraries that Qt needs to start. The native build now installs the EGL, OpenGL and X11 dependencies before packaging.
- Source downloads previously included the development test suites. The export now leaves out desktop and phone test cases, fixtures and the Android test runner. A full Git clone still includes the tests for contributors.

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
