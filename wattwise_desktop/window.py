"""The WattWise main window: navigation pane + Overview / History / Settings."""
from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QIcon, QPixmap
from PyQt6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton,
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

    PAGES = (("home", "Overview"), ("history", "History"), ("settings", "Settings"))

    def __init__(self, store, cfg, backend, quit_on_close=False):
        super().__init__()
        self.store, self.cfg, self.backend = store, cfg, backend
        self.quit_on_close = quit_on_close
        self.setWindowTitle(T.APP_NAME)
        self.setWindowIcon(QIcon(T.asset("wattwise.ico")))
        self.resize(1180, 860)
        self._glass = False
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(250)
        self._settle.timeout.connect(self._settled)
        if win11.transparency_enabled():
            # Must be set before the native window exists; surfaces stay solid
            # (Root/Page backgrounds) until the acrylic is confirmed in showEvent.
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumSize(QSize(860, 600))

        root = QWidget()
        root.setObjectName("Root")
        row = QHBoxLayout(root)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._nav())
        self.stack = QStackedWidget()
        row.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        from .history import HistoryPage
        from .settings import SettingsPage
        self.overview = OverviewPage(store)
        self.history = HistoryPage(store, cfg, backend)
        self.settings = SettingsPage(store, cfg, backend)
        self.settings.changed.connect(self.settings_changed)
        self.settings.update_check.connect(self.update_check_requested)
        self.frames = []
        for (key, title), page in zip(self.PAGES, (self.overview, self.history, self.settings)):
            frame = _PageFrame(title, page, self._refresh)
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
        win11.style_window(self)
        if self.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) and not self._glass:
            self._glass = win11.acrylic(self, T.GLASS_TINT)
            if self._glass:
                self.setStyleSheet(T.GLASS_STYLESHEET)

    # Accent acrylic lags while a window is dragged or resized: use a plain blur
    # while it moves and restore the acrylic shortly after it stops.
    def _moving(self):
        if not self._glass:
            return
        if not self._settle.isActive():
            win11.acrylic(self, T.GLASS_TINT, moving=True)
        self._settle.start()

    def _settled(self):
        if self._glass:
            win11.acrylic(self, T.GLASS_TINT)

    def moveEvent(self, e):
        super().moveEvent(e)
        self._moving()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._moving()

    def closeEvent(self, e):
        if self.quit_on_close:
            super().closeEvent(e)
            return
        e.ignore()  # keep running in the tray
        self.hide()
