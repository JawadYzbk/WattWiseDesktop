"""Sample data shaped like the backend's responses, for trying the window offline.

  python -m wattwise_desktop.demo            open the window with sample data
  python -m wattwise_desktop.demo --shots D  also save a screenshot of each page into folder D, then quit
"""
import math
import os
import random
import sys
from datetime import datetime, timedelta, timezone

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sample():
    rnd = random.Random(7)
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    # Grid: roughly 8 h on / 4 h off, shifted a little each day, plus a short gap with no data.
    segs, t, state = [], now - timedelta(days=7), "on"
    while t < now:
        length = timedelta(hours=8 if state == "on" else 4, minutes=rnd.randint(-40, 40))
        end = min(t + length, now)
        if not (now - timedelta(days=3, hours=2) < t < now - timedelta(days=3)):
            segs.append({"start": _iso(t), "end": _iso(end), "state": state})
        t, state = end, ("off" if state == "on" else "on")
    current = segs[-1]["state"]
    grid = {"threshold": 100.0, "hours": 168, "from": _iso(now - timedelta(days=7)), "to": _iso(now),
            "current": current, "currentVoltage": 231.0 if current == "on" else 0.0,
            "lastSample": _iso(now), "lastChange": segs[-1]["start"], "segments": segs}

    nxt = now + timedelta(hours=1, minutes=40)
    upcoming, t = [], now
    for st, h in (("on", 1.67), ("off", 4.1), ("on", 7.8), ("off", 3.9), ("on", 6.53)):
        end = t + timedelta(hours=h)
        upcoming.append({"state": st, "start": _iso(t), "end": _iso(end)})
        t = end
    forecast = {
        "status": "ready", "generatedAt": _iso(now), "coverageHours": 168, "neededHours": 48,
        "current": {"state": "on", "since": segs[-1]["start"]},
        "pattern": {"kind": "daily", "label": "Same hours every day", "periodHours": 24, "match": 0.82},
        "method": "pattern",
        "prediction": {"state": "off", "at": _iso(nxt), "earliest": _iso(nxt - timedelta(minutes=20)),
                       "latest": _iso(nxt + timedelta(minutes=25)), "overdue": False},
        "thenOn": {"at": _iso(nxt + timedelta(hours=4, minutes=5)), "earliest": _iso(nxt + timedelta(hours=3, minutes=40)),
                   "latest": _iso(nxt + timedelta(hours=4, minutes=30))},
        "upcoming": upcoming, "confidence": "high", "accuracy": {"medianErrorMinutes": 18, "tested": 12},
        "profile": [round(0.5 + 0.45 * math.sin((h - 6) / 24 * 2 * math.pi), 2) for h in range(24)],
        "stats": {"hoursPerDayThisWeek": 15.6, "hoursPerDayLastWeek": 14.9, "medianOutageMinutes": 245,
                  "medianOnMinutes": 470, "cutsPerDay": 2},
    }

    history = []
    for i in range(240):
        ts = now - timedelta(minutes=i)
        k = i / 240
        history.append({
            "id": 50000 - i, "timestamp": _iso(ts), "model": "PIP 5048MS",
            "loadPower": round(420 + 260 * math.sin(i / 17) + rnd.randint(-40, 40)),
            "pvInputPower": max(0, round(1300 * math.cos(k * 1.2) + rnd.randint(-60, 60))),
            "batteryCapacity": round(87 - 18 * k), "batteryVoltage": round(52.4 - 2.1 * k, 1),
            "pvVoltage": round(118 + rnd.random() * 6, 1), "acInputVoltage": 231 if i < 100 else 0,
        })
    telemetry = {"timestamp": _iso(now), "loadPower": 460.0, "batteryVoltage": 52.4, "batteryCapacity": 87,
                 "pvVoltage": 120.0, "model": "PIP 5048MS", "status": "Online", "acInputVoltage": 231.0,
                 "acOutputVoltage": 230.0, "acOutputFrequency": 50.0, "loadPercent": 12, "pvInputPower": 1240,
                 "batteryChargingCurrent": 12.0, "batteryDischargingCurrent": 0.0}
    return telemetry, grid, forecast, history


class DemoBackend:
    """Stands in for wattwise_desktop.api with the sample history."""

    def __init__(self, history):
        # Pretend there are many pages: older copies of the sample, 4 hours apart.
        self.rows = []
        for k in range(40):
            for r in history:
                ts = datetime.strptime(r["timestamp"], "%Y-%m-%dT%H:%M:%SZ") - timedelta(hours=4 * k)
                self.rows.append(dict(r, id=r["id"] - 240 * k, timestamp=ts.strftime("%Y-%m-%dT%H:%M:%SZ")))

    def history(self, cfg, page=1, limit=50, sort_by="timestamp", order="desc", **filters):
        rows = list(self.rows)
        rows.sort(key=lambda r: (r.get(sort_by) is None, r.get(sort_by)), reverse=(order == "desc"))
        total = len(rows)
        return {"total": total, "page": page, "limit": limit, "pages": max(1, -(-total // limit)),
                "data": rows[(page - 1) * limit: page * limit]}

    def devices(self, cfg):
        return [{"serial_number": "92932211101234", "alias": "Home inverter", "is_selected": True},
                {"serial_number": "92932211105678", "alias": "Workshop", "is_selected": False}]

    def select_device(self, cfg, serial):
        return {"status": "success"}

    def login(self, cfg):
        return "demo-token"


def main():
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from wattwise_desktop import theme, win11
    from wattwise_desktop.store import Store
    from wattwise_desktop.window import MainWindow

    shots = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None
    win11.set_app_id(theme.APP_ID)
    app = QApplication(sys.argv)
    app.setStyleSheet(theme.STYLESHEET)
    from PyQt6.QtCore import Qt
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    telemetry, grid, forecast, history = sample()
    store = Store()
    cfg = {"api_ip": "your-gateway.example.com", "api_port": "", "username": "demo", "password": "",
           "battery_threshold": 25, "alarm_enabled": True, "grid_sounds_enabled": True, "autostart_enabled": False}
    store.set_telemetry(telemetry, 25)
    store.set_extras({"history": history, "grid": grid, "forecast": forecast})
    win = MainWindow(store, cfg, DemoBackend(history), quit_on_close=True)
    win.show()
    if shots:
        os.makedirs(shots, exist_ok=True)
        steps = [("home", 0), ("history", 1), ("settings", 2)]

        def snap(i=0):
            if i:
                key = steps[i - 1][0]
                win.grab().save(os.path.join(shots, f"{key}.png"))
            if i == len(steps):
                win.resize(900, 640)
                QTimer.singleShot(600, lambda: (win.show_page("home"), QTimer.singleShot(
                    500, lambda: (win.grab().save(os.path.join(shots, "home_small.png")), app.quit()))))
                return
            win.show_page(steps[i][0])
            QTimer.singleShot(900, lambda: snap(i + 1))

        QTimer.singleShot(1200, snap)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
