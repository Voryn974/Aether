# Components and notices

Aether's desktop shell, interface, artwork, provider adapters, job manager, hardware estimates, model library and isolation code were written for this project. Aether does not include another assistant’s interface, a copy of ComfyUI or SwarmUI, or any chat or image generation weights. External engines and libraries are separate third-party dependencies.

| Component | Use | Terms and source |
| --- | --- | --- |
| CPython | Application runtime | [PSF terms](notices/Python.txt), [source](https://www.python.org/downloads/source/) |
| PySide6, Shiboken6 and Qt | Desktop widgets, private WebEngine renderer | [Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html), [Qt sources](https://download.qt.io/official_releases/qt/6.12/6.12.1/), [Qt for Python sources](https://download.qt.io/official_releases/QtForPython/pyside6/), [LGPL 3](notices/LGPL-3.txt) and [GPL 3](notices/GPL-3.txt) |
| Qt WebEngine and Chromium | Displaying bundled assets | [Qt WebEngine licensing and Chromium third-party notices](https://doc.qt.io/qt-6/qtwebengine-licensing.html) |
| PyNaCl and libsodium | Authenticated local profile storage and password-based key derivation | [PyNaCl license](notices/pynacl.txt), [libsodium license](notices/libsodium.txt), [source](https://github.com/pyca/pynacl) |
| cffi and pycparser | Bindings for local profile protection | [cffi license](notices/cffi.txt), [pycparser license](notices/pycparser.txt) |
| psutil | Local system readings | [BSD 3-Clause](notices/psutil.txt), [source](https://github.com/giampaolo/psutil) |
| Manrope, Latin variable font | Local typography | [SIL OFL 1.1](notices/Manrope.txt), from @fontsource-variable/manrope 6.0.0 |
| Inno Setup 7.1.1 | Windows installer | [Jordan Russell and Martijn Laan, installer terms](https://github.com/jrsoftware/issrc/blob/is-7_1_1/license.txt) |
| Microsoft Visual C++ v14 Redistributable | Windows x64 engine prerequisite, version 14.44 or later. The redistributable installer is obtained separately. | [Microsoft download instructions and supported versions](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) |
| PyInstaller | Native desktop packaging | [Terms and bootloader exception](notices/PyInstaller.txt) |
| llama.cpp b13743 | Optional local chat executable | [MIT](notices/llama.cpp.txt), [release](https://github.com/ggml-org/llama.cpp/releases/tag/b13743) |
| stable-diffusion.cpp 400a530 | Optional local image executable | [MIT and associated component notices in the engine archive](https://github.com/leejet/stable-diffusion.cpp/releases/tag/master-1352-400a530) |

<!-- full:start -->
## English OCR and nutrition in Full

- [Tesseract](https://github.com/tesseract-ocr/tesseract) and its [English tessdata_fast file](https://github.com/tesseract-ocr/tessdata_fast/blob/main/eng.traineddata) use the [Apache 2.0 license](notices/OCR-Apache-2.0.txt). Tesseract copyright includes Hewlett-Packard 1988–1995 and Google 2006–2022. The Linux OCR wheel includes Tesseract 5.5.4. The bundled language file has SHA-256 `7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2`.
- [tesserocr 2.13.0](https://pypi.org/project/tesserocr/2.13.0/) provides Python bindings under the [MIT license](notices/OCR-tesserocr.txt). The Linux wheel includes [Leptonica](https://github.com/DanBloomberg/leptonica) and its [license notice](notices/OCR-Leptonica.txt). Native dependency sets vary between systems.
- The Linux OCR wheel also links to image codecs. Supplementary Debian copyright files are provided for [JPEG](notices/OCR-libjpeg62-turbo.txt), [PNG](notices/OCR-libpng16-16t64.txt), [WebP](notices/OCR-libwebp7.txt), [TIFF](notices/OCR-libtiff6.txt) and [JBIG-KIT](notices/OCR-libjbig0.txt), including [GPL 2](notices/OCR-GPL-2.txt). These inventories can cover different versions from those in the wheel. Review the exact platform libraries and corresponding source obligations before redistributing the desktop package.
- Selected public-domain numbers from [USDA FoodData Central](https://fdc.nal.usda.gov/) support offline portion estimates. See [sources and calculations](docs/nutrition.md). Apple HealthKit and Android Health Connect have separate platform and distribution terms.
<!-- full:end -->

## Desktop distribution

The [installation guide](docs/install.md) describes the available packages. Find this file and the accompanying `notices/` folder at the following locations.

| Platform | Location |
| --- | --- |
| Windows | The installation folder alongside `AetherSandbox.exe` |
| Mac | Use **Show Package Contents** on the installed app, then open `Contents/Resources/Aether Documents` |
| Linux | `/opt/aether-base`, `/opt/aether-full` or the top level of the extracted portable folder |

Desktop builds include upstream Qt for Python component inventories where available under `notices/`. On Debian-based build hosts the packager also collects copyright notices and source-package versions for matching system libraries in `notices/debian/`. Use the versions listed in `packages.txt` to find the corresponding source through [Ubuntu Packages](https://packages.ubuntu.com/) or the [Debian source archive](https://sources.debian.org/). These inventories describe the upstream packages, which can contain additional components.

The desktop build uses dynamically loaded, replaceable Qt libraries. You may replace those libraries with compatible modified versions and reverse engineer as necessary to debug your modifications. The source and [build recipe](docs/build.md) are available separately. The universal Mac desktop combines native Intel and Apple silicon components from pinned wheels. Its separately bundled engines are Apple silicon only.

For a platform release, retain the associated notices and make the corresponding library sources available as their licenses require. Check license and signing requirements on each target before redistributing binaries. Do not add model weights to a release without reviewing the model's own terms.

Ollama, LM Studio, ComfyUI, eSpeak NG and platform speech engines are optional user-managed installations. Cloud provider services and model licenses have independent terms. Aether is unaffiliated with the providers.
