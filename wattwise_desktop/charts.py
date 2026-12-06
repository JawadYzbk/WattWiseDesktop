"""Charts drawn with QPainter, matching the phone app's charts (with hover details)."""
from datetime import timedelta

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

import grid_buckets

from . import fmt
from . import theme as T


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


def cell_color(bucket):
    f = grid_buckets.on_fraction(bucket)
    if f is None:
        return T.NO_DATA
    # Pull the cell toward the generator colour by however much of the hour was a
    # genset run, so marked time never reads as utility ("gov") power.
    base = mix(T.GRID_OFF, T.GRID_ON, f)
    gen = grid_buckets.generator_fraction(bucket) or 0.0
    return base if gen <= 0 else mix(base, T.GENERATOR, gen)


class _Chart(QWidget):
    """Base: mouse tracking, a tooltip box drawn last, small text helper."""

    def __init__(self, height, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(height)
        self._mouse = None
        self._tip = None

    def mouseMoveEvent(self, e):
        self._mouse = e.position()
        self.update()

    def leaveEvent(self, e):
        self._mouse = None
        self.update()

    def text(self, p, rect, s, px=11, color=T.FAINT, align=Qt.AlignmentFlag.AlignLeft):
        p.setFont(T.font(px))
        p.setPen(color)
        p.drawText(rect, int(align | Qt.AlignmentFlag.AlignVCenter), s)

    def tip(self, anchor, lines):
        self._tip = (anchor, lines)

    def draw_tip(self, p):
        if not self._tip:
            return
        anchor, lines = self._tip
        p.setFont(T.font(12))
        fm = p.fontMetrics()
        lh = 18
        w = max(fm.horizontalAdvance(t) + (14 if c else 0) for t, c in lines) + 22
        h = len(lines) * lh + 12
        x = anchor.x() + 12
        if x + w > self.width() - 4:
            x = anchor.x() - 12 - w
        y = min(max(anchor.y() - h / 2, 2), self.height() - h - 2)
        p.setPen(QPen(T.BORDER, 1))
        p.setBrush(QColor(9, 9, 11, 245))
        p.drawRoundedRect(QRectF(x, y, w, h), 8, 8)
        for i, (t, c) in enumerate(lines):
            ty = y + 6 + i * lh
            tx = x + 11
            if c is not None:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c)
                p.drawEllipse(QPointF(tx + 4, ty + lh / 2), 3.5, 3.5)
                tx += 14
            self.text(p, QRectF(tx, ty, w, lh), t, 12, T.MUTED if (i == 0 and c is None) else T.TEXT)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._tip = None
        self.draw(p)
        self.draw_tip(p)
        p.end()


