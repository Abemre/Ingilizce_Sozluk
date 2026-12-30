from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from app.capture import format_hotkey_display, validate_hotkey
from app.config import AppSettings
from app.database import ENTRY_TYPE_SENTENCE, ENTRY_TYPE_WORD, DictionaryEntry


class EntryDialog(QDialog):
    """Modal dialog for manually adding or editing a dictionary entry."""

    def __init__(
        self,
        entry: DictionaryEntry | None = None,
        default_entry_type: str = ENTRY_TYPE_WORD,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._entry = entry
        self._default_entry_type = default_entry_type
        self.setWindowTitle("Kaydı Düzenle" if entry else "Yeni Kayıt Ekle")
        self.setMinimumWidth(460)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.type_combo = QComboBox()
        self.type_combo.addItem("Kelime", ENTRY_TYPE_WORD)
        self.type_combo.addItem("Cümle / İfade", ENTRY_TYPE_SENTENCE)
        initial_type = self._entry.entry_type if self._entry else self._default_entry_type
        idx = self.type_combo.findData(initial_type)
        if idx >= 0:
            self.type_combo.setCurrentIndex(idx)

        self.english_edit = QLineEdit(self._entry.english_text if self._entry else "")
        self.english_edit.setPlaceholderText("ör. ubiquitous")

        self.turkish_edit = QLineEdit(self._entry.turkish_meaning if self._entry else "")
        self.turkish_edit.setPlaceholderText("ör. her yerde bulunan")

        self.phonetic_edit = QLineEdit(self._entry.phonetic if self._entry else "")
        self.phonetic_edit.setPlaceholderText("ör. /juːˈbɪk.wɪ.təs/")

        self.definition_edit = QTextEdit(
            self._entry.english_definition if self._entry else ""
        )
        self.definition_edit.setFixedHeight(64)
        self.definition_edit.setPlaceholderText("İngilizce açıklama (opsiyonel)")

        self.example_edit = QTextEdit(
            self._entry.example_sentence if self._entry else ""
        )
        self.example_edit.setFixedHeight(64)
        self.example_edit.setPlaceholderText("Örnek cümle (opsiyonel)")

        self.notes_edit = QTextEdit(self._entry.notes if self._entry else "")
        self.notes_edit.setFixedHeight(60)
        self.notes_edit.setPlaceholderText("Kişisel notlar")

        self.mastered_check = QCheckBox("Öğrenildi olarak işaretle")
        self.mastered_check.setChecked(self._entry.mastered if self._entry else False)

        form.addRow("Tür:", self.type_combo)
        form.addRow("İngilizce:", self.english_edit)
        form.addRow("Türkçe Anlam:", self.turkish_edit)
        form.addRow("Okunuş (IPA):", self.phonetic_edit)
        form.addRow("İngilizce Tanım:", self.definition_edit)
        form.addRow("Örnek Cümle:", self.example_edit)
        form.addRow("Notlar:", self.notes_edit)
        form.addRow("", self.mastered_check)

        layout.addLayout(form)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_btn = QPushButton("İptal")
        cancel_btn.clicked.connect(self.reject)

        save_btn = QPushButton("Kaydet")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._on_accept)

        buttons.addWidget(cancel_btn)
        buttons.addWidget(save_btn)
        layout.addLayout(buttons)

    def _on_accept(self) -> None:
        if not self.english_edit.text().strip():
            QMessageBox.warning(self, "Eksik Alan", "İngilizce kelime veya metin boş olamaz.")
            return
        self.accept()

    def values(self) -> dict:
        return {
            "entry_type": self.type_combo.currentData(),
            "english_text": self.english_edit.text().strip(),
            "turkish_meaning": self.turkish_edit.text().strip(),
            "phonetic": self.phonetic_edit.text().strip(),
            "english_definition": self.definition_edit.toPlainText().strip(),
            "example_sentence": self.example_edit.toPlainText().strip(),
            "notes": self.notes_edit.toPlainText().strip(),
            "mastered": self.mastered_check.isChecked(),
        }


_MODIFIER_KEYS = {
    int(Qt.Key.Key_Control),
    int(Qt.Key.Key_Shift),
    int(Qt.Key.Key_Alt),
    int(Qt.Key.Key_AltGr),
    int(Qt.Key.Key_Meta),
}


def qt_key_event_to_hotkey(key: int, modifiers: Qt.KeyboardModifier) -> str | None:
    """Convert a Qt key press + modifiers into '<ctrl>+<shift>+z' format."""
    if key in _MODIFIER_KEYS:
        return None

    parts: list[str] = []
    if modifiers & Qt.KeyboardModifier.ControlModifier:
        parts.append("<ctrl>")
    if modifiers & Qt.KeyboardModifier.ShiftModifier:
        parts.append("<shift>")
    if modifiers & Qt.KeyboardModifier.AltModifier:
        parts.append("<alt>")
    if modifiers & Qt.KeyboardModifier.MetaModifier:
        parts.append("<cmd>")

    key_token: str | None = None
    if int(Qt.Key.Key_A) <= key <= int(Qt.Key.Key_Z):
        key_token = chr(key).lower()
    elif int(Qt.Key.Key_0) <= key <= int(Qt.Key.Key_9):
        key_token = chr(key)
    elif int(Qt.Key.Key_F1) <= key <= int(Qt.Key.Key_F24):
        fnum = key - int(Qt.Key.Key_F1) + 1
        key_token = f"<f{fnum}>"
    elif key == int(Qt.Key.Key_Space):
        key_token = "<space>"

    if key_token is None:
        return None

    is_function_key = key_token.startswith("<f")
    if not parts and not is_function_key:
        return None

    parts.append(key_token)
    candidate = "+".join(parts)
    return candidate if validate_hotkey(candidate) else None


