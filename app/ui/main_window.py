from __future__ import annotations

import random
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QSystemTrayIcon,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.audio import PronunciationPlayer
from app.capture import SelectionCaptureService, format_hotkey_display
from app.config import AppSettings, load_settings, save_settings
from app.database import (
    ENTRY_TYPE_SENTENCE,
    ENTRY_TYPE_WORD,
    DictionaryDB,
    DictionaryEntry,
)
from app.ocr import extract_text_from_image
from app.translator import TranslationResult, translate_and_lookup
from app.ui.dialogs import EntryDialog, SettingsDialog
from app.ui.popup import CapturePopup
from app.ui.snip_overlay import ScreenSnipOverlay
from app.ui.styles import create_app_icon


class CaptureBridge(QObject):
    """Thread-safe signal bridge from hotkey thread to Qt main thread."""

    text_captured = Signal(str)
    ocr_triggered = Signal()


class OcrWorkerSignals(QObject):
    finished = Signal(str)
    failed = Signal(str)


class OcrWorker(QRunnable):
    """Background worker that extracts text from screenshot bytes via RapidOCR."""

    def __init__(self, image_bytes: bytes) -> None:
        super().__init__()
        self.image_bytes = image_bytes
        self.signals = OcrWorkerSignals()

    def run(self) -> None:
        try:
            text = extract_text_from_image(self.image_bytes)
            self.signals.finished.emit(text)
        except Exception as exc:
            self.signals.failed.emit(str(exc))


class TranslateWorkerSignals(QObject):
    finished = Signal(object)


class TranslateWorker(QRunnable):
    """Background worker that translates text without blocking the UI."""

    def __init__(
        self,
        text: str,
        source_lang: str,
        target_lang: str,
        fetch_definition: bool,
    ) -> None:
        super().__init__()
        self.text = text
        self.source_lang = source_lang
        self.target_lang = target_lang
        self.fetch_definition = fetch_definition
        self.signals = TranslateWorkerSignals()

    def run(self) -> None:
        result = translate_and_lookup(
            self.text,
            source_lang=self.source_lang,
            target_lang=self.target_lang,
            fetch_definition=self.fetch_definition,
        )
        self.signals.finished.emit(result)


