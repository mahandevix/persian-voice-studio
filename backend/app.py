import asyncio
import io
import json
import os
import platform
import secrets
import shlex
import shutil
import subprocess
import sys
import wave
from contextlib import ExitStack, asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from .jobs import Generator
from .models import Provisioner
from .pronunciation import WORD, apply_pronunciations, word_key
from .runtime import ENGINE_PYTHON, Runtime, installation_details
from .storage import Storage, data_directory
from .version import APP_VERSION

ROOT = Path(__file__).resolve().parents[1]
PORT = int(os.environ.get("PVS_PORT", "8000"))
ORIGIN = f"http://127.0.0.1:{PORT}"
TOKEN = secrets.token_urlsafe(32)
VOICE_LIMIT = 25 * 1024 * 1024
CSP = ("default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
       "form-action 'self'; media-src 'self' blob:; img-src 'self' data:")
TEXT_LIMIT = 100_000


class Install(BaseModel):
    directory: str | None = Field(default=None, max_length=4096)


class Options(BaseModel):
    exaggeration: float = Field(0.55, ge=0.25, le=0.70)
    temperature: float = Field(0.60, ge=0.1, le=1)
    cfg_weight: float = Field(0.50, ge=0, le=1)
    repetition_penalty: float = Field(1.6, ge=1, le=3)
    seed: int | None = Field(None, ge=0, le=4294967295)


class Generate(BaseModel):
    text: str = Field(min_length=1, max_length=TEXT_LIMIT)
    voice_id: UUID | None = None
    options: Options = Field(default_factory=Options)


class NarrationExport(BaseModel):
    clips: list[UUID] = Field(min_length=1, max_length=256)


class Preferences(BaseModel):
    language: str = Field(pattern=r"^(fa|en)$")
    theme: str = Field(pattern=r"^(system|dark|light)$")
    device: str = Field(pattern=r"^(auto|cpu|mps|cuda)$")


class VoiceInfo(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=400)


class CalibrateVoice(BaseModel):
    evaluation_voice_id: UUID | None = None


class ApplyCalibration(BaseModel):
    run: UUID
    candidate: int = Field(ge=0, le=5)


class ComparisonText(BaseModel):
    text: str = Field(min_length=1, max_length=180)


class ComparisonSegment(ComparisonText):
    expression: Literal["calm", "neutral", "expressive", "angry"]
    pause_ms: int = Field(ge=0, le=900)


class CompareVoice(BaseModel):
    segments: list[ComparisonSegment] = Field(min_length=1, max_length=3)
    interval: tuple[float, float]


ComparisonVariant = Literal["baseline", "calibrated", "suggested", "tagged"]


class ComparisonChoice(BaseModel):
    run: UUID
    variant: ComparisonVariant


class Pronunciation(BaseModel):
    word: str = Field(min_length=1, max_length=80)
    pronunciation: str = Field(min_length=1, max_length=120)


class StopOptions(BaseModel):
    open_terminal: bool = False


def restart_command(system: str, data: Path) -> str:
    overrides = {}
    if PORT != 8000:
        overrides["PVS_PORT"] = str(PORT)
    if os.environ.get("PVS_DATA_DIR"):
        overrides["PVS_DATA_DIR"] = str(data)
    if system == "Windows":
        quotes = str.maketrans({char: char * 2 for char in "'‘’‚‛"})
        commands = [f"Set-Location -LiteralPath '{str(ROOT).translate(quotes)}' -ErrorAction Stop"]
        for key, value in overrides.items():
            commands.append(f"$env:{key} = '{value.translate(quotes)}'")
        commands.append(r".\start.bat")
        return "& { " + "; ".join(commands) + " }"
    environment = "".join(f"{key}={shlex.quote(value)} " for key, value in overrides.items())
    path = shlex.quote(str(ROOT / "start.command"))
    return f"{environment}/bin/bash {path}"