class HotkeyCaptureButton(QPushButton):
    """Click and press any key combination to record a new global hotkey."""

    hotkey_recorded = Signal(str)
    invalid_attempt = Signal(str)

    def __init__(self, initial_hotkey: str, parent=None) -> None:
        super().__init__(parent)
        self._hotkey = initial_hotkey
        self._recording = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._start_recording)
        self._refresh_label()

    def set_hotkey(self, hotkey: str) -> None:
        self._hotkey = hotkey
        self._recording = False
        self._refresh_label()

    def _start_recording(self) -> None:
        self._recording = True
        self.setText("Tuşlara basın... (Esc: İptal)")
        self.setStyleSheet(
            "QPushButton { border: 1px solid #38bdf8; color: #38bdf8; background-color: #0f172a; }"
        )
        self.setFocus()

    def _stop_recording(self) -> None:
        self._recording = False
        self.setStyleSheet("")
        self._refresh_label()

    def _refresh_label(self) -> None:
        if validate_hotkey(self._hotkey):
            self.setText(f"{format_hotkey_display(self._hotkey)}  (Değiştirmek için tıkla)")
        else:
            self.setText("Kısayol kaydetmek için tıkla")

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if not self._recording:
            super().keyPressEvent(event)
            return

        key = event.key()
        mods = event.modifiers()
        if key in _MODIFIER_KEYS:
            return

        if key == int(Qt.Key.Key_Escape) and mods == Qt.KeyboardModifier.NoModifier:
            self._stop_recording()
            return

        recorded = qt_key_event_to_hotkey(key, mods)
        if recorded is None:
            self.invalid_attempt.emit(
                "Ctrl/Alt/Shift + Harf/Rakam veya F1–F12 tuşlarından birini kullanın."
            )
            return

        self._hotkey = recorded
        self._stop_recording()
        self.hotkey_recorded.emit(recorded)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        if self._recording:
            self._stop_recording()
        super().focusOutEvent(event)


