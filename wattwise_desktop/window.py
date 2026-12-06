"""The WattWise main window: navigation pane + Overview / History / Settings."""
from PyQt6.QtCore import QPoint, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QIcon, QPixmap
from PyQt6.QtWidgets import (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QButtonGroup, QComboBox,
                             QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPushButton,
                             QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

from . import __version__, fmt, win11
from . import theme as T
from .overview import OverviewPage
from .widgets import GLYPH, icon_button, icon_font, label


class _PageFrame(QWidget):
    """Scrollable page with a header row: title on the left, live status + refresh on the right."""

    def __init__(self, title, content, refresh_cb, parent=None):
        super().__init__(parent)
        self.setObjectName("Page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # content reflows instead
        holder = QWidget()
        holder.setObjectName("Page")
        col = QVBoxLayout(holder)
        self.col = col
        col.setContentsMargins(32, 24, 32, 32)
        col.setSpacing(18)
        head = QHBoxLayout()
        head.addWidget(label(title, px=26, weight=QFont.Weight.DemiBold))
        head.addStretch(1)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.RichText)
        self.status.setProperty("role", "muted")
        head.addWidget(self.status)
        self.refresh = icon_button("refresh", "Refresh now")
        self.refresh.clicked.connect(refresh_cb)
        head.addWidget(self.refresh)
        col.addLayout(head)
        col.addWidget(content)
        col.addStretch(1)
        scroll.setWidget(holder)
        outer.addWidget(scroll)


class MainWindow(QMainWindow):
    refresh_requested = pyqtSignal()
    settings_changed = pyqtSignal(dict)
    update_check_requested = pyqtSignal()
    mark_generator_requested = pyqtSignal()

    PAGES = (("home", "Overview"), ("history", "History"), ("settings", "Settings"))
    CAPTION_H = 40  # top strip that drags the window (glass mode, no native title bar)
    _INTERACTIVE = (QAbstractButton, QLineEdit, QComboBox, QAbstractSlider, QAbstractSpinBox)

    def __init__(self, store, cfg, backend, quit_on_close=False):
        super().__init__()
        self.store, self.cfg, self.backend = store, cfg, backend
        self.quit_on_close = quit_on_close
        self.setWindowTitle(T.APP_NAME)
        self.setWindowIcon(QIcon(T.asset("wattwise.ico")))
        self.resize(1180, 860)
        self._glass = False
        # Glass mode: the window draws over the title bar on native acrylic. Decided
        # before the native window exists (WM_NCCALCSIZE arrives during creation);
        # surfaces stay solid until showEvent confirms the backdrop.
        self._frameless = win11.transparency_enabled()
        if self._frameless:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumSize(QSize(860, 600))

        root = QWidget()
        root.setObjectName("Root")
        row = QHBoxLayout(root)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._nav())
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        self.caption_space = QWidget()  # keeps page headers clear of the caption buttons
        self.caption_space.setFixedHeight(self.CAPTION_H - 6)
        self.caption_space.setVisible(self._frameless)
        right.addWidget(self.caption_space)
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        row.addLayout(right, 1)
        self.setCentralWidget(root)

        from .history import HistoryPage
        from .settings import SettingsPage
        self.overview = OverviewPage(store)
        self.history = HistoryPage(store, cfg, backend)
        self.settings = SettingsPage(store, cfg, backend)
        self.settings.changed.connect(self.settings_changed)
        self.settings.update_check.connect(self.update_check_requested)
        self.overview.mark_generator.connect(self.mark_generator_requested)
        self.frames = []
        for (key, title), page in zip(self.PAGES, (self.overview, self.history, self.settings)):
            frame = _PageFrame(title, page, self._refresh)
            if self._frameless:
                frame.col.setContentsMargins(32, 4, 32, 32)
            self.frames.append(frame)
            self.stack.addWidget(frame)

        self._tick = QTimer(self)
        self._tick.timeout.connect(self._update_status)
        self._tick.start(15_000)
        store.changed.connect(self._update_status)
        self._update_status()

    # -- navigation pane --
    def _nav(self):
        nav = QFrame()
        nav.setObjectName("NavBar")
        nav.setFixedWidth(232)
        nav.setStyleSheet("QFrame#NavBar { border-right: 1px solid rgba(255, 255, 255, 0.08); }")
        lay = QVBoxLayout(nav)
        lay.setContentsMargins(14, 18, 14, 18)
        lay.setSpacing(4)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(QPixmap(T.asset("wattwise.png")).scaled(
            32, 32, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        brand.addWidget(logo)
        name = QVBoxLayout()
        name.setSpacing(0)
        title = QHBoxLayout()
        title.setSpacing(6)
        title.addWidget(label(T.APP_NAME, px=16, weight=QFont.Weight.DemiBold))
        version = label(f"v{__version__}", role="faint", px=11)
        version.setToolTip("Updates install automatically")
        title.addWidget(version, 0, Qt.AlignmentFlag.AlignBottom)
        title.addStretch(1)
        name.addLayout(title)
        self.nav_status = label("", role="faint", px=11)
        self.nav_status.setTextFormat(Qt.TextFormat.RichText)
        name.addWidget(self.nav_status)
        brand.addLayout(name, 1)
        lay.addLayout(brand)
        lay.addSpacing(18)
        self.nav_group = QButtonGroup(self)
        self.nav_buttons = {}
        for i, (key, title) in enumerate(self.PAGES):
            b = QPushButton(f"{GLYPH[key]}   {title}")
            b.setObjectName("NavItem")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            # Icon glyph and text in one label: icon font first, then text font.
            f = icon_font(15)
            f.setFamilies([f.family(), T.font(14).family()])
            b.setFont(f)
            b.clicked.connect(lambda _, idx=i: self.stack.setCurrentIndex(idx))
            self.nav_group.addButton(b, i)
            self.nav_buttons[key] = b
            lay.addWidget(b)
            if i == 0:
                b.setChecked(True)
        lay.addStretch(1)
        return nav

    def set_update_status(self, text):
        self.settings.set_update_status(text)

    def show_page(self, key):
        idx = [k for k, _ in self.PAGES].index(key)
        self.stack.setCurrentIndex(idx)
        self.nav_buttons[key].setChecked(True)

    def bring_to_front(self, page=None):
        if page:
            self.show_page(page)
        self.setWindowState((self.windowState() & ~Qt.WindowState.WindowMinimized) | Qt.WindowState.WindowActive)
        self.show()
        self.raise_()
        self.activateWindow()
        win11.bring_to_front(self)

    def _refresh(self):
        self.refresh_requested.emit()
        if self.stack.currentWidget() is self.frames[1]:
            self.history.reload()

    def _update_status(self):
        s = self.store
        if s.error and not s.telemetry:
            dot, text = T.DANGER, s.error
        elif s.online:
            dot, text = T.BATTERY, f"Live · {fmt.ago(s.updated)}"
        elif s.telemetry:
            dot, text = T.FAINT, f"Offline · {fmt.ago(s.updated) or ''}"
        else:
            dot, text = T.FAINT, "Connecting…"
        html = f"<span style='color:{dot.name()}'>●</span>&nbsp; {text}"
        for f in self.frames:
            f.status.setText(html)
        self.nav_status.setText(html)

    # -- window behaviour --
    def showEvent(self, e):
        super().showEvent(e)
        if not self._frameless:
            win11.style_window(self)
            return
        if self._glass:
            return
        hwnd = int(self.winId())
        self._glass = win11.glass_frame(hwnd) or win11.acrylic(self, T.GLASS_TINT)
        if self._glass:
            self.setStyleSheet(T.GLASS_STYLESHEET)
        else:  # no backdrop available: back to the normal title bar, solid surfaces
            self._frameless = False
            self.caption_space.hide()
            for f in self.frames:
                f.col.setContentsMargins(32, 24, 32, 32)
            win11.refresh_frame(hwnd)
            win11.style_window(self)

    def nativeEvent(self, event_type, message):
        # See win11.native_msg: use msg.hWnd, never winId() or super().nativeEvent here.
        if not self._frameless or bytes(event_type) != b"windows_generic_MSG":
            return False, 0
        msg = win11.native_msg(message)
        if msg.message == 0x0083 and msg.wParam:  # WM_NCCALCSIZE: client covers the title bar
            return True, win11.calc_client(msg)
        if not self._glass:
            return False, 0
        handled = win11.dwm_hit(msg)  # caption buttons drawn by Windows
        if handled is not None:
            return True, handled
        if msg.message == 0x0084:  # WM_NCHITTEST
            hit = win11.caption_button_hit(msg) or self._hit_test(msg.hWnd, win11.client_point(msg))
            if hit:
                return True, hit
        return False, 0

    def _hit_test(self, hwnd, phys):
        """Top edge resizes, the caption strip drags; everything else is normal client."""
        dpr = max(self.devicePixelRatioF(), 1.0)
        local = QPoint(int(phys[0] / dpr), int(phys[1] / dpr))
        if not win11.is_maximized(hwnd):
            edge = win11.top_resize_border(hwnd) / dpr
            if local.y() < edge:
                if local.x() < edge * 2:
                    return 13  # HTTOPLEFT
                if local.x() > self.width() - edge * 2:
                    return 14  # HTTOPRIGHT
                return 12  # HTTOP
        if local.y() < self.CAPTION_H:
            w = self.childAt(local)
            while w is not None and w is not self:
                if isinstance(w, self._INTERACTIVE):
                    return 0
                w = w.parentWidget()
            return 2  # HTCAPTION: drag, double-click to maximize, snap
        return 0

    def closeEvent(self, e):
        if self.quit_on_close:
            super().closeEvent(e)
            return
        e.ignore()  # keep running in the tray
        self.hide()
