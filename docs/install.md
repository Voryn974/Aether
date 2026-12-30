# Install the published Aether 1.0 prerelease

This page lists the published RC1 downloads. The RC2 changes on the release branch are still under review. Check the version in **Getting started**. In RC2, the version label includes the candidate number.

**v1.0.0-rc.1 is for testing.** Use **v0.7.0** in Releases for the stable version. The [candidate](verification.md#100-candidate) shares install and profile locations with previous versions. Back up protected profiles and make a separate copy of Standard data before upgrading. A separate operating system account and synthetic data are safest for testing. Restore a pre-upgrade backup if you return to an older version.

Open **Releases → v1.0.0-rc.1 → Assets** in the Aether GitHub repository. Pick an edition, then download **one installer or portable archive** for your computer and `Aether-1.0.0-rc.1-SHA256SUMS.txt`. The desktop packages include Python and the interface. No build tools, account or API key are required to open Aether.

- **Base** includes chat, the model library, Create studio, committees, agents, Inbox, Obsidian and market research.
- **Full** includes Base plus the calendar, food and water logs, nutrition label scanning, meal plans, workouts and other daily planning tools. Full opens on **Today**. Choose **Assistant** for the AI workspace, or select **Models** or **Create** directly from the side rail.

| Computer | Base download | Full download |
| --- | --- | --- |
| Windows x64 | `Aether-Base-1.0.0-rc.1-Windows-x64-Setup.exe` | `Aether-Full-1.0.0-rc.1-Windows-x64-Setup.exe` |
| Mac, Intel or Apple silicon | `Aether-Base-1.0.0-rc.1-macOS-universal2.dmg` | `Aether-Full-1.0.0-rc.1-macOS-universal2.dmg` |
| Linux x86-64, Debian package | `Aether-Base-1.0.0-rc.1-Linux-x86_64.deb` | `Aether-Full-1.0.0-rc.1-Linux-x86_64.deb` |
| Linux x86-64, portable | `Aether-Base-1.0.0-rc.1-Linux-x86_64.tar.xz` | `Aether-Full-1.0.0-rc.1-Linux-x86_64.tar.xz` |

The desktop packages and the two named `-source.zip` assets exclude Aether’s test cases and fixtures. The source archives and GitHub’s automatic **Source code** links are for [building from source](build.md). Generative model weights are separate downloads.

## Verify the download

Open a terminal in the folder containing your download. Use the command for your system, substituting the exact filename from the table. These examples use Base.

| System | Command |
| --- | --- |
| Windows PowerShell | `Get-FileHash -Algorithm SHA256 .\Aether-Base-1.0.0-rc.1-Windows-x64-Setup.exe` |
| macOS Terminal | `shasum -a 256 Aether-Base-1.0.0-rc.1-macOS-universal2.dmg` |
| Linux terminal | `sha256sum Aether-Base-1.0.0-rc.1-Linux-x86_64.deb` |

Compare all 64 hexadecimal characters with the line for **that exact file** in `Aether-1.0.0-rc.1-SHA256SUMS.txt`. Uppercase and lowercase match. If a filename is missing or the digest differs, stop and check the release before trying again.

For releases from 0.3.1 onward, you can also [verify the download with GitHub](attestations.md). A matching checksum verifies file integrity. Confirm you trust the repository and release independently. Windows Setup lacks a publisher signature. The Mac app has a local ad-hoc signature and lacks Apple notarization. **If your system blocks the app, leave its protections in place.** Use a trusted [source build](build.md) where permitted, or wait for a signed release. See the [verification notes](verification.md) for platform coverage.

## Windows x64

1. Use an up-to-date x64 Windows installation. The bundled chat and image engines need the **Microsoft Visual C++ v14 Redistributable for x64, version 14.44 or later**. If prompted, install or repair the [latest x64 package from Microsoft](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) and confirm Microsoft Corporation as the publisher. Setup can point you to Microsoft’s instructions. You install the runtime separately. Avoid standalone DLL downloads.
2. Run the verified `-Setup.exe` under your normal Windows account. The installer is per user and offers an optional desktop shortcut. The Microsoft runtime may require administrator approval.
3. Open **Aether Base** or **Aether Full** from Start. The default folder is `%LOCALAPPDATA%\Programs\Aether Base` or `%LOCALAPPDATA%\Programs\Aether Full`. Leave the `Aether` subfolder intact.

For a disposable session without guest networking, follow the [Windows Sandbox guide](isolation.md#windows-sandbox). A new guest may need its own copy of the Microsoft runtime.

## macOS

1. Check **Apple menu → About This Mac**. Base requires macOS 14 or later. Full requires macOS 15 or later for its OCR library.
2. Open the verified `.dmg`. Drag **Aether Base** or **Aether Full** to **Applications**, wait for the copy and eject the disk image.
3. Open the copied app in Applications. Follow your Mac’s security policy.

The universal desktop runs on Intel and Apple silicon. **Both bundled Mac inference engines require Apple silicon. The bundled image engine also requires macOS 26 or later.** On Intel, use separately installed compatible local engines or a local provider. On earlier Apple silicon systems you can still use bundled chat and a compatible image provider such as ComfyUI. Check **Model library → Hardware** before downloading large models.

## Linux x86-64

Use a recent graphical Linux system with glibc 2.39 or later, such as Ubuntu 24.04. Check with `getconf GNU_LIBC_VERSION`. Qt WebEngine requires a working Chromium sandbox. Launch as your ordinary desktop user.

### Debian package

On compatible Debian or Ubuntu systems, install the verified file from its download folder. Review any dependency changes requested by APT. Full users should substitute `Full` in the filename and `aether-full` for the launcher.

```sh
sudo apt install ./Aether-Base-1.0.0-rc.1-Linux-x86_64.deb
aether-base
```

You can also open the app from the desktop applications menu. Debian records this prerelease as `1.0.0~rc.1` so a future stable `1.0.0` can upgrade it. APT installs the program under `/opt/aether-base` or `/opt/aether-full`.

### Portable archive

The portable version also needs Qt’s multimedia libraries. On Ubuntu 24.04 these include `libpulse0`, `libva2` and `libva-drm2`. The Debian package lists these dependencies for APT.

The archive filename includes `-rc.1`. The folder inside uses the numeric version `1.0.0`. Extract the verified archive into a private folder you own. Use a fresh location and keep the entire directory together. Full users should substitute `Full` in both paths.

```sh
tar -xJf Aether-Base-1.0.0-rc.1-Linux-x86_64.tar.xz
cd Aether-Base-1.0.0-Linux-x86_64
./Aether/Aether
```

The portable build relies on your system’s desktop and graphics libraries. If a library is missing, use your distribution’s package manager or the Debian package on a compatible system. Preserve executable permissions and symbolic links. For private networking on compatible systems run `./Aether-Isolated`. See [isolation options](isolation.md).

## First launch, updates and removal

- All four external permissions start off. Open **Privacy & keys** to choose what to allow. For [local chat](models.md), enable model downloads only while you need them. For [cloud chat](cloud-models.md), add your own provider key for the session. See [Studio](studio.md) for image generation.
- Base and Full share `%USERPROFILE%\.aether` on Windows or `~/.aether` on macOS and Linux. Use one edition at a time. **Standard** stores preferences and Full planner records without encryption. [Protected profiles](profiles.md) encrypt their saved contents and `.aether` backups. Profile labels, model files and separately saved outputs remain visible.
- To bring a Standard planner into a protected profile, create the profile in **Full** and choose **Copy from Standard**. This leaves the unencrypted originals in Standard. Using Base later keeps the protected planner intact.
- Before an upgrade, use **Profiles → Save backup** for each protected profile. Keep the password that applied when you made each backup. With Aether closed, make separate private copies of Standard data and any model library or outputs you want to keep.
- To update from 1.0 or later, open **Getting started → Updates**. See [updates](updates.md) for what happens on each system. To update an earlier version or do it by hand, quit Aether, check [what changed](../CHANGELOG.md), verify the new package and repeat the installation for that edition. Extract a portable update into a fresh folder.
- To uninstall, use **Installed apps** in Windows, move the Mac app to Trash, run `sudo apt remove aether-base` or `sudo apt remove aether-full` for the Debian package, or remove the extracted portable folder. Your profiles, downloaded models, separately saved outputs and any keys saved in the operating system’s credential store remain. Review [what stays on disk](../SECURITY.md#what-survives-a-session) before deleting personal data.
