"""Main control panel — settings and toggles."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
  QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
  QCheckBox, QComboBox, QSlider, QGroupBox, QSystemTrayIcon, QMenu, QLineEdit,
)
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QStyle


class ControlPanel(QWidget):
  hover_toggled = pyqtSignal(bool)
  typing_toggled = pyqtSignal(bool)
  inplace_toggled = pyqtSignal(bool)
  bind_changed = pyqtSignal(str)
  voice_device_changed = pyqtSignal(object)
  tts_device_changed = pyqtSignal(object)
  opacity_changed = pyqtSignal(float)
  show_voice_chat = pyqtSignal()
  show_typing = pyqtSignal()
  tts_toggled = pyqtSignal(bool)
  install_vbcable = pyqtSignal()
  quit_app = pyqtSignal()

  def __init__(self):
    super().__init__()
    self.setWindowTitle("Discord Translate Overlay")
    self.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint)
    self.setMinimumWidth(380)
    self.setStyleSheet("""
      QWidget { background: #1e1e2e; color: #cdd6f4; font-size: 13px; }
      QGroupBox {
        border: 1px solid #45475a; border-radius: 8px;
        margin-top: 12px; padding-top: 14px; font-weight: bold;
      }
      QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: #89b4fa; }
      QCheckBox { spacing: 8px; }
      QPushButton {
        background: #45475a; border: none; border-radius: 6px;
        padding: 10px; color: #cdd6f4;
      }
      QPushButton:hover { background: #585b70; }
      #primary { background: #89b4fa; color: #1e1e2e; font-weight: bold; }
      #primary:hover { background: #b4befe; }
      QComboBox, QLineEdit {
        background: #313244; border: 1px solid #45475a;
        border-radius: 4px; padding: 4px; color: #cdd6f4;
      }
      #status { color: #a6e3a1; font-size: 11px; }
      #warn { color: #a6adc8; font-size: 11px; }
    """)

    layout = QVBoxLayout(self)
    layout.setSpacing(10)

    title = QLabel("Discord Translate Overlay")
    title.setStyleSheet("font-size: 18px; font-weight: bold; color: #cba6f7;")
    layout.addWidget(title)

    self.lbl_discord = QLabel("Discord: поиск...", objectName="status")
    layout.addWidget(self.lbl_discord)

    grp_hover = QGroupBox("Чат — перевод под курсором")
    h_layout = QVBoxLayout(grp_hover)
    self.chk_hover = QCheckBox("Авто-перевод при наведении")
    self.chk_hover.setChecked(True)
    self.chk_hover.toggled.connect(self.hover_toggled.emit)
    h_layout.addWidget(self.chk_hover)
    h_layout.addWidget(QLabel(
      "Включите флажок → наводите курсор на сообщение в Discord. Без хоткеев.",
      objectName="warn",
    ))
    layout.addWidget(grp_hover)

    grp_type = QGroupBox("Ввод — RU → EN прямо в Discord")
    t_layout = QVBoxLayout(grp_type)

    self.chk_inplace = QCheckBox("Переводить в Discord по бинду")
    self.chk_inplace.setChecked(True)
    self.chk_inplace.toggled.connect(self.inplace_toggled.emit)
    t_layout.addWidget(self.chk_inplace)

    bind_row = QHBoxLayout()
    bind_row.addWidget(QLabel("Клавиша:"))
    self.txt_bind = QLineEdit()
    self.txt_bind.setReadOnly(True)
    self.txt_bind.setPlaceholderText("Нажмите «Задать»")
    self.txt_bind.setMinimumWidth(120)
    self.btn_bind = QPushButton("Задать")
    self.btn_bind.setCheckable(True)
    self.btn_bind.clicked.connect(self._start_bind_capture)
    bind_row.addWidget(self.txt_bind)
    bind_row.addWidget(self.btn_bind)
    t_layout.addLayout(bind_row)

    t_layout.addWidget(QLabel(
      "1) Кликните в поле сообщения Discord\n"
      "2) Пишите по-русски — в панели видно «Буфер (N): …»\n"
      "3) Нажмите бинд (F8) — текст в Discord заменится на EN\n"
      "4) Enter — отправить",
      objectName="warn",
    ))

    self.chk_typing = QCheckBox("Показывать отдельное окно перевода")
    self.chk_typing.toggled.connect(self._on_typing_toggle)
    t_layout.addWidget(self.chk_typing)
    btn_show_typing = QPushButton("Открыть окно ввода")
    btn_show_typing.clicked.connect(self.show_typing.emit)
    t_layout.addWidget(btn_show_typing)
    layout.addWidget(grp_type)

    grp_voice = QGroupBox("Голос — наушники + озвучка")
    v_layout = QVBoxLayout(grp_voice)
    v_layout.addWidget(QLabel("Захват (Loopback):"))
    self.cmb_device = QComboBox()
    self._populate_loopback()
    self.cmb_device.currentIndexChanged.connect(self._device_changed)
    v_layout.addWidget(self.cmb_device)

    self.chk_tts = QCheckBox("Озвучивать перевод (TTS)")
    self.chk_tts.setChecked(True)
    self.chk_tts.toggled.connect(self.tts_toggled.emit)
    v_layout.addWidget(self.chk_tts)

    v_layout.addWidget(QLabel("Куда озвучивать:"))
    self.cmb_tts = QComboBox()
    self._populate_tts()
    self.cmb_tts.currentIndexChanged.connect(self._tts_device_changed)
    v_layout.addWidget(self.cmb_tts)

    self.lbl_vbcable = QLabel("", objectName="warn")
    v_layout.addWidget(self.lbl_vbcable)
    btn_vb = QPushButton("Установить VB-Cable")
    btn_vb.clicked.connect(self.install_vbcable.emit)
    v_layout.addWidget(btn_vb)

    btn_voice = QPushButton("Открыть голосовой перевод")
    btn_voice.setObjectName("primary")
    btn_voice.clicked.connect(self.show_voice_chat.emit)
    v_layout.addWidget(btn_voice)
    layout.addWidget(grp_voice)

    grp_d = QGroupBox("Discord API (IPC)")
    d_layout = QVBoxLayout(grp_d)
    d_layout.addWidget(QLabel("Application Client ID:"))
    self.txt_client_id = QLineEdit()
    self.txt_client_id.setPlaceholderText("из discord.com/developers/applications")
    d_layout.addWidget(self.txt_client_id)
    layout.addWidget(grp_d)

    opacity_row = QHBoxLayout()
    opacity_row.addWidget(QLabel("Прозрачность:"))
    self.slider_opacity = QSlider(Qt.Orientation.Horizontal)
    self.slider_opacity.setRange(50, 100)
    self.slider_opacity.setValue(92)
    self.slider_opacity.valueChanged.connect(lambda v: self.opacity_changed.emit(v / 100))
    opacity_row.addWidget(self.slider_opacity)
    layout.addLayout(opacity_row)

    btn_quit = QPushButton("Выход")
    btn_quit.clicked.connect(self.quit_app.emit)
    layout.addWidget(btn_quit)

    self._update_vbcable_label()
    self._setup_tray()

  def _setup_tray(self) -> None:
    self.tray = QSystemTrayIcon(self)
    self.tray.setToolTip("Discord Translate Overlay")
    menu = QMenu()
    act_show = QAction("Показать панель", self)
    act_show.triggered.connect(self.show)
    act_voice = QAction("Голосовой чат", self)
    act_voice.triggered.connect(self.show_voice_chat.emit)
    act_typing = QAction("Окно ввода", self)
    act_typing.triggered.connect(self.show_typing.emit)
    act_quit = QAction("Выход", self)
    act_quit.triggered.connect(self.quit_app.emit)
    menu.addAction(act_show)
    menu.addAction(act_typing)
    menu.addAction(act_voice)
    menu.addSeparator()
    menu.addAction(act_quit)
    self.tray.setContextMenu(menu)
    self.tray.activated.connect(self._tray_activated)
    self.tray.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
    self.tray.show()

  def _tray_activated(self, reason):
    if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
      self.show()

  def _populate_loopback(self) -> None:
    from src.services.audio_capture import list_loopback_devices
    self.cmb_device.blockSignals(True)
    self.cmb_device.clear()
    devices = list_loopback_devices()
    self.cmb_device.addItem("★ Авто (наушники системы)", None)
    for d in devices:
      label = d["name"]
      if d.get("default"):
        label = "★ " + label
      self.cmb_device.addItem(label, d["index"])
    self.cmb_device.blockSignals(False)

  def _populate_tts(self) -> None:
    from src.services.audio_capture import list_output_devices, find_vbcable
    self.cmb_tts.blockSignals(True)
    self.cmb_tts.clear()
    self.cmb_tts.addItem("★ Авто (наушники)", None)
    cable = find_vbcable()
    if cable:
      self.cmb_tts.addItem(f"VB-Cable → {cable['name']}", cable["index"])
    for d in list_output_devices():
      label = d["name"]
      if d.get("is_virtual"):
        label = "[Virtual] " + label
      self.cmb_tts.addItem(label, d["index"])
    self.cmb_tts.blockSignals(False)

  def _update_vbcable_label(self) -> None:
    from src.services.audio_capture import find_vbcable
    if find_vbcable():
      self.lbl_vbcable.setText("VB-Cable найден. Discord mic = CABLE Output.")
    else:
      self.lbl_vbcable.setText("VB-Cable не найден — TTS в наушники.")

  def _device_changed(self, _idx: int) -> None:
    self.voice_device_changed.emit(self.cmb_device.currentData())

  def _tts_device_changed(self, _idx: int) -> None:
    self.tts_device_changed.emit(self.cmb_tts.currentData())

  def _on_typing_toggle(self, checked: bool) -> None:
    self.typing_toggled.emit(checked)
    if checked:
      self.show_typing.emit()

  def _start_bind_capture(self) -> None:
    if not self.btn_bind.isChecked():
      return
    self.btn_bind.setText("Жмите клавишу…")
    self.txt_bind.setText("…")
    from pynput import keyboard

    def on_press(key):
      try:
        name = self._key_to_bind(key)
        if not name:
          return
        self.txt_bind.setText(name)
        self.btn_bind.setChecked(False)
        self.btn_bind.setText("Задать")
        self.bind_changed.emit(name)
      finally:
        return False  # stop listener

      return False

    self._bind_listener = keyboard.Listener(on_press=on_press)
    self._bind_listener.start()

  @staticmethod
  def _key_to_bind(key) -> str | None:
    from pynput import keyboard
    # Ignore pure modifiers alone
    if key in (keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r,
               keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r,
               keyboard.Key.alt, keyboard.Key.alt_l, keyboard.Key.alt_r,
               keyboard.Key.cmd, keyboard.Key.cmd_l, keyboard.Key.cmd_r):
      return None
    if isinstance(key, keyboard.KeyCode) and key.char:
      # Cyrillic / latin letter bind, e.g. э
      ch = key.char
      if ch.isprintable() and not ch.isspace():
        return ch
      return None
    # Special keys → pynput GlobalHotKeys format
    mapping = {
      keyboard.Key.f1: "<f1>", keyboard.Key.f2: "<f2>", keyboard.Key.f3: "<f3>",
      keyboard.Key.f4: "<f4>", keyboard.Key.f5: "<f5>", keyboard.Key.f6: "<f6>",
      keyboard.Key.f7: "<f7>", keyboard.Key.f8: "<f8>", keyboard.Key.f9: "<f9>",
      keyboard.Key.f10: "<f10>", keyboard.Key.f11: "<f11>", keyboard.Key.f12: "<f12>",
      keyboard.Key.insert: "<insert>", keyboard.Key.delete: "<delete>",
      keyboard.Key.home: "<home>", keyboard.Key.end: "<end>",
      keyboard.Key.page_up: "<page_up>", keyboard.Key.page_down: "<page_down>",
      keyboard.Key.pause: "<pause>", keyboard.Key.scroll_lock: "<scroll_lock>",
      keyboard.Key.print_screen: "<print_screen>",
      keyboard.Key.space: "<space>",
      keyboard.Key.tab: "<tab>",
    }
    return mapping.get(key)

  def set_bind(self, bind: str) -> None:
    self.txt_bind.setText(bind or "")

  def get_bind(self) -> str:
    return (self.txt_bind.text() or "").strip()

  def get_voice_device_index(self):
    return self.cmb_device.currentData()

  def get_tts_device_index(self):
    return self.cmb_tts.currentData()

  def set_discord_status(self, text: str) -> None:
    self.lbl_discord.setText(text)

  def select_loopback_index(self, index) -> None:
    if index is None:
      self.cmb_device.setCurrentIndex(0)
      return
    for i in range(self.cmb_device.count()):
      if self.cmb_device.itemData(i) == index:
        self.cmb_device.setCurrentIndex(i)
        return
