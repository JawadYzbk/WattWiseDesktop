"""Building blocks: cards, stat tiles, facts, segmented buttons, a Windows 11 toggle."""
from PyQt6.QtCore import QPropertyAnimation, QRectF, Qt, pyqtProperty, pyqtSignal, QEasingCurve
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QGridLayout, QHBoxLayout,
                             QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from . import theme as T


def label(text="", role=None, px=None, weight=None, color=None, wrap=False):
    lab = QLabel(text)
    if role:
        lab.setProperty("role", role)
    if px or weight:
        lab.setFont(T.font(px or 13, weight or QFont.Weight.Normal))
    if color is not None:
        lab.setStyleSheet(f"color: {color.name()};")
    lab.setWordWrap(wrap)
    return lab


class Panel(QFrame):
    """Rounded card with an optional title row (title left, action right)."""

    def __init__(self, title=None, action=None, parent=None):
        super().__init__(parent)
        self.setObjectName("Panel")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 16, 18, 18)
        self.body.setSpacing(14)
        if title or action:
            row = QHBoxLayout()
            if title:
                row.addWidget(label(title, px=14, weight=QFont.Weight.DemiBold))
            row.addStretch(1)
            if action:
                row.addWidget(action)
            self.body.addLayout(row)

    def add(self, w, stretch=0):
        if isinstance(w, QWidget):
            self.body.addWidget(w, stretch)
        else:
            self.body.addLayout(w, stretch)
        return w


