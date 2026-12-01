from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import QSizePolicy, QWidget

from kirc.config import BOX_SIZE

STICKER_COLORS = {
    "white": "#f5f5f5", "yellow": "#f3cc47", "green": "#28a064",
    "blue": "#3f73db", "red": "#d94b48", "orange": "#f08a24",
}


class CameraView(QWidget):
    """Draws the latest camera frame, or simulated stickers in demo mode."""

    def __init__(self, demo):
        super().__init__()
        self.demo = demo
        self.image = None
        self.colors = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_frame(self, image):
        self.image = None if image.isNull() else image
        self.update()

    def set_colors(self, colors):
        self.colors = colors
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0b0f14"))

        if self.image is not None:
            # Fit the frame without stretching it
            scale = min(self.width() / self.image.width(),
                        self.height() / self.image.height())
            width = self.image.width() * scale
            height = self.image.height() * scale
            painter.drawImage(
                QRectF((self.width() - width) / 2, (self.height() - height) / 2,
                       width, height),
                self.image,
            )
            # Match the area used by the color detector
            self._draw_grid(painter, BOX_SIZE * scale)
        elif self.demo:
            self._draw_grid(painter, min(self.width(), self.height()) * 0.7,
                            self.colors)
            painter.setPen(QColor("#9fb0c3"))
            painter.drawText(self.rect().adjusted(0, 10, 0, 0),
                             Qt.AlignTop | Qt.AlignHCenter, "SIMULATED CAMERA")
        else:
            painter.setPen(QColor("#9fb0c3"))
            painter.drawText(self.rect(), Qt.AlignCenter, "No camera image")

    def _draw_grid(self, painter, size, colors=None):
        left = (self.width() - size) / 2
        top = (self.height() - size) / 2
        cell = size / 3
        painter.setPen(QPen(QColor("#dce6f0"), 2))
        for row in range(3):
            for col in range(3):
                rect = QRectF(left + col * cell, top + row * cell, cell, cell)
                if colors:
                    painter.fillRect(rect, QColor(STICKER_COLORS[colors[row][col]]))
                painter.drawRect(rect)
