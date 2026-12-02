# Vajin – Persian AI Voice Studio

**Give words a voice.**

[راهنمای کامل فارسی](README.fa.md) · [Security](SECURITY.md)

Vajin generates Persian speech locally with Chatterbox Persian Expressive V2.5. The browser interface supports reference voices, generation history, and WAV/MP3 exports.

> **0.1.1-beta.1** is a public beta. Persian speech generation on Apple Silicon CPU is verified. The published ZIP passed clean installation, model download and CPU speech generation on [Windows Server 2022 x64](https://github.com/mahandevix/vajin/actions/runs/46773633304). A manual installation on desktop Windows was also successful. MPS and CUDA still need verification.

## Install

1. Download `PersianVoiceStudio-v0.1.1-beta.1.zip` from the [release notes](https://github.com/mahandevix/vajin/releases/tag/v0.1.1-beta.1) and extract it. This published beta uses the former archive name and includes the built interface.
2. Install compatible Python **3.11 or 3.12** if needed. [Official Python 3.12.10 installers](https://www.python.org/downloads/release/python-31210/) include macOS Universal 2 and Windows x64 builds. On Windows, enable the Python Launcher.
3. On macOS, run `setup.command` or `bash setup.command` from the extracted directory. On Windows, run `setup.bat`.
4. The browser opens at [127.0.0.1:8000](http://127.0.0.1:8000). In **Setup**, install the engine dependencies, download the **3.21 GB** model and select **Test the engine**.

Allow about **6 GB** free on macOS and **7 GB** on Windows for setup and model files. Setup needs internet access. Generation runs on the device. Run `start.command` or `start.bat` on later launches. Stop from Settings or the platform stop script. Local data persists when you replace the application folder.

## Development

In `frontend`, run `npm install` and `npm run build` with Node 22.12 or later. Run `python scripts/launcher.py setup --install-only` to prepare the web environment, then `python scripts/launcher.py smoke` to start the server, check the built UI and stop it. Install `backend/requirements.txt` and `httpx2` in a test environment to run `python -m unittest discover -s tests -v`.

Web dependencies live in `.venv-web`. The engine uses `.venv`, which allows existing installations to reuse their engine packages. For release builds, run `python scripts/package.py Vajin-v0.1.1-beta.1.zip` after building the frontend.

[Model integration](docs/model-integration.md) · [OpenAPI documentation](http://127.0.0.1:8000/docs) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [MIT license](LICENSE)
