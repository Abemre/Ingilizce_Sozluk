from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote

import requests
from deep_translator import GoogleTranslator, MyMemoryTranslator


@dataclass
class TranslationResult:
    english_text: str
    turkish_meaning: str
    english_definition: str = ""
    phonetic: str = ""
    example_sentence: str = ""
    error: str | None = None


def _translate_via_gtx(text: str, source_lang: str, target_lang: str) -> str:
    """Fast Google Translate JSON endpoint (fallback-friendly for desktop tools)."""
    resp = requests.get(
        "https://translate.googleapis.com/translate_a/single",
        params={
            "client": "gtx",
            "sl": source_lang,
            "tl": target_lang,
            "dt": "t",
            "q": text,
        },
        timeout=5.0,
    )
    resp.raise_for_status()
    data = resp.json()
    if isinstance(data, list) and data and isinstance(data[0], list):
        parts = [seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0]]
        return "".join(parts).strip()
    return ""


def _translate_text(text: str, source_lang: str, target_lang: str) -> tuple[str, str | None]:
    """Try multiple translation providers before returning an error."""
    query = text[:4000]
    errors: list[str] = []

    try:
        translated = _translate_via_gtx(query, source_lang, target_lang)
        if translated:
            return translated, None
    except Exception as exc:
        errors.append(str(exc))

    try:
        translated = (
            GoogleTranslator(source=source_lang, target=target_lang).translate(query) or ""
        ).strip()
        if translated:
            return translated, None
    except Exception as exc:
        errors.append(str(exc))

    try:
        mm_source = "en-GB" if source_lang == "en" else source_lang
        mm_target = "tr-TR" if target_lang == "tr" else target_lang
        translated = (
            MyMemoryTranslator(source=mm_source, target=mm_target).translate(query[:500]) or ""
        ).strip()
        if translated:
            return translated, None
    except Exception as exc:
        errors.append(str(exc))

    return "", f"Çeviri alınamadı: {errors[0] if errors else 'Bilinmeyen hata'}"


def _fetch_english_dictionary_info(word: str) -> tuple[str, str, str]:
    """Fetch phonetic, definition, and example sentence for a single English word."""
    url = f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote(word.lower())}"
    try:
        resp = requests.get(url, timeout=3.0)
        if resp.status_code != 200:
            return "", "", ""
        payload = resp.json()
        if not isinstance(payload, list) or not payload:
            return "", "", ""

        entry = payload[0]
        phonetic = entry.get("phonetic") or ""
        if not phonetic:
            for p in entry.get("phonetics", []):
                if p.get("text"):
                    phonetic = p["text"]
                    break

        definition = ""
        example = ""
        for meaning in entry.get("meanings", []):
            part = meaning.get("partOfSpeech", "")
            for d in meaning.get("definitions", []):
                text = (d.get("definition") or "").strip()
                if text:
                    definition = f"({part}) {text}" if part else text
                    example = (d.get("example") or "").strip()
                    return phonetic.strip(), definition, example
        return phonetic.strip(), definition, example
    except Exception:
        return "", "", ""


def translate_and_lookup(
    text: str,
    source_lang: str = "en",
    target_lang: str = "tr",
    fetch_definition: bool = True,
) -> TranslationResult:
    """Translate English text to Turkish and optionally fetch an English definition."""
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return TranslationResult(
            english_text="",
            turkish_meaning="",
            error="Boş metin çevrilemez.",
        )

    turkish_meaning, error = _translate_text(cleaned, source_lang, target_lang)

    phonetic = ""
    definition = ""
    example = ""
    if fetch_definition and len(cleaned.split()) == 1 and len(cleaned) <= 40:
        clean_word = cleaned.strip(".,!?;:\"'()[]{}")
        if clean_word:
            phonetic, definition, example = _fetch_english_dictionary_info(clean_word)

    return TranslationResult(
        english_text=cleaned,
        turkish_meaning=turkish_meaning,
        english_definition=definition,
        phonetic=phonetic,
        example_sentence=example,
        error=error,
    )
