"""History screen: filtered, server-sorted, paged list of stored readings."""
from PyQt6.QtCore import QAbstractTableModel, QDate, QModelIndex, Qt
from PyQt6.QtGui import QColor, QDoubleValidator, QFont
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QDateEdit, QHBoxLayout, QHeaderView, QLineEdit,
                             QPushButton, QTableView, QVBoxLayout, QWidget)

from . import fmt
from . import theme as T
from .tasks import run_async
from .widgets import Panel, icon_button, label

COLUMNS = (  # (server sort key, header, formatter)
    ("timestamp", "Time", lambda r: _time(r.get("timestamp"))),
    ("model", "Inverter model", lambda r: (r.get("model") or "Off Grid").upper()),
    ("loadPower", "Load", lambda r: f"{fmt.watts(r.get('loadPower'))} W"),
    ("batteryCapacity", "Battery", lambda r: f"{fmt.num(r.get('batteryCapacity'))}%"),
    ("batteryVoltage", "Battery voltage", lambda r: f"{float(r.get('batteryVoltage') or 0):.1f} V"),
    ("pvVoltage", "PV input", lambda r: f"{float(r.get('pvVoltage') or 0):.1f} V"),
)
PAGE_SIZES = (25, 50, 100, 200)
ANY_DATE = QDate(2020, 1, 1)


def _time(value):
    dt = fmt.parse(value)
    return dt.strftime("%Y-%m-%d  %H:%M") if dt else "—"


class HistoryModel(QAbstractTableModel):
    def __init__(self, store):
        super().__init__()
        self.store = store
        self.rows = []

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return COLUMNS[section][1]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        r = self.rows[index.row()]
        key = COLUMNS[index.column()][0]
        if role == Qt.ItemDataRole.DisplayRole:
            return COLUMNS[index.column()][2](r)
        if role == Qt.ItemDataRole.ForegroundRole:
            if key == "batteryCapacity" and float(r.get("batteryCapacity") or 0) < self.store.threshold:
                return QColor(T.DANGER)
            if key in ("timestamp", "model"):
                return QColor(T.MUTED)
            return QColor(T.TEXT)
        if role == Qt.ItemDataRole.FontRole and key in ("loadPower", "batteryCapacity"):
            f = T.font(13, QFont.Weight.DemiBold)
            return f
        return None


