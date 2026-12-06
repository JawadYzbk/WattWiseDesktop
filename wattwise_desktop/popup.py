"""Tray hover popup: acrylic flyout with live values, a 2-hour chart and grid history."""
from datetime import datetime, timedelta

from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPicture, QPixmap
from PyQt6.QtWidgets import QWidget

import grid_buckets
from wattwise_desktop import __version__, theme, win11

# Colours. Surfaces are translucent white so the acrylic blur shows through.
C_TEXT = QColor("#f4f4f5")
C_MUTED = QColor(255, 255, 255, 140)
C_FAINT = QColor(255, 255, 255, 90)
C_CARD = QColor(255, 255, 255, 12)
C_CARD_BORDER = QColor(255, 255, 255, 20)
C_HAIRLINE = QColor(255, 255, 255, 16)
C_OUTLINE = QColor(255, 255, 255, 34)
C_TRACK = QColor(255, 255, 255, 24)
C_SHADE = QColor(12, 12, 16, 84)        # painted over the blur to deepen it
C_SOLID = QColor("#111114")              # background when transparency is off
C_TIP = QColor(24, 24, 28, 245)
C_GREEN = QColor("#34d399")
C_VIOLET = QColor("#a78bfa")
C_AMBER = QColor("#fbbf24")
C_RED = QColor("#f87171")
C_GRID_ON = QColor("#38bdf8")
C_GENERATOR = QColor("#facc15")  # grid-on time the user marked as a genset run
C_GRID_OFF = QColor("#6b2d35")
C_NODATA = QColor(255, 255, 255, 18)

RADIUS = 8  # matches the corner Windows 11 rounds the window to


