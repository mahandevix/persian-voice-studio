"""Runs the publisher's Persian engine in an isolated persistent worker."""
import copy
import importlib.util
import inspect
import os
import sys
import sysconfig
import tempfile
import wave
from importlib.resources import files
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from .models import CHECKPOINT


def check_watermarker():
    """Provide Perth 1.0.1's resource lookup on environments without pkg_resources."""
    needs_compatibility = importlib.util.find_spec("pkg_resources") is None
    if needs_compatibility:
        compatibility = ModuleType("pkg_resources")
        compatibility.resource_filename = lambda package, name: os.fspath(files(package).joinpath(name))
        sys.modules["pkg_resources"] = compatibility
    try:
        import perth
        # Import directly to surface failures that Perth's public module swallows.
        from perth.perth_net.perth_net_implicit.perth_watermarker import PerthImplicitWatermarker
        perth.PerthImplicitWatermarker = PerthImplicitWatermarker
    finally:
        if needs_compatibility:
            sys.modules.pop("pkg_resources", None)


def load_engine(directory, device):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    check_watermarker()
    import torch
    from chatterbox import mtl_tts

    spec = importlib.util.spec_from_file_location("persian_tts_engine", directory / "persian_tts_engine.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    base = mtl_tts.ChatterboxMultilingualTTS
    # The upstream engine normally fetches the multilingual base. Load directly
    # from our verified local artifacts and use the Persian T3 from the start.
    def load_local(device):
        if "t3_model" in inspect.signature(base.from_local).parameters:
            return base.from_local(directory, device, t3_model=CHECKPOINT)
        # Older packaged Chatterbox versions expect the base checkpoint filename.
        with tempfile.TemporaryDirectory(dir=directory) as staging:
            local = Path(staging)
            for name in ("ve.pt", "s3gen.pt", "conds.pt", "grapheme_mtl_merged_expanded_v1.json"):
                os.link(directory / name, local / name)
            os.link(directory / CHECKPOINT, local / "t3_mtl23ls_v2.safetensors")
            return base.from_local(local, device)
    # Moving the saved speaker embedding to an accelerator can otherwise
    # attach a gradient graph, which prevents copying the voice defaults.
    with torch.no_grad(), patch.object(base, "from_pretrained", side_effect=load_local):
        engine = module.PersianCommercialTTS(str(directory / CHECKPOINT), device=device, load_ezafe=False)
    engine.default_conditionals = copy.deepcopy(engine.model.conds)
    return engine


def synthesize_file(engine, text, reference, options, path):
    import numpy as np

    audio = engine.synthesize(text, audio_prompt_path=reference, **options)
    if not np.isfinite(audio).all():
        raise ValueError("The engine produced invalid audio samples.")
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, engine.sr, 0, "NONE", "not compressed"))
        output.writeframes(pcm.tobytes())
    return len(pcm) / engine.sr


def worker(connection, directory, device):
    # Spawn inherits the parent's module search path. Prefer the actual Python
    # interpreter's model environment over packages from the web environment.
    engine_packages = sysconfig.get_path("purelib")
    sys.path.insert(0, engine_packages)
    engine = None
    while True:
        try:
            job = connection.recv()
        except EOFError:
            return
        try:
            if engine is None:
                engine = load_engine(Path(directory), device)
            if not job.get("reference") and engine._cached_ref is not None:
                engine.model.conds = copy.deepcopy(engine.default_conditionals)
                engine._cached_ref = None
            if job.get("check"):
                samples = engine.synthesize("سلام، این یک آزمایش صداست.", audio_prompt_path=None)
                if len(samples) < engine.sr // 2 or not (abs(samples) > 0.001).any():
                    raise ValueError("The test produced no usable sound.")
                connection.send({"ok": True})
                continue
            if job.get("calibration"):
                from .calibration import calibration_result

                def progress(phase, completed, total):
                    connection.send({"progress": {"phase": phase, "completed": completed, "total": total}})

                def generate_passage(text, reference, options, output):
                    synthesize_file(engine, text, reference, options, output)

                if job.get("comparison"):
                    from .voice_comparison import generate_comparison

                    result = generate_comparison(job, generate_passage, progress)
                else:
                    result = calibration_result(job, generate_passage, progress)
                connection.send(result)
                continue
            duration = synthesize_file(engine, job.get("spoken_text", job["text"]),
                                       job.get("reference"), job["options"], job["output"])
            connection.send({"duration": duration})
        except Exception as error:
            connection.send({"error": f"{type(error).__name__}: {error}"})
