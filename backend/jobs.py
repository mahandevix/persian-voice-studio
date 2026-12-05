import multiprocessing
import shutil
import threading
import time
from datetime import datetime, timezone
from uuid import uuid4

from .inference import worker
from .runtime import ENGINE_PYTHON


class Generator:
    def __init__(self, model, storage):
        self.model = model
        self.storage = storage
        self.context = multiprocessing.get_context("spawn")
        self.lock = threading.RLock()
        self.process = None
        self.connection = None
        self.device = None
        self.job = {"state": "idle"}
        self.calibration = {"state": "idle"}
        self.active = None

    def start(self, data, check=False, calibration=False):
        with self.lock:
            if self.active:
                raise RuntimeError("Generation is already running.")
            device = data.pop("device")
            if self.device != device or not self.process or not self.process.is_alive():
                self._unload()
                self.connection, child = self.context.Pipe()
                self.process = self.context.Process(target=worker, args=(child, str(self.model.path), device), daemon=True)
                # The web and model environments have different Starlette requirements.
                multiprocessing.set_executable(str(ENGINE_PYTHON))
                self.process.start()
                child.close()
                self.device = device
            key = uuid4().hex
            context = {"state": "running", "started": time.time(), "device": device, "id": key}
            self.active = key
            if calibration:
                work = self.storage.path / "tmp" / key
                self.calibration = {**context, "voice_id": data["voice_id"], "phase": "loading",
                                    "mode": "comparison" if data.get("comparison") else "sweep",
                                    "completed": 0, "total": 0}
                threading.Thread(target=self._calibrate, args=(self.connection, key, work, data), daemon=True).start()
                return self.calibration
            temporary = self.storage.path / "tmp" / f"{key}.wav"
            self.job = context
            threading.Thread(target=self._run, args=(self.connection, key, device, temporary, data, check), daemon=True).start()
            return self.job

    def _calibrate(self, connection, key, work, data):
        try:
            work.mkdir(mode=0o700)
            connection.send({**data, "calibration": True, "work": work})
            while True:
                result = connection.recv()
                with self.lock:
                    if self.active != key:
                        return
                    if "progress" in result:
                        self.calibration = {**self.calibration, **result["progress"]}
                        continue
                    if "error" in result:
                        raise RuntimeError(result["error"])
                    self._save_calibration(key, work, data["voice_id"], result, data.get("comparison", False))
                    self.calibration = {**self.calibration, "state": "done",
                                        "completed": self.calibration["total"]}
                    self.active = None
                    return
        except Exception as error:
            with self.lock:
                if self.active == key:
                    self.active = None
                    self._unload()
                    self.calibration = {**self.calibration, "state": "error",
                                        "error": str(error) or "The inference worker exited."}
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _save_calibration(self, key, work, voice_id, result, comparison):
        kind = "comparison" if comparison else "calibration"
        folder = self.storage.path / "fidelity" / voice_id / ("comparisons" if comparison else "runs")
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        published = folder / key
        work.replace(published)
        try:
            self.storage.put(kind, {"id": voice_id, "run": key, **result})
        except Exception:
            shutil.rmtree(published, ignore_errors=True)
            raise
        for path in folder.iterdir():
            if path != published:
                shutil.rmtree(path, ignore_errors=True)

    def _run(self, connection, key, device, temporary, data, check):
        started = time.monotonic()
        try:
            connection.send({**data, "output": str(temporary), "check": check})
            result = connection.recv()
            with self.lock:
                if self.active != key:
                    return
                if "error" in result:
                    self._unload()
                    self.job = {"state": "error", "id": key, "error": result["error"]}
                elif check:
                    self.job = {"state": "done", "id": key, "checked": True, "device": device}
                else:
                    output = self.storage.path / "output" / f"{key}.wav"
                    temporary.replace(output)
                    try:
                        item = self.storage.put("history", {
                            "id": key, "text": data["text"], "voice_id": data.get("voice_id"),
                            "voice": data.get("voice"), "options": data["options"], "model": "2.5",
                            "device": device, "created": datetime.now(timezone.utc).isoformat(),
                            "elapsed": time.monotonic() - started, **result,
                        })
                    except Exception:
                        output.unlink(missing_ok=True)
                        raise
                    self.job = {"state": "done", "id": key, "item": item}
                self.active = None
        except Exception as error:
            with self.lock:
                if self.active == key:
                    self.active = None
                    self._unload()
                    self.job = {"state": "error", "id": key, "error": str(error) or "The inference worker exited."}
        finally:
            temporary.unlink(missing_ok=True)

    def _unload(self):
        if self.process:
            if self.process.is_alive():
                self.process.terminate()
                self.process.join(3)
                if self.process.is_alive():
                    self.process.kill()
                    self.process.join()
            else:
                self.process.join()
            self.process.close()
            self.process = None
        if self.connection:
            self.connection.close()
            self.connection = None
        self.device = None

    def stop(self, calibration_id=None):
        with self.lock:
            if calibration_id is not None and (self.active != calibration_id
                                               or self.calibration.get("id") != calibration_id):
                return self.calibration
            if self.active:
                if self.calibration.get("id") == self.active:
                    self.calibration = {**self.calibration, "state": "cancelled"}
                else:
                    self.job = {"state": "cancelled", "id": self.active}
            self.active = None
            self._unload()
            return self.calibration if calibration_id is not None else self.job
