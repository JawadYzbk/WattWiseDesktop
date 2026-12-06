"""Mark stretches of grid-on time as generator runs.

The inverter only reports that it had AC input, not where the power came from, so a
generator run is indistinguishable from utility ("gov") power. Marking a range here
tells the backend which is which; anything left unmarked counts as utility, so only
the exceptions need an entry.
"""
from datetime import datetime, timedelta, timezone

import requests
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox, QDateTimeEdit, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout,
)

TIMEOUT = 10


def _parse_utc(value):
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _describe(mark):
    start, end = _parse_utc(mark.get("start")), _parse_utc(mark.get("end"))
    if not start or not end:
        return str(mark.get("id"))
    start, end = start.astimezone(), end.astimezone()
    label = "Generator" if mark.get("source") == "generator" else "Utility"
    if start.date() == end.date():
        when = f"{start:%d %b %H:%M}–{end:%H:%M}"
    else:
        when = f"{start:%d %b %H:%M} – {end:%d %b %H:%M}"
    note = mark.get("note")
    return f"{label} · {when}" + (f" · {note}" if note else "")


class GeneratorDialog(QDialog):
    """List, add and remove the ranges marked as generator-powered."""

    def __init__(self, api_url, token, parent=None):
        super().__init__(parent)
        self.api_url = api_url
        self.token = token
        self.setWindowTitle("Generator time")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "Grid-on time counts as utility power unless you mark it here.\n"
            "Mark the hours you ran the generator so they stop looking like the grid.",
            wordWrap=True,
        ))

        form = QFrame()
        form.setObjectName("Card")
        form_layout = QVBoxLayout(form)

        now = datetime.now()
        self.start_input = QDateTimeEdit(now - timedelta(hours=2))
        self.end_input = QDateTimeEdit(now)
        for widget, label in ((self.start_input, "From:"), (self.end_input, "To:")):
            widget.setCalendarPopup(True)
            widget.setDisplayFormat("yyyy-MM-dd HH:mm")
            row = QHBoxLayout()
            row.addWidget(QLabel(label))
            row.addWidget(widget)
            form_layout.addLayout(row)

        self.source_input = QComboBox()
        self.source_input.addItem("Generator", "generator")
        self.source_input.addItem("Utility (undo a mark)", "utility")
        source_row = QHBoxLayout()
        source_row.addWidget(QLabel("Powered by:"))
        source_row.addWidget(self.source_input)
        form_layout.addLayout(source_row)

        self.note_input = QLineEdit()
        self.note_input.setPlaceholderText("Note (optional)")
        form_layout.addWidget(self.note_input)

        add_button = QPushButton("Mark this range")
        add_button.clicked.connect(self.add_mark)
        form_layout.addWidget(add_button)
        layout.addWidget(form)

        layout.addWidget(QLabel("Marked ranges"))
        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget)

        buttons = QHBoxLayout()
        remove_button = QPushButton("Remove selected")
        remove_button.clicked.connect(self.remove_selected)
        buttons.addWidget(remove_button)
        buttons.addStretch()
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

        self.reload()

    # --- API ---
    @property
    def _headers(self):
        return {"Authorization": f"Bearer {self.token}"}

    def _fail(self, what, err):
        QMessageBox.warning(self, "Generator time", f"Could not {what}.\n\n{err}")

    def reload(self):
        self.list_widget.clear()
        try:
            res = requests.get(f"{self.api_url}/api/grid/sources",
                               headers=self._headers, timeout=TIMEOUT)
            if res.status_code == 404:
                self.list_widget.addItem("Needs the latest backend on the server.")
                return
            res.raise_for_status()
            marks = res.json().get("sources", [])
        except Exception as e:
            self._fail("load the marked ranges", e)
            return

        if not marks:
            self.list_widget.addItem("Nothing marked yet.")
            return
        for mark in marks:
            item = QListWidgetItem(_describe(mark))
            item.setData(Qt.ItemDataRole.UserRole, mark.get("id"))
            self.list_widget.addItem(item)

    def add_mark(self):
        start = self.start_input.dateTime().toPyDateTime().astimezone()
        end = self.end_input.dateTime().toPyDateTime().astimezone()
        if end <= start:
            QMessageBox.warning(self, "Generator time", "The end has to be after the start.")
            return
        body = {
            "start": start.astimezone(timezone.utc).isoformat(),
            "end": end.astimezone(timezone.utc).isoformat(),
            "source": self.source_input.currentData(),
            "note": self.note_input.text().strip() or None,
        }
        try:
            res = requests.post(f"{self.api_url}/api/grid/sources", json=body,
                                headers=self._headers, timeout=TIMEOUT)
            if res.status_code == 400:
                QMessageBox.warning(self, "Generator time",
                                    res.json().get("detail", "That range was rejected."))
                return
            res.raise_for_status()
        except Exception as e:
            self._fail("save that range", e)
            return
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
