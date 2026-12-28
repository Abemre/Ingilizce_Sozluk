from __future__ import annotations

from PySide6.QtCore import QEvent, QTimer, Qt, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.database import DictionaryEntry


class CapturePopup(QWidget):
    """Floating bottom-right toast popup shown after capturing a word/phrase."""

    update_requested = Signal(int, str)
    delete_requested = Signal(int)
    open_main_requested = Signal()
    speak_requested = Signal(str)

    def __init__(self, duration_ms: int = 3500) -> None:
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedWidth(390)

        self._entry_id: int | None = None
        self._current_english: str = ""
        self._duration_ms = max(1000, int(duration_ms))
        self._is_editing = False

        self._auto_close_timer = QTimer(self)
        self._auto_close_timer.setSingleShot(True)
        self._auto_close_timer.timeout.connect(self._on_auto_close_timeout)

        self._build_ui()

    def set_duration_ms(self, duration_ms: int) -> None:
        self._duration_ms = max(1000, int(duration_ms))

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)

        card = QFrame()
        card.setStyleSheet(
            """
            QFrame {
                background-color: #1e293b;
                border: 1px solid #38bdf8;
                border-radius: 12px;
            }
            """
        )
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        header = QHBoxLayout()
        self.badge_label = QLabel("Sözlüğe Eklendi")
        self.badge_label.setStyleSheet(
            "color: #38bdf8; font-weight: 700; font-size: 11px; border: none;"
        )
        header.addWidget(self.badge_label)
        header.addStretch()

        close_btn = QPushButton("✕")
        close_btn.setFixedSize(22, 22)
        close_btn.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: #94a3b8; font-weight: 700; }"
            "QPushButton:hover { color: #f8fafc; }"
        )
        close_btn.clicked.connect(self.hide)
        header.addWidget(close_btn)
        layout.addLayout(header)

        word_row = QHBoxLayout()
        word_row.setSpacing(8)
        self.english_label = QLabel("")
        self.english_label.setWordWrap(True)
        self.english_label.setStyleSheet(
            "color: #f8fafc; font-size: 16px; font-weight: 700; border: none;"
        )
        word_row.addWidget(self.english_label, 1)

        self.speak_btn = QPushButton("🔊 Dinle")
        self.speak_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.speak_btn.setStyleSheet(
            "QPushButton { background-color: #0f172a; border: 1px solid #334155; "
            "border-radius: 6px; padding: 4px 9px; color: #38bdf8; font-weight: 600; font-size: 11px; }"
            "QPushButton:hover { background-color: #1e293b; border-color: #38bdf8; }"
        )
        self.speak_btn.clicked.connect(self._on_speak_clicked)
        word_row.addWidget(self.speak_btn, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(word_row)

        self.meta_label = QLabel("")
        self.meta_label.setWordWrap(True)
        self.meta_label.setStyleSheet(
            "color: #94a3b8; font-size: 11px; border: none;"
        )
        layout.addWidget(self.meta_label)

        self.meaning_edit = QLineEdit()
        self.meaning_edit.setPlaceholderText("Türkçe karşılığı...")
        self.meaning_edit.setStyleSheet(
            """
            QLineEdit {
                background-color: #0f172a;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 6px 8px;
                color: #f1f5f9;
                font-size: 13px;
            }
            QLineEdit:focus { border: 1px solid #38bdf8; }
            """
        )
        self.meaning_edit.returnPressed.connect(self._on_save_clicked)
        self.meaning_edit.installEventFilter(self)
        layout.addWidget(self.meaning_edit)

        actions = QHBoxLayout()
        actions.setSpacing(6)

        self.save_btn = QPushButton("Anlamı Güncelle")
        self.save_btn.setStyleSheet(
            "QPushButton { background-color: #0284c7; border: none; border-radius: 6px; "
            "padding: 5px 10px; color: white; font-weight: 600; font-size: 12px; }"
            "QPushButton:hover { background-color: #0369a1; }"
        )
        self.save_btn.clicked.connect(self._on_save_clicked)

        self.delete_btn = QPushButton("Sil")
        self.delete_btn.setStyleSheet(
            "QPushButton { background-color: #7f1d1d; border: none; border-radius: 6px; "
            "padding: 5px 10px; color: #fecaca; font-weight: 600; font-size: 12px; }"
            "QPushButton:hover { background-color: #991b1b; }"
        )
        self.delete_btn.clicked.connect(self._on_delete_clicked)

        self.open_btn = QPushButton("Sözlük")
        self.open_btn.setStyleSheet(
            "QPushButton { background-color: #334155; border: none; border-radius: 6px; "
            "padding: 5px 10px; color: #e2e8f0; font-weight: 600; font-size: 12px; }"
            "QPushButton:hover { background-color: #475569; }"
        )
        self.open_btn.clicked.connect(self.open_main_requested.emit)

        actions.addWidget(self.save_btn)
        actions.addWidget(self.delete_btn)
        actions.addStretch()
        actions.addWidget(self.open_btn)
        layout.addLayout(actions)

    def show_entry(
        self,
        entry: DictionaryEntry,
        is_new: bool,
        warning: str | None = None,
        duration_ms: int | None = None,
    ) -> None:
        if duration_ms is not None:
            self.set_duration_ms(duration_ms)

        self._entry_id = entry.id
        self._current_english = entry.english_text
        self._is_editing = False

        category = "Kelime" if entry.entry_type == "word" else "Cümle"
        if warning:
            self.badge_label.setText(f"{category} Kaydedildi (Çeviri uyarısı)")
        elif is_new:
            self.badge_label.setText(f"✓ {category}lere Eklendi")
        else:
            self.badge_label.setText(f"↻ {category} Mevcut • {entry.lookup_count}x bakıldı")

        self.english_label.setText(entry.english_text)

        meta_parts: list[str] = []
        if entry.phonetic:
            meta_parts.append(entry.phonetic)
        if entry.english_definition:
            meta_parts.append(entry.english_definition)
        if warning:
            meta_parts.append(warning)
        self.meta_label.setText(" — ".join(meta_parts))
        self.meta_label.setVisible(bool(meta_parts))

        self.meaning_edit.setText(entry.turkish_meaning)
        self.meaning_edit.clearFocus()

        self.adjustSize()
        self._position_bottom_right()
        self.show()
        self.raise_()

        if self._is_mouse_inside():
            self._auto_close_timer.stop()
        else:
            self._auto_close_timer.start(self._duration_ms)

    def _is_mouse_inside(self) -> bool:
        return self.isVisible() and self.frameGeometry().contains(QCursor.pos())

    def _position_bottom_right(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        x = geo.right() - self.width() - 16
        y = geo.bottom() - self.height() - 16
        self.move(x, y)

    def _on_speak_clicked(self) -> None:
        if self._current_english:
            self.speak_requested.emit(self._current_english)

    def _on_save_clicked(self) -> None:
        self._is_editing = False
        if self._entry_id is not None:
            self.update_requested.emit(self._entry_id, self.meaning_edit.text().strip())
        self.hide()

    def _on_delete_clicked(self) -> None:
        self._is_editing = False
        if self._entry_id is not None:
            self.delete_requested.emit(self._entry_id)
        self.hide()

    def _on_auto_close_timeout(self) -> None:
        if self._is_mouse_inside() or self._is_editing:
            return
        self.hide()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._auto_close_timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if not self._is_editing:
            self._auto_close_timer.start(self._duration_ms)
        super().leaveEvent(event)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self.meaning_edit:
            if event.type() == QEvent.Type.FocusIn:
                self._is_editing = True
                self._auto_close_timer.stop()
            elif event.type() == QEvent.Type.FocusOut:
                self._is_editing = False
                if not self._is_mouse_inside():
                    self._auto_close_timer.start(self._duration_ms)
        return super().eventFilter(watched, event)
