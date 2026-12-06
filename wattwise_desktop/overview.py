"""Overview screen: same content and order as the phone app's Overview."""
from datetime import timedelta

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QStackedWidget,
                             QVBoxLayout, QWidget)

import grid_buckets

from . import charts, fmt
from . import theme as T
from .widgets import GLYPH, Fact, FlowRow, Panel, Segmented, StatTile, grid_of, icon_button, icon_font, label

GRID_ON_VOLTAGE = 100.0  # keep in sync with the backend


def _legend(items, square=True):
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(14)
    for name, color in items:
        dot = QLabel()
        dot.setFixedSize(10, 10)
        dot.setStyleSheet(f"background: {color.name()}; border-radius: {2 if square else 5}px;")
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(dot)
        row.addWidget(label(name, role="muted", px=12))
        lay.addLayout(row)
    return w


def _placeholder(text):
    lab = label(text, role="muted", px=13, wrap=True)
    lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lab.setMinimumHeight(70)
    return lab


class Chip(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setStyleSheet("background: rgba(0, 0, 0, 0.28); border: 1px solid rgba(255, 255, 255, 0.10);"
                           f" border-radius: 12px; padding: 4px 11px; color: #d4d4d8; font-size: 12px;")


class ForecastView(QWidget):
    """Learning state, or headline + chips + next-24h strip + usual schedule + stats."""
    CONF = {"high": ("High confidence", T.BATTERY), "medium": ("Medium confidence", T.SOLAR),
            "low": ("Low confidence", T.DANGER), "early": ("Early estimate", T.MUTED)}

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        self.headline = QLabel()
        self.headline.setTextFormat(Qt.TextFormat.RichText)
        self.headline.setFont(T.display_font(19))
        self.headline.setWordWrap(True)
        self.detail = label("", role="muted", px=13, wrap=True)
        self.detail.setTextFormat(Qt.TextFormat.RichText)
        head = QVBoxLayout()
        head.setSpacing(4)
        head.addWidget(self.headline)
        head.addWidget(self.detail)
        lay.addLayout(head)
        self.chips = FlowRow()
        self.chip_pattern, self.chip_method, self.chip_conf = Chip(), Chip(), Chip()
        for c in (self.chip_pattern, self.chip_method, self.chip_conf):
            self.chips.add(c)
        lay.addWidget(self.chips)
        self.progress = charts_progress()
        lay.addWidget(self.progress)
        self.strip_label = label("EXPECTED NEXT 24 HOURS", role="section")
        lay.addWidget(self.strip_label)
        self.strip = charts.ForecastStrip()
        lay.addWidget(self.strip)
        self.expected = label("", role="muted", px=12, wrap=True)
        self.expected.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.expected)
        self.sched_label = label("USUAL DAILY SCHEDULE · CHANCE OF GRID EACH HOUR", role="section")
        lay.addWidget(self.sched_label)
        self.schedule = charts.ScheduleChart()
        lay.addWidget(self.schedule)
        self.sched_note = label("Outlined bar = current hour. Recent days count more.", role="faint", px=11)
        lay.addWidget(self.sched_note)
        self.f_week, self.f_cut, self.f_on, self.f_cuts = (Fact("Grid per day (this week)"),
                                                          Fact("Typical cut length"),
                                                          Fact("Typical on period"), Fact("Cuts per day"))
        self.stats = grid_of([self.f_week, self.f_cut, self.f_on, self.f_cuts], 4)
        lay.addWidget(self.stats)

    def _ready_parts(self, visible):
        for w in (self.chips, self.strip_label, self.strip,
                  self.expected, self.sched_label, self.schedule, self.sched_note, self.stats):
            w.setVisible(visible)

    def set_forecast(self, f):
        now = fmt.now()
        if f.get("status") == "learning":
            self._ready_parts(False)
            need, have = f.get("neededHours") or 1, f.get("coverageHours") or 0
            self.headline.setText("Learning your grid schedule…")
            self.detail.setText(f"The forecast starts after {need:.0f} hours of readings. Collected so far: {have:.0f} hours.")
            self.progress.set(min(1.0, have / need), T.GRID)
            self.progress.show()
            return
        self.progress.hide()
        self._ready_parts(True)
        p = f.get("prediction")
        if not p:
            self.headline.setText("No forecast right now")
            self.detail.setText("There aren't enough similar past days to predict the next change yet."
                                if f.get("current") else "Waiting for a live reading.")
        else:
            on = p.get("state") == "on"
            color = (T.GRID_ON if on else T.DANGER).name()
            at = fmt.parse(p.get("at"))
            if p.get("overdue"):
                self.headline.setText(f"Grid is <span style='color:{color}'>overdue</span> — it's usually back by now"
                                      if on else f"Grid is <span style='color:{color}'>usually off by now</span>")
            else:
                self.headline.setText(
                    f"Grid expected {'back' if on else 'to go off'} at "
                    f"<span style='color:{color}'>{fmt.day_word(at, now)}{fmt.clock(at)}</span>"
                    f"<span style='color:{T.MUTED.name()}; font-size:14px'>&nbsp;&nbsp;in {fmt.duration(at - now)}</span>")
            detail = f"Likely between {fmt.clock(fmt.parse(p.get('earliest')))} and {fmt.clock(fmt.parse(p.get('latest')))}"
            then_on = fmt.parse((f.get("thenOn") or {}).get("at"))
            if then_on:
                detail += f" · then back around <span style='color:{T.TEXT.name()}'>{fmt.day_word(then_on, now)}{fmt.clock(then_on)}</span>"
            self.detail.setText(detail)

        pattern = f.get("pattern") or {}
        match = pattern.get("match")
        extra = f" <span style='color:{T.FAINT.name()}'>· {round(match * 100)}% match</span>" if match is not None and pattern.get("kind") != "none" else ""
        self.chip_pattern.setText(f"↻&nbsp; {pattern.get('label') or 'No clear pattern'}{extra}")
        self.chip_method.setText("◷&nbsp; " + ("Based on the repeating pattern" if f.get("method") == "pattern"
                                                else "Based on how long cuts usually last"))
        conf_text, conf_color = self.CONF.get(f.get("confidence"), self.CONF["early"])
        acc = f.get("accuracy") or {}
        acc_txt = ""
        if acc.get("medianErrorMinutes") is not None and acc.get("tested"):
            acc_txt = f" <span style='color:{T.FAINT.name()}'>· usually within {acc['medianErrorMinutes']:.0f} min ({acc['tested']} past cuts)</span>"
        self.chip_conf.setText(f"<span style='color:{conf_color.name()}'>●</span>&nbsp; {conf_text}{acc_txt}")

        self.strip.set_blocks(f.get("upcoming"))
        has_blocks = bool(self.strip.blocks)  # the server may have nothing to project yet
        self.strip_label.setVisible(has_blocks)
        self.strip.setVisible(has_blocks)
        on_blocks = [b for b in (f.get("upcoming") or []) if b.get("state") == "on"]
        if on_blocks:
            parts = []
            for b in on_blocks:
                s, e = fmt.parse(b["start"]), fmt.parse(b["end"])
                parts.append(f"{fmt.day_word(s, now)}{fmt.clock(s)}–{fmt.clock(e)}")
            self.expected.setText(f"Grid expected: <span style='color:#e4e4e7'>{', '.join(parts)}</span>")
            self.expected.show()
        else:
            self.expected.hide()
        self.schedule.set_profile(f.get("profile"))

        st = f.get("stats") or {}
        tw, lw = st.get("hoursPerDayThisWeek"), st.get("hoursPerDayLastWeek")
        if tw is not None and lw is not None and abs(tw - lw) >= 0.1:
            up = tw > lw
            self.f_week.set(fmt.hours(tw), f"{'▲' if up else '▼'} {fmt.hours(abs(tw - lw))} vs last week",
                            T.BATTERY if up else T.DANGER)
        else:
            self.f_week.set(fmt.hours(tw) if tw is not None else "—",
                            "same as last week" if lw is not None else "no data for last week yet")
        mo, mon = st.get("medianOutageMinutes"), st.get("medianOnMinutes")
        self.f_cut.set(fmt.duration(timedelta(minutes=mo)) if mo is not None else "—")
        self.f_on.set(fmt.duration(timedelta(minutes=mon)) if mon is not None else "—")
        cpd = st.get("cutsPerDay")
        self.f_cuts.set(fmt.num(cpd) if cpd is not None else "—", "last 7 days")


