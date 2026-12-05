# Vajin – Persian AI Voice Studio

**Give words a voice.**

[راهنمای کامل فارسی](README.fa.md) · [Security](SECURITY.md)

Vajin generates Persian speech locally with Chatterbox Persian Expressive V2.5. The browser interface supports reference voices, generation history, and WAV/MP3 exports. In **Paragraph narration**, separate paragraphs with blank lines, generate each section, and download the complete narration as one WAV file. The editor accepts up to 2,000 characters.

> **0.1.4** is the current stable release. CPU speech generation was verified on Apple Silicon and Windows x64 during beta testing. MPS speech generation was also verified on a Mac with Apple Silicon. CUDA is optional for compatible NVIDIA GPUs and requires a CUDA-enabled PyTorch installation. It is not available on Apple Silicon and has not been verified with Vajin.

## Install

1. Download `Vajin-v0.1.4.zip` from the [release notes](https://github.com/mahandevix/vajin/releases/tag/v0.1.4) and extract it. The archive includes the built interface. `SHA256SUMS.txt` is available on the same release page.
2. In the extracted folder, open `start.command` on macOS or `start.bat` on Windows. If Finder cannot open the script, run `bash start.command` in Terminal from that folder.
3. The browser opens at [127.0.0.1:8000](http://127.0.0.1:8000). In **Setup**, install the engine dependencies, download the **3.21 GB** model and select **Test the engine**.

Vajin reuses Python **3.11 or 3.12** when available. Otherwise, the first launch downloads a private copy of Python into the Vajin folder (about 27 MB on macOS, 49 MB on Windows x64).

Allow about **6 GB** free on macOS and **7 GB** on Windows for setup and model files. Setup needs internet access. Generation runs on the device. Local data persists when you replace the application folder.

## Stop and restart Vajin

In **Settings → Stop server**, you can stop Vajin and open Terminal on macOS or PowerShell on Windows from the confirmation dialog. After shutdown, select **Copy command**, paste the command into that window, and press Enter. The command includes the full path to Vajin.

When updating Vajin, stop the running copy before launching it from the new folder.

## Development

In `frontend`, run `npm install` and `npm run build` with Node 22.12 or later. Run `python scripts/launcher.py setup --install-only` to prepare the web environment, then `python scripts/launcher.py smoke` to start the server, check the built UI and stop it. Install `backend/requirements.txt` and `httpx2` in a test environment to run `python -m unittest discover -s tests -v`.

Web dependencies live in `.venv-web`. The engine uses `.venv`, which allows existing installations to reuse their engine packages. For release builds, run `python scripts/package.py Vajin-v0.1.4.zip` after building the frontend.

### Experimental voice calibration

Build the frontend from this branch and start Vajin from this checkout. To keep test uploads, profiles, and output separate from your regular Vajin data, run these commands from the branch root:

```bash
export PVS_DATA_DIR="$PWD/.qa-data" PVS_PORT=18014
./start.command
```

```powershell
$env:PVS_DATA_DIR = Join-Path (Get-Location) '.qa-data'
$env:PVS_PORT = '18014'
.\start.bat
```

In **Setup**, prepare the regular Vajin engine and model. Keep the environment variables above when downloading the optional local scoring models. On macOS:

```bash
.venv/bin/python -m pip install -r backend/requirements-fidelity.txt
.venv/bin/python -m backend.fidelity_metrics
```

On Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-fidelity.txt
.\.venv\Scripts\python.exe -m backend.fidelity_metrics
```

Open **Voices → Experimental voice calibration** on a profile. For the clearest comparison, add a second recording of the same speaker under its own profile and select it for evaluation. Generate comparison samples, audition them, and save the preferred sample for the voice. The chosen clip and settings become that voice’s defaults in Studio. The original can be restored from the same panel. With the optional models unavailable, the panel still generates samples for manual selection.

After saving a calibration sample, open **Compare calibration and expression tags** on the same profile. Enter the words from the audible excerpt or use local transcription to start the script. Review the text and edit the suggested expression and pause tags. **Generate comparison reads** compares original settings, the saved calibration, and the same calibration with tags. When an edit differs from the suggested delivery, Vajin also includes a read with the suggested tags if they change the calibrated delivery. The comparison keeps your listening preference alongside the audio.

[Model integration](docs/model-integration.md) · [OpenAPI documentation](http://127.0.0.1:8000/docs) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [MIT license](LICENSE)
