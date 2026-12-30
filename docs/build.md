# Build and verify Aether

For ready-to-run Base and Full downloads, follow the [installation guide](install.md). This guide covers local development, the native installers and the release process.

## Check an archive before use

[Verify the download](install.md#verify-the-download) against `Aether-1.0.0-rc.1-SHA256SUMS.txt` before opening it. The same procedure applies to `Aether-Base-1.0.0-rc.1-source.zip` and `Aether-Full-1.0.0-rc.1-source.zip`. If all eleven named assets are present in the same directory as the checksum file, run `sha256sum -c Aether-1.0.0-rc.1-SHA256SUMS.txt` on Linux or `shasum -a 256 -c Aether-1.0.0-rc.1-SHA256SUMS.txt` on macOS.

## Prerequisites

Build on the target OS with a trusted 64-bit CPython 3.12 installation including `venv`. Work in a private local directory containing `pyproject.toml`. Keep the model library outside it. Allow several GiB for wheels, temporary files, the complete desktop and installer extraction. Run desktop checks as an ordinary user with Qt WebEngine’s sandbox enabled.

| Target | Build requirements |
| --- | --- |
| Windows x64 | [Microsoft Visual C++ v14 Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) for x64, version 14.44 or later, for the engines. Setup packaging also requires [Inno Setup 7.1.1 x64](https://github.com/jrsoftware/issrc/releases/tag/is-7_1_1). |
| macOS | Base needs macOS 14 or later. Full needs macOS 15 or later for the pinned OCR wheel. Install Xcode command line tools. Use an Intel Mac and the official CPython 3.12 universal2 distribution for a universal desktop. Native Apple silicon builds produce arm64-only packages. |
| Linux x86-64 | The release targets Ubuntu 24.04 and compatible systems with glibc 2.39 or later. Install the Qt and graphics libraries listed below. Packaging uses `binutils`, `ldconfig` and `dpkg-deb`. The X11 check uses `xvfb` and `xauth`. |

Both bundled Mac engines require Apple silicon. The image engine also requires macOS 26 or later. Other supported Macs can use compatible separately installed native tools or local services. See [model setup](models.md) and [render devices](render-devices.md).

### Ubuntu 24.04 build dependencies

The Linux build uses the following packages on a standard x86-64 installation. If you plan to build offline, install them before disconnecting. The Debian packaging command also expects the standard `dpkg` and `libc-bin` utilities. Users installing the ready-made Debian package can follow the shorter [installation instructions](install.md#debian-package).

```sh
sudo apt-get update
sudo apt-get install --no-install-recommends --no-remove \
  binutils libpulse0 libva2 libva-drm2 libdrm2 libwayland-client0 libwayland-cursor0 libwayland-egl1 \
  libxcb1 libxcb-dri3-0 libssl3t64 libdbus-1-3 libgomp1 \
  libegl1 libgl1 libopengl0 libgl1-mesa-dri libvulkan1 libnss3 libxss1 \
  libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 \
  libxcb-render-util0 libxcb-shape0 libxcb-xkb1 libxcb-util1 libx11-xcb1 xvfb xauth
```

## Quick build from an edition’s source ZIP

Extract the whole ZIP, open its project directory and choose your platform command. For example, `Aether-Base-1.0.0-rc.1-source.zip` contains the folder `Aether-Base-1.0.0-source`. An ordinary Git checkout builds Full by default. For a verified build of a particular commit and edition, use [native packaging](#build-native-installers-from-a-git-checkout).

**Windows PowerShell**

```powershell
py -3.12 scripts\build.py --bootstrap --fetch-engines
```

**Linux or macOS**

```sh
python3.12 scripts/build.py --bootstrap --fetch-engines
```

`--bootstrap` installs hash-pinned wheels into a temporary virtual environment and removes it after the build. `--fetch-engines` downloads fixed llama.cpp and stable-diffusion.cpp archives, verifies their SHA-256 digests and extracts selected binaries, libraries and notices. Windows and Linux include a separate Vulkan renderer. The builder retries transient engine download failures twice, after two and five seconds. Certificate and checksum failures stop the build immediately. This step downloads no model weights and publishes nothing.

Open the result under `dist/Aether-desktop`. Keep the entire directory, including symlinks and executable permissions, together. To repeat the build, select a fresh `--output` directory.

| Platform | Launch from the output directory |
| --- | --- |
| Windows | `.\Aether\Aether.exe`. The optional [Sandbox helper](isolation.md#windows-sandbox) is alongside the `Aether` folder. |
| macOS | Open `Aether.app`. |
| Linux | `./Aether/Aether` or [`./Aether-Isolated`](isolation.md#start-on-linux) |

Replace `--fetch-engines` with `--ui-only` to use trusted runtimes on the executable search path, local services or approved cloud APIs. The optional Windows Sandbox helper and full installer checks require engine-included builds.

### Prepare an offline build

1. On a connected machine with the same OS, CPU and Python, run `python -m pip download --require-hashes --only-binary=:all: -r build-requirements.txt -d wheels`. For Full, also run `python -m pip download --require-hashes --only-binary=:all: -r requirements-ocr.txt -d wheels`.
2. For a universal Mac build, add the exact arm64 wheels in `ARM_WHEELS` in `scripts/universal_macos.py` to `wheels`. Both editions need the psutil and cffi wheels. Only Full needs tesserocr. Bootstrap verifies the additional hashes and merges corresponding native files in its temporary environment.
3. Collect the original archives for the target from `ARCHIVES` and `GPU_ARCHIVES` in `scripts/build.py` in an `engines` directory. Both Mac targets use the arm64 archives.
4. Copy the project, wheels and archives to the offline build host. Ensure system prerequisites are present. In the quick build command replace `--fetch-engines` with `--wheels wheels --archives engines`. The same two directory options work with `scripts.desktop_build`.

## Run directly from source

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe -m aether
```

**Linux or macOS**

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r requirements.txt
.venv/bin/python -m aether
```

Source launches use separately installed engines. For a temporary profile with external permissions locked, run the environment’s Python with `-m aether --offline --check`. The startup check exits automatically.

<!-- full:start -->
For nutrition label recognition and the Full test suite add `-r requirements-ocr.txt` to the installation command. Full can run directly from source on macOS 14 without OCR. Manual food entry and the local catalog remain available. The optional [iOS](../companions/ios/README.md) and [Android](../companions/android/README.md) companion projects have separate builds.
<!-- full:end -->

## Verification

Use a complete Git clone for development checks. Desktop packages and edition source ZIPs omit the test suites, fixtures and mobile test runners. Use the environment’s Python for the commands below.

```sh
python -m unittest tests.test_distribution -v
python -m unittest discover -s tests -v
python -m tests.suite
python -m aether --offline --check
```

- GitHub runs the Python, JavaScript and Qt desktop tests on every pull request and on pushes to `main` and release branches. Accessibility checks and native builds stay manual.
- The distribution tests check the edition, version, interface assets, document links and export exclusions. The Qt suite runs each desktop test in a separate process with temporary application data. On headless Linux use `python -m tests.suite --offscreen --jobs 2` if sufficient RAM is available. Use `QT_QPA_PLATFORM=offscreen` and `QT_QUICK_BACKEND=software` for an individual headless desktop check.
- When adding a guide or screenshot, register its filename in `_GUIDES` or `_FIGURES` in `scripts/build.py`. The desktop build copies those files only. Use a clean checkout and review the files you intend to distribute. Run `python -m unittest tests.test_build tests.test_distribution` after a documentation change.
- For JavaScript checks, use Node.js 24.2 or later and run `node --test tests/*.mjs`. When changing Tips or file sets, update the help text under `aether/ui`, run `node scripts/update_guide.mjs` and commit the resulting README changes. `node scripts/update_guide.mjs --check` detects differences without writing. The packaged app does not need Node.js.
- On Linux, run `python -m tests.linux_accessibility` to check names and focus through AT-SPI on a private virtual display. See `tests/linux_accessibility/README.md` in the development checkout for system dependencies. This check needs no microphone or model.
- For a direct upgrade, step-by-step upgrade and recovery rehearsal, see `tests/upgrade/README.md` in the development checkout. Use trusted local revisions and a non-root Linux account with private network namespaces. The check creates temporary data and does not open your profiles.
- To capture desktop screenshots, run `python -m tests.desktop_smoke --capture PATH`. The optional `--test-library PATH` runs a real local chat against a trusted fixture library. Add `--render` with the expected SD 1.5 EMA-only checkpoint, a compatible renderer and a working GGUF. Use `--isolated` on supported Linux hosts. See [verification notes](verification.md) for coverage and [isolation checks](isolation.md#verify-on-linux) for the kernel test.

### Rehearse a release

Use a clean Git checkout at the revision you intend to test. The command reads tracked files at `HEAD` and imports its helpers from the working tree. On Linux use an ordinary account with user and network namespaces, the desktop and OCR dependencies for Full, Git and Node.js 24.2 or later.

```sh
git status --short
git rev-parse HEAD
python -B -m tests.editions
```

The rehearsal runs in a private network namespace. It checks both source ZIPs for unexpected paths, repeated entries, links and changed bytes before creating temporary development copies. Each edition starts offline and checks its Tips before any developer files are added. The runner then adds the applicable test sources to the temporary copies and runs Python, Node and the offscreen Qt suites. Use `--jobs 2` for two desktop checks at once if memory permits. The original archives stay free of tests.

Run these separate checks in a normal Linux shell with the five previous release tags and the RC1 tag available locally. The [isolation guide](isolation.md#verify-on-linux) and the development checkouts under `tests/linux_accessibility` and `tests/upgrade` list prerequisites. Keep the tested commit and results together.

```sh
AETHER_TEST_NETNS=1 python -m unittest tests.test_isolation.LiveIsolationTests
python -m tests.linux_accessibility
python -I -B tests/upgrade/run.py \
  --legacy v0.3.1 --profiles v0.4.0 --studio v0.5.0 \
  --planner v0.6.0 --transfer v0.7.0 \
  --prerelease v1.0.0-rc.1 --candidate HEAD
```

For rollback, use the backup made by the previous version. Restore into a separate older installation with its own data directory. Opening the candidate’s live profile in an older app can damage newer records. The rehearsal verifies separate restores and reopens both copies after editing the candidate.

## Build native installers from a Git checkout

Use a clean checkout with the intended release committed. Check the version in `aether/__init__.py` and `pyproject.toml`, review [changes](../CHANGELOG.md) and exclude profiles, private files, downloaded weights and credentials. `python scripts/export.py` writes the two edition ZIPs under `dist/source` from `HEAD`. The desktop command creates its own fresh export from that same commit. Uncommitted app changes are absent.

Run the following on each target, replacing `Base` with `Full` for the other edition. On Windows substitute `py -3.12` for `python`.

```sh
python -m scripts.desktop_build --edition Base
```

For the 1.0 candidate this produces `dist/Aether-Base-1.0.0-<target>`. The build checks compressed Python modules, inspects the staged files and symlinks, checks edition-specific assets and launches the desktop with `--offline --check`. Compatible engines run with `--version`. Intel hosts verify the Apple silicon engine files without starting them. Older Mac systems skip image engine startup. Windows skips the Vulkan executable check when its system loader is unavailable. No generation weights are needed.

On **Linux or macOS**, run `python -m scripts.installers --edition Base`. On **Windows**, supply the actual compiler path in PowerShell.

```powershell
py -3.12 -m scripts.installers --edition Base --iscc "C:\Path\To\Inno Setup 7\ISCC.exe"
```

The installer command reads `dist` and writes `dist/packages`. Use `--input` to specify a different desktop parent directory and `--output` for a fresh package directory outside the desktop tree. The packager keeps files in a temporary folder until it checks the complete set for the platform and edition. It then moves the verified packages into place and prints their SHA-256 digests. On Linux and macOS, verification also checks that the owner can still run the executable files after extraction.

| Package | Verification performed by the packaging workflow |
| --- | --- |
| Windows Setup | A disposable GitHub-hosted Windows runner installs both editions in separate jobs, compares files and starts the installed desktop. It repeats Setup in the same folder, checks and starts the installed copy again, then uninstalls it. The local packaging command only compiles Setup. Reserve `--verify-windows-install` for the hosted workflow. |
| Mac DMG | The packager verifies the disk image, mounts it read-only, copies the app into a temporary directory, compares files and links, verifies architecture slices and the ad-hoc code signature, then tests startup. Publisher signing and notarization require separate release credentials. |
| Linux DEB and tar.xz | The packager checks ELF dependencies, extracts each package into temporary storage, checks the Debian launcher, compares files and links and tests each extracted app. It leaves the host package database unchanged. The workflow also checks the desktop through X11. |

### Check the Setup and uninstaller pages

Each Windows build clicks through Setup and the uninstaller with fictional data in a temporary home folder. It checks that only the chosen data and the app are removed, and that the standard uninstaller keeps everything when Aether’s window cannot open. For a quick look at the pages without building the desktop, enable **Only photograph the Setup and uninstaller pages**. The pictures are attached to the run. The page artwork is in `assets/setup`, and its colors match `aether/uninstall.py`.

### Check installed upgrades

On the manual **Desktop builds** form, enable **Rehearse upgrades** to test package replacement. Use this option on the disposable GitHub-hosted runners. It downloads the published 0.7.0 and 1.0 RC1 installers for the chosen platform and edition. The rehearsal checks each file against its pinned SHA-256 before use, upgrades from 0.7.0 through RC1 to the new build, compares the installed files to the build and returns to 0.7.0. It uses temporary profiles throughout.

- Windows runs each Setup in the same per-user directory. It checks the uninstaller before returning to 0.7.0.
- macOS copies each mounted app bundle into a temporary folder, replaces the whole bundle and reopens the retained 0.7.0 copy. Finder and Gatekeeper still need device checks.
- Linux runs dpkg in a private root with a temporary package database. It checks dependencies, package versions and the launcher link, removes the upgraded package and reinstalls 0.7.0.

The same option then updates an installed RC1 to the new build with the app’s own updater. A key made for that run signs a fixture release held in the test process, so nothing is published and shipped builds do not trust it. It stops and resumes a download, refuses a corrupt one and checks the installed files. Windows confirms that Setup waits for the old app and that the new one opens. Linux covers the portable folder and APT. macOS stops at the opened disk image.

The separate [data rehearsal](#rehearse-a-release) tests profile migration and recovery. Never open a newer personal profile in an older application.

### Optional phone companions

The existing manual **Desktop builds** workflow checks the companion sources when building Full. On macOS it runs the Swift export checks with CryptoKit and compiles the app for a generic iOS Simulator destination without signing. On Linux it checks the Android manifest, runs the Java 17 export checks and compiles the app sources if the Android 14 SDK is present. The job log states which checks ran. These checks use synthetic data.

The installer packages contain Aether for the desktop. The optional companion projects are source downloads. Before relying on data from a watch, test permissions and a short, reviewed transfer from your own phone. The companion guides cover the device steps.

## If GitHub reports a build failure

**Desktop builds** and **Stage verified installers** run manually. A push alone does not start either workflow. A failure email links to a particular attempt. Open that run in **Actions**, select the affected edition and operating system, and check the first failed step. A failed build cannot replace an existing release.

For a temporary runner failure, use **Re-run failed jobs** to keep the successful jobs on that commit. After a code fix, start fresh builds of both editions for all three systems on the new commit. Staging rejects a mix of commits.

On macOS the check first opens a normal Cocoa window. If the main thread stalls while waiting for Apple’s IconServices during activation, the check retries in the foreground using Qt’s Fusion style for the controls. If the same stall occurs again, the final check uses a visible, unfocused Cocoa window. Each retry requires its own diagnostic evidence. An unrelated timeout or a failing process stops the build.

The startup log reports the Qt style and whether the window gained focus. Hosted desktops can deny focus, so the check records this separately from whether Aether loaded its interface, bridge and required components. The retry settings apply only to the packaging checks.

## Stage a GitHub release

For a **1.0 prerelease**, select `release/1.0` in both manual workflows. Use the numeric version `1.0.0` and the matching candidate number, such as `RELEASE_CANDIDATE = 2` for `v1.0.0-rc.2`. Staging verifies the numeric package filenames, then adds the prerelease suffix to the public downloads. The archive contents stay unchanged.

For a **stable release**, complete [verification](verification.md), remove the candidate notice, set `RELEASE_CANDIDATE = None` in `aether/__init__.py`, date the changelog and update the download guides. Use `main` for both workflows. Commit the changes and repeat the checks on that revision. Keep the numeric version consistent with `pyproject.toml`.

1. From **Actions → Desktop builds**, run the manual workflow on the selected branch for all platforms and both editions. The default matrix uses Windows x64, an Intel Mac for universal2 and Ubuntu x86-64. This job has read-only repository access. Its installer artifacts expire after one day.
2. Review all six successful jobs and prepare an unpublished GitHub release draft for the matching tag. Enable **Set as a pre-release** for a candidate. Leave it off for the stable tag `v1.0.0`. Set the draft’s `target_commitish` to the exact full SHA of the reviewed commit. A branch name or conflicting tag stops staging. Review the [third-party notices and redistribution obligations](../THIRD_PARTY.md) and platform signing status before distributing.
3. Run **Stage verified installers** on the same branch and exact commit. Supply the numeric draft ID and one to six comma-separated successful desktop workflow run IDs covering both editions and all three platforms exactly once. Both Mac packages must have the same architecture target. The staging job needs `actions: read` to retrieve artifacts and `contents: write` to add draft assets.
4. Staging checks the source revision, GitHub artifact digests, filenames and sizes. It prepares both source ZIPs, the committed changelog and the checksum list. It refuses conflicting draft assets and verifies uploaded digests. Check the eight desktop packages, two source ZIPs and changelog against the checksum list. The final step [attests all twelve files through GitHub](attestations.md). Check the attestation and commit before publishing. Publishing remains a separate manual action.
5. Sign the draft as described below so that installed copies can update to it. A release published without this file is shown to users but cannot be installed from inside Aether. To repeat staging later, remove the `-UPDATE.json` file from the draft first.

### Sign updates

Only the release owner does this, on their own computer. Use a trusted checkout with the environment from [Run directly from source](#run-directly-from-source) and a signed-in [GitHub CLI](https://cli.github.com/). **Never put the private key or its passphrase in the repository, GitHub, an Actions secret or a chat.**

Create the key once, before the first release that includes the updater:

```sh
python -m scripts.sign_update keygen --key ~/aether-update.key
```

Copy the printed public key into `PUBLIC_KEYS` in `aether/update_keys.py` and commit it. Keep a second copy of the encrypted key file on an offline drive and store the passphrase separately. If the key is lost, installed copies cannot verify later releases and everyone has to install one by hand. To replace a key, ship a release signed by the old key that lists both public keys.

Sign each staged draft before publishing:

```sh
python -m scripts.sign_update sign --key ~/aether-update.key --tag v1.0.1
```

The command verifies the checksum list’s GitHub attestation for the draft’s commit, compares every asset digest, shows the packages and asks you to type the version. It then adds `Aether-<version>-UPDATE.json` to the draft. It does not publish.
