# Keeping a session offline

Choose the boundary you need before launching Aether. [Install and verify the desktop](install.md) first. Prepare any local models and runtimes before disconnecting.

| Launch | What it does | Where it works |
| --- | --- | --- |
| Default | Cloud APIs, model downloads, Inbox connections and market feeds start disabled. You can enable each separately. | All supported platforms |
| `--offline` | Locks all four application permissions off for this session. Local services still use their normal network connections. | All supported platforms |
| `--isolated` | Locks all four permissions off and gives Aether and its child processes a private Linux network with only loopback. | Linux with unprivileged user and network namespaces |
| Generated `.wsb` profile | Starts the Windows app with `--offline` inside a disposable guest with networking disabled. | Supported Windows editions with Windows Sandbox installed |
| Disconnected VM | Runs the app and providers in a guest with its virtual network adapters removed. | macOS, Linux or Windows with a compatible virtual machine |

Use **Linux isolated mode** when local model software must have no direct IP route to the internet, your LAN or other services on the host. Enabling network access requires quitting the isolated session and starting a new one. There is no in-session switch to relax the kernel boundary.

In a locked session, the [Market desk research team](market.md) can use synthetic practice data with a local model. External communication sources, public feeds, model downloads and cloud lookups cannot run. A previously downloaded model can still answer local questions. The [privacy guide](../SECURITY.md) lists what remains on disk.

## Lock the app’s external permissions

Quit all running copies first. These examples use the default Base installation. Substitute `Aether Full` or `aether-full` for Full.

| Package | Start a locked session |
| --- | --- |
| Windows Setup, PowerShell | `& "$env:LOCALAPPDATA\Programs\Aether Base\Aether\Aether.exe" --offline` |
| Mac app in Applications, Terminal | `open "/Applications/Aether Base.app" --args --offline` |
| Debian package | `aether-base --offline` |
| Linux portable, from the extracted folder | `./Aether/Aether --offline` |

You can also choose **Lock for session** in **Privacy & keys**. Local services can still reach networks available to them. If that matters for your workload, use one of the system-level controls below.

## Start on Linux

1. Install trusted dependencies, runtimes and models before going offline. Finish all downloads, including any auxiliary encoders, tokenizers and VAEs needed by your workflow. Avoid network-mounted or cloud-synced directories.
2. Quit the connected app. Open a terminal as your ordinary user. For a Debian installation run `aether-base --isolated` or `aether-full --isolated`. In an extracted portable folder run `./Aether-Isolated`.
3. Select a local model in the app. If a service is still starting, wait for it to load and refresh the list.

The following commands assume a source checkout with the Python environment active. For an installed build replace `python -m aether` with `aether-base`, `aether-full` or `./Aether/Aether` and keep the flags. Choose just one of `--offline` and `--isolated`. Isolation already includes the permission lock.

### Use a downloaded GGUF with llama.cpp

```sh
python -m aether --isolated
```

For a source checkout without a bundled runtime, install `llama-server` on your executable search path first. Launch a locally stored model from the model library. Its server inherits the private network automatically.

### Start a private Ollama service

```sh
python -m aether --isolated --isolated-ollama
```

The launcher checks `/usr/local/bin/ollama`, `/usr/bin/ollama` and `~/.local/bin/ollama`. It starts `ollama serve` on private loopback port 11434 and sets `OLLAMA_NO_CLOUD=1`. The model library must be readable by your account. If the usual Ollama daemon runs under a separate user, set `OLLAMA_MODELS` to a trusted local directory containing the models you prepared for this account. Avoid running concurrent writers on the same library.

### Start private ComfyUI and Ollama services together

```sh
python -m aether --isolated --isolated-ollama \
  --isolated-comfy "$HOME/ComfyUI" \
  --comfy-python "$HOME/ComfyUI/.venv/bin/python"
```

Omit `--isolated-ollama` for ComfyUI alone. The ComfyUI directory must contain a trusted installation with `main.py`. If you omit `--comfy-python`, the launcher tries `.venv/bin/python` then `venv/bin/python` under that directory. The interpreter must already have all required packages.

Choose **Standard · 127.0.0.1:8188** for ComfyUI in Studio. The managed service uses private loopback port 8188. The separate ComfyUI Desktop connection on port 8000 is unavailable in isolated mode. See [generation setup](generation.md) for the normal and permission-locked modes.

The launcher supplies the model library’s generated `aether_paths.yaml`. It requests that ComfyUI disable browser launch, all custom nodes, API nodes and metadata embedding. Confirm the installed version supports `--disable-auto-launch`, `--disable-all-custom-nodes`, `--disable-api-nodes`, `--disable-metadata` and `--extra-model-paths-config` before use. Outputs, logs, recent prompts and temporary files may still be saved by local runtimes. Check their storage policies.

## What happens at Linux startup