def _mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return QColor(int(a.red() + (b.red() - a.red()) * t),
                  int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


def _grid_cell_color(bucket):
    frac = grid_buckets.on_fraction(bucket)
    if frac is None:
        return C_NODATA
    # Blend off -> grid as before, then pull towards the generator colour for the share
    # of the hour that was a genset run, so a marked hour never reads as utility power.
    base = _mix(C_GRID_OFF, C_GRID_ON, frac)
    gen = grid_buckets.generator_fraction(bucket) or 0.0
    return base if gen <= 0 else _mix(base, C_GENERATOR, gen)


def _fmt_int(value):
    try:
        return f"{int(round(float(value or 0))):,}"
    except (TypeError, ValueError):
        return "0"


def _fmt_local_time(iso_value):
    dt = grid_buckets.parse_utc(iso_value)
    return dt.astimezone().strftime("%H:%M") if dt else None


def _fmt_hours(hours):
    h = int(hours)
    m = int(round((hours - h) * 60))
    if m == 60:
        h, m = h + 1, 0
    return f"{h}h {m:02d}m"


def _num(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


class StatusPopup(QWidget):
    """Frameless flyout shown while hovering the tray icon."""
    WIDTH = 408
    PAD = 16

    def __init__(self, grid_on_voltage=100.0):
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.grid_on_voltage = grid_on_voltage
        self._acrylic = False
        self._mouse = None  # cursor position inside the popup, for hover values
        self._tip = None    # (anchor, [(text, colour or None), ...]) drawn last
        self.data = None
        self.data_time = None
        self.history = []
        self.grid = None
        self.grid_supported = None  # None = not fetched yet
        self.forecast = None
        self.threshold = 25
        self._logo = QPixmap(theme.asset("wattwise.png"))
        self.setFixedSize(self.WIDTH, self._measure())

    # -- data --
    def set_data(self, data, threshold):
        self.data = data
        self.data_time = datetime.now()
        self.threshold = threshold
        self._relayout()

    def set_extras(self, extras):
        if extras.get("history") is not None:
            self.history = extras["history"]
        if extras.get("grid") is not None:
            self.grid = extras["grid"]
            self.grid_supported = True
        elif extras.get("grid_missing"):
            self.grid = None
            self.grid_supported = False
        # otherwise a temporary failure: keep the last good data
        if extras.get("forecast") is not None:
            self.forecast = extras["forecast"]
        self._relayout()

    def _measure(self):
        """Content height, found by painting once into a throwaway QPicture."""
        pic = QPicture()
        p = QPainter(pic)
        h = self._paint(p, self.WIDTH)
        p.end()
        return int(h)

    def _relayout(self):
        height = self._measure()
        if self.height() != height:
            bottom = self.geometry().bottom()
            self.setFixedSize(self.WIDTH, height)
            if self.isVisible():
                self.move(self.x(), bottom - height + 1)  # stay anchored to the taskbar
        if self.isVisible():
            self.update()

    # -- window --
    def showEvent(self, event):
        super().showEvent(event)
        self._acrylic = win11.acrylic(self)

    def mouseMoveEvent(self, event):
        self._mouse = event.position()
        self.update()

    def leaveEvent(self, event):
        self._mouse = None
        self.update()

    # -- painting helpers --
    @staticmethod
    def _font(size, weight=QFont.Weight.Normal, display=False, spacing=None):
        f = QFont()
        f.setFamilies(["Segoe UI Variable Display" if display else "Segoe UI Variable Text", "Segoe UI"])
        f.setPixelSize(size)
        f.setWeight(weight)
        if spacing:
            f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, spacing)
        return f

    def _text(self, p, x, y, text, size=12, color=C_TEXT, weight=QFont.Weight.Normal,
              align=Qt.AlignmentFlag.AlignLeft, w=0, display=False):
        p.setFont(self._font(size, weight, display))
        p.setPen(color)
        if w:
            p.drawText(QRectF(x, y, w, size + 8), int(align | Qt.AlignmentFlag.AlignVCenter), text)
        else:
            p.drawText(QPointF(x, y + size), text)

    def _label(self, p, x, y, text, color=C_MUTED, align=Qt.AlignmentFlag.AlignLeft, w=0):
        """Small caps section label."""
        p.setFont(self._font(10, QFont.Weight.DemiBold, spacing=108))
        p.setPen(color)
        if w:
            p.drawText(QRectF(x, y, w, 16), int(align | Qt.AlignmentFlag.AlignVCenter), text.upper())
        else:
            p.drawText(QPointF(x, y + 10), text.upper())

    def _width(self, p, text, font):
        p.setFont(font)
        return p.fontMetrics().horizontalAdvance(text)

    def _card(self, p, rect, radius=6):
        p.setPen(QPen(C_CARD_BORDER, 1))
        p.setBrush(C_CARD)
        p.drawRoundedRect(rect, radius, radius)

    def _dot(self, p, center, color, r=3.5):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(center, r, r)

    def _hovering(self, rect):
        return self._mouse is not None and rect.contains(self._mouse)

    def _hover_cell(self, p, rect, lines):
        if self._hovering(rect):
            p.setPen(QPen(C_TEXT, 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), 3, 3)
            self._tip = (QPointF(rect.center().x(), rect.top()), lines)

    def _draw_tip(self, p, anchor, lines):
        p.setFont(self._font(11))
        fm = p.fontMetrics()
        line_h = 18
        text_w = max(fm.horizontalAdvance(t) + (12 if c else 0) for t, c in lines)
        w, h = text_w + 20, len(lines) * line_h + 10
        x = anchor.x() + 12
        if x + w > self.width() - 6:
            x = anchor.x() - 12 - w
        y = min(max(anchor.y() - h / 2, 6), self.height() - h - 6)
        p.setPen(QPen(C_OUTLINE, 1))
        p.setBrush(C_TIP)
        p.drawRoundedRect(QRectF(x, y, w, h), 6, 6)
        for i, (text, color) in enumerate(lines):
            ty = y + 5 + i * line_h
            tx = x + 10
            if color is not None:
                self._dot(p, QPointF(tx + 3, ty + 9), color, 3)
                tx += 12
            self._text(p, tx, ty + 1, text, 11, C_MUTED if (i == 0 and color is None) else C_TEXT)

    def _hour_tip(self, bucket, day_name=None):
        start = bucket["start"]
        end = start + timedelta(hours=1)
        title = f"{day_name + ' ' if day_name else ''}{start:%H:%M}–{end:%H:%M}"
        if grid_buckets.on_fraction(bucket) is None:
            return [(title, None), ("No data", QColor(255, 255, 255, 80))]
        lines = [(title, None),
                 (f"Grid on: {round(grid_buckets.utility_on(bucket) / 60)} min", C_GRID_ON)]
        if bucket.get("generator", 0.0) >= 60:
            lines.append((f"Generator: {round(bucket['generator'] / 60)} min", C_GENERATOR))
        if bucket["off"] >= 60:
            lines.append((f"Grid off: {round(bucket['off'] / 60)} min", C_GRID_OFF.lighter(170)))
        return lines

    def _forecast_line(self):
        """(main text, detail text, colour) for the forecast row, or None to hide it."""
        f = self.forecast
        if not f:
            return None
        if f.get("status") == "learning":
            return (f"Learning the grid schedule… {f.get('coverageHours', 0)}/{f.get('neededHours', 48)} h",
                    "", C_MUTED)
        pr = f.get("prediction")
        if not pr:
            return None
        conf = {"high": "high", "medium": "medium", "low": "low", "early": "early estimate"}.get(
            f.get("confidence"), "")
        going_on = pr.get("state") == "on"
        if pr.get("overdue"):
            main = "Grid overdue: usually back by now" if going_on else "Grid usually off by now"
            return main, conf, C_GRID_ON if going_on else C_RED
        main = f"Grid expected {'back' if going_on else 'off'} {_fmt_local_time(pr.get('at'))}"
        then_on = f.get("thenOn")
        if not going_on and then_on:
            main += f" · back {_fmt_local_time(then_on.get('at'))}"
        detail = f"{_fmt_local_time(pr.get('earliest'))}–{_fmt_local_time(pr.get('latest'))}"
        if conf:
            detail += f" · {conf}"
        return main, detail, C_GRID_ON if going_on else C_RED

    # -- paint --
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        outer = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(C_OUTLINE, 1))
        p.setBrush(C_SHADE if self._acrylic else C_SOLID)
        p.drawRoundedRect(outer, RADIUS, RADIUS)
        self._tip = None
        self._paint(p, self.width())
        if self._tip:
            self._draw_tip(p, *self._tip)
        p.end()

    def _paint(self, p, width):
        """Paint the content; returns the total height used."""
        pad = self.PAD
        inner = width - 2 * pad
        d = self.data or {}
        y = pad

        # Header: logo, name, version · status pill
        if not self._logo.isNull():
            p.drawPixmap(QRectF(pad, y + 1, 22, 22), self._logo, QRectF(self._logo.rect()))
        self._text(p, pad + 30, y + 2, "WattWise", 15, C_TEXT, QFont.Weight.DemiBold, display=True)
        name_w = self._width(p, "WattWise", self._font(15, QFont.Weight.DemiBold, True))
        self._text(p, pad + 30 + name_w + 7, y + 6, f"v{__version__}", 10, C_FAINT)

        online = d.get("status") == "Online"
        updated = self.data_time.strftime("%H:%M") if self.data_time else "--:--"
        pill_txt = f"{'Online' if online else 'Offline'} · {updated}"
        pill_w = self._width(p, pill_txt, self._font(11)) + 28
        pill = QRectF(pad + inner - pill_w, y, pill_w, 24)
        p.setPen(QPen(C_CARD_BORDER, 1))
        p.setBrush(C_CARD)
        p.drawRoundedRect(pill, 12, 12)
        self._dot(p, QPointF(pill.x() + 12, pill.center().y()), C_GREEN if online else C_FAINT, 3.5)
        self._text(p, pill.x() + 20, y + 3, pill_txt, 11, C_MUTED)
        y += 24 + 14

        # Hero: battery ring | grid state, forecast underneath
        battery = int(_num(d.get("batteryCapacity")))
        low = battery < self.threshold
        bat_col = C_RED if low else C_GREEN
        volts = _num(d.get("batteryVoltage"))
        charge = _num(d.get("batteryChargingCurrent"))
        discharge = _num(d.get("batteryDischargingCurrent"))
        if charge > 0:
            bat_state, amps = "Charging", charge
        elif discharge > 0:
            bat_state, amps = "Discharging", discharge
        else:
            bat_state, amps = "Idle", 0
        grid_v = _num(d.get("acInputVoltage"))
        grid_on = grid_v >= self.grid_on_voltage
        grid_col = C_GRID_ON if grid_on else C_RED
        since = _fmt_local_time((self.grid or {}).get("lastChange"))
        forecast = self._forecast_line()

        hero_h = 108 + (40 if forecast else 0)
        hero = QRectF(pad, y, inner, hero_h)
        self._card(p, hero, 8)
        half = inner / 2

        ring = QRectF(pad + 16, y + 16, 76, 76)
        p.setBrush(Qt.BrushStyle.NoBrush)
        track = QPen(C_TRACK, 7)
        track.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(track)
        p.drawEllipse(ring)
        frac = max(0, min(100, battery)) / 100
        if frac > 0:
            arc = QPen(bat_col, 7)
            arc.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(arc)
            p.drawArc(ring, 90 * 16, int(-frac * 360 * 16))
        self._text(p, ring.x(), ring.y() + 22, f"{battery}%", 20, C_TEXT, QFont.Weight.DemiBold,
                   Qt.AlignmentFlag.AlignHCenter, ring.width(), display=True)
        self._text(p, ring.x(), ring.y() + 45, "battery", 9, C_MUTED, align=Qt.AlignmentFlag.AlignHCenter,
                   w=ring.width())
        bx = ring.right() + 14
        self._label(p, bx, y + 22, "Battery")
        self._text(p, bx, y + 40, bat_state, 13, bat_col if low else C_TEXT, QFont.Weight.DemiBold)
        sub = f"{volts:g} V" + (f" · {amps:g} A" if amps else "")
        self._text(p, bx, y + 61, sub, 11, C_MUTED)

        p.setPen(QPen(C_HAIRLINE, 1))
        p.drawLine(QPointF(pad + half + 6, y + 18), QPointF(pad + half + 6, y + 90))
        gx = pad + half + 22
        self._label(p, gx, y + 22, "Grid power")
        self._text(p, gx, y + 36, "On" if grid_on else "Off", 24, grid_col, QFont.Weight.DemiBold, display=True)
        gsub = (f"since {since} · " if since else "") + f"{grid_v:g} V"
        self._text(p, gx, y + 68, gsub, 11, C_MUTED)

        if forecast:
            main, detail, col = forecast
            fy = y + 108
            p.setPen(QPen(C_HAIRLINE, 1))
            p.drawLine(QPointF(pad + 12, fy), QPointF(pad + inner - 12, fy))
            self._dot(p, QPointF(pad + 18, fy + 20), col, 3.5)
            self._text(p, pad + 30, fy + 11, main, 11, C_TEXT, QFont.Weight.DemiBold)
            if detail:
                self._text(p, pad, fy + 11, detail, 10, C_MUTED, align=Qt.AlignmentFlag.AlignRight,
                           w=inner - 14)
        y += hero_h + 10

        # Three stat tiles
        flow_w = volts * amps
        tiles = [
            ("Load", f"{_fmt_int(d.get('loadPower'))} W", f"{_fmt_int(d.get('loadPercent'))}% of inverter",
             C_VIOLET, _num(d.get("loadPercent")) / 100),
            ("Solar", f"{_fmt_int(d.get('pvInputPower'))} W", f"PV {_num(d.get('pvVoltage')):g} V", C_AMBER, None),
            ("Battery", f"{_fmt_int(flow_w)} W",
             {"Charging": "into battery", "Discharging": "from battery"}.get(bat_state, "idle"),
             C_GREEN if bat_state == "Charging" else (C_RED if low else C_TEXT), None),
        ]
        tw = (inner - 16) / 3
        th = 66
        for i, (label, value, sub, col, bar) in enumerate(tiles):
            tx = pad + i * (tw + 8)
            r = QRectF(tx, y, tw, th)
            self._card(p, r)
            self._dot(p, QPointF(tx + 15, y + 17), col, 3)
            self._label(p, tx + 23, y + 9, label)
            self._text(p, tx + 12, y + 25, value, 17, col, QFont.Weight.DemiBold, display=True)
            self._text(p, tx + 12, y + 47, sub, 10, C_MUTED)
            if bar is not None:
                track_r = QRectF(tx + tw - 40, y + 15, 28, 4)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(C_TRACK)
                p.drawRoundedRect(track_r, 2, 2)
                p.setBrush(col)
                p.drawRoundedRect(QRectF(track_r.x(), track_r.y(), track_r.width() * max(0, min(1, bar)), 4), 2, 2)
        y += th + 18

        # Power chart (last 2 hours)
        self._label(p, pad, y, "Last 2 hours")
        lx = pad + inner
        lf = self._font(10)
        for name, col in reversed([("Load", C_VIOLET), ("Solar", C_AMBER), ("Battery %", C_GREEN)]):
            lx -= self._width(p, name, lf)
            self._text(p, lx, y - 1, name, 10, C_MUTED)
            lx -= 10
            self._dot(p, QPointF(lx + 3, y + 7), col, 3)
            lx -= 12
        y += 20
        self._draw_power_chart(p, QRectF(pad, y, inner, 108))
        y += 108 + 18

        # Grid history
        segments = (self.grid or {}).get("segments") or []
        if not self.grid_supported:
            msg = ("Loading grid history…" if self.grid_supported is None
                   else "Grid history needs the latest backend on the server.")
            self._card(p, QRectF(pad, y, inner, 56))
            self._label(p, pad + 12, y + 10, "Grid power history")
            self._text(p, pad + 12, y + 28, msg, 11, C_TEXT)
            return y + 56 + pad

        day = grid_buckets.last_24_hours(segments)
        gen_hours = grid_buckets.total_generator_hours(day)
        # Utility hours only: a generator run is not the grid being on.
        on_text = _fmt_hours(grid_buckets.total_on_hours(day) - gen_hours) + " on"
        if gen_hours * 3600 >= 60:
            on_text += f" · {_fmt_hours(gen_hours)} gen"
        self._label(p, pad, y, "Grid · last 24 hours")
        self._text(p, pad, y - 2, on_text, 11, C_TEXT,
                   QFont.Weight.DemiBold, Qt.AlignmentFlag.AlignRight, inner)
        y += 20
        cw = inner / 24
        for i, b in enumerate(day):
            cell = QRectF(pad + i * cw + 1, y, cw - 2, 22)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_grid_cell_color(b))
            p.drawRoundedRect(cell, 3, 3)
            self._hover_cell(p, cell, self._hour_tip(b))
        y += 26
        for i, b in enumerate(day):
            if i % 6 == 0:
                self._text(p, pad + i * cw, y, b["start"].strftime("%H:00"), 9, C_FAINT)
        self._text(p, pad, y, "now", 9, C_FAINT, align=Qt.AlignmentFlag.AlignRight, w=inner)
        y += 24

        week = grid_buckets.last_7_days(segments)
        days_with_data = [r for r in week if any(grid_buckets.on_fraction(b) is not None for b in r)]
        avg = (sum(grid_buckets.total_on_hours(r) for r in days_with_data) / len(days_with_data)
               if days_with_data else 0)
        self._label(p, pad, y, "Grid · last 7 days")
        self._text(p, pad, y - 2, f"avg {_fmt_hours(avg)} / day", 11, C_TEXT, QFont.Weight.DemiBold,
                   Qt.AlignmentFlag.AlignRight, inner)
        y += 20
        label_w = 38
        cw = (inner - label_w) / 24
        ch = 11
        now = datetime.now().astimezone()
        for r, row in enumerate(week):
            ry = y + r * (ch + 3)
            name = "Today" if r == 6 else row[0]["start"].strftime("%a")
            self._text(p, pad, ry - 2, name, 9, C_MUTED)
            for i, b in enumerate(row):
                if b["start"] > now:
                    continue  # future hour today
                cell = QRectF(pad + label_w + i * cw + 1, ry, cw - 2, ch)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_grid_cell_color(b))
                p.drawRoundedRect(cell, 2, 2)
                self._hover_cell(p, cell, self._hour_tip(b, name))
        y += 7 * (ch + 3) + 2
        for h in (0, 6, 12, 18):
            self._text(p, pad + label_w + h * cw, y, f"{h:02d}", 9, C_FAINT)
        y += 22

        # Legend
        lx = pad
        for name, col in (("Grid on", C_GRID_ON), ("Generator", C_GENERATOR),
                          ("Grid off", C_GRID_OFF), ("No data", C_NODATA)):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(lx, y + 3, 10, 10), 2, 2)
            self._text(p, lx + 15, y, name, 10, C_MUTED)
            lx += 15 + self._width(p, name, self._font(10)) + 18
        return y + 16 + pad

    def _draw_power_chart(self, p, rect):
        self._card(p, rect)
        cutoff = datetime.now().astimezone() - timedelta(hours=2)
        pts = []
        for row in self.history:
            ts = grid_buckets.parse_utc(row.get("timestamp"))
            if ts and ts >= cutoff:
                pts.append((ts, _num(row.get("loadPower")), _num(row.get("pvInputPower")),
                            _num(row.get("batteryCapacity"))))
        pts.sort(key=lambda r: r[0])
        if len(pts) < 2:
            self._text(p, rect.x(), rect.y() + rect.height() / 2 - 8, "Waiting for data…", 11, C_MUTED,
                       align=Qt.AlignmentFlag.AlignHCenter, w=rect.width())
            return
        area = rect.adjusted(10, 16, -10, -18)
        t0, t1 = pts[0][0], pts[-1][0]
        span = max((t1 - t0).total_seconds(), 1)
        peak = max(max(r[1] for r in pts), max(r[2] for r in pts), 100)
        top = peak * 1.15

        def xy(ts, val, scale):
            return QPointF(area.x() + (ts - t0).total_seconds() / span * area.width(),
                           area.bottom() - val / scale * area.height())

        mid = QPen(C_HAIRLINE, 1)
        mid.setStyle(Qt.PenStyle.DashLine)
        p.setPen(mid)
        gy = area.bottom() - 0.5 * area.height()
        p.drawLine(QPointF(area.x(), gy), QPointF(area.right(), gy))
        p.setPen(QPen(C_HAIRLINE, 1))
        p.drawLine(QPointF(area.x(), area.bottom()), QPointF(area.right(), area.bottom()))

        for idx, col in ((2, C_AMBER), (1, C_VIOLET)):
            path = QPainterPath()
            fill = QPainterPath()
            fill.moveTo(QPointF(area.x(), area.bottom()))
            for j, r in enumerate(pts):
                pt = xy(r[0], r[idx], top)
                if j == 0:
                    path.moveTo(pt)
                else:
                    path.lineTo(pt)
                fill.lineTo(pt)
            fill.lineTo(QPointF(area.right(), area.bottom()))
            fill.closeSubpath()
            fc = QColor(col)
            fc.setAlpha(46)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fc)
            p.drawPath(fill)
            p.setPen(QPen(col, 1.8))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)

        bat = QPainterPath()
        for j, r in enumerate(pts):
            pt = xy(r[0], r[3], 100)
            if j == 0:
                bat.moveTo(pt)
            else:
                bat.lineTo(pt)
        pen = QPen(C_GREEN, 1.3)
        pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.drawPath(bat)

        if self._hovering(rect):
            mx = min(max(self._mouse.x(), area.x()), area.right())
            r = min(pts, key=lambda q: abs(xy(q[0], 0, top).x() - mx))
            gx = xy(r[0], 0, top).x()
            guide = QPen(C_MUTED, 1)
            guide.setStyle(Qt.PenStyle.DotLine)
            p.setPen(guide)
            p.drawLine(QPointF(gx, area.top()), QPointF(gx, area.bottom()))
            for val, scale, col in ((r[1], top, C_VIOLET), (r[2], top, C_AMBER), (r[3], 100, C_GREEN)):
                p.setPen(QPen(QColor(20, 20, 24), 1.5))
                p.setBrush(col)
                p.drawEllipse(xy(r[0], val, scale), 3.5, 3.5)
            self._tip = (QPointF(gx, area.center().y()), [
                (r[0].astimezone().strftime("%H:%M"), None),
                (f"Load  {_fmt_int(r[1])} W", C_VIOLET),
                (f"Solar  {_fmt_int(r[2])} W", C_AMBER),
                (f"Battery  {int(r[3])}%", C_GREEN),
            ])

        self._text(p, area.x(), rect.y() + 3, f"peak {_fmt_int(peak)} W", 9, C_FAINT)
        self._text(p, area.x(), rect.bottom() - 15, t0.astimezone().strftime("%H:%M"), 9, C_FAINT)
        self._text(p, area.x(), rect.bottom() - 15, t1.astimezone().strftime("%H:%M"), 9, C_FAINT,
                   align=Qt.AlignmentFlag.AlignRight, w=area.width())
