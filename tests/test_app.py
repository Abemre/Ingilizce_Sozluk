from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app.audio import _split_tts_chunks, fetch_tts_audio
from app.capture import (
    SelectionCaptureService,
    _parse_win32_hotkey,
    format_hotkey_display,
    validate_hotkey,
)
from app.config import AppSettings, load_settings, save_settings
from app.database import DictionaryDB
from app.translator import TranslationResult, translate_and_lookup
from app.ui.dialogs import SettingsDialog, qt_key_event_to_hotkey
from app.ui.main_window import MainWindow


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_database_crud_and_deduplication(tmp_path: Path) -> None:
    db = DictionaryDB(tmp_path / "test.db")

    entry1, is_new1 = db.add_or_update_entry("Ubiquitous", "her yerde bulunan")
    assert is_new1 is True
    assert entry1.lookup_count == 1
    assert entry1.mastered is False

    # Same word with different casing/spaces increments lookup_count and fills definition
    entry2, is_new2 = db.add_or_update_entry(
        "  ubiquitous  ",
        "ignored_existing",
        english_definition="present everywhere",
    )
    assert is_new2 is False
    assert entry2.id == entry1.id
    assert entry2.lookup_count == 2
    assert entry2.turkish_meaning == "her yerde bulunan"
    assert entry2.english_definition == "present everywhere"

    db.add_or_update_entry("ephemeral", "kısa ömürlü")
    db.add_or_update_entry("Time flies when you are having fun.", "Eğlenirken zaman su gibi akar.")
    assert len(db.list_entries()) == 3
    assert len(db.list_entries(entry_type="word")) == 2
    assert len(db.list_entries(entry_type="sentence")) == 1
    assert len(db.list_entries(search="kısa")) == 1

    toggled = db.toggle_mastered(entry1.id)
    assert toggled is not None and toggled.mastered is True
    assert len(db.list_entries(filter_mode="mastered")) == 1
    assert len(db.list_entries(filter_mode="learning")) == 2

    stats = db.get_stats()
    assert stats["total"] == 3
    assert stats["words"] == 2
    assert stats["sentences"] == 1
    assert stats["mastered"] == 1
    assert stats["learning"] == 2
    assert stats["added_today"] == 3

    csv_path = tmp_path / "export.csv"
    exported = db.export_csv(csv_path, entry_type="word")
    assert exported == 2
    assert "Ubiquitous" in csv_path.read_text(encoding="utf-8-sig")

    assert db.delete_entry(entry1.id) is True
    assert db.get_entry(entry1.id) is None


def test_settings_roundtrip(tmp_path: Path) -> None:
    settings_file = tmp_path / "settings.json"
    cfg = AppSettings(
        hotkey="<ctrl>+<alt>+d",
        ocr_hotkey="<ctrl>+<shift>+x",
        show_popup_on_capture=False,
        popup_duration_sec=4.5,
        fetch_english_definition=False,
        start_minimized=True,
    )
    save_settings(cfg, settings_file)
    loaded = load_settings(settings_file)
    assert loaded == cfg
    assert AppSettings().popup_duration_sec == 3.5
    assert AppSettings().ocr_hotkey == "<ctrl>+<shift>+x"


def test_hotkey_validation_and_formatting() -> None:
    assert validate_hotkey("<ctrl>+<shift>+z") is True
    assert validate_hotkey("<f9>") is True
    assert validate_hotkey("not_a_valid_<>_key") is False
    assert format_hotkey_display("<ctrl>+<shift>+z") == "Ctrl + Shift + Z"
    assert _parse_win32_hotkey("<ctrl>+<shift>+z") == (0x0002 | 0x0004, ord("Z"))
    assert _parse_win32_hotkey("<f9>") == (0, 0x78)

    service = SelectionCaptureService(on_captured=lambda _: None)
    service.start("<ctrl>+<shift>+z")
    service.stop()


def test_capture_selected_text_restores_clipboard() -> None:
    clipboard = {"value": "previous clip"}

    def fake_paste() -> str:
        return clipboard["value"]

    def fake_copy(val: str) -> None:
        clipboard["value"] = val

    service = SelectionCaptureService(on_captured=lambda _: None)

    mock_controller = MagicMock()
    # When Ctrl+C is pressed, simulate target app copying "serendipity"
    def fake_press(key):
        if key == "c":
            clipboard["value"] = "  serendipity \n"

    mock_controller.press.side_effect = fake_press
    service._controller = mock_controller

    with (
        patch("app.capture.pyperclip.paste", side_effect=fake_paste),
        patch("app.capture.pyperclip.copy", side_effect=fake_copy),
        patch("app.capture.time.sleep", return_value=None),
    ):
        captured = service.capture_selected_text()

    assert captured == "serendipity"
    assert clipboard["value"] == "previous clip"


