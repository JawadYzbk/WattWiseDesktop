"""Mark stretches of grid-on time as generator runs.

The inverter only reports that it had AC input, not where the power came from, so a
generator run is indistinguishable from utility ("gov") power. Marking a range here
tells the backend which is which; anything left unmarked counts as utility, so only
the exceptions need an entry.

The quick way is the list of runs: the backend groups grid-on time into the stretches
it actually happened in, and one click on a run says "that was the generator" (or
takes it back). The custom range below is there for the times that needs correcting.
"""
from datetime import datetime, timedelta, timezone

import requests
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox, QDateTimeEdit, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QVBoxLayout,
    QWidget,
)

TIMEOUT = 10
# How far back the run list looks. Two days covers "last night" without a long list.
RUN_HOURS = 48

GENERATOR = "generator"
UTILITY = "utility"


def _parse_utc(value):
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _local(value):
    dt = _parse_utc(value)
    return dt.astimezone() if dt else None


def _day_word(day, today):
    if day == today:
        return ""
    if day == today - timedelta(days=1):
        return "Yesterday "
    return f"{day:%a %d %b} "


def _duration(seconds):
    minutes = int(round(seconds / 60))
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


def _describe_run(run):
    """"Yesterday 19:40 – 23:05 · 3h 25m", or "… – now" while it is still going."""
    start, end = _local(run.get("start")), _local(run.get("end"))
    if not start or not end:
        return "?"
    today = datetime.now().astimezone().date()
    when = f"{_day_word(start.date(), today)}{start:%H:%M} – "
    when += "now" if run.get("live") else f"{end:%H:%M}"
    return f"{when} · {_duration(run.get('onSeconds') or 0)}"


def _describe_mark(mark):
    start, end = _local(mark.get("start")), _local(mark.get("end"))
    if not start or not end:
        return str(mark.get("id"))
    label = "Generator" if mark.get("source") == GENERATOR else "Grid"
    if start.date() == end.date():
        when = f"{start:%d %b %H:%M}–{end:%H:%M}"
    else:
        when = f"{start:%d %b %H:%M} – {end:%d %b %H:%M}"
    note = mark.get("note")
    return f"{label} · {when}" + (f" · {note}" if note else "")


