from __future__ import annotations

import ctypes
import sys
import traceback
from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.config import DATA_DIR, load_settings
from app.database import DictionaryDB
from app.ui.main_window import MainWindow
from app.ui.styles import APP_QSS


def _log_fatal_error(exc_type, exc_value, exc_tb) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    log_path = Path(DATA_DIR) / "error.log"
    details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    log_path.write_text(details, encoding="utf-8")
    try:
        ctypes.windll.user32.MessageBoxW(
            0,
            f"Uygulama başlatılırken hata oluştu:\n\n{exc_value}\n\nDetay: {log_path}",
            "Kişisel İngilizce Sözlüğüm - Hata",
            0x10,
        )
    except Exception:
        pass


def main() -> int:
    sys.excepthook = _log_fatal_error

    app = QApplication(sys.argv)
    app.setApplicationName("Kişisel İngilizce Sözlüğüm")
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(APP_QSS)

    settings = load_settings()
    db = DictionaryDB()

    window = MainWindow(db=db, settings=settings, enable_hotkey=True)
    if not settings.start_minimized:
        window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