class SettingsDialog(QDialog):
    """Settings dialog for global hotkey and capture behavior."""

    PRESETS = [
        ("Ctrl + Shift + Z (Önerilen)", "<ctrl>+<shift>+z"),
        ("Ctrl + Shift + D", "<ctrl>+<shift>+d"),
        ("Ctrl + Alt + D", "<ctrl>+<alt>+d"),
        ("Alt + Q", "<alt>+q"),
        ("F9", "<f9>"),
        ("Özel...", "__custom__"),
    ]

    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self._settings = settings
        self.setWindowTitle("Uygulama Ayarları")
        self.setMinimumWidth(450)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.preset_combo = QComboBox()
        matched_index = len(self.PRESETS) - 1
        for idx, (label, val) in enumerate(self.PRESETS):
            self.preset_combo.addItem(label, val)
            if val == self._settings.hotkey:
                matched_index = idx
        self.preset_combo.setCurrentIndex(matched_index)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)

        self.record_btn = HotkeyCaptureButton(self._settings.hotkey)
        self.record_btn.hotkey_recorded.connect(self._on_hotkey_recorded)
        self.record_btn.invalid_attempt.connect(self._show_record_warning)

        self.hotkey_edit = QLineEdit(self._settings.hotkey)
        self.hotkey_edit.setPlaceholderText("ör. <ctrl>+<shift>+z")
        self.hotkey_edit.textChanged.connect(self._on_hotkey_text_changed)

        self.preview_label = QLabel()
        self.preview_label.setStyleSheet("color: #38bdf8; font-size: 12px;")

        self.ocr_record_btn = HotkeyCaptureButton(self._settings.ocr_hotkey)
        self.ocr_record_btn.hotkey_recorded.connect(self._on_ocr_hotkey_recorded)
        self.ocr_record_btn.invalid_attempt.connect(self._show_record_warning)

        self.ocr_hotkey_edit = QLineEdit(self._settings.ocr_hotkey)
        self.ocr_hotkey_edit.setPlaceholderText("ör. <ctrl>+<shift>+x")
        self.ocr_hotkey_edit.textChanged.connect(self._on_ocr_hotkey_text_changed)

        self.popup_check = QCheckBox("Kısayol sonrası sağ altta bilgi/düzenleme kartı göster")
        self.popup_check.setChecked(self._settings.show_popup_on_capture)

        self.popup_duration_spin = QDoubleSpinBox()
        self.popup_duration_spin.setRange(1.0, 15.0)
        self.popup_duration_spin.setSingleStep(0.5)
        self.popup_duration_spin.setDecimals(1)
        self.popup_duration_spin.setSuffix(" sn")
        self.popup_duration_spin.setValue(self._settings.popup_duration_sec)

        self.definition_check = QCheckBox(
            "Tek kelimeler için İngilizce tanım ve okunuş (IPA) getir"
        )
        self.definition_check.setChecked(self._settings.fetch_english_definition)

        self.minimized_check = QCheckBox("Başlangıçta sistem tepsisinde (gizli) başlat")
        self.minimized_check.setChecked(self._settings.start_minimized)

        form.addRow("Tuşla Değiştir:", self.record_btn)
        form.addRow("Hazır Kısayol:", self.preset_combo)
        form.addRow("Kısayol Kodu:", self.hotkey_edit)
        form.addRow("Ekran OCR Kısayolu:", self.ocr_record_btn)
        form.addRow("OCR Kısayol Kodu:", self.ocr_hotkey_edit)
        form.addRow("Önizleme:", self.preview_label)
        form.addRow("", self.popup_check)
        form.addRow("Bildirim Süresi:", self.popup_duration_spin)
        form.addRow("", self.definition_check)
        form.addRow("", self.minimized_check)

        layout.addLayout(form)

        hint = QLabel(
            "İpucu: Bir metni tarayıcıda veya PDF'de seçip kısayola bastığınızda "
            "metin otomatik çevrilir ve SQLite sözlüğünüze eklenir."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #94a3b8; font-size: 11px; margin-top: 6px;")
        layout.addWidget(hint)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_btn = QPushButton("İptal")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Kaydet")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._on_save)
        buttons.addWidget(cancel_btn)
        buttons.addWidget(save_btn)
        layout.addLayout(buttons)

        self._update_preview()

    def _on_preset_changed(self) -> None:
        val = self.preset_combo.currentData()
        if val and val != "__custom__":
            self.hotkey_edit.setText(val)

    def _on_hotkey_recorded(self, recorded: str) -> None:
        self.hotkey_edit.setText(recorded)

    def _on_ocr_hotkey_recorded(self, recorded: str) -> None:
        self.ocr_hotkey_edit.setText(recorded)

    def _on_ocr_hotkey_text_changed(self) -> None:
        raw = self.ocr_hotkey_edit.text().strip()
        self.ocr_record_btn.set_hotkey(raw)
        if validate_hotkey(raw):
            self.preview_label.setText(f"OCR Kısayolu: {format_hotkey_display(raw)}")
            self.preview_label.setStyleSheet("color: #34d399; font-size: 12px;")
        else:
            self.preview_label.setText("Geçersiz OCR kısayolu (ör: <ctrl>+<shift>+x)")
            self.preview_label.setStyleSheet("color: #f87171; font-size: 12px;")

    def _on_hotkey_text_changed(self) -> None:
        raw = self.hotkey_edit.text().strip()
        self.record_btn.set_hotkey(raw)
        matched = self.preset_combo.findData(raw)
        self.preset_combo.blockSignals(True)
        self.preset_combo.setCurrentIndex(
            matched if matched >= 0 else self.preset_combo.count() - 1
        )
        self.preset_combo.blockSignals(False)
        self._update_preview()

    def _show_record_warning(self, message: str) -> None:
        self.preview_label.setText(message)
        self.preview_label.setStyleSheet("color: #fbbf24; font-size: 12px;")

    def _update_preview(self) -> None:
        raw = self.hotkey_edit.text().strip()
        if validate_hotkey(raw):
            self.preview_label.setText(f"Geçerli: {format_hotkey_display(raw)}")
            self.preview_label.setStyleSheet("color: #34d399; font-size: 12px;")
        else:
            self.preview_label.setText("Geçersiz format (ör: <ctrl>+<shift>+d)")
            self.preview_label.setStyleSheet("color: #f87171; font-size: 12px;")

    def _on_save(self) -> None:
        raw = self.hotkey_edit.text().strip()
        ocr_raw = self.ocr_hotkey_edit.text().strip()
        if not validate_hotkey(raw):
            QMessageBox.warning(
                self,
                "Geçersiz Kısayol",
                "Lütfen geçerli bir kısayol girin (ör. <ctrl>+<shift>+z veya <f9>).",
            )
            return
        if not validate_hotkey(ocr_raw):
            QMessageBox.warning(
                self,
                "Geçersiz OCR Kısayolu",
                "Lütfen geçerli bir ekran OCR kısayolu girin (ör. <ctrl>+<shift>+x).",
            )
            return
        self.accept()

    def updated_settings(self) -> AppSettings:
        return AppSettings(
            hotkey=self.hotkey_edit.text().strip(),
            ocr_hotkey=self.ocr_hotkey_edit.text().strip(),
            source_lang=self._settings.source_lang,
            target_lang=self._settings.target_lang,
            show_popup_on_capture=self.popup_check.isChecked(),
            popup_duration_sec=float(self.popup_duration_spin.value()),
            fetch_english_definition=self.definition_check.isChecked(),
            start_minimized=self.minimized_check.isChecked(),
        )
