"""Voice chat log — translated phrases from Discord headphones + TTS."""

from datetime import datetime

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
  QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTextEdit,
)


class VoiceChatOverlay(QWidget):
  def __init__(self, opacity: float = 0.92):
    super().__init__()
    self.setWindowTitle("Голосовой перевод Discord")
    self.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
    self.setWindowOpacity(opacity)
    self.setMinimumSize(420, 520)
    self.setMaximumWidth(520)

    self.setStyleSheet("""
      QWidget { background: #1e1e2e; color: #cdd6f4; }
      QTextEdit {
        background: #181825; border: 1px solid #313244;
        border-radius: 8px; color: #cdd6f4; font-size: 13px; padding: 8px;
      }
      QPushButton {
        background: #45475a; border: none; border-radius: 6px;
        padding: 10px 14px; color: #cdd6f4; font-weight: bold;
      }
      QPushButton:hover { background: #585b70; }
      QPushButton:checked { background: #a6e3a1; color: #1e1e2e; }
      #title { font-size: 15px; font-weight: bold; color: #89b4fa; }
      #status { color: #6c7086; font-size: 11px; }
      #live { color: #fab387; font-size: 12px; }
    """)

    layout = QVBoxLayout(self)
    layout.setSpacing(10)

    header = QHBoxLayout()
    self.lbl_title = QLabel("Голосовой чат — перевод + озвучка", objectName="title")
    btn_min = QPushButton("—")
    btn_min.setFixedSize(28, 28)
    btn_min.clicked.connect(self.showMinimized)
    header.addWidget(self.lbl_title)
    header.addStretch()
    header.addWidget(btn_min)
    layout.addLayout(header)

    self.lbl_status = QLabel(
      "Нажмите «Слушать» — захват звука из наушников Discord",
      objectName="status",
    )
    layout.addWidget(self.lbl_status)

    self.lbl_live = QLabel("", objectName="live")
    self.lbl_live.setWordWrap(True)
    layout.addWidget(self.lbl_live)

    self.chat_log = QTextEdit()
    self.chat_log.setReadOnly(True)
    self.chat_log.setPlaceholderText(
      "Здесь появятся фразы:\nEN оригинал → RU перевод\n(и озвучка перевода)"
    )
    layout.addWidget(self.chat_log, stretch=1)

    btn_row = QHBoxLayout()
    self.btn_record = QPushButton("Слушать")
    self.btn_record.setCheckable(True)
    self.btn_clear = QPushButton("Очистить")
    self.btn_clear.clicked.connect(self.chat_log.clear)
    btn_row.addWidget(self.btn_record)
    btn_row.addWidget(self.btn_clear)
    layout.addLayout(btn_row)

  def set_listening(self, active: bool) -> None:
    self.btn_record.setChecked(active)
    self.btn_record.setText("Стоп" if active else "Слушать")
    if active:
      self.lbl_status.setText("Слушаю наушники → распознаю EN → перевожу RU → озвучиваю")
    else:
      self.lbl_status.setText("Остановлено")
      self.lbl_live.setText("")

  def set_status(self, text: str) -> None:
    self.lbl_status.setText(text)

  def append_phrase(self, original_en: str, translated_ru: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    html = (
      f'<p style="margin:6px 0;padding:6px;background:#313244;border-radius:6px;">'
      f'<span style="color:#6c7086;">[{ts}]</span><br>'
      f'<span style="color:#a6adc8;">EN: {self._esc(original_en)}</span><br>'
      f'<span style="color:#a6e3a1;font-weight:bold;">RU: {self._esc(translated_ru)}</span>'
      f"</p>"
    )
    self.chat_log.append(html)
    sb = self.chat_log.verticalScrollBar()
    sb.setValue(sb.maximum())
    self.lbl_live.setText(f"Последнее: {translated_ru[:140]}")

  def set_live_partial(self, text: str) -> None:
    if text:
      self.lbl_live.setText(text)

  @staticmethod
  def _esc(s: str) -> str:
    return (
      s.replace("&", "&amp;")
      .replace("<", "&lt;")
      .replace(">", "&gt;")
    )
