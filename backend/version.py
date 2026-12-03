"""Read the application version from the package manifest shipped with Vajin."""
import json
from pathlib import Path


manifest = Path(__file__).resolve().parents[1] / "frontend" / "package.json"
APP_VERSION = json.loads(manifest.read_text(encoding="utf-8"))["version"]