Aether refuses to enter this mode as root, with existing sockets or after threads have started. In a fresh process it creates private Linux user and network namespaces, maps your existing non-root user and group IDs, and brings up only the new loopback device. It drops namespace capabilities, prevents privilege gains through executable files and checks that an internal TCP connection works. It checks IPv4 and IPv6 routing to documentation addresses without transmitting packets. If setup or checks fail, launch stops. No host firewall, interface, routing table or system-wide namespace setting is changed.

A host process listening at `127.0.0.1` is outside this namespace. Ollama or ComfyUI already running elsewhere and a separately launched LM Studio instance cannot be reached from it. Launch the supported services inside Aether using the flags above. They receive a restricted environment and discard their console output. Shutdown requests termination of the managed process groups. After an abrupt crash a surviving child retains its isolated network until it exits.

## Linux troubleshooting

- **Namespace or mapping failure.** Some distributions, containers and enterprise policies block user namespaces or make `/proc` read-only. Keep those protections intact. Use a compatible Linux machine or a virtual machine with all network adapters disconnected.
- **Inherited sockets or multiple threads.** Try a fresh terminal process outside an IDE or service manager. Existing sockets could otherwise retain access to their original network.
- **Service unavailable.** Verify model files and dependencies are installed locally, GPU resources are available, and the runtime uses a supported version. Aether refuses world-writable launcher paths, including paths under shared temporary directories. Keep installations in a trusted location that other users cannot change.
- **Embedded UI fails.** The Linux desktop must support Qt WebEngine's own sandbox. Aether clears inherited Chromium flags, sandbox overrides and remote debugging settings for an isolated launch. Use a supported desktop configuration with the renderer sandbox enabled.

## Linux security limits

This is **network isolation for a trusted app and its descendants**. Files, devices, local desktop services and filesystem-based Unix sockets can still be shared with the host. Another program could copy a saved output, perform a lookup or relay data on behalf of a local process. A deceptive workflow or executable can still harm files accessible to your user. Only load runtimes and model files you trust, and keep installation directories private.

For untrusted code or stricter confidentiality, use a dedicated offline machine or a VM with all network adapters removed. Disable shared folders, guest clipboard synchronization and other host integration. An offline application permission by itself cannot isolate a separately running provider.

## Verify on Linux

An installed application can check startup in a private namespace with a temporary profile. Run `aether-base --isolated --check`, `aether-full --isolated --check` or `./Aether-Isolated --check`. The check exits automatically.

Developers can run the optional kernel test from a complete Git checkout as an ordinary user. [Release packages](install.md) exclude the test suite.

```sh
AETHER_TEST_NETNS=1 python -m unittest tests.test_isolation -v
```

This test uses a temporary child process. It binds the same port independently on host and private loopback, checks namespace identity, verifies the capability drop and route restrictions, and launches a synthetic service that talks to the private listener. It also verifies that shutdown stops that service. It requires no model downloads, credentials or external requests.

## Windows Sandbox

