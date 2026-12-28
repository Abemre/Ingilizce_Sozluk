from __future__ import annotations

import hashlib
from pathlib import Path

import requests
from PySide6.QtCore import QObject, QRunnable, QThreadPool, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from app.config import DATA_DIR

AUDIO_CACHE_DIR = DATA_DIR / "audio_cache"


def _split_tts_chunks(text: str, max_len: int = 180) -> list[str]:
    """Split text into <=max_len chunks on word boundaries for TTS requests."""
    words = text.strip().split()
    if not words:
        return []

    chunks: list[str] = []
    current = ""
    for word in words:
        if len(word) > max_len:
            if current:
                chunks.append(current)
                current = ""
            for i in range(0, len(word), max_len):
                chunks.append(word[i : i + max_len])
            continue

        candidate = f"{current} {word}".strip() if current else word
        if len(candidate) <= max_len:
            current = candidate
        else:
            chunks.append(current)
            current = word

    if current:
        chunks.append(current)
    return chunks


def fetch_tts_audio(text: str, cache_dir: Path = AUDIO_CACHE_DIR) -> Path:
    """Return a cached MP3 file path for English text, downloading if needed."""
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        raise ValueError("Seslendirilecek metin boş.")

    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(cleaned.lower().encode("utf-8")).hexdigest()[:20]
    target_path = cache_dir / f"{digest}.mp3"

    if target_path.exists() and target_path.stat().st_size > 0:
        return target_path

    chunks = _split_tts_chunks(cleaned, max_len=180)
    audio_bytes = bytearray()
    for chunk in chunks:
        resp = requests.get(
            "https://translate.google.com/translate_tts",
            params={
                "ie": "UTF-8",
                "client": "tw-ob",
                "tl": "en",
                "q": chunk,
            },
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=6.0,
        )
        resp.raise_for_status()
        if not resp.content:
            raise RuntimeError("Boş ses verisi döndü.")
        audio_bytes.extend(resp.content)

    tmp_path = target_path.with_suffix(".tmp")
    tmp_path.write_bytes(bytes(audio_bytes))
    tmp_path.replace(target_path)
    return target_path


class _AudioWorkerSignals(QObject):
    ready = Signal(str, int)
    failed = Signal(str, int)


class _AudioDownloadWorker(QRunnable):
    def __init__(self, text: str, request_id: int, cache_dir: Path) -> None:
        super().__init__()
        self.text = text
        self.request_id = request_id
        self.cache_dir = cache_dir
        self.signals = _AudioWorkerSignals()

    def run(self) -> None:
        try:
            path = fetch_tts_audio(self.text, cache_dir=self.cache_dir)
            self.signals.ready.emit(str(path), self.request_id)
        except Exception as exc:
            self.signals.failed.emit(str(exc), self.request_id)


class PronunciationPlayer(QObject):
    """Non-blocking English pronunciation player with local MP3 caching."""

    error_occurred = Signal(str)

    def __init__(self, cache_dir: Path = AUDIO_CACHE_DIR, parent=None) -> None:
        super().__init__(parent)
        self._cache_dir = cache_dir
        self._request_id = 0
        self._active_workers: set[_AudioDownloadWorker] = set()

        self._audio_output = QAudioOutput(self)
        self._audio_output.setVolume(0.9)
        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._audio_output)

    def speak(self, text: str) -> None:
        cleaned = " ".join(text.strip().split())
        if not cleaned:
            self.error_occurred.emit("Seslendirilecek metin bulunamadı.")
            return

        self._request_id += 1
        req_id = self._request_id
        self._player.stop()

        worker = _AudioDownloadWorker(cleaned, req_id, self._cache_dir)
        self._active_workers.add(worker)
        worker.signals.ready.connect(
            lambda path, rid, w=worker: self._on_audio_ready(path, rid, w)
        )
        worker.signals.failed.connect(
            lambda err, rid, w=worker: self._on_audio_failed(err, rid, w)
        )
        QThreadPool.globalInstance().start(worker)

    def _on_audio_ready(
        self, path_str: str, request_id: int, worker: _AudioDownloadWorker
    ) -> None:
        self._active_workers.discard(worker)
        if request_id != self._request_id:
            return
        self._player.setSource(QUrl.fromLocalFile(path_str))
        self._player.play()

    def _on_audio_failed(
        self, err: str, request_id: int, worker: _AudioDownloadWorker
    ) -> None:
        self._active_workers.discard(worker)
        if request_id != self._request_id:
            return
        self.error_occurred.emit(f"Sesli telaffuz çalınamadı: {err}")

    def stop(self) -> None:
        self._request_id += 1
        self._player.stop()
