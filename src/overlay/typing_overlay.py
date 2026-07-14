"""Overlay: type RU here OR auto-read Discord input → live EN translation."""

from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtWidgets import (
  QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTextEdit, QApplication,
)
from PyQt6.QtGui import QKeySequence, QShortcut


class TypingOverlay(QWidget):
  text_changed = pyqtSignal(str)  # RU text from editable box
  paste_requested = pyqtSignal()
  closed = pyqtSignal()

  def __init__(self, opacity: float = 0.92):
    super().__init__()
    self.setWindowTitle("Перевод ввода Discord")
    self.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
    self.setWindowOpacity(opacity)
    self.setMinimumWidth(400)
    self.setMaximumWidth(460)

    self.setStyleSheet("""
      QWidget { background: #1e1e2e; color: #cdd6f4; }
      QTextEdit {
        background: #313244; border: 1px solid #45475a;
        border-radius: 6px; padding: 6px; color: #cdd6f4; font-size: 14px;
      }
      #ruLabel { color: #f38ba8; font-weight: bold; }
      #enLabel { color: #a6e3a1; font-weight: bold; }
      QPushButton {
        background: #45475a; border: none; border-radius: 6px;
        padding: 8px 12px; color: #cdd6f4; font-weight: bold;
      }
      QPushButton:hover { background: #585b70; }
      #primary { background: #a6e3a1; color: #1e1e2e; }
      #status { color: #6c7086; font-size: 11px; }
    """)

    layout = QVBoxLayout(self)
    layout.setSpacing(8)

    header = QHBoxLayout()
    title = QLabel("Перевод ввода (RU → EN)")
    title.setStyleSheet("font-size: 14px; font-weight: bold;")
    btn_close = QPushButton("✕")
    btn_close.setFixedSize(28, 28)
    btn_close.clicked.connect(self.hide)
    header.addWidget(title)
    header.addStretch()
    header.addWidget(btn_close)
    layout.addLayout(header)

    layout.addWidget(QLabel("Пишите здесь по-русски (или в Discord — подхватим):", objectName="ruLabel"))
    self.txt_ru = QTextEdit()
    self.txt_ru.setPlaceholderText("Привет, как дела?...")
    self.txt_ru.setMaximumHeight(100)
    self.txt_ru.textChanged.connect(self._on_ru_edited)
    layout.addWidget(self.txt_ru)

    layout.addWidget(QLabel("Английский (в Discord):", objectName="enLabel"))
    self.txt_en = QTextEdit()
    self.txt_en.setReadOnly(True)
    self.txt_en.setMaximumHeight(100)
    self.txt_en.setPlaceholderText("Hello, how are you?")
    layout.addWidget(self.txt_en)

    btn_row = QHBoxLayout()
    self.btn_paste = QPushButton("Вставить EN в Discord")
    self.btn_paste.setObjectName("primary")
    self.btn_paste.clicked.connect(self.paste_requested.emit)
    self.btn_copy = QPushButton("Копировать EN")
    self.btn_copy.clicked.connect(self._copy_en)
    self.btn_clear = QPushButton("Очистить")
    self.btn_clear.clicked.connect(self._clear)
    btn_row.addWidget(self.btn_paste)
    btn_row.addWidget(self.btn_copy)
    btn_row.addWidget(self.btn_clear)
    layout.addLayout(btn_row)

    self.lbl_status = QLabel("Включите флажок «Перевод ввода»", objectName="status")
    layout.addWidget(self.lbl_status)

    self._debounce = QTimer(self)
    self._debounce.setSingleShot(True)
    self._debounce.timeout.connect(self._emit_text)
    self._ignore_set = False

    # Ctrl+Enter → paste to Discord
    QShortcut(QKeySequence("Ctrl+Return"), self, self.paste_requested.emit)

  def _on_ru_edited(self) -> None:
    if self._ignore_set:
      return
    self._debounce.start(250)

  def _emit_text(self) -> None:
    self.text_changed.emit(self.txt_ru.toPlainText())

  def update_text(self, ru: str, en: str, from_discord: bool = False) -> None:
    """Update EN (and optionally RU from Discord poll without stealing focus)."""
    self.txt_en.setPlainText(en)
    if from_discord:
      # Don't overwrite while user types in our box unless Discord text differs and our box empty/synced
      current = self.txt_ru.toPlainText()
      if not self.txt_ru.hasFocus() or not current:
        self._ignore_set = True
        self.txt_ru.setPlainText(ru)
        self._ignore_set = False
      self.lbl_status.setText("Из Discord ✓ — перевод обновлён")
    else:
      if ru:
        self.lbl_status.setText("Перевод готов · Ctrl+Enter = вставить в Discord")
      else:
        self.lbl_status.setText("Пишите по-русски...")

  def set_active(self, active: bool) -> None:
    if active:
      self.lbl_status.setText("Пишите RU здесь или в Discord — перевод сам")
      self.show()
      self.raise_()
      self.txt_ru.setFocus()
    else:
      self.lbl_status.setText("Перевод ввода выключен")

  def english_text(self) -> str:
    return self.txt_en.toPlainText().strip()

  def _copy_en(self) -> None:
    text = self.english_text()
    if text:
      QApplication.clipboard().setText(text)
      self.lbl_status.setText("EN скопирован")

  def _clear(self) -> None:
    self.txt_ru.clear()
    self.txt_en.clear()
