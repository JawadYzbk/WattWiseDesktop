import sys
import os
import json
import threading
import time
import subprocess
import requests
import winsound
import winreg
import ctypes
from ctypes import wintypes
from datetime import datetime, timedelta
from PyQt6.QtWidgets import (
    QApplication, QSystemTrayIcon, QMenu, QDialog, QVBoxLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QCheckBox,
    QFrame, QMessageBox, QWidget
)
from PyQt6.QtGui import (
    QIcon, QPainter, QColor, QFont, QPen, QPainterPath, QCursor, QGuiApplication, QPixmap
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QObject, QTimer, QRectF, QPointF

import grid_buckets
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from wattwise_desktop import __version__, api as ww_api, theme as ww_theme, win11 as ww_win11
from wattwise_desktop import updater as ww_updater
from wattwise_desktop.store import Store
from wattwise_desktop.window import MainWindow
from wattwise_desktop.popup import StatusPopup, C_GRID_ON, _fmt_int
from wattwise_desktop.generator_dialog import GeneratorDialog

SINGLE_INSTANCE_KEY = "WattWiseDesktop"

# Determine Application Directory
def get_app_dir():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

APP_DIR = get_app_dir()

# Constants
def _find_config_dir():
    """Folder holding tray_config.json. The packaged app lives in
    ShinePlatform/dist/WattWise/, so it looks upward and shares the same
    settings (server, account, alerts) as running tray_app.py from source."""
    d, first = APP_DIR, None
    for _ in range(4):
        if os.path.exists(os.path.join(d, "tray_config.json")):
            # Prefer the ShinePlatform folder itself (it holds tray_app.py); an older
            # build left its own copy in dist\, which must not win.
            if os.path.exists(os.path.join(d, "tray_app.py")):
                return d
            first = first or d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return first or APP_DIR


CONFIG_DIR = _find_config_dir()
CONFIG_FILE = os.path.join(CONFIG_DIR, "tray_config.json")
LOG_FILE = os.path.join(CONFIG_DIR, "tray_app.log")
# Packaged build (PyInstaller): what "Start with Windows" launches when it exists.
DIST_EXE = os.path.join(CONFIG_DIR, "dist", "WattWise", "WattWise.exe")
UPDATE_INTERVAL = 10000  # ms
EXTRAS_INTERVAL = 180    # seconds between history / grid-history refreshes

# Grid (utility power) counts as present at or above this AC input voltage.
# Keep in sync with GRID_ON_VOLTAGE in the backend.
GRID_ON_VOLTAGE = 100.0
# A grid change is announced only after this many polls in a row agree.
GRID_CONFIRM_POLLS = 2
LOW_BATTERY_CONFIRM_READINGS = 2

# Sounds: (frequency Hz, duration ms)
GRID_ON_TONES = [(523, 140), (659, 140), (784, 140), (1047, 360)]      # rising chime
GRID_OFF_TONES = [(1047, 220), (784, 220), (587, 220), (392, 500)]     # falling tones
LOW_BATTERY_TONES = [(880, 350), (660, 350)] * 4                       # ~2.8 s siren


def get_full_api_url(ip: str, port: str) -> str:
    ip = ip.strip()
    port = str(port).strip()

    # 1. Determine base scheme and host
    if ip.startswith("http://") or ip.startswith("https://"):
        url = ip
    elif "onrender.com" in ip:
        url = f"https://{ip}"
    else:
        url = f"http://{ip}"

    # 2. Append port if needed and not standard HTTP/S port
    if port and port not in ["80", "443", ""]:
        # Do not append if port is already present in url (e.g. host:port)
        if not url.endswith(f":{port}") and ":" not in url[8:]:
            url = f"{url}:{port}"

    return url.rstrip('/')

# QSS Modern Dark Theme
QSS_THEME = """
QWidget {
    background-color: #0a0a0b;
    color: #ffffff;
    font-family: 'Segoe UI', sans-serif;
}
QFrame#Card {
    background-color: #141416;
    border-radius: 12px;
    border: 1px solid #27272a;
}
QLabel#Header {
    color: #00ffcc;
    font-size: 16px;
    font-weight: bold;
}
QLabel#SubHeader {
    color: #94a3b8;
    font-size: 11px;
    font-weight: bold;
    text-transform: uppercase;
}
QLineEdit {
    background-color: #1a1a1c;
    border: 1px solid #333;
    border-radius: 6px;
    padding: 8px;
    color: #ffffff;
}
QLineEdit:focus {
    border: 1px solid #3b82f6;
}
QPushButton {
    background-color: #3b82f6;
    color: white;
    border-radius: 6px;
    padding: 10px;
    font-weight: bold;
}
QPushButton:hover {
    background-color: #2563eb;
}
QPushButton#Secondary {
    background-color: transparent;
    border: 1px solid #333;
}
QPushButton#Secondary:hover {
    background-color: #1a1a1c;
}
QCheckBox {
    spacing: 10px;
}
QCheckBox::indicator {
    width: 18px;
    height: 18px;
}
"""

def log_message(msg):
    try:
        with open(LOG_FILE, "a") as f:
            f.write(f"[{datetime.now()}] {msg}\n")
    except: pass


# --- SOUND ---------------------------------------------------------------
_sound_lock = threading.Lock()


def _run_sound(fn):
    """Run a sound function on a background thread; sounds never overlap."""
    def runner():
        with _sound_lock:
            try:
                fn()
            except Exception as e:
                log_message(f"Sound error: {e}")
    threading.Thread(target=runner, daemon=True).start()


def _play_tones(tones):
    for freq, dur in tones:
        winsound.Beep(freq, dur)
        time.sleep(0.03)


def _speak(text):
    """Speak text with the built-in Windows voice (System.Speech via PowerShell)."""
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.Volume = 100; $s.Rate = -1; $s.Speak($env:PIQ6_SPEAK)"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        env=dict(os.environ, PIQ6_SPEAK=text),
        timeout=60,
        check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def play_grid_on():
    _run_sound(lambda: _play_tones(GRID_ON_TONES))


def play_grid_off():
    _run_sound(lambda: _play_tones(GRID_OFF_TONES))


def play_low_battery(battery):
    def alert():
        _play_tones(LOW_BATTERY_TONES)
        try:
            _speak(f"Warning. Battery is low. {int(battery)} percent remaining. Please reduce the load.")
        except Exception as e:
            log_message(f"Voice alert failed, using tones: {e}")
            _play_tones(LOW_BATTERY_TONES)
    _run_sound(alert)


# --- DATA ----------------------------------------------------------------
class TelemetryWorker(QThread):
    data_received = pyqtSignal(dict)    # latest /api/telemetry payload
    extras_received = pyqtSignal(dict)  # {"history": [...], "grid": {...} | None}
    error_occurred = pyqtSignal(str)
    unauthorized = pyqtSignal()

    def __init__(self, config_provider):
        super().__init__()
        self.config_provider = config_provider
        self._running = True
        self._last_extras = 0.0

    def stop(self):
        self._running = False

    def request_extras(self):
        """Fetch history and grid history on the next poll."""
        self._last_extras = 0.0

    def run(self):
        while self._running:
            config = self.config_provider()
            api_url = get_full_api_url(config['api_ip'], config.get('api_port', ''))
            token = config.get("token")

            # If we have a token, try it first
            if token and self._poll(api_url, token):
                time.sleep(UPDATE_INTERVAL / 1000)
                continue

            # If no token or token expired, try silent login if we have credentials
            if config["username"] and config["password"]:
                token = self._login_silent(api_url, config["username"], config["password"])
                if token:
                    self.config_provider()["token"] = token  # Update live config
                    if self._poll(api_url, token):
                        time.sleep(UPDATE_INTERVAL / 1000)
                        continue

            self.error_occurred.emit("No active session")
            time.sleep(UPDATE_INTERVAL / 1000)

    def _poll(self, api_url, token):
        if not self._check_telemetry(api_url, token):
            return False
        if time.time() - self._last_extras >= EXTRAS_INTERVAL:
            self._fetch_extras(api_url, token)
        return True

    def _check_telemetry(self, api_url, token):
        headers = {"Authorization": f"Bearer {token}"}
        try:
            response = requests.get(f"{api_url}/api/telemetry", headers=headers, timeout=5)
            if response.status_code == 200:
                data = response.json()
                if isinstance(data, dict):
                    self.data_received.emit(data)
                    return True
            elif response.status_code == 401:
                return False
        except: pass
        return False

    def _fetch_extras(self, api_url, token):
        headers = {"Authorization": f"Bearer {token}"}
        # None = keep what we had (temporary failure); grid_missing = server has no /api/grid.
        extras = {"history": None, "grid": None, "grid_missing": False, "forecast": None}
        try:
            res = requests.get(f"{api_url}/api/history", headers=headers,
                               params={"limit": 240, "order": "desc"}, timeout=10)  # 4 h for the window's chart
            if res.status_code == 200:
                extras["history"] = res.json().get("data", [])
        except Exception as e:
            log_message(f"History fetch failed: {e}")
        try:
            res = requests.get(f"{api_url}/api/grid", headers=headers,
                               params={"hours": 24 * 7}, timeout=15)
            if res.status_code == 200:
                extras["grid"] = res.json()
            elif res.status_code == 404:
                extras["grid_missing"] = True
                log_message("Backend has no /api/grid yet (deploy the latest backend).")
        except Exception as e:
            log_message(f"Grid fetch failed: {e}")
        try:
            offset = int(datetime.now().astimezone().utcoffset().total_seconds() // 60)
            res = requests.get(f"{api_url}/api/grid/forecast", headers=headers,
                               params={"tz_offset": offset}, timeout=20)
            if res.status_code == 200:
                extras["forecast"] = res.json()
        except Exception as e:
            log_message(f"Forecast fetch failed: {e}")
        self._last_extras = time.time()
        self.extras_received.emit(extras)

    def _login_silent(self, api_url, username, password):
        try:
            res = requests.post(f"{api_url}/api/auth/login",
                               json={"username": username, "password": password},
                               timeout=5)
            if res.status_code == 200:
                return res.json().get("token")
        except: pass
        return None


# --- TRAY ICON HOVER (Windows) ---------------------------------------------
# Qt's tray icon gets a mouse-move callback from Windows only while the cursor is over the
# icon itself (on the taskbar or in the hidden-icons flyout), but Qt ignores it. We subclass
# Qt's tray message window to see it. QSystemTrayIcon.geometry() is not used for hover,
# because for a hidden icon it returns the "^" overflow button.
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.SetWindowLongPtrW.restype = ctypes.c_void_p
_user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
_user32.CallWindowProcW.restype = ctypes.c_ssize_t
_user32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.EnumWindows.argtypes = [_ENUMPROC, wintypes.LPARAM]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]

GWLP_WNDPROC = -4
WM_MOUSEMOVE = 0x0200
QT_TRAY_CALLBACK = 0x8000 + 101          # MYWM_NOTIFYICON (WM_APP + 101) in Qt's tray code
QT_TRAY_WINDOW_TITLE = "QTrayIconMessageWindow"


class TrayHoverHook:
    """Calls `on_hover()` whenever the cursor moves over this app's tray icon."""

    def __init__(self, on_hover):
        self.on_hover = on_hover
        self.hwnd = None
        self._old_proc = None
        self._proc = _WNDPROC(self._wndproc)  # keep a reference so it isn't garbage-collected

    def _find_window(self):
        pid = os.getpid()
        found = []

        def check(hwnd, _):
            owner = wintypes.DWORD()
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value == pid:
                buf = ctypes.create_unicode_buffer(64)
                _user32.GetWindowTextW(hwnd, buf, 64)
                if buf.value == QT_TRAY_WINDOW_TITLE:
                    found.append(hwnd)
            return True

        _user32.EnumWindows(_ENUMPROC(check), 0)
        return found[0] if found else None

    def install(self):
        if self.hwnd:
            return True
        hwnd = self._find_window()
        if not hwnd:
            return False
        old = _user32.SetWindowLongPtrW(hwnd, GWLP_WNDPROC, ctypes.cast(self._proc, ctypes.c_void_p))
        if not old:
            return False
        self.hwnd, self._old_proc = hwnd, old
        return True

    def uninstall(self):
        if self.hwnd and self._old_proc:
            _user32.SetWindowLongPtrW(self.hwnd, GWLP_WNDPROC, self._old_proc)
        self.hwnd = self._old_proc = None

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == QT_TRAY_CALLBACK and (lparam & 0xFFFF) == WM_MOUSEMOVE:
            try:
                self.on_hover()
            except Exception as e:
                log_message(f"Hover hook error: {e}")
        return _user32.CallWindowProcW(self._old_proc, hwnd, msg, wparam, lparam)


# --- SETTINGS ---------------------------------------------------------------
class SettingsDialog(QDialog):
    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config = config
        self.init_ui()

    def init_ui(self):
        self.setWindowTitle("WattWise settings")
        self.setFixedWidth(400)
        self.setStyleSheet(QSS_THEME)

        layout = QVBoxLayout(self)
        layout.setSpacing(20)
        layout.setContentsMargins(30, 30, 30, 30)

        header = QLabel("PI Q6 CONFIGURATION")
        header.setObjectName("Header")
        layout.addWidget(header)

        # Network Group
        net_card = QFrame()
        net_card.setObjectName("Card")
        net_layout = QVBoxLayout(net_card)

        net_layout.addWidget(QLabel("NETWORK PROTOCOLS", objectName="SubHeader"))

        self.ip_input = QLineEdit(self.config["api_ip"])
        self.ip_input.setPlaceholderText("IP Address")
        net_layout.addWidget(QLabel("API IP:"))
        net_layout.addWidget(self.ip_input)

        ports_layout = QHBoxLayout()
        self.api_port = QLineEdit(self.config["api_port"])
        self.dash_port = QLineEdit(self.config.get("dashboard_port", "8000"))

        p1 = QVBoxLayout()
        p1.addWidget(QLabel("API Port:"))
        p1.addWidget(self.api_port)

        p2 = QVBoxLayout()
        p2.addWidget(QLabel("Dash Port:"))
        p2.addWidget(self.dash_port)

        ports_layout.addLayout(p1)
        ports_layout.addLayout(p2)
        net_layout.addLayout(ports_layout)

        layout.addWidget(net_card)

        # Auth Group
        auth_card = QFrame()
        auth_card.setObjectName("Card")
        auth_layout = QVBoxLayout(auth_card)
        auth_layout.addWidget(QLabel("AUTHENTICATION", objectName="SubHeader"))

        self.user_input = QLineEdit(self.config["username"])
        self.pass_input = QLineEdit(self.config["password"])
        self.pass_input.setEchoMode(QLineEdit.EchoMode.Password)

        auth_layout.addWidget(QLabel("Username:"))
        auth_layout.addWidget(self.user_input)
        auth_layout.addWidget(QLabel("Password:"))
        auth_layout.addWidget(self.pass_input)

        layout.addWidget(auth_card)

        # Alerts Group
        alert_card = QFrame()
        alert_card.setObjectName("Card")
        alert_layout = QVBoxLayout(alert_card)
        alert_layout.addWidget(QLabel("SYSTEM ALERTS", objectName="SubHeader"))

        thresh_layout = QHBoxLayout()
        thresh_layout.addWidget(QLabel("Battery Threshold (%):"))
        self.thresh_input = QLineEdit(str(self.config["battery_threshold"]))
        self.thresh_input.setFixedWidth(60)
        thresh_layout.addWidget(self.thresh_input)
        alert_layout.addLayout(thresh_layout)

        self.alarm_check = QCheckBox("Low battery alarm (sound + voice)")
        self.alarm_check.setChecked(self.config["alarm_enabled"])
        alert_layout.addWidget(self.alarm_check)

        self.grid_sound_check = QCheckBox("Sound when grid power comes / goes")
        self.grid_sound_check.setChecked(self.config.get("grid_sounds_enabled", True))
        alert_layout.addWidget(self.grid_sound_check)

        layout.addWidget(alert_card)

        # Startup Group
        startup_card = QFrame()
        startup_card.setObjectName("Card")
        startup_layout = QVBoxLayout(startup_card)
        startup_layout.addWidget(QLabel("SYSTEM STARTUP", objectName="SubHeader"))

        self.autostart_check = QCheckBox("AutoStart with Windows")
        self.autostart_check.setChecked(self.config.get("autostart_enabled", False))
        startup_layout.addWidget(self.autostart_check)

        path_label = QLabel(f"Location: {APP_DIR}")
        path_label.setStyleSheet("font-size: 10px; color: #64748b; font-style: italic;")
        path_label.setWordWrap(True)
        startup_layout.addWidget(path_label)

        layout.addWidget(startup_card)

        # Buttons
        btn_layout = QHBoxLayout()
        save_btn = QPushButton("APPLY PROTOCOLS")
        save_btn.clicked.connect(self.accept)
        btn_layout.addWidget(save_btn)
        layout.addLayout(btn_layout)

    def get_values(self):
        return {
            "api_ip": self.ip_input.text(),
            "api_port": self.api_port.text(),
            "dashboard_port": self.dash_port.text(),
            "username": self.user_input.text(),
            "password": self.pass_input.text(),
            "battery_threshold": int(self.thresh_input.text()),
            "alarm_enabled": self.alarm_check.isChecked(),
            "grid_sounds_enabled": self.grid_sound_check.isChecked(),
            "autostart_enabled": self.autostart_check.isChecked()
        }


# --- APP ------------------------------------------------------------------
class ShineTrayApp(QObject):
    UPDATE_FIRST_CHECK_MS = 45_000          # after startup: give the network time at login
    UPDATE_INTERVAL_MS = 12 * 3600 * 1000   # then twice a day for long-running sessions
    UPDATE_CLEANUP_MS = 90_000              # leftovers of the previous version go after this

    _update_staged = pyqtSignal(str)        # staged exe path (from the update thread)
    _update_status = pyqtSignal(str, bool)  # status text, manual check

    def __init__(self):
        super().__init__()
        self._updating = False
        self.load_config()
        self.last_alarm_time = 0
        self.grid_state = None          # "on" / "off" once known
        self._grid_candidate = None
        self._grid_candidate_count = 0
        self._last_reading_key = None
        self._low_reading_key = None    # last reading counted toward a low-battery alarm
        self._low_count = 0             # new low readings in a row
        self._icon_hover_time = 0.0   # last mouse-move over the tray icon (time.monotonic)
        self._icon_hover_pos = None   # cursor position at that moment
        self._leave_ticks = 0

        # Taskbar button and notifications show WattWise, not Python (must precede QApplication).
        ww_win11.set_app_id(ww_theme.APP_ID)
        self.app = QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)
        self.app.setApplicationName(ww_theme.APP_NAME)
        self.app.setWindowIcon(QIcon(ww_theme.asset("wattwise.ico")))
        self.app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
        # Scoped stylesheet: native Windows 11 controls stay native (the old QSS_THEME
        # restyled every widget). QSS_THEME is kept only for the legacy SettingsDialog.
        self.app.setStyleSheet(ww_theme.STYLESHEET)

        # Only one WattWise: a second launch just brings this window to the front.
        if self._already_running():
            sys.exit(0)
        self._instance_server = QLocalServer()
        QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
        self._instance_server.listen(SINGLE_INSTANCE_KEY)
        self._instance_server.newConnection.connect(self._second_launch)

        self.store = Store()
        self.store.threshold = self.config["battery_threshold"]
        self.window = MainWindow(self.store, self.config, ww_api)
        self.window.settings_changed.connect(self.apply_settings)
        self.window.refresh_requested.connect(lambda: self.worker.request_extras())
        self.window.update_check_requested.connect(lambda: self.check_updates(manual=True))
        self.window.mark_generator_requested.connect(self.show_generator_dialog)

        self.tray = QSystemTrayIcon(self._create_tray_icon("#64748b"), self.app)
        self.tray.setToolTip("WattWise: starting…")
        self.tray.activated.connect(self.on_tray_activated)

        menu = QMenu()
        version = menu.addAction(f"WattWise v{__version__}")
        version.setEnabled(False)
        menu.addSeparator()
        open_dash = menu.addAction("Open WattWise")
        f = open_dash.font()
        f.setBold(True)
        open_dash.setFont(f)
        open_dash.triggered.connect(self.open_dashboard)

        generator = menu.addAction("Mark generator time…")
        generator.triggered.connect(self.show_generator_dialog)

        settings = menu.addAction("Settings")
        settings.triggered.connect(self.show_settings)
        self.update_action = menu.addAction("Check for updates")
        self.update_action.triggered.connect(lambda: self.check_updates(manual=True))

        menu.addSeparator()
        quit_app = menu.addAction("Quit WattWise")
        quit_app.triggered.connect(self.quit)

        self.tray.setContextMenu(menu)
        self.tray.show()

        self.popup = StatusPopup(GRID_ON_VOLTAGE)
        self.hover_hook = TrayHoverHook(self._on_icon_hover)
        self._install_hover_hook()
        self.hover_timer = QTimer()
        self.hover_timer.setInterval(150)
        self.hover_timer.timeout.connect(self._check_hover)
        self.hover_timer.start()

        # Update Startup Registry
        self.update_autostart_registry()

        # Worker
        self.worker = TelemetryWorker(lambda: self.config)
        self.worker.data_received.connect(self.on_data)
        self.worker.extras_received.connect(self.popup.set_extras)
        self.worker.extras_received.connect(self.store.set_extras)
        self.worker.error_occurred.connect(self.on_error)
        self.worker.unauthorized.connect(self.on_unauthorized)
        self.worker.start()

        # Silent self-update (packaged build only)
        self._update_staged.connect(self._apply_update)
        self._update_status.connect(self._show_update_status)
        if ww_updater.is_packaged():
            QTimer.singleShot(self.UPDATE_CLEANUP_MS,
                              lambda: ww_updater.cleanup(ww_updater.install_dir(), log_message))
            QTimer.singleShot(self.UPDATE_FIRST_CHECK_MS, self.check_updates)
            self.update_timer = QTimer(self)
            self.update_timer.timeout.connect(self.check_updates)
            self.update_timer.start(self.UPDATE_INTERVAL_MS)
        if ww_updater.UPDATED_FLAG in sys.argv:
            log_message(f"Started after updating to v{__version__}.")

    # -- updates --
    def check_updates(self, manual=False):
        """Look for a newer release in the background; install it silently if found."""
        if self._updating:
            return
        if not ww_updater.is_packaged():
            self._show_update_status("Updates apply to the installed app (running from source).", manual)
            return
        self._updating = True
        if manual:
            self._show_update_status("Checking for updates…", manual)

        def work():
            try:
                rel = ww_updater.newer_release()
                if not rel:
                    self._updating = False
                    self._update_status.emit(
                        f"Up to date · checked {datetime.now():%H:%M}", manual)
                    return
                log_message(f"Update available: {rel['version']} (running v{__version__}).")
                self._update_status.emit(f"Installing {rel['version']}…", manual)
                exe = ww_updater.stage(rel, ww_updater.install_dir(), log_message)
                self._update_staged.emit(exe)
            except Exception as e:
                self._updating = False
                log_message(f"Update check failed: {e}")
                self._update_status.emit("Couldn't check for updates (offline?)", manual)

        threading.Thread(target=work, daemon=True).start()

    def _show_update_status(self, text, manual):
        self.window.set_update_status(text)
        if manual and text.startswith(("Up to date", "Couldn't", "Updates apply")):
            self.tray.showMessage("WattWise", text, QSystemTrayIcon.MessageIcon.Information, 3000)

    def _apply_update(self, staged_exe):
        """Hand over to the staged copy, which swaps the files and restarts us."""
        try:
            ww_updater.launch_finisher(staged_exe, ww_updater.install_dir())
        except Exception as e:
            self._updating = False
            log_message(f"Could not start the update: {e}")
            return
        log_message("Restarting to finish the update.")
        self.quit()

    def load_config(self):
        defaults = {
            "api_ip": "localhost",
            "api_port": "8001",
            "dashboard_port": "8000",
            "username": "",
            "password": "",
            "battery_threshold": 25,
            "alarm_enabled": True,
            "grid_sounds_enabled": True,
            "autostart_enabled": False,
            "token": None
        }
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r") as f:
                    self.config = {**defaults, **json.load(f)}
            except: self.config = defaults
        else:
            self.config = defaults

    def save_config(self):
        try:
            with open(CONFIG_FILE, "w") as f:
                json.dump(self.config, f, indent=4)
        except: pass

    def _create_tray_icon(self, color, grid_on=False):
        """WattWise bolt on a rounded tile. The tile colour is the status:
        green = battery OK, red = battery low, grey = no data; blue dot = grid power on.
        Drawn per size so it stays crisp at 16 px (the full app icon is too detailed)."""
        icon = QIcon()
        bolt = [(0.56, 0.08), (0.24, 0.56), (0.47, 0.56), (0.40, 0.92), (0.76, 0.42), (0.53, 0.42), (0.66, 0.08)]
        for size in (16, 20, 24, 32, 40, 48, 64):
            pix = QPixmap(size, size)
            pix.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pix)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(QRectF(0, 0, size, size), size * 0.24, size * 0.24)
            path = QPainterPath()
            path.moveTo(bolt[0][0] * size, bolt[0][1] * size)
            for x, y in bolt[1:]:
                path.lineTo(x * size, y * size)
            path.closeSubpath()
            painter.setBrush(QColor("#0b1424"))
            painter.drawPath(path)
            if grid_on:
                d = size * 0.42
                painter.setPen(QPen(QColor("#0b1424"), max(1.0, size / 16)))
                painter.setBrush(C_GRID_ON)
                painter.drawEllipse(QRectF(size - d - 0.5, size - d - 0.5, d, d))
            painter.end()
            icon.addPixmap(pix)
        return icon

    # -- single instance --
    def _already_running(self):
        """True if WattWise is already running (and asks it to show its window)."""
        for _ in range(3):  # a cold start can be slow to connect
            sock = QLocalSocket()
            sock.connectToServer(SINGLE_INSTANCE_KEY)
            if sock.waitForConnected(1500):
                # This new process was started by the user, so it may hand the
                # running one permission to bring its window to the front.
                try:
                    ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
                except Exception:
                    pass
                sock.write(b"show")
                sock.waitForBytesWritten(1500)
                sock.disconnectFromServer()
                log_message("Already running: asked the running WattWise to show its window.")
                return True
            if sock.error() != QLocalSocket.LocalSocketError.ServerNotFoundError:
                time.sleep(0.3)
                continue
            return False
        return False

    def _second_launch(self):
        conn = self._instance_server.nextPendingConnection()
        if conn:
            conn.deleteLater()
        log_message("Second launch: showing the window.")
        self.open_dashboard()

    # -- settings from the window --
    def apply_settings(self, values):
        old = dict(self.config)
        self.config.update(values)
        account_keys = ("api_ip", "api_port", "username", "password")
        if "token" not in values and any(old.get(k) != self.config.get(k) for k in account_keys):
            self.config["token"] = None  # new server or account: sign in again
        if "battery_threshold" in values:
            self.store.set_threshold(self.config["battery_threshold"])
        self.save_config()
        if "autostart_enabled" in values:
            self.update_autostart_registry()
        self.worker.request_extras()

    # -- data --
    def on_data(self, data):
        # The cloud now and then sends an empty reading (0 V, 0 %). A battery inverter
        # that is reporting never reads 0 V, so skip it and keep showing the last one.
        if float(data.get("batteryVoltage") or 0) <= 0:
            log_message("Skipped empty reading (battery voltage 0)")
            return
        battery = int(data.get("batteryCapacity") or 0)
        threshold = self.config["battery_threshold"]
        self.popup.set_data(data, threshold)
        self.store.set_telemetry(data, threshold)  # the window gets the same filtered reading
        self.update_grid_state(data)

        grid_txt = {"on": "Grid on", "off": "Grid off"}.get(self.grid_state, "Grid ?")
        self._set_tip(f"WattWise: Battery {battery}% · {grid_txt} · Load {_fmt_int(data.get('loadPower'))} W")

        low = battery < threshold
        self.tray.setIcon(self._create_tray_icon("#ef4444" if low else "#22c55e", self.grid_state == "on"))
        if not low:
            self._low_reading_key, self._low_count = None, 0
            return
        # Alarm only once the battery reads low on LOW_BATTERY_CONFIRM_READINGS new
        # readings in a row, so a single glitch reading can't set it off.
        key = data.get("timestamp") or (battery, data.get("batteryVoltage"), data.get("loadPower"))
        if key != self._low_reading_key:
            self._low_reading_key = key
            self._low_count += 1
        if self._low_count >= LOW_BATTERY_CONFIRM_READINGS:
            self.check_alarm(battery)

    def update_grid_state(self, data):
        if data.get("status") == "Offline":
            return  # stale reading; don't guess
        # The server stores a new reading about once a minute while we poll every 10 s,
        # so only count a poll toward a change when it is a new reading.
        key = data.get("timestamp") or (
            data.get("acInputVoltage"), data.get("loadPower"),
            data.get("batteryVoltage"), data.get("pvInputPower"),
        )
        if key == self._last_reading_key:
            return
        self._last_reading_key = key
        observed = "on" if float(data.get("acInputVoltage") or 0) >= GRID_ON_VOLTAGE else "off"
        if self.grid_state is None:
            self.grid_state = observed  # first reading: set silently
            return
        if observed == self.grid_state:
            self._grid_candidate, self._grid_candidate_count = None, 0
            return
        if observed == self._grid_candidate:
            self._grid_candidate_count += 1
        else:
            self._grid_candidate, self._grid_candidate_count = observed, 1
        if self._grid_candidate_count >= GRID_CONFIRM_POLLS:
            self.grid_state = observed
            self._grid_candidate, self._grid_candidate_count = None, 0
            self.on_grid_change(observed)

    def on_grid_change(self, state):
        log_message(f"Grid power {'restored' if state == 'on' else 'lost'}")
        if state == "on":
            self.tray.showMessage("Grid power is back", "Utility electricity is on.",
                                  QSystemTrayIcon.MessageIcon.Information)
        else:
            self.tray.showMessage("Grid power is off", "Running on battery / solar.",
                                  QSystemTrayIcon.MessageIcon.Warning)
        if self.config.get("grid_sounds_enabled", True):
            if state == "on":
                play_grid_on()
            else:
                play_grid_off()
        self.worker.request_extras()

    def on_error(self, msg):
        self._set_tip(f"WattWise: {msg}")
        self.store.set_error("Not signed in — open Settings" if msg == "No active session" else msg)
        self.tray.setIcon(self._create_tray_icon("#64748b"))

    def on_unauthorized(self):
        self.on_error("Unauthorized")
        # Attempt one silent login
        if self.config["username"] and self.config["password"]:
            threading.Thread(target=self.login_async, daemon=True).start()

    def login_async(self):
        api_url = get_full_api_url(self.config['api_ip'], self.config.get('api_port', ''))
        try:
            res = requests.post(f"{api_url}/api/auth/login",
                               json={"username": self.config["username"], "password": self.config["password"]},
                               timeout=10)
            if res.status_code == 200:
                self.config["token"] = res.json().get("token")
                self.save_config()
        except: pass

    def check_alarm(self, battery):
        if self.config["alarm_enabled"]:
            now = time.time()
            if now - self.last_alarm_time > 120:
                self.last_alarm_time = now
                self.tray.showMessage("Battery low",
                                      f"Battery is at {battery}%, below your {self.config['battery_threshold']}% alert level. "
                                      "Reduce the load if you can.",
                                      QSystemTrayIcon.MessageIcon.Critical)
                play_low_battery(battery)

    # -- hover popup --
    def _install_hover_hook(self, attempt=0):
        if self.hover_hook.install():
            log_message("Tray hover hook installed.")
            self.tray.setToolTip("")  # the popup replaces the plain tooltip
        elif attempt < 10:
            QTimer.singleShot(1000, lambda: self._install_hover_hook(attempt + 1))
        else:
            log_message("Tray hover hook not available; showing the popup on click only.")

    def _set_tip(self, text):
        # With the hover popup working, the plain tooltip would just cover it.
        self.tray.setToolTip("" if self.hover_hook.hwnd else text)

    def _on_icon_hover(self):
        self._icon_hover_time = time.monotonic()
        self._icon_hover_pos = QCursor.pos()

    def _over_icon(self):
        """True while the cursor is on the tray icon (moving, or resting where it last moved)."""
        since = time.monotonic() - self._icon_hover_time
        if since < 0.35:
            return True
        return since < 20 and self._icon_hover_pos is not None and QCursor.pos() == self._icon_hover_pos

    def _position_popup(self):
        cursor = self._icon_hover_pos or QCursor.pos()
        screen = QGuiApplication.screenAt(cursor) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry()
        w, h = self.popup.width(), self.popup.height()
        if avail.contains(cursor):
            # Icon is in the hidden-icons flyout: open beside the cursor so the flyout stays visible.
            x = cursor.x() - w - 24
            if x < avail.left() + 8:
                x = cursor.x() + 24
            y = cursor.y() - h + 40
        else:
            # Icon is on the taskbar: open just above (or below) it.
            x = cursor.x() - w // 2
            y = avail.bottom() - h - 8 if cursor.y() > avail.bottom() else avail.top() + 8
        x = min(max(x, avail.left() + 8), avail.right() - w - 8)
        y = min(max(y, avail.top() + 8), avail.bottom() - h - 8)
        self.popup.move(x, y)

    def _show_popup(self):
        self._position_popup()
        self.popup.show()
        self.popup.raise_()

    def _check_hover(self):
        over_popup = self.popup.isVisible() and self.popup.geometry().contains(QCursor.pos())
        if self._over_icon():
            self._leave_ticks = 0
            if not self.popup.isVisible():
                self._show_popup()
        elif over_popup:
            self._leave_ticks = 0
        elif self.popup.isVisible():
            self._leave_ticks += 1
            if self._leave_ticks >= 2:  # ~0.3 s after leaving both the icon and the popup
                self.popup.hide()

    def on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            # A click counts as hovering the icon (also works if the hover hook isn't available).
            self._on_icon_hover()
            self._leave_ticks = 0
            self._show_popup()
        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.open_dashboard()

    def show_generator_dialog(self):
        """Mark grid-on time that was really the generator, not utility power."""
        self.popup.hide()
        api_url = get_full_api_url(self.config["api_ip"], self.config.get("api_port", ""))
        token = self.config.get("token")
        if not token and self.config.get("username") and self.config.get("password"):
            # The poller signs in for us, but it may not have run yet.
            token = self.worker._login_silent(
                api_url, self.config["username"], self.config["password"])
            if token:
                self.config["token"] = token
        if not token:
            QMessageBox.information(
                self.window, "Generator time",
                "Sign in first: open Settings and save your WattWise credentials.")
            return
        GeneratorDialog(api_url, token, self.window).exec()
        self.worker.request_extras()

    def show_settings(self):
        self.popup.hide()
        self.window.bring_to_front("settings")

    def update_autostart_registry(self):
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        app_name = "WattWise"
        # Prefer the packaged WattWise.exe in dist\; fall back to the script.
        # (Only the tray app: the desktop window replaces the old local web
        # dashboard that start_all_silent.vbs also launched.)
        if getattr(sys, "frozen", False):
            command = f'"{sys.executable}"'
        elif os.path.exists(DIST_EXE):
            command = f'"{DIST_EXE}"'
        else:
            command = f'wscript.exe "{os.path.join(APP_DIR, "start_tray.vbs")}"'

        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
            try:
                winreg.DeleteValue(key, "ShineMonitor")  # entry from older versions
            except FileNotFoundError:
                pass
            if self.config.get("autostart_enabled", False):
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, app_name)
                except FileNotFoundError:
                    pass
            winreg.CloseKey(key)
        except Exception as e:
            log_message(f"Failed to update registry: {e}")

    def open_dashboard(self):
        """Opens the WattWise window (it used to open the local web dashboard)."""
        self.popup.hide()
        self.window.bring_to_front("home")

    def quit(self):
        self.hover_timer.stop()
        self.hover_hook.uninstall()
        self.popup.hide()
        self.window.quit_on_close = True
        self.window.close()
        self._instance_server.close()
        self.worker.stop()
        self.worker.wait()
        self.app.quit()

    def run(self):
        sys.exit(self.app.exec())

def _log_uncaught(exc_type, exc, tb):
    """pythonw has no console: write crashes to tray_app.log instead of losing them."""
    import traceback
    log_message("Unhandled error:\n" + "".join(traceback.format_exception(exc_type, exc, tb)))


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    sys.excepthook = _log_uncaught
    if ww_updater.FINISH_FLAG in sys.argv:
        # Running from the staged copy: swap the files in, restart, and exit.
        i = sys.argv.index(ww_updater.FINISH_FLAG)
        ww_updater.finish_update(sys.argv[i + 1], sys.argv[i + 2], log_message)
        sys.exit(0)
    app = ShineTrayApp()
    app.run()
