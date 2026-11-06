"""Reusable dashboard widgets - stat cards and the lap table."""
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from core import analysis
from core.db import LAP_KIND_LABELS, Lap
from UI import theme
from UI.theme import fmt_delta, fmt_lap, fmt_sector, pretty_name

LAP_ID_ROLE = Qt.ItemDataRole.UserRole + 1
SORT_ROLE = Qt.ItemDataRole.UserRole + 2


def fmt_date(iso: str, with_time: bool = True) -> str:
    try:
        d = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return iso or ""
    return d.strftime("%d.%m.%Y. %H:%M" if with_time else "%d.%m.%Y.")


class StatCard(QFrame):
    def __init__(self, label: str, value: str = "-", hint: str = ""):
        super().__init__()
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(2)
        self._label = QLabel(label.upper())
        self._label.setObjectName("CardLabel")
        self._value = QLabel(value)
        self._value.setObjectName("CardValue")
        self._hint = QLabel(hint)
        self._hint.setObjectName("Dim")
        lay.addWidget(self._label)
        lay.addWidget(self._value)
        lay.addWidget(self._hint)

    def set(self, value: str, hint: str = "", color: str | None = None):
        self._value.setText(value)
        self._value.setStyleSheet(f"color: {color};" if color else "")
        self._hint.setText(hint)


class SortItem(QTableWidgetItem):
    """Table item that sorts by a hidden value instead of the shown text."""

    def __init__(self, text: str, sort_value=None):
        super().__init__(text)
        self.setData(SORT_ROLE, sort_value if sort_value is not None else text)
        self.setFlags(self.flags() & ~Qt.ItemFlag.ItemIsEditable)

    def __lt__(self, other):
        a, b = self.data(SORT_ROLE), other.data(SORT_ROLE)
        try:
            return a < b
        except TypeError:
            return str(a) < str(b)


class LapTable(QTableWidget):
    """Sortable table of laps, best lap and best sectors are highlighted."""

    selection_changed_laps = Signal(list)
    lap_activated = Signal(int)

    def __init__(self, show_session_info: bool = True):
        super().__init__()
        self.show_session_info = show_session_info
        self.laps: list[Lap] = []
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(34)
        self.horizontalHeader().setHighlightSections(False)
        self.setSortingEnabled(True)
        self.setWordWrap(False)
        self.itemSelectionChanged.connect(lambda: self.selection_changed_laps.emit(self.selected_lap_ids()))
        self.itemDoubleClicked.connect(self._double_clicked)

    def _columns(self, sector_count: int) -> list[str]:
        cols = ["Krug", "Vrijeme", "Δ najbolji"]
        cols += [f"S{i + 1}" for i in range(sector_count)]
        cols += ["Validan", "V max", "Gorivo", "Gume °C", "Borba"]
        if self.show_session_info:
            cols += ["Staza", "Auto"]
        cols += ["Datum"]
        return cols

    def set_laps(self, laps: list[Lap]):
        self.laps = laps
        self.setSortingEnabled(False)
        self.clear()

        sector_count = max((len(l.sectors) for l in laps), default=3)
        cols = self._columns(sector_count)
        self.setColumnCount(len(cols))
        self.setHorizontalHeaderLabels(cols)
        self.setRowCount(len(laps))

        valid = [l for l in laps if l.valid]
        best = min((l.lap_time_ms for l in valid), default=None)
        best_sec = analysis.best_sectors(laps)

        mono = QFont(theme.MONO)
        bold_mono = QFont(theme.MONO)
        bold_mono.setBold(True)

        for row, lap in enumerate(laps):
            is_best = lap.valid and lap.lap_time_ms == best
            cells = [
                SortItem(str(lap.lap_number), lap.lap_number),
                SortItem(fmt_lap(lap.lap_time_ms), lap.lap_time_ms),
                SortItem(
                    "—" if best is None or is_best else fmt_delta(lap.lap_time_ms - best),
                    (lap.lap_time_ms - best) if best else 0,
                ),
            ]
            for i in range(sector_count):
                t = lap.sectors[i] if i < len(lap.sectors) else None
                cells.append(SortItem(fmt_sector(t), t or 0))
            temp = sum(lap.tyre_temp) / 4 if lap.tyre_temp else 0
            cells += [
                SortItem(LAP_KIND_LABELS.get(lap.kind) or ("✓" if lap.valid else "✗"), int(lap.valid)),
                SortItem(f"{lap.max_speed:.0f}", lap.max_speed),
                SortItem(f"{lap.fuel_used:.2f} L", lap.fuel_used),
                SortItem(f"{temp:.0f}", temp),
                SortItem(f"{lap.battle_pct:.0f}%" if lap.battle_pct >= 1 else "", lap.battle_pct),
            ]
            if self.show_session_info:
                cells += [SortItem(pretty_name(lap.track)), SortItem(pretty_name(lap.car))]
            cells.append(SortItem(fmt_date(lap.recorded_at), lap.recorded_at))

            for col, item in enumerate(cells):
                item.setData(LAP_ID_ROLE, lap.id)
                if col in (1, 2) or 3 <= col < 3 + sector_count:
                    item.setFont(mono)
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if not lap.valid:
                    item.setForeground(QColor(theme.TEXT_DIM))
                self.setItem(row, col, item)

            if is_best:
                self.item(row, 1).setForeground(QColor(theme.PURPLE))
                self.item(row, 1).setFont(bold_mono)
                self.item(row, 0).setText(f"★ {lap.lap_number}")
            elif lap.valid and best:
                self.item(row, 2).setForeground(QColor(theme.YELLOW if lap.lap_time_ms - best < 1000 else theme.RED))

            for i in range(sector_count):
                if lap.valid and i < len(lap.sectors) and i < len(best_sec) and lap.sectors[i] == best_sec[i]:
                    self.item(row, 3 + i).setForeground(QColor(theme.PURPLE))

            valid_item = self.item(row, 3 + sector_count)
            valid_item.setForeground(QColor(theme.GREEN if lap.valid else theme.RED))
            valid_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if lap.battle_pct >= 1:
                self.item(row, 7 + sector_count).setForeground(QColor(theme.ACCENT))

        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.setSortingEnabled(True)

    def selected_lap_ids(self) -> list[int]:
        ids = []
        for idx in self.selectionModel().selectedRows():
            lap_id = self.item(idx.row(), 0).data(LAP_ID_ROLE)
            if lap_id not in ids:
                ids.append(lap_id)
        return ids

    def _double_clicked(self, item: QTableWidgetItem):
        self.lap_activated.emit(item.data(LAP_ID_ROLE))