def open_restart_terminal(system: str) -> bool:
    try:
        if system == "Darwin":
            result = subprocess.run(
                ["/usr/bin/open", "-b", "com.apple.Terminal", str(ROOT)], timeout=5,
            )
            return result.returncode == 0
        if system == "Windows":
            powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            subprocess.Popen([str(powershell), "-NoLogo", "-NoProfile"], cwd=ROOT,
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
            return True
    except (OSError, KeyError, subprocess.TimeoutExpired):
        pass
    return False


def create_app(request_shutdown=None):
    pending = Storage(data_directory())
    model = Provisioner(pending.path / "models")
    generator = Generator(model, pending)
    runtime = Runtime()
    runtime_installation = installation_details()

    @asynccontextmanager
    async def lifespan(app):
        model.start("validate")
        runtime.start()
        yield
        model.cancel.set()
        generator.stop()

    app = FastAPI(title="Vajin – Persian AI Voice Studio", version=APP_VERSION, lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if request.headers.get("host") not in {f"127.0.0.1:{PORT}", "127.0.0.1"}:
            return PlainTextResponse("Invalid host", 400)
        origin = request.headers.get("origin")
        remote = request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}
        if remote or (origin and origin != ORIGIN):
            return PlainTextResponse("Cross-origin requests are blocked", 403)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            token = request.headers.get("x-studio-token", "")
            if not secrets.compare_digest(token.encode(), TOKEN.encode()):
                return PlainTextResponse("Invalid local session token", 403)
            length = request.headers.get("content-length", "0")
            if request.headers.get("transfer-encoding") or not length.isascii() or not length.isdecimal():
                return PlainTextResponse("A valid Content-Length is required", 411)
            limit = VOICE_LIMIT + 1024 * 1024 if request.url.path == "/api/voices" else 1024 * 1024
            if len(length) > 10 or int(length) > limit:
                return JSONResponse({"detail": "Request is too large."}, status_code=413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = CSP
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def preferences():
        return pending.get("settings", "preferences") or {"language": "fa", "theme": "system", "device": "auto"}

    def device():
        devices = runtime.job["devices"]
        selected = preferences()["device"]
        if selected == "auto":
            # Use CPU unless an accelerator has passed the real synthesis test.
            candidate = generator.job.get("device")
            return candidate if generator.job.get("checked") and candidate in devices else "cpu"
        if selected not in devices:
            raise HTTPException(409, f"{selected.upper()} is not currently available.")
        return selected

    def get_item(kind, key):
        item = pending.get(kind, key.hex)
        if item is None:
            raise HTTPException(404, "Item not found.")
        return item

    @app.get("/docs", include_in_schema=False)
    def docs():
        return HTMLResponse('<!doctype html><meta charset="utf-8"><title>Vajin API</title>'
                            '<h1>Vajin API</h1><p><a href="/openapi.json">OpenAPI schema</a></p>')

    @app.get("/api/health")
    def health():
        return {"app": "persian-voice-studio", "version": app.version}

    @app.get("/api/status")
    def status():
        model_status = model.status()
        runtime_status = runtime.job
        if model_status["job"]["state"] == "validate" or runtime_status["state"] in {"idle", "checking"}:
            startup_page = None
        else:
            startup_page = "studio" if model_status["ready"] and runtime_status["state"] == "ready" else "setup"
        return {"token": TOKEN, "model": model_status, "runtime": runtime_status,
                "startup_page": startup_page, "runtime_installation": runtime_installation,
                "generation": generator.job, "calibration": generator.calibration, "active_device": generator.device,
                "preferences": preferences(), "platform": f"{platform.system()} {platform.machine()}",
                "python": platform.python_version(), "data": str(pending.path), "version": app.version}

    @app.post("/api/runtime")
    def install_runtime():
        if sys.prefix == sys.base_prefix:
            raise HTTPException(409, "Run the platform setup script to create the isolated Python environment.")
        try:
            runtime.start(install=True)
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from error
        return runtime.job

    @app.post("/api/model")
    def install_model(body: Install):
        path = Path(body.directory).expanduser() if body.directory else None
        if path is not None and (not path.is_absolute() or not path.is_dir()):
            raise HTTPException(422, "Enter the absolute path of the folder containing the downloaded files.")
        if generator.active:
            raise HTTPException(409, "Wait for generation to finish.")
        try:
            model.start("install", path)
            generator.stop()
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from error
        return model.job

    @app.post("/api/model/validate")
    def validate():
        try:
            model.start("validate")
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from error
        return model.job

    @app.post("/api/model/cancel")
    def cancel_download():
        model.cancel.set()
        return {"ok": True}

    def start_generation(job, check=False, calibration=False):
        if not model.status()["ready"] or runtime.job["state"] != "ready":
            raise HTTPException(409, "Finish installing the runtime and model first.")
        if model.job["state"] == "install":
            raise HTTPException(409, "Wait for the model installation to finish.")
        try:
            data = {**job, "device": device()}
            if calibration:
                return generator.start(data, calibration=True)
            return generator.start(data, check=check)
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from error

    @app.post("/api/model/test")
    def test_model():
        return start_generation({}, check=True)

    @app.post("/api/generate")
    def generate(body: Generate):
        text = body.text.strip()
        if not text:
            raise HTTPException(422, "Enter text to synthesize.")
        spoken_text = apply_pronunciations(text, pending.list("pronunciations"))
        if len(spoken_text) > TEXT_LIMIT:
            raise HTTPException(422, "The text exceeds the synthesis limit after applying pronunciations.")
        with generator.lock:
            voice = get_item("voices", body.voice_id) if body.voice_id else None
            profile = voice.get("fidelity") if voice else None
            options = body.options.model_dump()
            reference = pending.path / "voices" / f"{voice['id']}.wav" if voice else None
            if profile:
                options = {**profile["options"], **body.options.model_dump(exclude_unset=True)}
                if profile["file"]:
                    selected = pending.path / "fidelity" / voice["id"] / profile["file"]
                    if not selected.is_file():
                        raise HTTPException(409, "The selected reference clip is missing. Restore the original reference or recalibrate.")
                    reference = selected
            return start_generation({
                "text": text, "spoken_text": spoken_text, "options": options,
                "voice_id": voice["id"] if voice else None, "voice": voice["name"] if voice else None,
                "reference": str(reference) if reference else None,
            })

    @app.get("/api/pronunciations")
    def pronunciations():
        return pending.list("pronunciations")

    @app.post("/api/pronunciations")
    def save_pronunciation(body: Pronunciation):
        word = body.word.strip()
        pronunciation = body.pronunciation.strip()
        if not WORD.fullmatch(word) or not any(character.isalpha() for character in word):
            raise HTTPException(422, "Enter a single word.")
        if not pronunciation or len(pronunciation.splitlines()) != 1:
            raise HTTPException(422, "Enter a pronunciation on one line.")
        return pending.put("pronunciations", {
            "id": word_key(word), "word": word, "pronunciation": pronunciation,
        })

    @app.delete("/api/pronunciations/{key}")
    def delete_pronunciation(key: str):
        pending.delete("pronunciations", key)
        return {"ok": True}

    @app.post("/api/generate/cancel")
    @app.post("/api/model/unload")
    def cancel_generation():
        return generator.stop()

    @app.get("/api/voices")
    def voices():
        return pending.list("voices")

    @app.post("/api/voices")
    async def create_voice(name: str = Form(max_length=80), description: str = Form(default="", max_length=400),
                           consent: bool = Form(), audio: UploadFile = File()):
        if not consent or not name.strip():
            raise HTTPException(422, {"code": "voice_form", "message": "Enter a voice name and confirm permission to use this recording."})
        if Path(audio.filename or "").suffix.lower() not in {".wav", ".mp3", ".flac", ".ogg"}:
            raise HTTPException(415, "Choose a WAV, MP3, FLAC, or OGG recording.")
        if runtime.job["state"] != "ready":
            raise HTTPException(409, "Install the audio runtime first.")
        import numpy as np
        import soundfile as sf
        key = uuid4().hex
        raw = pending.path / "tmp" / key
        path = pending.path / "voices" / f"{key}.wav"
        original = pending.path / "voices" / f"{key}.original"
        saved = False
        try:
            size = 0
            with raw.open("wb") as file:
                while block := await audio.read(1024 * 1024):
                    size += len(block)
                    if size > VOICE_LIMIT:
                        raise HTTPException(413, "Reference audio must be 25 MB or smaller.")
                    file.write(block)
            def convert():
                with sf.SoundFile(raw) as stream:
                    duration = len(stream) / stream.samplerate
                    if not 5 <= duration <= 30:
                        raise HTTPException(422, {
                            "code": "voice_duration", "seconds": duration,
                            "message": f"The recording is {duration:.2f} seconds. Choose a 5–30 second recording.",
                        })
                    if not 8000 <= stream.samplerate <= 96000 or stream.channels > 8:
                        raise HTTPException(422, {
                            "code": "voice_format",
                            "message": "Use a recording at 8–96 kHz with up to 8 channels.",
                        })
                    waveform = stream.read(dtype="float32", always_2d=True).mean(axis=1)
                    if not np.isfinite(waveform).all():
                        raise HTTPException(422, {"code": "voice_decode", "message": "The recording contains invalid audio samples."})
                    if not (abs(waveform) > 0.001).any():
                        raise HTTPException(422, {"code": "voice_silent", "message": "The recording is silent."})
                    sf.write(path, waveform, stream.samplerate, format="WAV", subtype="PCM_16")
                return duration
            duration = await asyncio.to_thread(convert)
            raw.replace(original)
            item = pending.put("voices", {"id": key, "name": name.strip(), "description": description.strip(),
                                          "duration": duration, "original_extension": Path(audio.filename).suffix.lower()})
            saved = True
            return item
        except sf.LibsndfileError as error:
            raise HTTPException(422, {"code": "voice_decode", "message": "This audio file could not be decoded."}) from error
        finally:
            raw.unlink(missing_ok=True)
            if not saved:
                path.unlink(missing_ok=True)
                original.unlink(missing_ok=True)

    @app.put("/api/voices/{key}")
    def edit_voice(key: UUID, info: VoiceInfo):
        if not info.name.strip():
            raise HTTPException(422, "Enter a voice name.")
        with generator.lock:
            item = get_item("voices", key)
            return pending.put("voices", {**item, "name": info.name.strip(), "description": info.description.strip()})

    @app.get("/api/voices/{key}/audio")
    def voice_audio(key: UUID):
        get_item("voices", key)
        return FileResponse(pending.path / "voices" / f"{key.hex}.wav", media_type="audio/wav")

    @app.get("/api/voices/{key}/original")
    def voice_original(key: UUID):
        item = get_item("voices", key)
        path = pending.path / "voices" / f"{key.hex}.original"
        if not path.is_file():
            path = pending.path / "voices" / f"{key.hex}.wav"
        extension = item.get("original_extension", ".wav") if path.suffix == ".original" else ".wav"
        return FileResponse(path, filename=f"{key.hex}{extension}")

    @app.get("/api/voices/{key}/fidelity")
    def voice_fidelity(key: UUID):
        from .reference_audio import analyze, read_reference

        get_item("voices", key)
        try:
            quality = analyze(*read_reference(pending.path / "voices" / f"{key.hex}.wav"))[0]
        except (OSError, RuntimeError, ValueError) as error:
            raise HTTPException(422, "The reference recording could not be analyzed.") from error
        return {"quality": quality, "result": pending.get("calibration", key.hex)}

    @app.post("/api/voices/{key}/fidelity")
    def calibrate_voice(key: UUID, body: CalibrateVoice):
        with generator.lock:
            get_item("voices", key)
            evaluation = None
            if body.evaluation_voice_id:
                if body.evaluation_voice_id == key:
                    raise HTTPException(422, "Choose a separate recording of the same speaker.")
                other = get_item("voices", body.evaluation_voice_id)
                evaluation = pending.path / "voices" / f"{other['id']}.wav"
            baseline = Options().model_dump()
            conservative = Options(exaggeration=0.40, temperature=0.45, cfg_weight=0.45).model_dump()
            return start_generation({
                "voice_id": key.hex,
                "reference": pending.path / "voices" / f"{key.hex}.wav",
                "evaluation": evaluation,
                "scoring_models": pending.path / "models" / "fidelity",
                "embedding_cache": pending.path / "fidelity" / key.hex / "embeddings",
                "settings": {"default": baseline, "conservative": conservative},
            }, calibration=True)

    @app.post("/api/calibration/{job}/cancel")
    def cancel_calibration(job: UUID):
        return generator.stop(calibration_id=job.hex)

    @app.get("/api/voices/{key}/fidelity/{run}/samples/{sample}")
    def calibration_audio(key: UUID, run: UUID, sample: int):
        result = pending.get("calibration", key.hex)
        if not result or result["run"] != run.hex or not 0 <= sample < len(result["candidates"]):
            raise HTTPException(404, "Calibration sample not found.")
        path = pending.path / "fidelity" / key.hex / "runs" / run.hex / f"sample-{sample}.wav"
        if not path.is_file():
            raise HTTPException(404, "Calibration sample not found.")
        return FileResponse(path, media_type="audio/wav")

    @app.get("/api/voices/{key}/fidelity/reference")
    def selected_reference(key: UUID):
        item = get_item("voices", key)
        filename = (item.get("fidelity") or {}).get("file")
        path = (pending.path / "fidelity" / key.hex / filename if filename
                else pending.path / "voices" / f"{key.hex}.wav")
        if not path.is_file():
            raise HTTPException(404, "Reference clip not found.")
        return FileResponse(path, media_type="audio/wav")

    def comparison_source(key):
        from .prosody import reference_excerpt
        from .reference_audio import read_reference

        get_item("voices", key)
        path = pending.path / "voices" / f"{key.hex}.wav"
        result = pending.get("calibration", key.hex)
        try:
            audio, rate = read_reference(path)
            interval = reference_excerpt(audio, rate, result.get("held_out") if result else None)
        except (OSError, RuntimeError, ValueError) as error:
            raise HTTPException(422, "The reference recording could not be analyzed.") from error
        return path, audio, rate, interval

    @app.get("/api/voices/{key}/fidelity/comparison")
    def voice_comparison(key: UUID):
        get_item("voices", key)
        return pending.get("comparison", key.hex)

    @app.get("/api/voices/{key}/fidelity/comparison/reference")
    def comparison_reference(key: UUID):
        import soundfile as sf
        from .reference_audio import cut

        _, audio, rate, interval = comparison_source(key)
        wav = io.BytesIO()
        sf.write(wav, cut(audio, rate, interval), rate, format="WAV", subtype="PCM_16")
        return Response(wav.getvalue(), media_type="audio/wav")

    @app.post("/api/voices/{key}/fidelity/comparison/transcript")
    def comparison_transcript(key: UUID):
        path, _, _, interval = comparison_source(key)
        try:
            command = [str(ENGINE_PYTHON), "-m", "backend.voice_comparison", str(path),
                       str(pending.path / "models" / "fidelity"), *map(str, interval)]
            completed = subprocess.run(command, cwd=ROOT, timeout=60, capture_output=True,
                                       text=True, check=True, env={**os.environ, "HF_HUB_OFFLINE": "1"})
            transcript = json.loads(completed.stdout.splitlines()[-1])
        except (OSError, ValueError, IndexError, subprocess.SubprocessError) as error:
            raise HTTPException(409, "Local transcription is unavailable. Enter the excerpt text manually.") from error
        if not transcript.strip():
            raise HTTPException(422, "No speech was transcribed. Enter the excerpt text manually.")
        return {"text": transcript}

    @app.post("/api/voices/{key}/fidelity/comparison/plan")
    def comparison_plan(key: UUID, body: ComparisonText):
        from .prosody import split_passage, suggest_segments

        _, audio, rate, interval = comparison_source(key)
        parts = split_passage(body.text)
        if not parts or "[" in body.text or "]" in body.text or any(
            not any(char.isalpha() for char in part) for part in parts
        ):
            raise HTTPException(422, "Enter a short excerpt. Use the expression controls to set tags.")
        try:
            return {"interval": interval, "segments": suggest_segments(audio, rate, interval, parts)}
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/api/voices/{key}/fidelity/comparison")
    def compare_voice(key: UUID, body: CompareVoice):
        with generator.lock:
            voice = get_item("voices", key)
            profile = voice.get("fidelity")
            if not profile:
                raise HTTPException(409, "Save a calibrated sample for this voice first.")
            reference, _, _, interval = comparison_source(key)
            if tuple(interval) != body.interval:
                raise HTTPException(409, "The reference excerpt changed. Suggest tags again for the current excerpt.")
            selected = pending.path / "fidelity" / key.hex / profile["file"] if profile["file"] else reference
            if not selected.is_file():
                raise HTTPException(409, "The saved calibration clip is missing.")
            segments = [segment.model_dump() for segment in body.segments]
            segments[-1]["pause_ms"] = 0
            passage = " ".join(segment["text"].strip() for segment in segments)
            if len(passage) > 180 or "[" in passage or "]" in passage or any(
                not any(char.isalpha() for char in segment["text"]) for segment in segments
            ):
                raise HTTPException(422, "Use up to 180 characters of text and select the tags separately.")
            return start_generation({
                "comparison": True, "voice_id": key.hex, "reference": reference, "selected_reference": selected,
                "segments": segments, "interval": interval, "baseline": Options().model_dump(),
                "settings": profile["options"], "scoring_models": pending.path / "models" / "fidelity",
                "embedding_cache": pending.path / "fidelity" / key.hex / "embeddings",
                "calibration_version": {"run": profile["run"], "candidate": profile["candidate"]},
            }, calibration=True)

    @app.get("/api/voices/{key}/fidelity/comparison/{run}/{variant}")
    def comparison_audio(key: UUID, run: UUID, variant: Literal["original"] | ComparisonVariant):
        result = pending.get("comparison", key.hex)
        path = pending.path / "fidelity" / key.hex / "comparisons" / run.hex / f"{variant}.wav"
        if not result or result["run"] != run.hex or not path.is_file():
            raise HTTPException(404, "Comparison recording not found.")
        return FileResponse(path, media_type="audio/wav")

    @app.put("/api/voices/{key}/fidelity/comparison")
    def select_comparison(key: UUID, body: ComparisonChoice):
        with generator.lock:
            result = pending.get("comparison", key.hex)
            if not result or result["run"] != body.run.hex or all(
                sample["variant"] != body.variant for sample in result["samples"]
            ):
                raise HTTPException(404, "Comparison recording not found.")
            return pending.put("comparison", {**result, "preferred": body.variant})

    @app.put("/api/voices/{key}/fidelity")
    def apply_calibration(key: UUID, body: ApplyCalibration):
        with generator.lock:
            if generator.active:
                raise HTTPException(409, "Wait for the current audio job to finish.")
            item = get_item("voices", key)
            result = pending.get("calibration", key.hex)
            if not result or result["run"] != body.run.hex or body.candidate >= len(result["candidates"]):
                raise HTTPException(404, "Calibration sample not found.")
            candidate = result["candidates"][body.candidate]
            if not candidate["usable_audio"]:
                raise HTTPException(422, "Choose a sample with usable audio.")
            folder = pending.path / "fidelity" / key.hex
            filename = None
            if candidate["reference"]:
                source = folder / "runs" / body.run.hex / f"reference-{candidate['reference']}.wav"
                if not source.is_file():
                    raise HTTPException(404, "Calibration reference clip not found.")
                filename = f"selected-{body.run.hex}-{body.candidate}.wav"
                staging = folder / f"{uuid4().hex}.tmp"
                try:
                    shutil.copyfile(source, staging)
                    staging.replace(folder / filename)
                finally:
                    staging.unlink(missing_ok=True)
            item["fidelity"] = {
                "file": filename, "options": candidate["options"], "interval": candidate["interval"],
                "run": body.run.hex, "candidate": body.candidate,
            }
            return save_profile(item)

    def save_profile(item):
        pending.put("voices", item)
        folder = pending.path / "fidelity" / item["id"]
        selected = (item.get("fidelity") or {}).get("file")
        for old in folder.glob("selected-*.wav"):
            if old.name != selected:
                try:
                    old.unlink(missing_ok=True)
                except OSError:
                    pass
        return item

    @app.delete("/api/voices/{key}/fidelity")
    def reset_profile(key: UUID):
        with generator.lock:
            if generator.active:
                raise HTTPException(409, "Wait for the current audio job to finish.")
            item = get_item("voices", key)
            item.pop("fidelity", None)
            return save_profile(item)

    @app.get("/api/history")
    def history():
        return pending.list("history")

    @app.post("/api/narration/export")
    def export_narration(body: NarrationExport):
        for key in body.clips:
            get_item("history", key)
        target = pending.path / "tmp" / f"{uuid4().hex}.wav"
        try:
            with ExitStack() as stack:
                output = None
                audio_format = None
                for key in body.clips:
                    path = pending.path / "output" / f"{key.hex}.wav"
                    with wave.open(str(path), "rb") as clip:
                        clip_format = (clip.getnchannels(), clip.getsampwidth(), clip.getframerate())
                        if output is None:
                            audio_format = clip_format
                            output = stack.enter_context(wave.open(str(target), "wb"))
                            output.setnchannels(clip_format[0])
                            output.setsampwidth(clip_format[1])
                            output.setframerate(clip_format[2])
                        elif clip_format != audio_format:
                            raise HTTPException(422, "The selected WAV files have different audio formats.")
                        while frames := clip.readframes(65536):
                            output.writeframesraw(frames)
        except Exception as error:
            target.unlink(missing_ok=True)
            if isinstance(error, FileNotFoundError):
                raise HTTPException(404, "A paragraph audio file is missing.") from error
            if isinstance(error, (wave.Error, EOFError)):
                raise HTTPException(422, "A paragraph audio file is not a readable WAV.") from error
            raise
        return FileResponse(target, media_type="audio/wav", filename="vajin-narration.wav",
                            background=BackgroundTask(target.unlink, missing_ok=True))

    @app.get("/api/history/{key}/audio")
    def audio_output(key: UUID, format: str = "wav", download: bool = False):
        get_item("history", key)
        path = pending.path / "output" / f"{key.hex}.wav"
        if not path.is_file():
            raise HTTPException(404, "The generated audio file is missing.")
        if format == "wav":
            return FileResponse(path, media_type="audio/wav", filename=f"vajin-{key.hex[:8]}.wav" if download else None)
        if format != "mp3":
            raise HTTPException(422, "Use WAV or MP3.")
        import soundfile as sf
        target = pending.path / "tmp" / f"{uuid4().hex}.mp3"
        try:
            samples, rate = sf.read(path)
            sf.write(target, samples, rate, format="MP3")
        except (RuntimeError, ValueError) as error:
            target.unlink(missing_ok=True)
            raise HTTPException(503, "This installation of libsndfile does not support MP3 export.") from error
        return FileResponse(target, media_type="audio/mpeg", filename=f"vajin-{key.hex[:8]}.mp3",
                            background=BackgroundTask(target.unlink, missing_ok=True))

    def remove(kind, key, folder):
        get_item(kind, key)
        (pending.path / folder / f"{key.hex}.wav").unlink(missing_ok=True)
        pending.delete(kind, key.hex)
        return {"ok": True}

    @app.delete("/api/voices/{key}")
    def delete_voice(key: UUID):
        with generator.lock:
            if generator.active:
                raise HTTPException(409, "Stop the audio job before deleting a voice.")
            get_item("voices", key)
            generator.stop()
            paths = [pending.path / "voices" / f"{key.hex}{extension}" for extension in (".wav", ".original")]
            paths.append(pending.path / "fidelity" / key.hex)
            staging = pending.path / "tmp" / f"delete-{uuid4().hex}"
            staging.mkdir(mode=0o700)
            moved = []
            try:
                for path in paths:
                    if path.exists():
                        path.replace(staging / path.name)
                        moved.append(path)
                pending.delete_voice(key.hex)
            except Exception:
                for path in reversed(moved):
                    (staging / path.name).replace(path)
                staging.rmdir()
                raise
            shutil.rmtree(staging, ignore_errors=True)
            return {"ok": True}

    def remove_history(key: UUID):
        result = remove("history", key, "output")
        if generator.job.get("item", {}).get("id") == key.hex:
            generator.job = {"state": "idle"}
        return result

    @app.delete("/api/history/{key}")
    def delete_history(key: UUID):
        with generator.lock:
            return remove_history(key)

    @app.delete("/api/history")
    def delete_all_history():
        with generator.lock:
            if generator.active:
                raise HTTPException(409, "Stop generation before clearing history.")
            deleted = failed = 0
            for item in pending.list("history"):
                try:
                    remove_history(UUID(item["id"]))
                except OSError:
                    failed += 1
                else:
                    deleted += 1
            return {"deleted": deleted, "failed": failed}

    @app.put("/api/preferences")
    def set_preferences(body: Preferences):
        return pending.put("settings", {"id": "preferences", **body.model_dump()})

    @app.post("/api/stop")
    def stop(body: StopOptions | None = None):
        if runtime.job["state"] == "installing":
            raise HTTPException(409, "Wait for dependency installation to finish.")
        if request_shutdown is None:
            raise HTTPException(503, "Start the application through its launcher to enable shutdown.")
        system = platform.system()
        terminal_failed = bool(body and body.open_terminal and not open_restart_terminal(system))
        return JSONResponse({"ok": True, "restart_command": restart_command(system, pending.path),
                             "terminal_failed": terminal_failed}, background=BackgroundTask(request_shutdown))

    dist = ROOT / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app