def charts_progress():
    from .widgets import LevelBar
    bar = LevelBar()
    bar.hide()
    return bar


class OverviewPage(QWidget):
    mark_generator = pyqtSignal()

    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.store = store
        self.hours = 2
        self.alert_dismissed = False
        self.was_low = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)

        # Low battery banner
        self.banner = QFrame()
        self.banner.setObjectName("Banner")
        b = QHBoxLayout(self.banner)
        b.setContentsMargins(16, 10, 8, 10)
        warn = QLabel(GLYPH["warning"])
        warn.setFont(icon_font(18))
        warn.setStyleSheet(f"color: {T.DANGER.name()};")
        b.addWidget(warn)
        self.banner_text = label("", px=13, wrap=True)
        self.banner_text.setTextFormat(Qt.TextFormat.RichText)
        b.addWidget(self.banner_text, 1)
        close = icon_button("close", "Dismiss", 12)
        close.clicked.connect(self._dismiss)
        b.addWidget(close)
        self.banner.hide()
        lay.addWidget(self.banner)

        # Tiles
        self.t_battery = StatTile(GLYPH["battery"], "Battery")
        self.t_grid = StatTile(GLYPH["plug"], "Grid power")
        self.t_solar = StatTile(GLYPH["sun"], "Solar")
        self.t_load = StatTile(GLYPH["gauge"], "Home load")
        lay.addWidget(grid_of([self.t_battery, self.t_grid, self.t_solar, self.t_load], 4))

        # Forecast
        self.forecast_panel = Panel("Grid forecast")
        self.forecast_stack = QStackedWidget()
        self.forecast_msg = _placeholder("Analysing grid history…")
        self.forecast_view = ForecastView()
        self.forecast_stack.addWidget(self.forecast_msg)
        self.forecast_stack.addWidget(self.forecast_view)
        self.forecast_panel.add(self.forecast_stack)
        lay.addWidget(self.forecast_panel)

        # Power chart
        rng = Segmented(["1 h", "2 h", "4 h"], "2 h")
        rng.changed.connect(self._range)
        power = Panel("Power", rng)
        power.add(_legend([("Load W", T.LOAD), ("Solar W", T.SOLAR), ("Battery %", T.BATTERY)], square=False))
        self.power = charts.PowerChart()
        power.add(self.power)
        lay.addWidget(power)

        # Grid history
        grid_actions = QWidget()
        ga = QHBoxLayout(grid_actions)
        ga.setContentsMargins(0, 0, 0, 0)
        ga.setSpacing(14)
        ga.addWidget(_legend([("Grid on", T.GRID_ON), ("Generator", T.GENERATOR),
                              ("Grid off", T.GRID_OFF), ("No data", T.NO_DATA)]))
        mark_button = QPushButton("Mark generator…")
        mark_button.setCursor(Qt.CursorShape.PointingHandCursor)
        mark_button.setToolTip("Say which grid-on runs were really the generator")
        mark_button.clicked.connect(self.mark_generator)
        ga.addWidget(mark_button)
        grid_panel = Panel("Grid power", grid_actions)
        self.grid_stack = QStackedWidget()
        self.grid_msg = _placeholder("Loading grid history…")
        gv = QWidget()
        gl = QVBoxLayout(gv)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setSpacing(12)
        self.f_today, self.f_24h, self.f_avg, self.f_cuts = (Fact("Today"), Fact("Last 24 hours"),
                                                            Fact("Daily average (7 days)"), Fact("Cuts in last 24 hours"))
        gl.addWidget(grid_of([self.f_today, self.f_24h, self.f_avg, self.f_cuts], 4))
        gl.addSpacing(6)
        gl.addWidget(label("LAST 24 HOURS · MINUTES OF GRID POWER PER HOUR", role="section"))
        self.day = charts.GridDayChart()
        gl.addWidget(self.day)
        gl.addSpacing(6)
        gl.addWidget(label("LAST 7 DAYS · HOUR BY HOUR", role="section"))
        self.week = charts.WeekHeatmap()
        gl.addWidget(self.week)
        self.grid_stack.addWidget(self.grid_msg)
        self.grid_stack.addWidget(gv)
        grid_panel.add(self.grid_stack)
        lay.addWidget(grid_panel)
        lay.addStretch(1)

        store.changed.connect(self.refresh)
        self.refresh()

    def _dismiss(self):
        self.alert_dismissed = True
        self.banner.hide()

    def _range(self, key):
        self.hours = int(key.split()[0])
        self.power.set_rows(self.store.history, self.hours)

    def refresh(self):
        s, d = self.store, self.store.telemetry or {}
        now = fmt.now()
        has = bool(s.telemetry)
        battery = int(round(float(d.get("batteryCapacity") or 0)))
        low = has and battery < s.threshold
        if low != self.was_low:
            self.was_low = low
            if not low:
                self.alert_dismissed = False
        self.banner_text.setText(
            f"<b style='color:#fca5a5'>Battery low: {battery}%.</b> It is below your {s.threshold}% alert level. "
            "Reduce the load if you can.")
        self.banner.setVisible(low and not self.alert_dismissed)

        # Battery
        charge = float(d.get("batteryChargingCurrent") or 0)
        use = float(d.get("batteryDischargingCurrent") or 0)
        flow = f"charging {fmt.num(charge)} A" if charge > 0 else (f"using {fmt.num(use)} A" if use > 0 else "idle")
        color = T.DANGER if low else T.BATTERY
        self.t_battery.icon.setText(GLYPH["charging"] if charge > 0 else GLYPH["battery"])
        self.t_battery.set(str(battery) if has else "—", "%", f"{fmt.num(d.get('batteryVoltage'))} V · {flow}",
                           color, battery / 100 if has else 0)

        # Grid
        grid = s.grid or {}
        threshold = grid.get("threshold") or GRID_ON_VOLTAGE
        volts = float(d.get("acInputVoltage") or 0)
        on = volts >= threshold
        live = s.online
        if not has:
            detail = "No reading yet"
        elif live:
            detail = f"{fmt.num(volts)} V"
            last = fmt.parse(grid.get("lastChange"))
            if last:
                detail += f" · since {fmt.clock(last)} · {fmt.duration(now - last)}"
            p = (s.forecast or {}).get("prediction")
            if p and not p.get("overdue"):
                detail += f" · {'back' if p.get('state') == 'on' else 'off'} ~{fmt.clock(fmt.parse(p.get('at')))}"
        else:
            detail = f"{fmt.num(volts)} V · not live"
        self.t_grid.set(("On" if on else "Off") if has else "—", "", detail,
                        T.MUTED if not live else (T.GRID if on else T.DANGER))

        self.t_solar.set(fmt.watts(d.get("pvInputPower")), "W", f"Panels at {fmt.num(d.get('pvVoltage'))} V", T.SOLAR)
        self.t_load.set(fmt.watts(d.get("loadPower")), "W", f"{fmt.num(d.get('loadPercent'))}% of inverter capacity", T.LOAD)

        # Forecast
        if s.forecast_status == "ready" and s.forecast:
            self.forecast_view.set_forecast(s.forecast)
            self.forecast_stack.setCurrentWidget(self.forecast_view)
        else:
            self.forecast_msg.setText({
                "loading": "Analysing grid history…",
                "unavailable": "The forecast needs the latest backend. Deploy it to see predictions.",
            }.get(s.forecast_status, "Couldn't load the forecast. It will retry in a moment."))
            self.forecast_stack.setCurrentWidget(self.forecast_msg)

        self.power.set_rows(s.history, self.hours)

        # Grid history
        if s.grid_status == "ready":
            segs = grid.get("segments") or []
            day = grid_buckets.last_24_hours(segs)
            week = grid_buckets.last_7_days(segs)
            with_data = [r for r in week if any(grid_buckets.on_fraction(b) is not None for b in r)]
            avg = sum(grid_buckets.total_on_hours(r) for r in with_data) / len(with_data) if with_data else 0
            gen_today = grid_buckets.total_generator_hours(week[-1])
            gen_day = grid_buckets.total_generator_hours(day)
            self.f_today.set(
                fmt.hours(grid_buckets.total_on_hours(week[-1]) - gen_today),
                f"+ {fmt.hours(gen_today)} generator" if gen_today > 0 else None,
                T.GENERATOR)
            self.f_24h.set(
                fmt.hours(grid_buckets.total_on_hours(day) - gen_day),
                f"+ {fmt.hours(gen_day)} generator" if gen_day > 0 else None,
                T.GENERATOR)
            self.f_avg.set(fmt.hours(avg))
            self.f_cuts.set(str(fmt.count_outages(segs, now - timedelta(hours=24))))
            self.day.set_buckets(day)
            self.week.set_days(week)
            self.grid_stack.setCurrentIndex(1)
        else:
            self.grid_msg.setText({
                "loading": "Loading grid history…",
                "unavailable": "Grid history needs the latest backend. Deploy it to start seeing these charts.",
            }.get(s.grid_status, "Couldn't load grid history. It will retry in a moment."))
            self.grid_stack.setCurrentIndex(0)