class PowerChart(_Chart):
    """Load + solar (W, filled) and battery % (dashed, right axis) over the last N hours."""
    SERIES = (("Solar", T.SOLAR), ("Load", T.LOAD), ("Battery", T.BATTERY))

    def __init__(self, parent=None):
        super().__init__(240, parent)
        self.rows = []
        self.hours = 2

    def set_rows(self, rows, hours=None):
        pts = []
        for r in rows or []:
            ts = fmt.parse(r.get("timestamp"))
            if ts:
                pts.append((ts, float(r.get("pvInputPower") or 0), float(r.get("loadPower") or 0),
                            float(r.get("batteryCapacity") or 0)))
        pts.sort(key=lambda q: q[0])
        self.rows = pts
        if hours:
            self.hours = hours
        self.update()

    def draw(self, p):
        if self.rows:
            latest = self.rows[-1][0]
            pts = [r for r in self.rows if latest - r[0] <= timedelta(hours=self.hours)]
        else:
            pts = []
        if len(pts) < 2:
            self.text(p, QRectF(self.rect()), "Waiting for data…", 13, T.FAINT, Qt.AlignmentFlag.AlignCenter)
            return
        area = QRectF(46, 8, self.width() - 46 - 40, self.height() - 8 - 26)
        t0, t1 = pts[0][0], pts[-1][0]
        span = max((t1 - t0).total_seconds(), 60)
        peak = max(max(r[1] for r in pts), max(r[2] for r in pts), 100)
        top = nice_ceil(peak * 1.1)

        def x(ts):
            return area.left() + (ts - t0).total_seconds() / span * area.width()

        def y(v, scale):
            return area.bottom() - max(0.0, min(v, scale)) / scale * area.height()

        # grid lines + axes labels
        dash = QPen(T.BORDER, 1)
        dash.setStyle(Qt.PenStyle.DashLine)
        for i in range(5):
            gy = area.bottom() - area.height() * i / 4
            p.setPen(dash)
            p.drawLine(QPointF(area.left(), gy), QPointF(area.right(), gy))
            v = top * i / 4
            self.text(p, QRectF(0, gy - 8, 40, 16), f"{v / 1000:g}k" if v >= 1000 else f"{v:.0f}", 11,
                      T.FAINT, Qt.AlignmentFlag.AlignRight)
            if i % 2 == 0:
                self.text(p, QRectF(area.right() + 6, gy - 8, 34, 16), f"{25 * i}%", 11, T.FAINT)
        for i in range(4):
            ts = t0 + timedelta(seconds=span * i / 3)
            al = Qt.AlignmentFlag.AlignLeft if i == 0 else (Qt.AlignmentFlag.AlignRight if i == 3 else Qt.AlignmentFlag.AlignHCenter)
            cx = x(ts)
            rect = QRectF(cx - (0 if i == 0 else (60 if i == 3 else 30)), area.bottom() + 6, 60, 16)
            self.text(p, rect, fmt.clock(ts), 11, T.FAINT, al)

        for idx, color in ((1, T.SOLAR), (2, T.LOAD)):
            path = QPainterPath()
            for j, r in enumerate(pts):
                pt = QPointF(x(r[0]), y(r[idx], top))
                path.moveTo(pt) if j == 0 else path.lineTo(pt)
            fill = QPainterPath(path)
            fill.lineTo(QPointF(area.right(), area.bottom()))
            fill.lineTo(QPointF(area.left(), area.bottom()))
            fill.closeSubpath()
            grad = QLinearGradient(0, area.top(), 0, area.bottom())
            c1 = QColor(color)
            c1.setAlpha(70)
            c2 = QColor(color)
            c2.setAlpha(0)
            grad.setColorAt(0, c1)
            grad.setColorAt(1, c2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(grad)
            p.drawPath(fill)
            p.setPen(QPen(color, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)

        bat = QPainterPath()
        for j, r in enumerate(pts):
            pt = QPointF(x(r[0]), y(r[3], 100))
            bat.moveTo(pt) if j == 0 else bat.lineTo(pt)
        pen = QPen(T.BATTERY, 1.6)
        pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.drawPath(bat)

        if self._mouse is not None and area.adjusted(-4, -4, 4, 4).contains(self._mouse):
            r = min(pts, key=lambda q: abs(x(q[0]) - self._mouse.x()))
            gx = x(r[0])
            guide = QPen(T.MUTED, 1)
            guide.setStyle(Qt.PenStyle.DotLine)
            p.setPen(guide)
            p.drawLine(QPointF(gx, area.top()), QPointF(gx, area.bottom()))
            for v, scale, c in ((r[1], top, T.SOLAR), (r[2], top, T.LOAD), (r[3], 100, T.BATTERY)):
                p.setPen(QPen(T.PANEL, 2))
                p.setBrush(c)
                p.drawEllipse(QPointF(gx, y(v, scale)), 4, 4)
            self.tip(QPointF(gx, area.center().y()), [
                (fmt.clock(r[0]), None),
                (f"Solar  {fmt.watts(r[1])} W", T.SOLAR),
                (f"Load  {fmt.watts(r[2])} W", T.LOAD),
                (f"Battery  {r[3]:.0f}%", T.BATTERY),
            ])


def nice_ceil(v):
    import math
    mag = 10 ** math.floor(math.log10(max(v, 1)))
    for step in (1, 2, 2.5, 5, 10):
        if step * mag >= v:
            return step * mag
    return 10 * mag


class GridDayChart(_Chart):
    """Last 24 hours: stacked minutes per hour (on / off / no data)."""

    def __init__(self, parent=None):
        super().__init__(180, parent)
        self.buckets = []

    def set_buckets(self, buckets):
        self.buckets = buckets
        self.update()

    def draw(self, p):
        if not self.buckets:
            return
        area = QRectF(34, 6, self.width() - 34, self.height() - 6 - 22)
        n = len(self.buckets)
        bw = area.width() / n
        now = fmt.now()
        for m in (0, 30, 60):
            gy = area.bottom() - area.height() * m / 60
            self.text(p, QRectF(0, gy - 8, 28, 16), f"{m}m", 11, T.FAINT, Qt.AlignmentFlag.AlignRight)
        for i, b in enumerate(self.buckets):
            on, off = b["on"] / 60, b["off"] / 60
            gen = b.get("generator", 0.0) / 60
            elapsed = 60 if i < n - 1 else max(0, min(60, (now - b["start"]).total_seconds() / 60))
            none = max(0.0, elapsed - on - off)
            bx = area.left() + i * bw + 1.5
            w = bw - 3
            yb = area.bottom()
            for minutes, color in ((max(0.0, on - gen), T.GRID_ON), (gen, T.GENERATOR),
                                   (off, T.GRID_OFF), (none, T.NO_DATA)):
                if minutes <= 0:
                    continue
                h = area.height() * minutes / 60
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(color)
                p.drawRoundedRect(QRectF(bx, yb - h, w, h), 2, 2)
                yb -= h
            col = QRectF(area.left() + i * bw, area.top(), bw, area.height())
            if self._mouse is not None and col.contains(self._mouse):
                p.setPen(QPen(QColor(255, 255, 255, 40), 1))
                p.setBrush(QColor(255, 255, 255, 12))
                p.drawRoundedRect(col.adjusted(0.5, 0, -0.5, 0), 3, 3)
                self.tip(QPointF(col.center().x(), area.center().y()), [(fmt.describe_hour(b), None)])
            if i % 3 == 0:
                self.text(p, QRectF(area.left() + i * bw - 4, area.bottom() + 4, 50, 16),
                          b["start"].strftime("%H:%M"), 11, T.FAINT)


class WeekHeatmap(_Chart):
    """Last 7 days x 24 hours; colour = share of the hour with grid power."""
    LABEL_W, TOTAL_W, ROW_H, GAP = 52, 70, 20, 4

    def __init__(self, parent=None):
        super().__init__(7 * 24 + 26, parent)
        self.days = []

    def set_days(self, days):
        self.days = days
        self.update()

    def draw(self, p):
        if not self.days:
            return
        grid_w = self.width() - self.LABEL_W - self.TOTAL_W
        cw = grid_w / 24
        now = fmt.now()
        for r, row in enumerate(self.days):
            ry = r * (self.ROW_H + self.GAP)
            today = r == len(self.days) - 1
            name = "Today" if today else row[0]["start"].strftime("%a")
            self.text(p, QRectF(0, ry, self.LABEL_W, self.ROW_H), name, 12, T.TEXT if today else T.MUTED)
            for i, b in enumerate(row):
                cell = QRectF(self.LABEL_W + i * cw + 1.5, ry, cw - 3, self.ROW_H)
                if b["start"] > now:
                    p.setPen(QPen(T.BORDER, 1, Qt.PenStyle.DashLine))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(cell.adjusted(0.5, 0.5, -0.5, -0.5), 3, 3)
                    continue
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(cell_color(b))
                p.drawRoundedRect(cell, 3, 3)
                if self._mouse is not None and cell.contains(self._mouse):
                    p.setPen(QPen(T.TEXT, 1.5))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(cell.adjusted(-1, -1, 1, 1), 4, 4)
                    self.tip(QPointF(cell.center().x(), cell.center().y()),
                             [(f"{b['start']:%a} {fmt.describe_hour(b)}", None)])
            has = any(grid_buckets.on_fraction(b) is not None for b in row)
            self.text(p, QRectF(self.width() - self.TOTAL_W, ry, self.TOTAL_W, self.ROW_H),
                      fmt.hours(grid_buckets.total_on_hours(row)) if has else "—", 12, T.TEXT,
                      Qt.AlignmentFlag.AlignRight)
        ly = 7 * (self.ROW_H + self.GAP) + 4
        for h in range(0, 24, 3):
            self.text(p, QRectF(self.LABEL_W + h * cw, ly, 40, 16), f"{h:02d}", 11, T.FAINT)
        self.text(p, QRectF(self.width() - self.TOTAL_W, ly, self.TOTAL_W, 16), "on / day", 11, T.FAINT,
                  Qt.AlignmentFlag.AlignRight)


class ForecastStrip(_Chart):
    """Expected next 24 hours as one strip of on / off / unknown blocks."""

    def __init__(self, parent=None):
        super().__init__(52, parent)
        self.blocks = []

    def set_blocks(self, upcoming):
        self.blocks = []
        for b in upcoming or []:
            s, e = fmt.parse(b.get("start")), fmt.parse(b.get("end"))
            if s and e and e > s:
                self.blocks.append((b.get("state"), s, e))
        self.update()

    def draw(self, p):
        if not self.blocks:
            return
        t0, t1 = self.blocks[0][1], self.blocks[-1][2]
        span = (t1 - t0).total_seconds()
        bar = QRectF(0, 0, self.width(), 28)
        clip = QPainterPath()
        clip.addRoundedRect(bar, 7, 7)
        p.save()
        p.setClipPath(clip)
        for state, s, e in self.blocks:
            x0 = bar.left() + (s - t0).total_seconds() / span * bar.width()
            x1 = bar.left() + (e - t0).total_seconds() / span * bar.width()
            color = {"on": T.GRID_ON, "off": T.GRID_OFF}.get(state, T.NO_DATA)
            r = QRectF(x0, bar.top(), x1 - x0 + 0.5, bar.height())
            p.fillRect(r, color)
            if self._mouse is not None and r.contains(self._mouse):
                self.tip(QPointF(self._mouse.x(), bar.center().y()),
                         [(f"{fmt.clock(s)}–{fmt.clock(e)} · " + ("no data" if state not in ("on", "off") else f"grid {state}"), None)])
        p.restore()
        for i in range(5):
            ts = t0 + timedelta(seconds=span * i / 4)
            al = Qt.AlignmentFlag.AlignLeft if i == 0 else (Qt.AlignmentFlag.AlignRight if i == 4 else Qt.AlignmentFlag.AlignHCenter)
            cx = bar.width() * i / 4
            rect = QRectF(cx - (0 if i == 0 else (60 if i == 4 else 30)), 32, 60, 16)
            self.text(p, rect, "now" if i == 0 else fmt.clock(ts), 11, T.FAINT, al)

    def draw_tip(self, p):
        # The strip is short: draw the tip inside the bar row only.
        super().draw_tip(p)


class ScheduleChart(_Chart):
    """Chance of grid power for each hour of the day (learned profile)."""

    def __init__(self, parent=None):
        super().__init__(150, parent)
        self.profile = []

    def set_profile(self, profile):
        self.profile = list(profile or [])
        self.update()

    def draw(self, p):
        area = QRectF(38, 6, self.width() - 38, self.height() - 6 - 22)
        bw = area.width() / 24
        now_h = fmt.now().hour
        for v in (0, 50, 100):
            gy = area.bottom() - area.height() * v / 100
            self.text(p, QRectF(0, gy - 8, 32, 16), f"{v}%", 11, T.FAINT, Qt.AlignmentFlag.AlignRight)
        for h in range(24):
            v = self.profile[h] if h < len(self.profile) else None
            bx = area.left() + h * bw + 1.5
            w = bw - 3
            if v is None:
                rect = QRectF(bx, area.bottom() - 3, w, 3)
                color = T.NO_DATA
            else:
                hgt = max(2.0, area.height() * v)
                rect = QRectF(bx, area.bottom() - hgt, w, hgt)
                color = QColor(T.GRID_ON)
                color.setAlphaF(0.35 + 0.65 * v)
            p.setPen(QPen(T.TEXT, 1.5) if h == now_h else Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(rect, 3, 3)
            col = QRectF(area.left() + h * bw, area.top(), bw, area.height())
            if self._mouse is not None and col.contains(self._mouse):
                rng = f"{h:02d}:00–{(h + 1) % 24:02d}:00"
                self.tip(QPointF(col.center().x(), area.center().y()),
                         [(f"{rng} · " + ("no data yet" if v is None else f"grid on {round(v * 100)}% of the time"), None)])
            if h % 3 == 0:
                self.text(p, QRectF(area.left() + h * bw, area.bottom() + 4, 30, 16), f"{h:02d}", 11, T.FAINT)