The optional helper writes a plain XML profile. It neither enables Windows features nor opens a virtual machine. Use a supported Windows PC, for example Windows 11 Pro, Enterprise or Education with hardware virtualization and [Windows Sandbox](https://learn.microsoft.com/windows/security/application-security/application-isolation/windows-sandbox/) already available. Windows Home users can use a disconnected VM.

1. [Check the Windows installer](install.md#verify-the-download) and install your edition. Open the folder containing `AetherSandbox.exe` and the `Aether` subdirectory. For the default installer this is `%LOCALAPPDATA%\Programs\Aether Base` or `%LOCALAPPDATA%\Programs\Aether Full`. Keep the installation on a fixed local drive. The `Aether` directory itself should contain just `Aether.exe` and `_internal`, including `_internal\runtime\llama-server.exe`.
2. Use the regular app to prepare a small chat GGUF, a standalone image checkpoint supported by the on-device renderer, or both in a dedicated library, then close the app. ComfyUI-only workflows require a separate environment. A library with only the files you need saves startup time and disk space.
3. From the folder containing the helper, use PowerShell to generate a new profile.

```powershell
.\AetherSandbox.exe --app .\Aether --models "$env:USERPROFILE\.aether\models" --memory-mb 8192 --output .\Aether.wsb
```

From a source checkout with Python 3.11 or newer, the standalone helper has the same options. Point it at the `Aether` folder containing the installed Windows executable.

```powershell
py -3 .\scripts\windows_sandbox.py --app "$env:LOCALAPPDATA\Programs\Aether Base\Aether" --models "$env:USERPROFILE\.aether\models" --output .\Aether.wsb
```

The default `--workload chat` copies GGUF chat weights. For CPU image rendering choose `--workload image` or `--workload both`. For example, if you have enough memory for a 12 GiB guest and your host, run

```powershell
.\AetherSandbox.exe --app .\Aether --models "$env:USERPROFILE\.aether\models" --workload image --memory-mb 12288 --output .\AetherImage.wsb
```

To include LoRAs and VAEs, add `--image-extras` to an image or both workload. This explicitly maps each nonempty `loras` and `vae` folder read-only and copies **all** its SafeTensors files into the guest. Use dedicated folders with only the files you want to share. Aether checks downloaded components against their stored hashes and validates selected local component files before rendering. Local additions have no publisher hash. Without this switch the component folders remain unmapped.

Omit `--models` and use the default workload to inspect the interface in an empty guest. The helper refuses to overwrite an existing profile. Save the profile outside both the app and model folders. Use a local directory free of shortcuts, junctions, symbolic links, hard links and cloud sync placeholders.

4. **Inspect the file in a text editor** before opening it with Windows Sandbox. Check that `Networking`, `ClipboardRedirection`, `AudioInput`, `VideoInput`, `PrinterRedirection` and `VGpu` each say `Disable`. Every mapped folder should say `ReadOnly` is `true`. The launch command should use only fixed guest paths and include `--offline`.
5. Open the verified `.wsb` file with Windows Sandbox. Wait for the guest to copy the models and launch Aether. Start a GGUF from the model library or choose the image checkpoint in Create studio. The app displays its offline permission lock. Windows Sandbox enforces the separate network boundary. Closing the sandbox discards the guest session, including generated files.

### Missing Visual C++ runtime in the guest

A fresh sandbox can lack the Microsoft Visual C++ runtime even if the host already has it. Aether’s bundled x64 engines require the [Microsoft Visual C++ v14 Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) for x64, version 14.44 or later. If a missing DLL prevents startup or **Model library → Hardware** reports a missing runtime, keep guest networking disabled.

1. On the host, get [vc_redist.x64.exe from Microsoft](https://aka.ms/vc14/vc_redist.x64.exe). Put that single file in a new, dedicated local folder separate from the app, model library and profile. Open **Properties → Digital Signatures** and confirm a valid Microsoft Corporation signature before continuing.
2. Generate a new profile with the same options and add `--vc-redist-dir "C:\AetherPrerequisite"` using your dedicated folder. The helper checks the filename and file layout. You must verify the publisher yourself.
3. Inspect the extra read-only mapping to `C:\AetherRedist`. The guest shows instructions and pauses before launching Aether. Open that folder in the **guest**, verify the publisher and run the Microsoft installer there. Once installation finishes, return to the paused command window and press a key. The guest checks for the required runtime files before starting Aether.

The helper and profile never execute or download the installer. The mapped folder stays visible to the guest. Keep it dedicated to this one file. Repeat the guest installation when starting a new disposable session.

### What the guest can read

The app folder is mapped read-only as `C:\AetherApp`. With `--models`, read-only mappings expose the library's **entire** `.index` and the selected weights folders. Chat maps `gguf`, image maps `checkpoints` and both maps the two folders. Use a separate library with only your chosen files. The index can reveal metadata about other installed models. The image option requires a dedicated checkpoints folder containing only image checkpoints. A fixed guest command copies the metadata and selected weights to `C:\AetherData`, where Aether can create temporary files without modifying the host library. Aether checks the hash of each selected managed file before starting chat or rendering an image.

The helper checks layout, paths, metadata consistency, sizes and basic file signatures. These checks cannot authenticate a publisher or certify a model. Mappings remain live. Recheck the folders before every session and regenerate the profile after moving or changing them. The profile reveals local paths, so keep it private. Never add credentials or sensitive files to mapped directories.

### Memory, disk and feature limits

- The profile defaults to 8,192 MB. Leave several GiB for the host. A starting estimate for the guest is the largest model's file size plus at least 25% for runtime buffers and another 3–4 GiB for Windows and the UI. Larger context sizes and some models require more.
- The guest needs disk space for a complete copy of **all** mapped model files, runtime data and working space. The helper prints the combined size and the largest model size. Insufficient guest space or RAM can prevent launch or model loading.
- The guest uses CPU inference with virtual GPU access disabled. The profile omits host Ollama, LM Studio and ComfyUI installations. Use a separate disconnected VM for advanced media workflows or to retain generated outputs after shutdown.
- Device and clipboard redirection are limited. Keep host and guest updated. For stronger separation, use a disconnected machine or a guest with all host integrations removed.

## macOS and other disconnected VMs

Aether’s `--isolated` command requires Linux. For a network boundary on a Mac, use a trusted virtualization product that supports the guest and CPU architecture you need. For example, an Apple silicon Mac can run a compatible macOS guest. The universal desktop supports Intel and Apple silicon. Its bundled chat and image engines require Apple silicon, and its image engine needs macOS 26 or later. Match your guest to the [installation requirements](install.md#macos).

1. Prepare trusted installers and models separately. Use an offline installation image or a read-only virtual disk to import only the files needed by the guest.
2. With the VM powered off, remove every virtual network adapter, including shared, bridged and host-only interfaces. Disable shared folders, synchronized clipboard, drag and drop, camera, microphone and USB passthrough.
3. Boot the guest and confirm there is no external network interface or default route. Copy the tools and model library into guest-local storage and detach the transfer disk.
4. Run Aether with `--offline` and start any required local providers **inside the same guest**. Verify model fit against the guest's allocated RAM and devices. GPU acceleration may be unavailable.
5. Protect or discard the virtual disk and snapshots after use. They can retain prompts, outputs and model caches.
