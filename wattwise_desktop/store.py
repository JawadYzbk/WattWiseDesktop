"""Shared live state, fed by tray_app (after its empty-reading filter)."""
from PyQt6.QtCore import QObject, pyqtSignal

from . import fmt


class Store(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.telemetry = None
        self.updated = None          # reading time (from the server) or receive time
        self.grid = None
        self.grid_status = "loading"  # loading | ready | unavailable | error
        self.forecast = None
        self.forecast_status = "loading"
        self.history = []
        self.error = None
        self.threshold = 25

    def set_telemetry(self, data, threshold=None):
        self.telemetry = data
        self.updated = fmt.parse(data.get("timestamp")) or fmt.now()
        self.error = None
        if threshold is not None:
            self.threshold = threshold
        self.changed.emit()

    def set_extras(self, extras):
        """Same meaning as tray_app's worker: None = temporary failure, keep what we had."""
        if extras.get("history") is not None:
            self.history = extras["history"]
        if extras.get("grid") is not None:
            self.grid, self.grid_status = extras["grid"], "ready"
        elif extras.get("grid_missing"):
            self.grid, self.grid_status = None, "unavailable"
        elif self.grid_status == "loading":
            self.grid_status = "error"
        if extras.get("forecast") is not None:
            self.forecast, self.forecast_status = extras["forecast"], "ready"
        elif extras.get("grid_missing"):
            self.forecast_status = "unavailable"
        elif self.forecast_status == "loading":
            self.forecast_status = "error"
        self.changed.emit()

    def set_error(self, message):
        self.error = message
        self.changed.emit()

    def set_threshold(self, value):
        self.threshold = value
        self.changed.emit()

    @property
    def online(self):
        return bool(self.telemetry) and self.telemetry.get("status") == "Online"
