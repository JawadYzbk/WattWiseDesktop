"""Settings screen (Windows 11 settings style): server & account, alerts, inverters, startup."""
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (QButtonGroup, QHBoxLayout, QLineEdit, QPushButton, QRadioButton, QSlider,
                             QVBoxLayout, QWidget)

from . import __version__
from . import theme as T
from .tasks import run_async
from .widgets import Panel, Toggle, icon_button, label, setting_row


def server_text(cfg):
    """One address from the old api_ip + api_port fields."""
    ip = (cfg.get("api_ip") or "").strip()
    port = str(cfg.get("api_port") or "").strip()
    if ip and port and port not in ("80", "443") and ":" not in ip.split("//")[-1]:
        return f"{ip}:{port}"
    return ip


def split_server(text):
    """Back to api_ip + api_port so existing configs and the worker keep working."""
    t = text.strip().rstrip("/")
    scheme = ""
    if "://" in t:
        scheme, t = t.split("://", 1)
        scheme += "://"
    host, port = t, ""
    if ":" in t and t.rsplit(":", 1)[1].isdigit():
        host, port = t.rsplit(":", 1)
    return scheme + host, port


class SettingsPage(QWidget):
    update_check = pyqtSignal()
    changed = pyqtSignal(dict)  # partial config update for tray_app to apply and save

    def __init__(self, store, cfg, backend, parent=None):
        super().__init__(parent)
        self.store, self.cfg, self.backend = store, cfg, backend
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)

        # Server & account
        acct = Panel("Server & account")
        self.server = QLineEdit(server_text(cfg))
        self.server.setPlaceholderText("your-gateway.example.com")
        self.user = QLineEdit(cfg.get("username") or "")
        self.user.setPlaceholderText("Username")
        self.password = QLineEdit(cfg.get("password") or "")
        self.password.setPlaceholderText("Password")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        for title, sub, w in (("Server address", "Your MonitorMyInverter gateway", self.server),
                              ("Username", None, self.user), ("Password", "Saved on this PC to reconnect automatically", self.password)):
            w.setMinimumWidth(320)
            acct.add(setting_row(title, sub, w))
        btns = QHBoxLayout()
        self.acct_status = label("", role="muted", px=12, wrap=True)
        btns.addWidget(self.acct_status, 1)
        self.sign_in = QPushButton("Save and sign in")
        self.sign_in.setDefault(True)
        self.sign_in.clicked.connect(self._sign_in)
        btns.addWidget(self.sign_in)
        acct.add(btns)
        lay.addWidget(acct)

        # Alerts
        alerts = Panel("Alerts")
        level = QWidget()
        lv = QHBoxLayout(level)
        lv.setContentsMargins(0, 0, 0, 0)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setValue(int(cfg.get("battery_threshold") or 25))
        self.slider.setFixedWidth(220)
        self.level_value = label(f"{self.slider.value()}%", px=18, weight=QFont.Weight.DemiBold, color=T.BATTERY)
        self.level_value.setFixedWidth(52)
        self.level_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lv.addWidget(self.slider)
        lv.addWidget(self.level_value)
        self._level_timer = QTimer(self)
        self._level_timer.setSingleShot(True)
        self._level_timer.setInterval(400)
        self._level_timer.timeout.connect(lambda: self._emit({"battery_threshold": self.slider.value()}))
        self.slider.valueChanged.connect(self._level_moved)
        alerts.add(setting_row("Low battery alert level",
                               "Alarm when the battery drops below this. Repeats every 2 minutes while low.", level))
        self.alarm = Toggle(cfg.get("alarm_enabled", True))
        self.alarm.toggled.connect(lambda v: self._emit({"alarm_enabled": v}))
        alerts.add(setting_row("Low battery alarm", "Siren and a spoken warning", self.alarm))
        self.grid_sounds = Toggle(cfg.get("grid_sounds_enabled", True))
        self.grid_sounds.toggled.connect(lambda v: self._emit({"grid_sounds_enabled": v}))
        alerts.add(setting_row("Grid sounds", "Chime when grid power comes back, tones when it goes off", self.grid_sounds))
        lay.addWidget(alerts)

        # Inverters
        self.inverters = Panel("Inverters", self._reload_button())
        self.dev_box = QVBoxLayout()
        self.dev_box.setSpacing(6)
        self.dev_group = QButtonGroup(self)
        self.dev_group.idClicked.connect(self._select_device)
        self.dev_status = label("Open this page to load your inverters.", role="muted", px=12)
        self.inverters.add(self.dev_box)
        self.inverters.add(self.dev_status)
        lay.addWidget(self.inverters)

        # Startup
        start = Panel("Startup")
        self.autostart = Toggle(cfg.get("autostart_enabled", False))
        self.autostart.toggled.connect(lambda v: self._emit({"autostart_enabled": v}))
        start.add(setting_row("Start WattWise with Windows", "Runs in the tray and keeps the alerts on", self.autostart))
        lay.addWidget(start)

        # About / updates
        about = Panel("About")
        self.update_btn = QPushButton("Check for updates")
        self.update_btn.clicked.connect(self.update_check)
        self.update_row = setting_row(f"WattWise v{__version__}",
                                      "Updates download and install by themselves, then WattWise restarts",
                                      self.update_btn)
        about.add(self.update_row)
        self.update_status = label("", role="faint", px=12)
        self.update_status.hide()
        about.add(self.update_status)
        lay.addWidget(about)
        self._devices_loaded = False
        self.devices = []

    def _reload_button(self):
        b = icon_button("refresh", "Reload inverters", 13)
        b.clicked.connect(self._load_devices)
        return b

    def showEvent(self, e):
        super().showEvent(e)
        if not self._devices_loaded:
            self._devices_loaded = True
            self._load_devices()

    def set_update_status(self, text):
        self.update_status.setText(text)
        self.update_status.setVisible(bool(text))

    def _emit(self, values):
        self.changed.emit(values)

    def _level_moved(self, v):
        self.level_value.setText(f"{v}%")
        self._level_timer.start()

    # -- account --
    def _sign_in(self):
        ip, port = split_server(self.server.text())
        if not ip:
            self.acct_status.setText("Enter your server address.")
            return
        trial = dict(self.cfg, api_ip=ip, api_port=port, username=self.user.text().strip(),
                     password=self.password.text(), token=None)
        self.sign_in.setEnabled(False)
        self.acct_status.setStyleSheet("")
        self.acct_status.setText("Signing in… the server can take up to a minute to wake up.")

        def ok(token):
            self.sign_in.setEnabled(True)
            self.acct_status.setStyleSheet(f"color: {T.BATTERY.name()};")
            self.acct_status.setText("Signed in. Live data will appear in a few seconds.")
            self._emit({"api_ip": ip, "api_port": port, "username": trial["username"],
                        "password": trial["password"], "token": token})
            self._load_devices()

        def fail(msg):
            self.sign_in.setEnabled(True)
            self.acct_status.setStyleSheet(f"color: {T.DANGER.name()};")
            self.acct_status.setText(f"Couldn't sign in: {msg}")

        run_async(self.backend.login, trial, on_done=ok, on_error=fail)

    # -- inverters --
    def _load_devices(self):
        self.dev_status.setText("Loading…")
        self.dev_status.show()
        run_async(self.backend.devices, self.cfg, on_done=self._show_devices,
                  on_error=lambda m: self.dev_status.setText(f"Couldn't load inverters: {m}"))

    def _show_devices(self, devices):
        while self.dev_box.count():
            item = self.dev_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for b in self.dev_group.buttons():
            self.dev_group.removeButton(b)
        self.devices = devices or []
        for i, d in enumerate(self.devices):
            rb = QRadioButton(f"{d.get('alias') or d.get('serial_number')}   ·   {d.get('serial_number')}")
            rb.setChecked(bool(d.get("is_selected")))
            self.dev_group.addButton(rb, i)
            self.dev_box.addWidget(rb)
        self.dev_status.setVisible(not self.devices)
        self.dev_status.setText("No inverters found.")

    def _select_device(self, idx):
        serial = self.devices[idx].get("serial_number")
        self.dev_status.setText("Switching inverter…")
        self.dev_status.show()

        def done(_):
            self.dev_status.hide()
            self._emit({})  # tray_app refreshes live data

        run_async(self.backend.select_device, self.cfg, serial, on_done=done,
                  on_error=lambda m: self.dev_status.setText(f"Couldn't switch: {m}"))
