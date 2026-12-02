"""Verify the shipped beta on Windows using the same API as the studio."""

import hashlib
import io
import json
import os
import socket
import subprocess
import tempfile
import time
import urllib.request
import wave
import zipfile
from pathlib import Path


VERSION = "0.1.1-beta.1"
ARCHIVE = f"PersianVoiceStudio-v{VERSION}.zip"
SHA256 = "9a64bc849ab4884a161ba4ee370d0fae2f0e9c1c02a0a1411588224b8fac8d7e"
DOWNLOAD = (
    "https://raw.githubusercontent.com/mahandevix/persian-voice-studio/"
    "d17865934bec5ce6455444c043662a3cfaeff5bb/"
)
LOOPBACK = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def install_release(directory):
    with urllib.request.urlopen(DOWNLOAD + ARCHIVE, timeout=60) as response:
        archive = response.read()
    with urllib.request.urlopen(DOWNLOAD + "SHA256SUMS.txt", timeout=60) as response:
        checksum = response.read().decode("ascii").split()
    if checksum != [SHA256, ARCHIVE] or hashlib.sha256(archive).hexdigest() != SHA256:
        raise RuntimeError("The published archive or checksum differs from the verified release.")
    with zipfile.ZipFile(io.BytesIO(archive)) as package:
        package.extractall(directory)
    (setup,) = directory.rglob("setup.bat")
    root = setup.parent
    print("Verified the published ZIP and checksum. Installing with setup.bat.", flush=True)
    subprocess.run(
        ["cmd.exe", "/d", "/c", "setup.bat", "--install-only"],
        cwd=root, stdin=subprocess.DEVNULL, check=True, timeout=300,
    )
    if not (root / ".venv-web" / ".studio-ready").is_file():
        raise RuntimeError("setup.bat did not finish installing the web environment.")
    return root


def exercise_studio(root, data):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    environment = {**os.environ, "PVS_PORT": str(port), "PVS_DATA_DIR": str(data)}
    python = root / ".venv-web" / "Scripts" / "python.exe"
    server = subprocess.Popen(
        [str(python), "scripts/launcher.py", "start", "--no-browser"], cwd=root, env=environment,
    )
    token = None

    def request(path, payload=None):
        body = None if payload is None else json.dumps(payload).encode()
        headers = {} if body is None else {"Content-Type": "application/json", "x-studio-token": token}
        message = urllib.request.Request(url + path, data=body, headers=headers)
        with LOOPBACK.open(message, timeout=10) as response:
            return response.read()

    def status():
        return json.loads(request("/api/status"))

    def wait_for(label, read, pending, timeout):
        print(f"Waiting for {label}.", flush=True)
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            if server.poll() is not None:
                raise RuntimeError(f"The studio exited during {label}: {server.returncode}.")
            last = read()
            if last["state"] not in pending:
                return last
            time.sleep(2)
        raise TimeoutError(f"{label} timed out. Last state: {last}")

    def readiness():
        try:
            current = status()
        except (ConnectionError, urllib.error.URLError, TimeoutError):
            return {"state": "starting"}
        return {"state": current["startup_page"] or "starting", "status": current}

    def completed(label, path, read, pending, expected, timeout, payload=None):
        request(path, {} if payload is None else payload)
        result = wait_for(label, read, pending, timeout)
        if result["state"] != expected:
            raise RuntimeError(f"{label} failed: {result}")
        return result

    try:
        startup = wait_for("initial setup screen", readiness, {"starting"}, 45)
        initial = startup["status"]
        token = initial["token"]
        if startup["state"] != "setup" or initial["version"] != VERSION:
            raise RuntimeError("Expected the published beta to start on the fresh setup screen.")
        if not initial["platform"].startswith("Windows ") or b'id="root"' not in request("/"):
            raise RuntimeError("The production interface did not load on Windows.")

        completed("engine installation", "/api/runtime", lambda: status()["runtime"], {"installing"}, "ready", 1200)
        completed("model download", "/api/model", lambda: status()["model"]["job"], {"install"}, "done", 1200)
        if status()["startup_page"] != "studio":
            raise RuntimeError("The app did not report readiness after setting up the engine and model.")
        checked = completed("engine test", "/api/model/test", lambda: status()["generation"], {"running"}, "done", 300)
        if not checked.get("checked") or checked["device"] != "cpu":
            raise RuntimeError("The engine test did not verify CPU synthesis.")
        generated = completed(
            "Persian speech generation", "/api/generate", lambda: status()["generation"],
            {"running"}, "done", 300, {"text": "سلام، این آزمایش استودیو صدای فارسی روی ویندوز است.",
                                      "options": {"seed": 42}},
        )
        key = generated["item"]["id"]
        with wave.open(io.BytesIO(request(f"/api/history/{key}/audio")), "rb") as audio:
            if audio.getframerate() <= 0 or audio.getnframes() < audio.getframerate() // 2:
                raise RuntimeError("The generated WAV has less than half a second of audio.")
            if not any(audio.readframes(audio.getnframes())):
                raise RuntimeError("The generated WAV is silent.")
            print(f"Generated a {audio.getnframes() / audio.getframerate():.2f}-second WAV.", flush=True)
        request("/api/stop", {})
        if server.wait(timeout=20) != 0:
            raise RuntimeError("The studio did not shut down cleanly.")
        print("Verified Windows setup, model download, CPU synthesis, WAV output, and shutdown.", flush=True)
    finally:
        if server.poll() is None:
            server.kill()
            server.wait()


if __name__ == "__main__":
    if os.name != "nt" or "RUNNER_TEMP" not in os.environ:
        raise SystemExit("Run this smoke test on the hosted Windows runner.")
    # The disposable runner owns this directory. Windows can still hold DLL
    # handles after shutdown, so leave cleanup to the runner.
    directory = Path(tempfile.mkdtemp(prefix="pvs-release-", dir=os.environ["RUNNER_TEMP"]))
    exercise_studio(install_release(directory), directory / "studio-data")