class StatTile(QFrame):
    """Icon + label, big coloured value with unit, detail line, optional extra widget."""

    def __init__(self, glyph, title, parent=None):
        super().__init__(parent)
        self.setObjectName("Panel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        self.icon = QLabel(glyph)
        self.icon.setFont(icon_font(15))
        head.addWidget(self.icon)
        head.addWidget(label(title, role="muted", px=13))
        head.addStretch(1)
        lay.addLayout(head)
        val = QHBoxLayout()
        val.setSpacing(4)
        self.value = QLabel("—")
        self.value.setFont(T.display_font(30))
        self.unit = label("", role="faint", px=13)
        val.addWidget(self.value, 0, Qt.AlignmentFlag.AlignBaseline)
        val.addWidget(self.unit, 0, Qt.AlignmentFlag.AlignBaseline)
        val.addStretch(1)
        lay.addLayout(val)
        self.bar = LevelBar()
        self.bar.hide()
        lay.addWidget(self.bar)
        self.detail = label("", role="muted", px=12, wrap=True)
        lay.addWidget(self.detail)
        lay.addStretch(1)

    def set(self, value, unit, detail, color, level=None):
        self.value.setText(value)
        self.value.setStyleSheet(f"color: {color.name()};")
        self.icon.setStyleSheet(f"color: {color.name()};")
        self.unit.setText(unit or "")
        self.detail.setText(detail)
        if level is None:
            self.bar.hide()
        else:
            self.bar.show()
            self.bar.set(level, color)


class LevelBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(6)
        self._v, self._c = 0.0, T.BATTERY

    def set(self, fraction, color):
        self._v, self._c = max(0.0, min(1.0, fraction)), color
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        r = QRectF(self.rect())
        p.setBrush(T.BORDER)
        p.drawRoundedRect(r, 3, 3)
        if self._v > 0:
            p.setBrush(self._c)
            p.drawRoundedRect(QRectF(r.x(), r.y(), max(r.height(), r.width() * self._v), r.height()), 3, 3)


class Fact(QFrame):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setObjectName("Inset")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(3)
        lay.addWidget(label(title, role="muted", px=12))
        self.value = QLabel("—")
        self.value.setFont(T.display_font(18))
        lay.addWidget(self.value)
        self.hint = label("", role="faint", px=11, wrap=True)
        self.hint.hide()
        lay.addWidget(self.hint)
        lay.addStretch(1)  # keep values top-aligned whether or not there's a hint

    def set(self, value, hint=None, hint_color=None):
        self.value.setText(value)
        if hint:
            self.hint.setText(hint)
            self.hint.setStyleSheet(f"color: {(hint_color or T.FAINT).name()};")
            self.hint.show()
        else:
            self.hint.hide()


class ResponsiveGrid(QWidget):
    """Equal-width columns: `wide` columns when there's room, `narrow` otherwise."""

    def __init__(self, widgets, wide=4, narrow=2, min_cell=200, spacing=12, parent=None):
        super().__init__(parent)
        self.widgets, self.wide, self.narrow, self.min_cell = widgets, wide, narrow, min_cell
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(spacing)
        self.cols = 0
        self._layout(wide)

    def _layout(self, cols):
        if cols == self.cols:
            return
        self.cols = cols
        for w in self.widgets:
            self.grid.removeWidget(w)
        for c in range(max(self.wide, self.narrow)):
            self.grid.setColumnStretch(c, 1 if c < cols else 0)
        for i, w in enumerate(self.widgets):
            self.grid.addWidget(w, i // cols, i % cols)

    def resizeEvent(self, e):
        fits = e.size().width() >= self.wide * self.min_cell
        self._layout(self.wide if fits else self.narrow)
        super().resizeEvent(e)


def grid_of(widgets, columns, spacing=12):
    return ResponsiveGrid(widgets, wide=columns, narrow=min(2, columns), spacing=spacing)


class FlowRow(QWidget):
    """Lays children left to right and wraps onto new lines (for chips)."""

    def __init__(self, spacing=8, parent=None):
        super().__init__(parent)
        self.items, self.spacing = [], spacing
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

    def add(self, w):
        w.setParent(self)
        self.items.append(w)
        self.updateGeometry()

    def _place(self, width, apply):
        x = y = line_h = 0
        for w in self.items:
            if w.isHidden():
                continue
            hint = w.sizeHint()
            if x and x + hint.width() > width:
                x, y = 0, y + line_h + self.spacing
                line_h = 0
            if apply:
                w.setGeometry(x, y, min(hint.width(), width), hint.height())
            x += hint.width() + self.spacing
            line_h = max(line_h, hint.height())
        return y + line_h

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._place(width, False)

    def sizeHint(self):
        from PyQt6.QtCore import QSize
        return QSize(400, self._place(400, False))

    def minimumSizeHint(self):
        from PyQt6.QtCore import QSize
        return QSize(120, self._place(max(120, self.width()), False))

    def resizeEvent(self, e):
        self._place(e.size().width(), True)
        self.setMinimumHeight(self._place(e.size().width(), False))
        super().resizeEvent(e)


class Segmented(QWidget):
    """Small pill group of exclusive buttons (like the phone app's 1 h / 2 h / 4 h)."""
    changed = pyqtSignal(str)

    def __init__(self, options, current, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.setStyleSheet(f"""
            Segmented {{ background: rgba(0, 0, 0, 0.28); border: 1px solid rgba(255, 255, 255, 0.10); border-radius: 9px; }}
            QPushButton {{ border: none; border-radius: 6px; padding: 4px 12px; color: {T.MUTED.name()};
                           background: transparent; font-size: 12px; }}
            QPushButton:checked {{ background: {T.BORDER.name()}; color: {T.TEXT.name()}; }}
            QPushButton:hover:!checked {{ color: {T.TEXT.name()}; }}
        """)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.group = QButtonGroup(self)
        for key in options:
            b = QPushButton(key)
            b.setCheckable(True)
            b.setChecked(key == current)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.group.addButton(b)
            lay.addWidget(b)
        self.group.buttonClicked.connect(lambda b: self.changed.emit(b.text()))


class Toggle(QAbstractButton):
    """Windows 11 style on/off switch."""

    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(42, 22)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _animate(self, on):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def get_knob(self):
        return self._pos

    def set_knob(self, v):
        self._pos = v
        self.update()

    knob = pyqtProperty(float, get_knob, set_knob)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        on = self.isChecked()
        if on:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(T.BATTERY if self.isEnabled() else T.FAINT)
        else:
            p.setPen(QPen(T.MUTED, 1))
            p.setBrush(QColor(0, 0, 0, 0))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = 12 if not self.underMouse() else 14
        x = 5 + self._pos * (self.width() - 22) - (d - 12) / 2  # 12 px knob, grows on hover
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(T.BG if on else T.MUTED)
        p.drawEllipse(QRectF(x, (self.height() - d) / 2, d, d))

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

    def sizeHint(self):
        return self.size()


def setting_row(title, subtitle, control):
    """Title + grey description on the left, control on the right (Windows 11 settings row)."""
    w = QFrame()
    w.setObjectName("Inset")
    lay = QHBoxLayout(w)
    lay.setContentsMargins(16, 12, 16, 12)
    text = QVBoxLayout()
    text.setSpacing(2)
    text.addWidget(label(title, px=14))
    if subtitle:
        text.addWidget(label(subtitle, role="faint", px=12, wrap=True))
    lay.addLayout(text, 1)
    lay.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
    return w


# Segoe Fluent Icons (Windows 11) with Segoe MDL2 Assets as fallback.
GLYPH = {
    "home": "", "history": "", "settings": "", "refresh": "",
    "battery": "", "charging": "", "plug": "", "sun": "",
    "gauge": "", "warning": "", "close": "", "filter": "",
    "up": "", "down": "", "left": "", "right": "", "power": "",
}


def icon_font(px):
    f = QFont("Segoe Fluent Icons")
    if not f.exactMatch():
        f = QFont("Segoe MDL2 Assets")
    f.setPixelSize(px)
    return f


def icon_button(glyph, tooltip, px=15):
    b = QPushButton(GLYPH.get(glyph, glyph))
    b.setFont(icon_font(px))
    b.setToolTip(tooltip)
    b.setFixedSize(34, 34)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setStyleSheet(f"""
        QPushButton {{ border: none; border-radius: 8px; color: {T.MUTED.name()}; background: transparent; }}
        QPushButton:hover {{ background: rgba(255,255,255,0.06); color: {T.TEXT.name()}; }}
        QPushButton:disabled {{ color: {T.FAINT.name()}; }}
    """)
    b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    return b
