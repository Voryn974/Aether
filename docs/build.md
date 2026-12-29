# Build and run Aether

Use a trusted 64-bit CPython 3.12 installation with the venv module. The quick build creates its own environment. Work from the folder containing `pyproject.toml`. Use a local directory you own. Keep your model library outside the project.

## Check a complete build on your computer

From a Git clone with Python 3.12, run `python -m scripts.desktop_build --edition Base` or `python -m scripts.desktop_build --edition Full`. On Windows you can use `py -3.12` in place of `python`. The command packages the current **commit**, checks the resulting directory for unwanted files, starts each bundled engine with its version flag and launches the desktop with a temporary profile and external permissions locked. These checks require a working desktop and its graphics libraries. They do not load generative models. Use a new `--output` directory for another run.

## Quick build

Choose one command below. The `--bootstrap` option creates a temporary Python environment, installs the hash-checked dependencies from PyPI, builds the application and removes the temporary environment. The `--fetch-engines` option downloads pinned engine packages from GitHub, including the separate Vulkan engine on Windows and Linux. These commands never upload anything. Allow several GiB of free space for the build.

## Windows x64

In PowerShell, use the Python launcher. No activation or script-policy changes are necessary.

```powershell
py -3.12 scripts\build.py --bootstrap --fetch-engines
```

Open `dist\Aether-desktop\Aether\Aether.exe`. Keep `_internal` in place. The optional `AetherSandbox.exe` helper sits next to the Aether folder. See [Windows Sandbox instructions](isolation.md).

## macOS on Apple silicon and Linux x86-64

Use a native arm64 Python on an Apple silicon Mac. Base supports macOS 14 or later. The Full build requires macOS 15 or later for the pinned English OCR wheel. The packaged image engine requires macOS 26 or later. Earlier supported Macs can run chat and use an independently installed compatible sd-cli or ComfyUI for images. Linux needs a desktop supporting Qt 6 and Chromium's normal sandbox. macOS builds require Xcode command line tools for local ad-hoc signing.

```sh
python3.12 scripts/build.py --bootstrap --fetch-engines
```

On macOS, open `dist/Aether-desktop/Aether.app`. On Linux, run `./dist/Aether-desktop/Aether/Aether`. A Linux archive is built against the host's system libraries. If a prebuilt archive needs a newer glibc, build from source on your target distribution. Keep executable permissions and symbolic links intact when copying the folder.

### Build options

- Build on the OS that will run the program. The Linux preview was built on Debian 13 and expects a recent distribution with glibc 2.39 or later. The bundled engine targets are Windows x64, Linux x86-64 and macOS arm64. Packages are local development builds. Sign and test each target before public distribution.
- `--fetch-engines` obtains fixed official llama.cpp and stable-diffusion.cpp release archives and verifies their pinned SHA-256 checksums before installing selected runtime files. This is a separate build-time download. Chat weights, image checkpoints and credentials are separate.
- `--archives PATH` uses an existing directory containing the original archives named in `ARCHIVES` and `GPU_ARCHIVES` in `scripts/build.py` and checks the same hashes. For a completely offline build, pre-download the platform's Python wheels on a connected machine with `python -m pip download --require-hashes --only-binary=:all: -r build-requirements.txt -d wheels`. Use the same OS and CPU architecture for the downloads. Copy the wheels and engine archives to the offline machine. Replace `--fetch-engines` in the quick build with `--wheels wheels --archives PATH`.
- `--ui-only` builds without bundled engines. You may supply supported trusted runtimes on PATH, run a compatible local service or opt into a cloud API. The Windows Sandbox helper expects the engine-included build.
- To keep a previous build, pass a fresh location such as `--output dist/Aether-test2`. The script refuses to replace an existing distribution.

<!-- full:start -->
The Full bootstrap installs the pinned OCR wheel automatically. On macOS 14, you can launch Full directly from source using just the core requirements below and enter food information manually. When collecting wheels for an offline Full build, also run `python -m pip download --require-hashes --only-binary=:all: -r requirements-ocr.txt -d wheels` using CPython 3.12 on the target system.
<!-- full:end -->

### Run directly from source

For Windows, in PowerShell, run

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe -m aether
```

For Linux or macOS, in a terminal, run

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r requirements.txt
.venv/bin/python -m aether
```

<!-- full:start -->
For a Full source launch with nutrition label scanning or a manual Full build, add `-r requirements-ocr.txt` to the pip command above. Without that optional dependency, manual entry and the local food catalog still work. The optional [iOS companion](../companions/ios/README.md) and [Android companion](../companions/android/README.md) have their own native builds in the Full source tree.
<!-- full:end -->

