# Aether changelog

This file tracks user-visible changes and known issues. Both editions include each change unless a section names an edition. **Unreleased** records changes on the main branch since the last release.

## Unreleased

### Added

- Added this changelog to the project and both desktop editions.
- Added a manual desktop build check that inspects each edition and starts its chat engine, image engine and desktop app with outside access turned off in the app.

### Fixed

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