class StatCard(QFrame):
    def __init__(self, title: str) -> None:
        super().__init__()
        self.setObjectName("StatCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)

        self.value_label = QLabel("0")
        self.value_label.setObjectName("StatValue")
        self.title_label = QLabel(title)
        self.title_label.setObjectName("StatTitle")

        layout.addWidget(self.value_label)
        layout.addWidget(self.title_label)

    def set_value(self, value: int) -> None:
        self.value_label.setText(str(value))


class DictionaryPanel(QWidget):
    """Reusable tab panel for either Words ('word') or Sentences ('sentence')."""

    data_changed = Signal(object)  # emits selected/updated entry_id or None
    status_message = Signal(str, int)
    speak_requested = Signal(str)

    def __init__(self, db: DictionaryDB, entry_type: str, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.entry_type = entry_type
        self._selected_entry_id: int | None = None
        self._current_english_text: str = ""
        self._entries_cache: list[DictionaryEntry] = []
        self._is_word = entry_type == ENTRY_TYPE_WORD
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(10)

        # Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self.search_input = QLineEdit()
        placeholder = (
            "Kelime ara (İngilizce, Türkçe, tanım veya notlar)..."
            if self._is_word
            else "Cümle ara (İngilizce, Türkçe veya notlar)..."
        )
        self.search_input.setPlaceholderText(placeholder)
        self.search_input.textChanged.connect(self.refresh)
        toolbar.addWidget(self.search_input, 1)

        self.filter_combo = QComboBox()
        self.filter_combo.addItem("Tümü", "all")
        self.filter_combo.addItem("Öğreniliyor", "learning")
        self.filter_combo.addItem("Öğrenildi", "mastered")
        self.filter_combo.currentIndexChanged.connect(self.refresh)
        toolbar.addWidget(self.filter_combo)

        add_btn = QPushButton("+ Kelime Ekle" if self._is_word else "+ Cümle Ekle")
        add_btn.setObjectName("PrimaryButton")
        add_btn.clicked.connect(self._add_manual_entry)
        toolbar.addWidget(add_btn)

        export_btn = QPushButton("CSV Dışa Aktar")
        export_btn.clicked.connect(self._export_csv)
        toolbar.addWidget(export_btn)

        layout.addLayout(toolbar)

        # Splitter: Table + Detail Inspector
        splitter = QSplitter(Qt.Orientation.Horizontal)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            [
                "İngilizce Kelime" if self._is_word else "İngilizce Cümle",
                "Türkçe Anlam",
                "Tekrar",
                "Durum",
                "Güncelleme",
            ]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)

        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.cellDoubleClicked.connect(self._on_double_clicked)
        splitter.addWidget(self.table)

        # Detail panel
        self.detail_card = QFrame()
        self.detail_card.setObjectName("DetailCard")
        self.detail_card.setMinimumWidth(300)
        detail_layout = QVBoxLayout(self.detail_card)
        detail_layout.setContentsMargins(14, 14, 14, 14)
        detail_layout.setSpacing(8)

        detail_header = QHBoxLayout()
        self.detail_word_label = QLabel("Bir kayıt seçin")
        self.detail_word_label.setWordWrap(True)
        self.detail_word_label.setStyleSheet(
            "font-size: 16px; font-weight: 700; color: #f8fafc;"
        )
        detail_header.addWidget(self.detail_word_label, 1)

        self.detail_speak_btn = QPushButton("🔊 Dinle")
        self.detail_speak_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.detail_speak_btn.clicked.connect(self._on_speak_clicked)
        detail_header.addWidget(self.detail_speak_btn, 0, Qt.AlignmentFlag.AlignTop)
        detail_layout.addLayout(detail_header)

        self.detail_phonetic_label = QLabel("")
        self.detail_phonetic_label.setStyleSheet("color: #38bdf8; font-size: 12px;")
        detail_layout.addWidget(self.detail_phonetic_label)

        detail_layout.addWidget(QLabel("Türkçe Anlam"))
        self.detail_tr_edit = QLineEdit()
        detail_layout.addWidget(self.detail_tr_edit)

        detail_layout.addWidget(QLabel("Kategori"))
        self.detail_type_combo = QComboBox()
        self.detail_type_combo.addItem("Kelime", ENTRY_TYPE_WORD)
        self.detail_type_combo.addItem("Cümle / İfade", ENTRY_TYPE_SENTENCE)
        detail_layout.addWidget(self.detail_type_combo)

        detail_layout.addWidget(QLabel("İngilizce Tanım"))
        self.detail_def_edit = QTextEdit()
        self.detail_def_edit.setFixedHeight(58)
        detail_layout.addWidget(self.detail_def_edit)

        detail_layout.addWidget(QLabel("Örnek Cümle"))
        self.detail_example_edit = QTextEdit()
        self.detail_example_edit.setFixedHeight(56)
        detail_layout.addWidget(self.detail_example_edit)

        detail_layout.addWidget(QLabel("Notlar"))
        self.detail_notes_edit = QTextEdit()
        self.detail_notes_edit.setFixedHeight(56)
        detail_layout.addWidget(self.detail_notes_edit)

        detail_actions = QHBoxLayout()
        self.detail_save_btn = QPushButton("Kaydet")
        self.detail_save_btn.setObjectName("PrimaryButton")
        self.detail_save_btn.clicked.connect(self._save_detail_changes)

        self.detail_master_btn = QPushButton("Öğrendim")
        self.detail_master_btn.setObjectName("SuccessButton")
        self.detail_master_btn.clicked.connect(self._toggle_selected_mastered)

        self.detail_delete_btn = QPushButton("Sil")
        self.detail_delete_btn.setObjectName("DangerButton")
        self.detail_delete_btn.clicked.connect(self._delete_selected_entry)

        detail_actions.addWidget(self.detail_save_btn)
        detail_actions.addWidget(self.detail_master_btn)
        detail_actions.addWidget(self.detail_delete_btn)
        detail_layout.addLayout(detail_actions)
        detail_layout.addStretch()

        self._set_detail_enabled(False)

        splitter.addWidget(self.detail_card)
        splitter.setSizes([660, 360])
        layout.addWidget(splitter, 1)

    def refresh(self, *_args, select_id: int | None = None) -> None:
        target_id = select_id if select_id is not None else self._selected_entry_id
        search = self.search_input.text()
        filter_mode = self.filter_combo.currentData() or "all"

        self._entries_cache = self.db.list_entries(
            search=search,
            filter_mode=filter_mode,
            entry_type=self.entry_type,
        )
        self.table.blockSignals(True)
        self.table.setRowCount(len(self._entries_cache))

        selected_row = -1
        for row_idx, entry in enumerate(self._entries_cache):
            en_item = QTableWidgetItem(entry.english_text)
            en_item.setData(Qt.ItemDataRole.UserRole, entry.id)

            tr_item = QTableWidgetItem(entry.turkish_meaning or "—")
            count_item = QTableWidgetItem(f"{entry.lookup_count}x")
            count_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            status_text = "Öğrenildi" if entry.mastered else "Öğreniliyor"
            status_item = QTableWidgetItem(status_text)
            status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            date_item = QTableWidgetItem(entry.updated_at[:16].replace("T", " "))

            self.table.setItem(row_idx, 0, en_item)
            self.table.setItem(row_idx, 1, tr_item)
            self.table.setItem(row_idx, 2, count_item)
            self.table.setItem(row_idx, 3, status_item)
            self.table.setItem(row_idx, 4, date_item)

            if target_id is not None and entry.id == target_id:
                selected_row = row_idx

        self.table.blockSignals(False)

        if selected_row >= 0:
            self.table.selectRow(selected_row)
            self._populate_detail(self._entries_cache[selected_row])
        elif self._entries_cache:
            self.table.selectRow(0)
            self._populate_detail(self._entries_cache[0])
        else:
            self._selected_entry_id = None
            self._clear_detail()

    def _on_selection_changed(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            self._selected_entry_id = None
            self._clear_detail()
            return
        row_idx = rows[0].row()
        if 0 <= row_idx < len(self._entries_cache):
            self._populate_detail(self._entries_cache[row_idx])

    def _on_double_clicked(self, row: int, _col: int) -> None:
        if not (0 <= row < len(self._entries_cache)):
            return
        entry = self._entries_cache[row]
        dlg = EntryDialog(entry=entry, parent=self)
        if dlg.exec():
            vals = dlg.values()
            try:
                updated = self.db.update_entry(entry_id=entry.id, **vals)
                self.data_changed.emit(updated.id if updated else None)
            except Exception as exc:
                QMessageBox.warning(self, "Hata", f"Kayıt güncellenemedi: {exc}")

    def _set_detail_enabled(self, enabled: bool) -> None:
        for widget in (
            self.detail_speak_btn,
            self.detail_tr_edit,
            self.detail_type_combo,
            self.detail_def_edit,
            self.detail_example_edit,
            self.detail_notes_edit,
            self.detail_save_btn,
            self.detail_master_btn,
            self.detail_delete_btn,
        ):
            widget.setEnabled(enabled)

    def _clear_detail(self) -> None:
        self._current_english_text = ""
        self.detail_word_label.setText("Bir kayıt seçin")
        self.detail_phonetic_label.setText("")
        self.detail_tr_edit.clear()
        self.detail_def_edit.clear()
        self.detail_example_edit.clear()
        self.detail_notes_edit.clear()
        self._set_detail_enabled(False)

    def _populate_detail(self, entry: DictionaryEntry) -> None:
        self._selected_entry_id = entry.id
        self._current_english_text = entry.english_text
        self.detail_word_label.setText(entry.english_text)
        phonetic_parts = [p for p in (entry.phonetic, f"{entry.lookup_count}x bakıldı") if p]
        self.detail_phonetic_label.setText(" • ".join(phonetic_parts))
        self.detail_tr_edit.setText(entry.turkish_meaning)
        type_idx = self.detail_type_combo.findData(entry.entry_type)
        if type_idx >= 0:
            self.detail_type_combo.setCurrentIndex(type_idx)
        self.detail_def_edit.setPlainText(entry.english_definition)
        self.detail_example_edit.setPlainText(entry.example_sentence)
        self.detail_notes_edit.setPlainText(entry.notes)
        self.detail_master_btn.setText(
            "Tekrar Öğren" if entry.mastered else "Öğrendim"
        )
        self._set_detail_enabled(True)

    def _on_speak_clicked(self) -> None:
        if self._current_english_text:
            self.speak_requested.emit(self._current_english_text)

    def _save_detail_changes(self) -> None:
        if self._selected_entry_id is None:
            return
        entry = self.db.get_entry(self._selected_entry_id)
        if not entry:
            return
        updated = self.db.update_entry(
            entry_id=entry.id,
            english_text=entry.english_text,
            turkish_meaning=self.detail_tr_edit.text().strip(),
            english_definition=self.detail_def_edit.toPlainText().strip(),
            phonetic=entry.phonetic,
            example_sentence=self.detail_example_edit.toPlainText().strip(),
            notes=self.detail_notes_edit.toPlainText().strip(),
            mastered=entry.mastered,
            entry_type=self.detail_type_combo.currentData(),
        )
        self.data_changed.emit(updated.id if updated else None)
        self.status_message.emit("Değişiklikler kaydedildi.", 3000)

    def _toggle_selected_mastered(self) -> None:
        if self._selected_entry_id is None:
            return
        updated = self.db.toggle_mastered(self._selected_entry_id)
        if updated:
            self.data_changed.emit(updated.id)

    def _delete_selected_entry(self) -> None:
        if self._selected_entry_id is None:
            return
        entry = self.db.get_entry(self._selected_entry_id)
        if not entry:
            return
        reply = QMessageBox.question(
            self,
            "Kaydı Sil",
            f"'{entry.english_text}' sözlükten silinsin mi?",
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.db.delete_entry(entry.id)
            self._selected_entry_id = None
            self.data_changed.emit(None)

    def _add_manual_entry(self) -> None:
        dlg = EntryDialog(default_entry_type=self.entry_type, parent=self)
        if dlg.exec():
            vals = dlg.values()
            entry, _ = self.db.add_or_update_entry(
                english_text=vals["english_text"],
                turkish_meaning=vals["turkish_meaning"],
                english_definition=vals["english_definition"],
                phonetic=vals["phonetic"],
                example_sentence=vals["example_sentence"],
                notes=vals["notes"],
                entry_type=vals["entry_type"],
            )
            if vals["mastered"] and not entry.mastered:
                self.db.toggle_mastered(entry.id)
            self.data_changed.emit(entry.id)

    def _export_csv(self) -> None:
        default_name = "kelimelerim.csv" if self._is_word else "cumlelerim.csv"
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "CSV Olarak Dışa Aktar",
            str(Path.home() / "Desktop" / default_name),
            "CSV Dosyaları (*.csv)",
        )
        if not path_str:
            return
        count = self.db.export_csv(Path(path_str), entry_type=self.entry_type)
        QMessageBox.information(
            self, "Dışa Aktarıldı", f"{count} kayıt CSV dosyasına aktarıldı."
        )


class MainWindow(QMainWindow):
    """Main personal dictionary window with system tray and global hotkey capture."""

    def __init__(
        self,
        db: DictionaryDB | None = None,
        settings: AppSettings | None = None,
        enable_hotkey: bool = True,
    ) -> None:
        super().__init__()
        self.db = db or DictionaryDB()
        self.settings = settings or load_settings()
        self._enable_hotkey = enable_hotkey
        self._force_quit = False
        self._tray_notified_once = False

        self._flashcards: list[DictionaryEntry] = []
        self._flashcard_index = 0
        self._flashcard_revealed = False

        self._thread_pool = QThreadPool.globalInstance()
        self._bridge = CaptureBridge()
        self._bridge.text_captured.connect(self._on_text_captured)
        self._bridge.ocr_triggered.connect(self._start_screen_snip)

        self.capture_service = SelectionCaptureService(
            on_captured=self._bridge.text_captured.emit,
            hotkey_id=1,
        )
        self.ocr_hotkey_service = SelectionCaptureService(
            on_triggered=self._bridge.ocr_triggered.emit,
            hotkey_id=2,
        )
        self.snip_overlay = ScreenSnipOverlay()
        self.snip_overlay.region_captured.connect(self._on_snip_region_captured)
        self.snip_overlay.canceled.connect(
            lambda: self.statusBar().showMessage("Ekran seçimi iptal edildi.", 2500)
        )

        self.player = PronunciationPlayer(parent=self)
        self.player.error_occurred.connect(
            lambda msg: self.statusBar().showMessage(msg, 4000)
        )

        self.popup = CapturePopup(
            duration_ms=int(self.settings.popup_duration_sec * 1000)
        )
        self.popup.update_requested.connect(self._on_popup_update_meaning)
        self.popup.delete_requested.connect(self._on_popup_delete_entry)
        self.popup.open_main_requested.connect(self.show_and_activate)
        self.popup.speak_requested.connect(self.player.speak)

        self._icon = create_app_icon()
        self.setWindowIcon(self._icon)
        self.setWindowTitle("Kişisel İngilizce Sözlüğüm")
        self.resize(1120, 720)
        self.setMinimumSize(880, 580)

        self._build_ui()
        self._setup_tray()
        self._reload_all()

        if self._enable_hotkey:
            self._start_hotkey_listener()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 16, 18, 12)
        root.setSpacing(14)

        # Header
        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Kişisel İngilizce Sözlüğüm")
        title.setObjectName("TitleLabel")
        subtitle = QLabel(
            "Herhangi bir yerde İngilizce metin seçip kısayola basın; kelimeler ve cümleler ayrı sekmelere kaydedilsin."
        )
        subtitle.setObjectName("SubtitleLabel")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col)
        header.addStretch()

        self.hotkey_badge = QPushButton()
        self.hotkey_badge.setObjectName("HotkeyBadge")
        self.hotkey_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hotkey_badge.setToolTip("Kısayolu değiştirmek için tıklayın")
        self.hotkey_badge.clicked.connect(self._open_settings)
        self._refresh_hotkey_badge()
        header.addWidget(self.hotkey_badge)

        self.ocr_btn = QPushButton("📷 Ekran Çevir")
        self.ocr_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ocr_btn.setToolTip(
            f"Ekran görüntüsü alarak çevir ({format_hotkey_display(self.settings.ocr_hotkey)})"
        )
        self.ocr_btn.clicked.connect(self._start_screen_snip)
        header.addWidget(self.ocr_btn)

        settings_btn = QPushButton("Ayarlar")
        settings_btn.clicked.connect(self._open_settings)
        header.addWidget(settings_btn)
        root.addLayout(header)

        # Stats
        stats_row = QHBoxLayout()
        stats_row.setSpacing(10)
        self.stat_total = StatCard("Toplam Kayıt")
        self.stat_words = StatCard("Kelimeler")
        self.stat_sentences = StatCard("Cümleler")
        self.stat_learning = StatCard("Öğreniliyor")
        self.stat_mastered = StatCard("Öğrenildi")
        self.stat_today = StatCard("Bugün Eklenen")
        for card in (
            self.stat_total,
            self.stat_words,
            self.stat_sentences,
            self.stat_learning,
            self.stat_mastered,
            self.stat_today,
        ):
            stats_row.addWidget(card)
        root.addLayout(stats_row)

        # Tabs
        self.tabs = QTabWidget()
        self.words_panel = DictionaryPanel(self.db, ENTRY_TYPE_WORD, parent=self)
        self.words_panel.data_changed.connect(self._on_panel_data_changed)
        self.words_panel.status_message.connect(self.statusBar().showMessage)
        self.words_panel.speak_requested.connect(self.player.speak)

        self.sentences_panel = DictionaryPanel(self.db, ENTRY_TYPE_SENTENCE, parent=self)
        self.sentences_panel.data_changed.connect(self._on_panel_data_changed)
        self.sentences_panel.status_message.connect(self.statusBar().showMessage)
        self.sentences_panel.speak_requested.connect(self.player.speak)

        self.tabs.addTab(self.words_panel, "Kelimeler")
        self.tabs.addTab(self.sentences_panel, "Cümleler")
        self.tabs.addTab(self._build_flashcard_tab(), "Tekrar (Flashcard)")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        root.addWidget(self.tabs, 1)

        self.statusBar().showMessage("Hazır • Kısayol dinleniyor.")

    def _build_flashcard_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(14)

        top = QHBoxLayout()
        self.fc_type_combo = QComboBox()
        self.fc_type_combo.addItem("Kelimeler ve Cümleler", None)
        self.fc_type_combo.addItem("Sadece Kelimeler", ENTRY_TYPE_WORD)
        self.fc_type_combo.addItem("Sadece Cümleler", ENTRY_TYPE_SENTENCE)
        self.fc_type_combo.currentIndexChanged.connect(self._load_flashcards)
        top.addWidget(self.fc_type_combo)

        self.fc_mode_combo = QComboBox()
        self.fc_mode_combo.addItem("Öğrenilenler", "learning")
        self.fc_mode_combo.addItem("Tümü", "all")
        self.fc_mode_combo.currentIndexChanged.connect(self._load_flashcards)
        top.addWidget(self.fc_mode_combo)

        shuffle_btn = QPushButton("Karıştır")
        shuffle_btn.clicked.connect(self._shuffle_flashcards)
        top.addWidget(shuffle_btn)
        top.addStretch()

        self.fc_progress_label = QLabel("0 / 0")
        self.fc_progress_label.setStyleSheet("color: #94a3b8; font-weight: 600;")
        top.addWidget(self.fc_progress_label)
        layout.addLayout(top)

        self.fc_frame = QFrame()
        self.fc_frame.setObjectName("FlashcardFrame")
        fc_layout = QVBoxLayout(self.fc_frame)
        fc_layout.setContentsMargins(32, 36, 32, 32)
        fc_layout.setSpacing(12)

        fc_layout.addStretch()

        self.fc_word_label = QLabel("Sözlüğünüzde henüz kayıt yok.")
        self.fc_word_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fc_word_label.setWordWrap(True)
        self.fc_word_label.setStyleSheet(
            "font-size: 26px; font-weight: 700; color: #f8fafc;"
        )
        fc_layout.addWidget(self.fc_word_label)

        self.fc_phonetic_label = QLabel("")
        self.fc_phonetic_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fc_phonetic_label.setStyleSheet("font-size: 14px; color: #38bdf8;")
        fc_layout.addWidget(self.fc_phonetic_label)

        self.fc_answer_label = QLabel("")
        self.fc_answer_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fc_answer_label.setWordWrap(True)
        self.fc_answer_label.setStyleSheet(
            "font-size: 20px; font-weight: 600; color: #34d399; margin-top: 10px;"
        )
        fc_layout.addWidget(self.fc_answer_label)

        self.fc_extra_label = QLabel("")
        self.fc_extra_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fc_extra_label.setWordWrap(True)
        self.fc_extra_label.setStyleSheet("font-size: 13px; color: #cbd5e1;")
        fc_layout.addWidget(self.fc_extra_label)

        fc_layout.addStretch()

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch()

        self.fc_speak_btn = QPushButton("🔊 Dinle")
        self.fc_speak_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fc_speak_btn.clicked.connect(self._speak_flashcard)

        self.fc_reveal_btn = QPushButton("Anlamı Göster")
        self.fc_reveal_btn.setObjectName("PrimaryButton")
        self.fc_reveal_btn.clicked.connect(self._reveal_flashcard)

        self.fc_next_btn = QPushButton("Sonraki Kart")
        self.fc_next_btn.clicked.connect(self._next_flashcard)

        self.fc_master_btn = QPushButton("Öğrendim ✓")
        self.fc_master_btn.setObjectName("SuccessButton")
        self.fc_master_btn.clicked.connect(self._mark_flashcard_mastered)

        btn_row.addWidget(self.fc_speak_btn)
        btn_row.addWidget(self.fc_reveal_btn)
        btn_row.addWidget(self.fc_next_btn)
        btn_row.addWidget(self.fc_master_btn)
        btn_row.addStretch()
        fc_layout.addLayout(btn_row)

        layout.addWidget(self.fc_frame, 1)
        return tab

    def _setup_tray(self) -> None:
        self.tray_icon = QSystemTrayIcon(self._icon, self)
        self.tray_icon.setToolTip("Kişisel İngilizce Sözlüğüm")

        menu = QMenu(self)
        open_action = QAction("Sözlüğü Aç", self)
        open_action.triggered.connect(self.show_and_activate)

        settings_action = QAction("Ayarlar", self)
        settings_action.triggered.connect(self._open_settings)

        quit_action = QAction("Çıkış", self)
        quit_action.triggered.connect(self.quit_app)

        menu.addAction(open_action)
        menu.addAction(settings_action)
        menu.addSeparator()
        menu.addAction(quit_action)

        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.show_and_activate()

    def show_and_activate(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _start_hotkey_listener(self) -> None:
        errors: list[str] = []
        try:
            self.capture_service.start(self.settings.hotkey)
        except Exception as exc:
            errors.append(f"Metin kısayolu: {exc}")
        try:
            self.ocr_hotkey_service.start(self.settings.ocr_hotkey)
        except Exception as exc:
            errors.append(f"OCR kısayolu: {exc}")
        self._refresh_hotkey_badge()
        if errors:
            self.statusBar().showMessage(" • ".join(errors))

    def _start_screen_snip(self) -> None:
        self.statusBar().showMessage("Ekran bölgesini seçin (İptal: Esc)...")
        self.snip_overlay.start_snip()

    def _on_snip_region_captured(self, png_bytes: bytes) -> None:
        self.statusBar().showMessage("Görselden metin okunuyor (OCR)...")
        worker = OcrWorker(png_bytes)
        worker.signals.finished.connect(self._on_ocr_finished)
        worker.signals.failed.connect(self._on_ocr_failed)
        self._thread_pool.start(worker)

    def _on_ocr_finished(self, text: str) -> None:
        if not text:
            self.statusBar().showMessage("Seçilen alanda okunabilir metin bulunamadı.", 4000)
            if self.tray_icon.isVisible() and not self.isVisible():
                self.tray_icon.showMessage(
                    "Metin Bulunamadı",
                    "Seçilen ekran bölgesinde okunabilir metin algılanamadı.",
                    QSystemTrayIcon.MessageIcon.Information,
                    2500,
                )
            return
        self._on_text_captured(text)

    def _on_ocr_failed(self, error_msg: str) -> None:
        self.statusBar().showMessage(f"OCR hatası: {error_msg}", 5000)

    def _refresh_hotkey_badge(self) -> None:
        self.hotkey_badge.setText(
            f"Kısayol: {format_hotkey_display(self.settings.hotkey)} ✎"
        )
        if hasattr(self, "ocr_btn"):
            self.ocr_btn.setToolTip(
                f"Ekran görüntüsü alarak çevir ({format_hotkey_display(self.settings.ocr_hotkey)})"
            )

    def _on_text_captured(self, text: str) -> None:
        if not text:
            self.statusBar().showMessage(
                "Seçili metin algılanamadı. Önce metni seçip kısayola basın.", 4000
            )
            if self.tray_icon.isVisible() and not self.isVisible():
                self.tray_icon.showMessage(
                    "Metin Seçilmedi",
                    "Önce bir İngilizce kelime veya cümle seçip kısayola basın.",
                    QSystemTrayIcon.MessageIcon.Information,
                    2500,
                )
            return

        preview = text if len(text) <= 45 else f"{text[:42]}..."
        self.statusBar().showMessage(f"Çevriliyor: {preview}")

        worker = TranslateWorker(
            text=text,
            source_lang=self.settings.source_lang,
            target_lang=self.settings.target_lang,
            fetch_definition=self.settings.fetch_english_definition,
        )
        worker.signals.finished.connect(self._on_translation_finished)
        self._thread_pool.start(worker)

    def _on_translation_finished(self, result: TranslationResult) -> None:
        if not result.english_text:
            return

        entry, is_new = self.db.add_or_update_entry(
            english_text=result.english_text,
            turkish_meaning=result.turkish_meaning,
            english_definition=result.english_definition,
            phonetic=result.phonetic,
            example_sentence=result.example_sentence,
        )
        self._reload_all(select_id=entry.id)

        category = "Kelime" if entry.entry_type == ENTRY_TYPE_WORD else "Cümle"
        status_word = "Eklendi" if is_new else f"Güncellendi ({entry.lookup_count}x)"
        self.statusBar().showMessage(
            f"{category} {status_word}: {entry.english_text} → {entry.turkish_meaning}",
            6000,
        )

        if self.settings.show_popup_on_capture:
            self.popup.show_entry(
                entry,
                is_new=is_new,
                warning=result.error,
                duration_ms=int(self.settings.popup_duration_sec * 1000),
            )
        elif self.tray_icon.isVisible():
            self.tray_icon.showMessage(
                f"{entry.english_text} ({category} {status_word})",
                entry.turkish_meaning or (result.error or "Anlam kaydedildi"),
                QSystemTrayIcon.MessageIcon.Information,
                3500,
            )

    def _on_popup_update_meaning(self, entry_id: int, new_meaning: str) -> None:
        entry = self.db.get_entry(entry_id)
        if not entry:
            return
        self.db.update_entry(
            entry_id=entry.id,
            english_text=entry.english_text,
            turkish_meaning=new_meaning,
            english_definition=entry.english_definition,
            phonetic=entry.phonetic,
            example_sentence=entry.example_sentence,
            notes=entry.notes,
            mastered=entry.mastered,
            entry_type=entry.entry_type,
        )
        self._reload_all(select_id=entry_id)
        self.statusBar().showMessage("Anlam güncellendi.", 3000)

    def _on_popup_delete_entry(self, entry_id: int) -> None:
        self.db.delete_entry(entry_id)
        self._reload_all()
        self.statusBar().showMessage("Kayıt silindi.", 3000)

    def _on_panel_data_changed(self, select_id: object) -> None:
        resolved_id = select_id if isinstance(select_id, int) else None
        self._reload_all(select_id=resolved_id)

    def _reload_all(self, select_id: int | None = None) -> None:
        self._refresh_stats()
        self.words_panel.refresh(select_id=select_id)
        self.sentences_panel.refresh(select_id=select_id)
        self._load_flashcards()

    def _refresh_stats(self) -> None:
        stats = self.db.get_stats()
        self.stat_total.set_value(stats["total"])
        self.stat_words.set_value(stats["words"])
        self.stat_sentences.set_value(stats["sentences"])
        self.stat_learning.set_value(stats["learning"])
        self.stat_mastered.set_value(stats["mastered"])
        self.stat_today.set_value(stats["added_today"])

    def _open_settings(self) -> None:
        if self._enable_hotkey:
            self.capture_service.stop()
            self.ocr_hotkey_service.stop()

        try:
            dlg = SettingsDialog(self.settings, parent=self)
            if dlg.exec():
                new_settings = dlg.updated_settings()
                self.settings = new_settings
                save_settings(self.settings)
                self.popup.set_duration_ms(int(self.settings.popup_duration_sec * 1000))
                self._refresh_hotkey_badge()
                self.statusBar().showMessage("Ayarlar kaydedildi.", 3000)
        finally:
            if self._enable_hotkey:
                self._start_hotkey_listener()

    # --- Flashcard tab ---

    def _on_tab_changed(self, index: int) -> None:
        if index == 2:
            self._load_flashcards()

    def _load_flashcards(self) -> None:
        mode = self.fc_mode_combo.currentData() or "learning"
        entry_type = self.fc_type_combo.currentData()
        self._flashcards = self.db.list_entries(
            filter_mode=mode,
            entry_type=entry_type,
        )
        self._flashcard_index = 0
        self._flashcard_revealed = False
        self._render_flashcard()

    def _shuffle_flashcards(self) -> None:
        random.shuffle(self._flashcards)
        self._flashcard_index = 0
        self._flashcard_revealed = False
        self._render_flashcard()

    def _render_flashcard(self) -> None:
        total = len(self._flashcards)
        if total == 0:
            self.fc_progress_label.setText("0 / 0")
            self.fc_word_label.setText("Bu filtrede tekrar edilecek kayıt yok.")
            self.fc_phonetic_label.setText("")
            self.fc_answer_label.setText("")
            self.fc_extra_label.setText("")
            self.fc_speak_btn.setEnabled(False)
            self.fc_reveal_btn.setEnabled(False)
            self.fc_next_btn.setEnabled(False)
            self.fc_master_btn.setEnabled(False)
            return

        if self._flashcard_index >= total:
            self._flashcard_index = 0

        entry = self._flashcards[self._flashcard_index]
        self.fc_progress_label.setText(f"{self._flashcard_index + 1} / {total}")
        self.fc_word_label.setText(entry.english_text)
        self.fc_phonetic_label.setText(entry.phonetic)

        self.fc_speak_btn.setEnabled(True)
        self.fc_reveal_btn.setEnabled(not self._flashcard_revealed)
        self.fc_next_btn.setEnabled(True)
        self.fc_master_btn.setEnabled(not entry.mastered)

        if self._flashcard_revealed:
            self.fc_answer_label.setText(entry.turkish_meaning or "(Türkçe anlam girilmemiş)")
            extras = [
                part
                for part in (
                    entry.english_definition,
                    f"Örnek: {entry.example_sentence}" if entry.example_sentence else "",
                    f"Not: {entry.notes}" if entry.notes else "",
                )
                if part
            ]
            self.fc_extra_label.setText("\n".join(extras))
        else:
            self.fc_answer_label.setText("")
            self.fc_extra_label.setText("")

    def _speak_flashcard(self) -> None:
        if not self._flashcards:
            return
        entry = self._flashcards[self._flashcard_index]
        self.player.speak(entry.english_text)

    def _reveal_flashcard(self) -> None:
        self._flashcard_revealed = True
        self._render_flashcard()

    def _next_flashcard(self) -> None:
        if not self._flashcards:
            return
        self._flashcard_index = (self._flashcard_index + 1) % len(self._flashcards)
        self._flashcard_revealed = False
        self._render_flashcard()

    def _mark_flashcard_mastered(self) -> None:
        if not self._flashcards:
            return
        entry = self._flashcards[self._flashcard_index]
        if not entry.mastered:
            self.db.toggle_mastered(entry.id)
        self._reload_all()

    # --- Window lifecycle ---

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self._force_quit and QSystemTrayIcon.isSystemTrayAvailable():
            event.ignore()
            self.hide()
            if not self._tray_notified_once:
                self._tray_notified_once = True
                self.tray_icon.showMessage(
                    "Arka Planda Çalışıyor",
                    f"Kısayol aktif ({format_hotkey_display(self.settings.hotkey)}). "
                    "Çıkmak için sağ alttaki ikona sağ tıklayın.",
                    QSystemTrayIcon.MessageIcon.Information,
                    3500,
                )
            return
        self.capture_service.stop()
        self.ocr_hotkey_service.stop()
        super().closeEvent(event)

    def quit_app(self) -> None:
        self._force_quit = True
        self.capture_service.stop()
        self.ocr_hotkey_service.stop()
        self.snip_overlay.close()
        self.player.stop()
        self.popup.close()
        self.tray_icon.hide()
        self.close()
        QApplication.quit()
