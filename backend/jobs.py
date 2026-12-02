import multiprocessing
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
        self.lock = threading.Lock()
        self.process = None
        self.connection = None
        self.device = None
        self.job = {"state": "idle"}
        self.active = None

    def start(self, data, check=False):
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
            temporary = self.storage.path / "tmp" / f"{key}.wav"
            self.active = key
            self.job = {"state": "running", "started": time.time(), "device": device, "id": key}
            threading.Thread(target=self._run, args=(self.connection, key, device, temporary, data, check), daemon=True).start()
            return self.job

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

    def stop(self):
        with self.lock:
            if self.active:
                self.job = {"state": "cancelled", "id": self.active}
            self.active = None
            self._unload()
            return self.job
