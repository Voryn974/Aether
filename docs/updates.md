# Update Aether from inside the app

Open **Getting started → Updates** or **Privacy & keys → Updates**. Choose **Check now** to look for a newer version. Read **What changes**, then choose **Download update** and **Install**. Nothing is downloaded or installed until you ask.

Versions before 1.0 have no updater. Install 1.0 [from the release page](install.md) once.

## What each system does

| Installation | What Install does |
| --- | --- |
| Windows Setup | Aether closes. Setup waits for it to exit, replaces the program in the same folder and opens the new version. |
| Mac app | Aether closes and opens the verified disk image. Drag the app to **Applications** and choose **Replace**. |
| Linux portable folder | Aether unpacks the new version beside the current folder, closes and opens it. The old folder stays until you delete it. |
| Linux Debian package | Aether shows a command to run in a terminal. APT asks for your administrator password. |
| Run or built from source | Aether can tell you about a new version. Update your checkout yourself. |

Each edition updates only itself. A stable version is never offered a test version. A release candidate can be offered a later candidate or the stable version.

Windows Setup has no publisher signature and the Mac app is not notarized by Apple. Windows can still block or question Setup. On a Mac, Aether marks the disk image as downloaded, so macOS runs the same checks as for a browser download and may refuse to open the new app. **Leave these protections in place.** Replacing the Mac app automatically has to wait for notarization.

## When Aether contacts GitHub

- Only when you choose **Check now**, **Download update** or **Resume download**, or when you turn on **Check when Aether opens**. That option is off by default and tries at most once a day, even if GitHub does not answer. It applies to both editions and every profile on the computer.
- A check asks `api.github.com` for the public list of releases, then reads one signed file from `github.com` if there is a newer version. Every installation sends the same request. GitHub can see your IP address, the time and that the request came from Aether. Aether does not send your version, edition, profile or any content.
- A download comes from `github.com` and its delivery host. The filename shows your edition and system.
- These requests follow your system proxy settings and appear in the [request monitor](privacy.md#check-destinations-and-stop-access) as **Aether updates**.
- **Lock for session**, `--offline` and `--isolated` block all of this, including the daily check.

## How an update is verified

The release owner signs a list of the exact file names, sizes and SHA-256 digests with a private Ed25519 key kept off GitHub. Aether contains only the public half. It refuses to download when the signature is missing or wrong, when the signed version differs from the release or when the version is not newer. After the download it checks the complete file against the signed digest, and checks again just before it starts the installer.

A person who took over the GitHub repository could not make Aether install a file without that private key. They could hide a new version from you or show an unsigned one, which Aether will not install. The signature cannot protect against someone who holds the key, or against other software already running under your account. If a build contains no public key, it can look for a new version but cannot download it.

## Your work and interruptions

- Saved profiles, planner data, settings and models are stored outside the program and are not touched by the installer. The new version can upgrade saved data when it opens. **Save a backup in Profiles, or copy your Standard data, before installing** if you may want to return to the old version.
- Unsent drafts, unsaved replies and Standard’s session-only projects are lost when Aether closes. The review lists what applies to your workspace. Aether will not start an update while a chat, render or download is running.
- On Windows and Mac, close other windows of the same edition first.
- A stopped or interrupted download resumes from the saved bytes. A file that does not match is discarded.
- If the disk is full, Aether says so and keeps the bytes it has.
- If Windows Setup is interrupted, run it again from `%USERPROFILE%\.aether\updates` in your edition’s folder. The log is beside it.

Downloads are kept in `~/.aether/updates`. Aether removes an installer once its version is running. Choose **Discard download** to remove one sooner.
