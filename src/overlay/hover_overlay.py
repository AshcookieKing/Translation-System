"""Small floating tooltip for hover translation."""

from PyQt6.QtCore import Qt, QPoint, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QCursor
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel, QApplication


class HoverOverlay(QWidget):
  translate_requested = pyqtSignal()

  def __init__(self, opacity: float = 0.92):
    super().__init__()
    self.setWindowFlags(
      Qt.WindowType.FramelessWindowHint
      | Qt.WindowType.WindowStaysOnTopHint
      | Qt.WindowType.Tool
    )
    self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    self.setWindowOpacity(opacity)

    self._container = QWidget(self)
    self._container.setObjectName("hoverContainer")
    self._container.setStyleSheet("""
      #hoverContainer {
        background: rgba(30, 30, 46, 230);
        border: 1px solid #89b4fa;
        border-radius: 8px;
        padding: 8px;
      }
      QLabel { color: #cdd6f4; }
      #original { color: #a6adc8; font-size: 11px; }
      #translated { color: #a6e3a1; font-size: 13px; font-weight: bold; }
      #hint { color: #6c7086; font-size: 10px; }
    """)

    layout = QVBoxLayout(self._container)
    layout.setContentsMargins(10, 8, 10, 8)
    layout.setSpacing(4)

    self.lbl_original = QLabel("Наведите курсор на текст в Discord")
    self.lbl_original.setObjectName("original")
    self.lbl_original.setWordWrap(True)
    self.lbl_original.setMaximumWidth(360)

    self.lbl_translated = QLabel("")
    self.lbl_translated.setObjectName("translated")
    self.lbl_translated.setWordWrap(True)
    self.lbl_translated.setMaximumWidth(360)

    self.lbl_hint = QLabel("Авто-перевод по флажку · без хоткеев")
    self.lbl_hint.setObjectName("hint")

    layout.addWidget(self.lbl_original)
    layout.addWidget(self.lbl_translated)
    layout.addWidget(self.lbl_hint)

    outer = QVBoxLayout(self)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.addWidget(self._container)

    self.hide()

  def show_translation(self, original: str, translated: str) -> None:
    self.lbl_original.setText(original[:500])
    self.lbl_translated.setText(translated[:500])
    self._position_near_cursor()
    self.adjustSize()
    self.show()

  def show_status(self, message: str) -> None:
    self.lbl_original.setText(message)
    self.lbl_translated.setText("")
    self._position_near_cursor()
    self.adjustSize()
    self.show()

  def _position_near_cursor(self) -> None:
    pos = QCursor.pos()
    screen = QApplication.primaryScreen()
    if screen:
      geo = screen.availableGeometry()
      x = min(pos.x() + 16, geo.right() - self.width() - 10)
      y = min(pos.y() + 16, geo.bottom() - self.height() - 10)
      self.move(max(geo.left(), x), max(geo.top(), y))