class GeneratorDialog(QDialog):
    """Flip recent grid-on runs between utility and generator power."""

    def __init__(self, api_url, token, parent=None):
        super().__init__(parent)
        self.api_url = api_url
        self.token = token
        self.setWindowTitle("Generator time")
        self.setMinimumWidth(520)
        self.setMinimumHeight(520)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "Grid-on time counts as utility power unless you say otherwise.\n"
            "Click a run below to mark it as the generator — click again to take it back.",
            wordWrap=True,
        ))

        self.runs_box = QVBoxLayout()
        self.runs_box.setSpacing(6)
        runs_holder = QWidget()
        runs_holder.setLayout(self.runs_box)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(runs_holder)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(QLabel("Grid-on runs, last 2 days"))
        layout.addWidget(scroll, 1)

        self.custom_toggle = QPushButton("Custom range…")
        self.custom_toggle.setCheckable(True)
        self.custom_toggle.toggled.connect(self._toggle_custom)
        layout.addWidget(self.custom_toggle)
        layout.addWidget(self._build_custom())

        buttons = QHBoxLayout()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.reload)
        buttons.addWidget(refresh)
        buttons.addStretch()
        close_button = QPushButton("Close")
        close_button.setDefault(True)
        close_button.clicked.connect(self.accept)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

        self.reload()

    # --- the custom-range half, hidden until asked for ---
    def _build_custom(self):
        self.custom = QFrame()
        self.custom.setObjectName("Card")
        self.custom.setVisible(False)
        box = QVBoxLayout(self.custom)

        now = datetime.now()
        self.start_input = QDateTimeEdit(now - timedelta(hours=2))
        self.end_input = QDateTimeEdit(now)
        for widget, label in ((self.start_input, "From:"), (self.end_input, "To:")):
            widget.setCalendarPopup(True)
            widget.setDisplayFormat("yyyy-MM-dd HH:mm")
            row = QHBoxLayout()
            row.addWidget(QLabel(label))
            row.addWidget(widget)
            box.addLayout(row)

        self.source_input = QComboBox()
        self.source_input.addItem("Generator", GENERATOR)
        self.source_input.addItem("Grid (clear the mark)", UTILITY)
        source_row = QHBoxLayout()
        source_row.addWidget(QLabel("Powered by:"))
        source_row.addWidget(self.source_input)
        box.addLayout(source_row)

        self.note_input = QLineEdit()
        self.note_input.setPlaceholderText("Note (optional)")
        box.addWidget(self.note_input)

        add_button = QPushButton("Mark this range")
        add_button.clicked.connect(self.add_custom)
        box.addWidget(add_button)

        box.addWidget(QLabel("Marked ranges"))
        self.list_widget = QListWidget()
        self.list_widget.setMaximumHeight(120)
        box.addWidget(self.list_widget)
        remove_button = QPushButton("Remove selected")
        remove_button.clicked.connect(self.remove_selected)
        box.addWidget(remove_button)
        return self.custom

    def _toggle_custom(self, shown):
        self.custom.setVisible(shown)
        self.custom_toggle.setText("Custom range ▴" if shown else "Custom range…")
        self.adjustSize()

    # --- API ---
    @property
    def _headers(self):
        return {"Authorization": f"Bearer {self.token}"}

    def _fail(self, what, err):
        QMessageBox.warning(self, "Generator time", f"Could not {what}.\n\n{err}")

    def _post(self, path, body, what):
        try:
            res = requests.post(f"{self.api_url}{path}", json=body,
                                headers=self._headers, timeout=TIMEOUT)
            if res.status_code == 404:
                QMessageBox.information(
                    self, "Generator time",
                    "The server needs the latest MonitorMyInverter backend for this.")
                return False
            if res.status_code == 400:
                QMessageBox.warning(self, "Generator time",
                                    res.json().get("detail", "That range was rejected."))
                return False
            res.raise_for_status()
            return True
        except Exception as e:
            self._fail(what, e)
            return False

    def reload(self):
        runs, marks, error = [], [], None
        try:
            res = requests.get(f"{self.api_url}/api/grid", params={"hours": RUN_HOURS},
                               headers=self._headers, timeout=TIMEOUT)
            res.raise_for_status()
            body = res.json()
            runs = list(reversed(body.get("runs") or []))  # newest first
            marks = body.get("sources") or []
            if "runs" not in body:
                error = "The server needs the latest MonitorMyInverter backend."
        except Exception as e:
            error = str(e)

        self._draw_runs(runs, error)
        self._draw_marks(marks, error)

    def _clear_runs(self):
        while self.runs_box.count():
            item = self.runs_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _draw_runs(self, runs, error):
        self._clear_runs()
        if error:
            self.runs_box.addWidget(QLabel(error, wordWrap=True))
            return
        if not runs:
            self.runs_box.addWidget(QLabel("No grid-on time in the last 2 days."))
            return
        for run in runs:
            self.runs_box.addWidget(self._run_row(run))
        self.runs_box.addStretch()

    def _run_row(self, run):
        source = run.get("source")
        row = QFrame()
        row.setObjectName("Card")
        line = QHBoxLayout(row)

        label = QLabel(_describe_run(run))
        if source == GENERATOR:
            label.setStyleSheet("color: #facc15;")
        elif source == "mixed":
            label.setStyleSheet("color: #a1a1aa;")
        line.addWidget(label, 1)

        if source == "mixed":
            line.addWidget(QLabel("part generator"))

        button = QPushButton("Generator ✓" if source == GENERATOR else "Mark generator")
        button.setToolTip("Click to count this run as utility power again."
                          if source == GENERATOR else
                          "Click to count this run as a generator run.")
        button.clicked.connect(lambda _, r=run, s=source: self.toggle_run(r, s))
        line.addWidget(button)
        return row

    def toggle_run(self, run, source):
        """One click: generator if it wasn't, back to plain grid if it was."""
        start, end = run.get("start"), run.get("end")
        if not start or not end:
            return
        if source == GENERATOR:
            ok = self._post("/api/grid/sources/clear", {"start": start, "end": end},
                            "clear that run")
        else:
            ok = self._post("/api/grid/sources",
                            {"start": start, "end": end, "source": GENERATOR},
                            "mark that run")
        if ok:
            self.reload()

    def _draw_marks(self, marks, error):
        self.list_widget.clear()
        if error:
            self.list_widget.addItem(error)
            return
        if not marks:
            self.list_widget.addItem("Nothing marked yet.")
            return
        for mark in marks:
            item = QListWidgetItem(_describe_mark(mark))
            item.setData(Qt.ItemDataRole.UserRole, mark.get("id"))
            self.list_widget.addItem(item)

    def add_custom(self):
        start = self.start_input.dateTime().toPyDateTime().astimezone()
        end = self.end_input.dateTime().toPyDateTime().astimezone()
        if end <= start:
            QMessageBox.warning(self, "Generator time", "The end has to be after the start.")
            return
        body = {
            "start": start.astimezone(timezone.utc).isoformat(),
            "end": end.astimezone(timezone.utc).isoformat(),
        }
        if self.source_input.currentData() == UTILITY:
            # "Grid" on a custom range means take the mark off, not layer another on.
            ok = self._post("/api/grid/sources/clear", body, "clear that range")
        else:
            body["source"] = GENERATOR
            body["note"] = self.note_input.text().strip() or None
            ok = self._post("/api/grid/sources", body, "save that range")
        if ok:
            self.note_input.clear()
            self.reload()

    def remove_selected(self):
        item = self.list_widget.currentItem()
        mark_id = item.data(Qt.ItemDataRole.UserRole) if item else None
        if mark_id is None:
            QMessageBox.information(self, "Generator time", "Pick a marked range first.")
            return
        try:
            res = requests.delete(f"{self.api_url}/api/grid/sources/{mark_id}",
                                  headers=self._headers, timeout=TIMEOUT)
            res.raise_for_status()
        except Exception as e:
            self._fail("remove that range", e)
            return
        self.reload()