A source launch uses separately installed local engines. To keep a reusable build environment, follow these instructions with `build-requirements.txt` instead, then run `python scripts/build.py --fetch-engines` using the environment’s Python. Desktop bundle users do not need a Python installation.

## Verification

For the development checks, use a full Git clone. Source archives and desktop packages omit the test suites. With the environment's Python, run the following from the checkout root.

```sh
python -m unittest discover -s tests -v
python -m tests.desktop_smoke
python -m tests.research_smoke
python -m tests.graph_smoke
python -m aether --check
```

Use the environment-specific Python path if the environment is inactive. The desktop check exercises the real UI and simulated generation. It uses no cloud API keys, downloads or external calls. Pass `--capture PATH` to save screenshots. With `--test-library PATH` the smoke test additionally loads the first GGUF model from a trusted fixture library and runs a chat prompt. To test a real local render too, add `--render` and use a dedicated test library with that GGUF and the official SD 1.5 EMA-only checkpoint. This check uses a fixed image hash. It tests the studio, image preview, settings reuse, file save and PNG integrity. Use `--isolated` for the private Linux network. For a headless Linux check set `QT_QPA_PLATFORM=offscreen` and `QT_QUICK_BACKEND=software`. Never disable Chromium's sandbox to make a test pass.

Run the whole desktop suite with `python -m tests.suite`. It starts a fresh Qt process for each screen test using a temporary workspace. On Linux without a display, run `python -m tests.suite --offscreen --jobs 2`. The optional second job requires extra memory. Check failures in a single process with `python -m tests.research_smoke` or the corresponding test module. The mock-provider suite requires no account credentials or generative model downloads.
<!-- full:start -->
For the Full suite install the OCR requirements above. Its label test reads a synthetic image through the English OCR engine.
<!-- full:end -->

For the additional pure JavaScript tests, use Node.js 22.7 or later and run `node --test tests/*.mjs`. Node is a development tool only. The [verification notes](verification.md) describe platform coverage and fixtures.

Run the packaged executable with `--check` to verify that the desktop can display bundled assets and query the local hardware service. On supported Linux systems combine `--check --isolated`, and use `AETHER_TEST_NETNS=1 python -m unittest tests.test_isolation` to test real network isolation. The optional live checks do not change system firewall settings.

## Check an archive before use

Compare your download against `Aether-0.2.0-SHA256SUMS.txt`. Substitute your file's actual name. These examples use the Base distribution.

| Platform | Command |
| --- | --- |
| Windows PowerShell | `Get-FileHash .\Aether-Base-0.2.0-source.zip -Algorithm SHA256` |
| macOS | `shasum -a 256 Aether-Base-0.2.0-source.zip` |
| Linux | `sha256sum Aether-Base-0.2.0-Linux-x86_64.tar.xz` |

If you have all listed files together, use `sha256sum -c Aether-0.2.0-SHA256SUMS.txt`. A matching checksum verifies integrity. Verify the publisher independently.

## Prepare a source release

<!-- full:start -->
From the Full Git checkout, `python scripts/export.py` exports separate Base and Full ZIPs under `dist/source`. It reads the current committed tree. Commit your intended changes first. Review `git status --short` and ensure the repository contains no profiles, secrets, downloaded generative models or private notes. Build each edition from its own freshly extracted ZIP. The export selects distinct files and launch defaults before packaging.
<!-- full:end -->

If you received a Git bundle, you can preserve the existing main commit and author with these commands from the folder containing the bundle.

```sh
git clone ./Aether-0.2.0.bundle Aether
cd Aether
git remote remove origin
git log -1 --format=fuller
git fsck --full
```

When starting from a plain source ZIP, extract it, review the files and initialize a new repository. Check that your configured Git identity uses the intended public name and email or GitHub-provided private noreply address before committing.

```sh
git init -b main
git add .
git status --short
git diff --cached --stat
git commit -m "Add Aether desktop assistant"
```

### Publish on GitHub

Only run these commands if you want a **public** repository and you have reviewed the source. With [GitHub CLI](https://cli.github.com/) signed into the desired account and permission to create repositories, run the following in the Git checkout.

```sh
gh auth status
gh repo create Aether --public --source=. --remote=origin --push
```

If the public repository already exists and is empty, use its actual URL instead. Add it with `git remote add origin URL`, then use `git push -u origin main`. Check remote content first and never force a push over someone else's changes.

### Distribute a desktop build

Build and test on each target. Archive the entire distribution directory, preserving executable bits and symbolic links. Include the edition, OS, CPU architecture and version in the filename. Review [dependency notices](../THIRD_PARTY.md), make required sources available, select a license for your own code and sign builds for your target platforms. Attach verified archives and checksums as release assets. The build and export scripts perform no publishing.
