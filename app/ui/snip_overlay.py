from __future__ import annotations

from PySide6.QtCore import QBuffer, QIODevice, QPoint, QRect, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QRegion,
)
from PySide6.QtWidgets import QWidget


class ScreenSnipOverlay(QWidget):
    """Frameless fullscreen overlay for selecting a screen region to OCR."""

    region_captured = Signal(bytes)
    canceled = Signal()

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._screenshot: QPixmap | None = None
        self._origin = QPoint()
        self._current = QPoint()
        self._selecting = False

    def start_snip(self) -> None:
        """Capture the current screen and show the selection overlay."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self.canceled.emit()
            return

        self._screenshot = screen.grabWindow(0)
        self._screenshot.setDevicePixelRatio(1.0)
        geo = screen.geometry()
        self.setGeometry(geo)
        self._origin = QPoint()
        self._current = QPoint()
        self._selecting = False

        self.showFullScreen()
        self.raise_()
        self.activateWindow()

    def _selection_rect(self) -> QRect:
        return QRect(self._origin, self._current).normalized()

    def _scaled_rect(self, rect: QRect) -> QRect:
        if self._screenshot is None or self.width() <= 0 or self.height() <= 0:
            return rect
        sx = self._screenshot.width() / self.width()
        sy = self._screenshot.height() / self.height()
        return QRect(
            int(round(rect.x() * sx)),
            int(round(rect.y() * sy)),
            int(round(rect.width() * sx)),
            int(round(rect.height() * sy)),
        )

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        if self._screenshot is not None:
            painter.drawPixmap(self.rect(), self._screenshot)

        dim = QColor(15, 23, 42, 110)
        rect = self._selection_rect()
        if self._selecting and rect.width() > 4 and rect.height() > 4:
            # Fill only the 4 strips around the selection so the selected text is untouched
            w = self.width()
            h = self.height()
            painter.fillRect(0, 0, w, rect.top(), dim)
            painter.fillRect(0, rect.bottom() + 1, w, h - rect.bottom() - 1, dim)
            painter.fillRect(0, rect.top(), rect.left(), rect.height(), dim)
            painter.fillRect(
                rect.right() + 1, rect.top(), w - rect.right() - 1, rect.height(), dim
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#38bdf8"), 2))
            painter.drawRect(rect)
        else:
            painter.fillRect(self.rect(), dim)
    
        # Helper banner at top center
        hint = "Metni seçmek için fareyle sürükleyin  •  İptal: Esc veya sağ tık"
        banner_w = 430
        banner_h = 34
        bx = (self.width() - banner_w) // 2
        by = 24
        painter.setBrush(QColor(15, 23, 42, 220))
        painter.setPen(QPen(QColor("#38bdf8"), 1))
        painter.drawRoundedRect(bx, by, banner_w, banner_h, 8, 8)
        painter.setPen(QColor("#f8fafc"))
        painter.drawText(
            QRect(bx, by, banner_w, banner_h),
            Qt.AlignmentFlag.AlignCenter,
            hint,
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self._cancel()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.position().toPoint()
            self._current = self._origin
            self._selecting = True
            self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._selecting:
            self._current = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or not self._selecting:
            return
        self._selecting = False
        rect = self._selection_rect()
        self.hide()

        if rect.width() < 8 or rect.height() < 8 or self._screenshot is None:
            self.canceled.emit()
            return

        cropped = self._screenshot.copy(self._scaled_rect(rect))

        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        cropped.save(buf, "PNG")
        png_bytes = bytes(buf.data())
        buf.close()

        self.region_captured.emit(png_bytes)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()
            return
        super().keyPressEvent(event)

    def _cancel(self) -> None:
        self._selecting = False
        self.hide()
        self.canceled.emit()
