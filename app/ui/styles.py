from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap

APP_QSS = """
QMainWindow, QDialog {
    background-color: #0f172a;
    color: #e2e8f0;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #e2e8f0;
    font-family: "Segoe UI", sans-serif;
}

QLabel#TitleLabel {
    font-size: 20px;
    font-weight: 700;
    color: #f8fafc;
}

QLabel#SubtitleLabel {
    font-size: 12px;
    color: #94a3b8;
}

QLabel#HotkeyBadge, QPushButton#HotkeyBadge {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 5px 10px;
    color: #38bdf8;
    font-weight: 600;
    font-size: 12px;
}

QPushButton#HotkeyBadge:hover {
    background-color: #273549;
    border-color: #38bdf8;
}

QFrame#StatCard, QFrame#DetailCard, QFrame#FlashcardFrame {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 10px;
}

QLabel#StatValue {
    font-size: 18px;
    font-weight: 700;
    color: #f8fafc;
}

QLabel#StatTitle {
    font-size: 11px;
    color: #94a3b8;
}

QLineEdit, QTextEdit, QComboBox, QDoubleSpinBox {
    background-color: #0f172a;
    border: 1px solid #334155;
    border-radius: 7px;
    padding: 7px 10px;
    color: #f1f5f9;
    selection-background-color: #0284c7;
}

QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #38bdf8;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #1e293b;
    border: 1px solid #334155;
    selection-background-color: #0284c7;
    color: #f1f5f9;
}

QPushButton {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 7px;
    padding: 7px 14px;
    color: #e2e8f0;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #334155;
    border-color: #475569;
}

QPushButton:pressed {
    background-color: #0f172a;
}

QPushButton#PrimaryButton {
    background-color: #0284c7;
    border: 1px solid #0369a1;
    color: #ffffff;
}

QPushButton#PrimaryButton:hover {
    background-color: #0369a1;
}

QPushButton#SuccessButton {
    background-color: #059669;
    border: 1px solid #047857;
    color: #ffffff;
}

QPushButton#SuccessButton:hover {
    background-color: #047857;
}

QPushButton#DangerButton {
    background-color: #7f1d1d;
    border: 1px solid #991b1b;
    color: #fecaca;
}

QPushButton#DangerButton:hover {
    background-color: #991b1b;
}

QTableWidget {
    background-color: #1e293b;
    alternate-background-color: #172033;
    border: 1px solid #334155;
    border-radius: 10px;
    gridline-color: #293548;
    selection-background-color: #0369a1;
    selection-color: #ffffff;
    outline: none;
}

QTableWidget::item {
    padding: 6px 10px;
    border: none;
}

QHeaderView::section {
    background-color: #0f172a;
    color: #94a3b8;
    padding: 8px 10px;
    border: none;
    border-bottom: 1px solid #334155;
    font-weight: 600;
    font-size: 12px;
}

QTabWidget::pane {
    border: none;
    background-color: transparent;
}

QTabBar::tab {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 8px 18px;
    margin-right: 4px;
    color: #94a3b8;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #0284c7;
    border-color: #0284c7;
    color: #ffffff;
}

QCheckBox {
    spacing: 8px;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #475569;
    background-color: #0f172a;
}

QCheckBox::indicator:checked {
    background-color: #0284c7;
    border-color: #38bdf8;
}

QStatusBar {
    background-color: #0b1120;
    color: #94a3b8;
    border-top: 1px solid #1e293b;
}
"""


def create_app_icon() -> QIcon:
    """Create a crisp programmatic tray/window icon without external assets."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    painter.setBrush(QColor("#0284c7"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(4, 4, 56, 56, 14, 14)

    painter.setPen(QColor("#ffffff"))
    font = QFont("Segoe UI", 22, QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "EN")
    painter.end()

    return QIcon(pixmap)
