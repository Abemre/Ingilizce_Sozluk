from __future__ import annotations

import threading
from typing import Any

_engine_lock = threading.Lock()
_ocr_engine: Any | None = None


def _get_engine() -> Any:
    """Lazy-load RapidOCR once so app startup stays fast."""
    global _ocr_engine
    if _ocr_engine is not None:
        return _ocr_engine
    with _engine_lock:
        if _ocr_engine is None:
            from rapidocr_onnxruntime import RapidOCR

            _ocr_engine = RapidOCR()
    return _ocr_engine


def _preprocess_for_ocr(image_bytes: bytes) -> Any:
    """Upscale small subtitle crops and add padding so edge letters aren't missed."""
    try:
        import cv2
        import numpy as np

        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            return image_bytes

        h, w = img.shape[:2]
        if h < 180 or w < 360:
            scale = 2.0
            img = cv2.resize(
                img,
                None,
                fx=scale,
                fy=scale,
                interpolation=cv2.INTER_CUBIC,
            )

        # Add clean border padding so RapidOCR text detector doesn't clip edge characters
        img = cv2.copyMakeBorder(
            img,
            16,
            16,
            16,
            16,
            cv2.BORDER_REPLICATE,
        )
        return img
    except Exception:
        return image_bytes


def extract_text_from_image(image_bytes: bytes) -> str:
    """Run OCR on PNG/JPEG image bytes and return normalized English text."""
    if not image_bytes:
        return ""

    engine = _get_engine()
    ocr_input = _preprocess_for_ocr(image_bytes)
    result, _elapsed = engine(ocr_input)
    if not result:
        return ""

    lines: list[str] = []
    for item in result:
        if not item or len(item) < 2:
            continue
        text = str(item[1]).strip()
        if text:
            lines.append(text)

    return " ".join(" ".join(lines).split())