class HistoryPage(QWidget):
    def __init__(self, store, cfg, backend, parent=None):
        super().__init__(parent)
        self.store, self.cfg, self.backend = store, cfg, backend
        self.page, self.pages, self.total = 1, 1, 0
        self.sort_by, self.order = "timestamp", "desc"
        self.loaded = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        # Filters
        filters = Panel()
        row = QHBoxLayout()
        row.setSpacing(10)
        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self.start = self._date("Start date")
        self.end = self._date("End date")
        self.min_load = self._num("Min load W")
        self.max_load = self._num("Max load W")
        self.min_bat = self._num("Min battery V")
        self.max_bat = self._num("Max battery V")
        self.model_q = QLineEdit()
        self.model_q.setPlaceholderText("Inverter model")
        self.model_q.returnPressed.connect(self.apply)
        for w in (self.start, self.end, self.min_load, self.max_load):
            row.addWidget(w, 1)
        for w in (self.min_bat, self.max_bat):
            row2.addWidget(w, 1)
        row2.addWidget(self.model_q, 2)
        reset = QPushButton("Reset")
        reset.clicked.connect(self.reset)
        go = QPushButton("Filter")
        go.setDefault(True)
        go.clicked.connect(self.apply)
        row2.addWidget(reset)
        row2.addWidget(go)
        filters.body.setSpacing(10)
        filters.add(row)
        filters.add(row2)
        lay.addWidget(filters)

        # Table
        self.model = HistoryModel(store)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setMinimumHeight(520)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        head.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        head.setSortIndicatorShown(True)
        head.setSortIndicator(0, Qt.SortOrder.DescendingOrder)
        head.setSectionsClickable(True)
        head.sectionClicked.connect(self._sort)
        lay.addWidget(self.table, 1)

        # Pager
        pager = QHBoxLayout()
        self.summary = label("", role="muted", px=12)
        pager.addWidget(self.summary)
        pager.addStretch(1)
        self.size = QComboBox()
        for n in PAGE_SIZES:
            self.size.addItem(f"{n} per page", n)
        self.size.setCurrentIndex(1)
        self.size.currentIndexChanged.connect(lambda _: self._go(1))
        pager.addWidget(self.size)
        self.prev = icon_button("left", "Previous page")
        self.prev.clicked.connect(lambda: self._go(self.page - 1))
        self.page_label = label("", px=13)
        self.next = icon_button("right", "Next page")
        self.next.clicked.connect(lambda: self._go(self.page + 1))
        pager.addWidget(self.prev)
        pager.addWidget(self.page_label)
        pager.addWidget(self.next)
        lay.addLayout(pager)
        self.status = label("", role="muted", px=13)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.status)

    def _date(self, tip):
        d = QDateEdit()
        d.setCalendarPopup(True)
        d.setDisplayFormat("yyyy-MM-dd")
        d.setMinimumDate(ANY_DATE)
        d.setSpecialValueText(f"{tip}: any")
        d.setDate(ANY_DATE)
        d.setToolTip(tip)
        d.setMinimumWidth(140)
        return d

    def _num(self, placeholder):
        e = QLineEdit()
        e.setPlaceholderText(placeholder)
        e.setValidator(QDoubleValidator(0, 1e6, 2))
        e.setMinimumWidth(100)
        e.returnPressed.connect(self.apply)
        return e

    def showEvent(self, e):
        super().showEvent(e)
        if not self.loaded:
            self.loaded = True
            self.reload()

    def _filters(self):
        def d(edit):
            return None if edit.date() == ANY_DATE else edit.date().toString("yyyy-MM-dd")

        def n(edit):
            t = edit.text().strip()
            return float(t) if t else None
        return {
            "start_date": d(self.start), "end_date": d(self.end),
            "min_load_power": n(self.min_load), "max_load_power": n(self.max_load),
            "min_battery_voltage": n(self.min_bat), "max_battery_voltage": n(self.max_bat),
            "model": self.model_q.text().strip() or None,
        }

    def apply(self):
        self._go(1)

    def reset(self):
        for w in (self.start, self.end):
            w.setDate(ANY_DATE)
        for w in (self.min_load, self.max_load, self.min_bat, self.max_bat, self.model_q):
            w.clear()
        self._go(1)

    def _sort(self, section):
        key = COLUMNS[section][0]
        self.order = ("asc" if self.order == "desc" else "desc") if key == self.sort_by else "desc"
        self.sort_by = key
        self.table.horizontalHeader().setSortIndicator(
            section, Qt.SortOrder.AscendingOrder if self.order == "asc" else Qt.SortOrder.DescendingOrder)
        self._go(1)

    def _go(self, page):
        if page < 1 or (self.pages and page > self.pages and page != 1):
            return
        self.page = page
        self.reload()

    def reload(self):
        self.status.setText("Loading…")
        self.prev.setEnabled(False)
        self.next.setEnabled(False)
        run_async(self.backend.history, self.cfg, page=self.page, limit=self.size.currentData(),
                  sort_by=self.sort_by, order=self.order, **self._filters(),
                  on_done=self._loaded, on_error=self._failed)

    def _loaded(self, result):
        rows = result.get("data") or []
        self.total = int(result.get("total") or len(rows))
        self.pages = max(1, int(result.get("pages") or 1))
        self.model.set_rows(rows)
        limit = self.size.currentData()
        first = 0 if not self.total else (self.page - 1) * limit + 1
        last = min(self.total, self.page * limit)
        self.summary.setText(f"{self.total:,} readings · showing {first:,}–{last:,}")
        self.page_label.setText(f"Page {self.page} of {self.pages}")
        self.prev.setEnabled(self.page > 1)
        self.next.setEnabled(self.page < self.pages)
        self.status.setText("" if rows else "No readings match these filters.")

    def _failed(self, message):
        self.status.setText(f"Couldn't load history: {message}")
        self.prev.setEnabled(self.page > 1)
        self.next.setEnabled(self.page < self.pages)
