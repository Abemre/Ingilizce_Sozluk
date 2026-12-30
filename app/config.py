from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "dictionary.db"
SETTINGS_PATH = DATA_DIR / "settings.json"


@dataclass
class AppSettings:
    hotkey: str = "<ctrl>+<shift>+z"
    ocr_hotkey: str = "<ctrl>+<shift>+x"
    source_lang: str = "en"
    target_lang: str = "tr"
    show_popup_on_capture: bool = True
    popup_duration_sec: float = 3.5
    fetch_english_definition: bool = True
    start_minimized: bool = False


def load_settings(path: Path = SETTINGS_PATH) -> AppSettings:
    """Load settings from JSON, falling back to defaults."""
    if not path.exists():
        return AppSettings()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        defaults = asdict(AppSettings())
        filtered = {k: raw.get(k, v) for k, v in defaults.items()}
        return AppSettings(**filtered)
    except (OSError, json.JSONDecodeError, TypeError):
        return AppSettings()


def save_settings(settings: AppSettings, path: Path = SETTINGS_PATH) -> None:
    """Persist settings to JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(asdict(settings), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