def test_translate_and_lookup_with_mocks() -> None:
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = [
        {
            "phonetic": "/rɪˈzɪl.jənt/",
            "meanings": [
                {
                    "partOfSpeech": "adjective",
                    "definitions": [
                        {
                            "definition": "able to recover quickly",
                            "example": "She is remarkably resilient.",
                        }
                    ],
                }
            ],
        }
    ]

    def fake_get(url: str, *args, **kwargs):
        if "translate.googleapis.com" in url:
            gtx_resp = MagicMock()
            gtx_resp.raise_for_status.return_value = None
            gtx_resp.json.return_value = [[["dirençli", "resilient", None, None, 1]]]
            return gtx_resp
        return mock_resp

    with patch("app.translator.requests.get", side_effect=fake_get):
        result = translate_and_lookup("resilient")

    assert result.english_text == "resilient"
    assert result.turkish_meaning == "dirençli"
    assert result.phonetic == "/rɪˈzɪl.jənt/"
    assert "(adjective) able to recover quickly" in result.english_definition
    assert result.example_sentence == "She is remarkably resilient."
    assert result.error is None


def test_main_window_integration(qapp, tmp_path: Path) -> None:
    db = DictionaryDB(tmp_path / "ui_test.db")
    settings = AppSettings(show_popup_on_capture=True)
    window = MainWindow(db=db, settings=settings, enable_hotkey=False)

    try:
        window._on_translation_finished(
            TranslationResult(
                english_text="eloquent",
                turkish_meaning="belagatli",
                english_definition="(adjective) fluent or persuasive",
                phonetic="/ˈel.ə.kwənt/",
                example_sentence="An eloquent speech.",
            )
        )
        window._on_translation_finished(
            TranslationResult(
                english_text="Better late than never.",
                turkish_meaning="Geç olsun güç olmasın.",
            )
        )

        assert window.words_panel.table.rowCount() == 1
        assert window.sentences_panel.table.rowCount() == 1
        assert window.stat_total.value_label.text() == "2"
        assert window.stat_words.value_label.text() == "1"
        assert window.stat_sentences.value_label.text() == "1"
        assert window.stat_learning.value_label.text() == "2"
        assert window.words_panel.detail_word_label.text() == "eloquent"
        assert window.sentences_panel.detail_word_label.text() == "Better late than never."
        assert window.popup.isVisible() is True
        assert window.popup._duration_ms == 3500
        assert window.words_panel.detail_speak_btn.isEnabled() is True

        # Popup stays open when mouse is inside, closes on timeout when mouse is outside
        with patch.object(window.popup, "_is_mouse_inside", return_value=True):
            window.popup._on_auto_close_timeout()
            assert window.popup.isVisible() is True

        with patch.object(window.popup, "_is_mouse_inside", return_value=False):
            window.popup._on_auto_close_timeout()
            assert window.popup.isVisible() is False

        # Flashcard reveal, speak button, and mark mastered
        window.tabs.setCurrentIndex(2)
        assert window.fc_speak_btn.isEnabled() is True
        window._reveal_flashcard()
        assert window.fc_answer_label.text() != ""
        window._mark_flashcard_mastered()
        assert window.stat_mastered.value_label.text() == "1"
    finally:
        window.popup.close()
        window._force_quit = True
        window.tray_icon.hide()
        window.close()


def test_tts_audio_cache_and_chunking(tmp_path: Path) -> None:
    chunks = _split_tts_chunks("one two three four five", max_len=10)
    assert chunks == ["one two", "three four", "five"]

    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.content = b"ID3MOCKAUDIO"

    with patch("app.audio.requests.get", return_value=mock_resp) as mock_get:
        first_path = fetch_tts_audio("Resilient", cache_dir=tmp_path)
        second_path = fetch_tts_audio("  resilient ", cache_dir=tmp_path)

    assert first_path == second_path
    assert first_path.read_bytes() == b"ID3MOCKAUDIO"
    assert mock_get.call_count == 1


def test_settings_dialog_hotkey_recording(qapp) -> None:
    assert (
        qt_key_event_to_hotkey(
            int(Qt.Key.Key_K),
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier,
        )
        == "<ctrl>+<alt>+k"
    )
    assert (
        qt_key_event_to_hotkey(int(Qt.Key.Key_F8), Qt.KeyboardModifier.NoModifier)
        == "<f8>"
    )
    # Single letter without modifier is rejected
    assert (
        qt_key_event_to_hotkey(int(Qt.Key.Key_A), Qt.KeyboardModifier.NoModifier)
        is None
    )

    dlg = SettingsDialog(AppSettings())
    dlg.record_btn.hotkey_recorded.emit("<ctrl>+<alt>+k")
    assert dlg.hotkey_edit.text() == "<ctrl>+<alt>+k"
    assert "Ctrl + Alt + K" in dlg.record_btn.text()
    assert dlg.updated_settings().hotkey == "<ctrl>+<alt>+k"
    dlg.ocr_record_btn.hotkey_recorded.emit("<ctrl>+<alt>+o")
    assert dlg.ocr_hotkey_edit.text() == "<ctrl>+<alt>+o"
    assert dlg.updated_settings().ocr_hotkey == "<ctrl>+<alt>+o"
    dlg.close()


def test_ocr_extract_text_normalization() -> None:
    from app.ocr import extract_text_from_image

    mock_engine = MagicMock(
        return_value=(
            [
                ([[0, 0], [1, 0], [1, 1], [0, 1]], "Hello", 0.99),
                ([[0, 2], [1, 2], [1, 3], [0, 3]], "  world! ", 0.98),
            ],
            [0.1],
        )
    )
    with patch("app.ocr._get_engine", return_value=mock_engine):
        assert extract_text_from_image(b"PNGDATA") == "Hello world!"
    assert extract_text_from_image(b"") == ""
