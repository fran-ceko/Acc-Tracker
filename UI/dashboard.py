"""
Main application window - browse sessions and laps, see records
and compare laps against each other.
"""
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QMainWindow, QMessageBox, QPushButton, QSplitter, QStackedWidget, QTableWidget, QVBoxLayout, QWidget,
)

from core import analysis
from core.accReader import SESSION_TYPES
from core.db import Database, Lap
from UI import theme
from UI.comparePage import ComparePage
from UI.tracksPage import TracksPage
from UI.theme import fmt_delta, fmt_lap, pretty_name
from UI.widgets import LapTable, SortItem, StatCard, fmt_date

ALL = "__all__"


def _title(text: str, obj: str = "SectionTitle") -> QLabel:
    label = QLabel(text)
    label.setObjectName(obj)
    return label


class Filters(QWidget):
    """Track / car filter shared by all pages."""

    def __init__(self, db: Database, on_change):
        super().__init__()
        self.db = db
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.track = QComboBox()
        self.car = QComboBox()
        self.valid_only = QCheckBox("Samo validni")
        lay.addWidget(QLabel("Staza"))
        lay.addWidget(self.track)
        lay.addSpacing(6)
        lay.addWidget(QLabel("Auto"))
        lay.addWidget(self.car)
        lay.addSpacing(6)
        lay.addWidget(self.valid_only)
        self.reload()
        self.track.currentIndexChanged.connect(on_change)
        self.car.currentIndexChanged.connect(on_change)
        self.valid_only.toggled.connect(on_change)

    def reload(self):
        for combo, values, label in ((self.track, self.db.tracks(), "Sve staze"),
                                     (self.car, self.db.cars(), "Svi auti")):
            current = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(label, ALL)
            for v in values:
                combo.addItem(pretty_name(v), v)
            idx = combo.findData(current)
            combo.setCurrentIndex(max(idx, 0))
            combo.blockSignals(False)

    @property
    def track_value(self):
        v = self.track.currentData()
        return None if v in (None, ALL) else v

    @property
    def car_value(self):
        v = self.car.currentData()
        return None if v in (None, ALL) else v


class LapTimesChart(pg.PlotWidget):
    """Lap time progression, valid laps as dots, invalid as crosses."""

    def __init__(self, height: int = 220):
        super().__init__()
        self.setFixedHeight(height)
        self.showGrid(x=False, y=True, alpha=0.12)
        self.setMenuEnabled(False)
        self.hideButtons()
        self.setMouseEnabled(x=False, y=False)
        self.getAxis("left").setWidth(64)
        self.getAxis("left").tickStrings = lambda values, scale, spacing: [fmt_lap(v * 1000) for v in values]
        self.setLabel("bottom", "Krug")

    def set_laps(self, laps: list[Lap]):
        self.clear()
        if not laps:
            return
        laps = sorted(laps, key=lambda l: l.recorded_at)
        x = np.arange(1, len(laps) + 1)
        y = np.array([l.lap_time_ms / 1000 for l in laps])
        valid = np.array([l.valid for l in laps])

        if valid.any():
            best = y[valid].min()
            cutoff = best * 1.07
            self.plot(x[valid], np.minimum(y[valid], cutoff), pen=pg.mkPen(theme.BORDER, width=1.2))
            self.plot(x[valid], np.minimum(y[valid], cutoff), pen=None, symbol="o", symbolSize=8,
                      symbolBrush=theme.ACCENT, symbolPen=None)
            bi = int(np.where(valid & (y == best))[0][0])
            self.plot([x[bi]], [y[bi]], pen=None, symbol="star", symbolSize=16,
                      symbolBrush=theme.PURPLE, symbolPen=None)
            self.addLine(y=best, pen=pg.mkPen(theme.PURPLE, width=1, style=Qt.PenStyle.DashLine))
            invalid_y = np.minimum(y[~valid], cutoff)
            self.setYRange(best - 0.3, min(y.max(), cutoff) + 0.3)
        else:
            invalid_y = y[~valid]
        if (~valid).any():
            self.plot(x[~valid], invalid_y, pen=None, symbol="x", symbolSize=8,
                      symbolBrush=theme.TEXT_DIM, symbolPen=pg.mkPen(theme.TEXT_DIM))


# ---------------------------------------------------------------- pages

class OverviewPage(QWidget):
    def __init__(self, db: Database, filters: Filters, on_compare):
        super().__init__()
        self.db, self.filters = db, filters
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        grid = QGridLayout()
        grid.setSpacing(14)
        self.c_best = StatCard("Najbolji krug")
        self.c_theo = StatCard("Teoretski najbolji")
        self.c_avg = StatCard("Prosjek (validni)")
        self.c_cons = StatCard("Konzistentnost")
        self.c_laps = StatCard("Krugova")
        for i, c in enumerate((self.c_best, self.c_theo, self.c_avg, self.c_cons, self.c_laps)):
            grid.addWidget(c, 0, i)
        lay.addLayout(grid)

        lay.addWidget(_title("Napredak vremena"))
        frame = QFrame()
        frame.setObjectName("Card")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(8, 8, 8, 8)
        self.chart = LapTimesChart()
        fl.addWidget(self.chart)
        lay.addWidget(frame)

        head = QHBoxLayout()
        head.addWidget(_title("Top 10 krugova"))
        head.addStretch()
        self.compare_btn = QPushButton("Usporedi top 3")
        self.compare_btn.setObjectName("Primary")
        self.compare_btn.clicked.connect(lambda: on_compare([l.id for l in self._top[:3]]))
        head.addWidget(self.compare_btn)
        lay.addLayout(head)
        self.table = LapTable()
        self.table.lap_activated.connect(lambda _i: on_compare(self.table.selected_lap_ids()))
        lay.addWidget(self.table, 1)
        self._top = []

    def refresh(self):
        laps = self.db.laps(self.filters.track_value, self.filters.car_value, self.filters.valid_only.isChecked())
        valid = [l for l in laps if l.valid]
        best = min((l.lap_time_ms for l in valid), default=None)
        theo = analysis.theoretical_best(laps) if self.filters.track_value else None
        avg = analysis.average_lap(laps)
        cons = analysis.consistency(laps)

        best_lap = next((l for l in valid if l.lap_time_ms == best), None)
        self.c_best.set(fmt_lap(best), f"{pretty_name(best_lap.track)} · {pretty_name(best_lap.car)}"
                        if best_lap else "", theme.PURPLE if best else None)
        self.c_theo.set(fmt_lap(theo), f"{fmt_delta(theo - best)} s do najboljeg" if theo and best
                        else "odaberi stazu")
        self.c_avg.set(fmt_lap(avg), f"{fmt_delta(avg - best)} s od najboljeg" if avg and best else "")
        self.c_cons.set(f"±{cons:.3f}s" if cons is not None else "-", "std. devijacija vremena",
                        theme.GREEN if cons is not None and cons < 0.5 else None)
        self.c_laps.set(str(len(laps)), f"{len(valid)} validnih")

        self.chart.set_laps(laps)
        self._top = sorted(valid, key=lambda l: l.lap_time_ms)[:10]
        self.table.set_laps(self._top)
        self.compare_btn.setEnabled(len(self._top) >= 2)


class SessionsPage(QWidget):
    def __init__(self, db: Database, filters: Filters, on_compare):
        super().__init__()
        self.db, self.filters, self.on_compare = db, filters, on_compare
        self.sessions = []

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(1)
        lay.addWidget(splitter)

        # left: list of sessions
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 14, 0)
        ll.addWidget(_title("Sesije"))
        self.list = QTableWidget()
        self.list.setColumnCount(3)
        self.list.setHorizontalHeaderLabels(["Datum", "Staza / auto", "Najbolji"])
        self.list.verticalHeader().setVisible(False)
        self.list.verticalHeader().setDefaultSectionSize(44)
        self.list.setShowGrid(False)
        self.list.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.list.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.list.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.list.horizontalHeader().setStretchLastSection(True)
        self.list.itemSelectionChanged.connect(self._session_selected)
        ll.addWidget(self.list)
        splitter.addWidget(left)

        # right: details
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(14, 0, 0, 0)
        rl.setSpacing(14)
        head = QHBoxLayout()
        self.title = _title("Odaberi sesiju")
        head.addWidget(self.title)
        head.addStretch()
        self.delete_btn = QPushButton("Obriši sesiju")
        self.delete_btn.clicked.connect(self._delete)
        head.addWidget(self.delete_btn)
        self.compare_btn = QPushButton("Usporedi odabrane")
        self.compare_btn.setObjectName("Primary")
        self.compare_btn.setEnabled(False)
        self.compare_btn.clicked.connect(lambda: on_compare(self.table.selected_lap_ids()))
        head.addWidget(self.compare_btn)
        rl.addLayout(head)
        self.subtitle = _title("", "Dim")
        rl.addWidget(self.subtitle)

        cards = QHBoxLayout()
        cards.setSpacing(14)
        self.c_best = StatCard("Najbolji")
        self.c_theo = StatCard("Teoretski")
        self.c_avg = StatCard("Prosjek")
        self.c_cons = StatCard("Konzistentnost")
        for c in (self.c_best, self.c_theo, self.c_avg, self.c_cons):
            cards.addWidget(c)
        rl.addLayout(cards)

        frame = QFrame()
        frame.setObjectName("Card")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(8, 8, 8, 8)
        self.chart = LapTimesChart(170)
        fl.addWidget(self.chart)
        rl.addWidget(frame)

        self.table = LapTable(show_session_info=False)
        self.table.selection_changed_laps.connect(lambda ids: self.compare_btn.setEnabled(len(ids) >= 2))
        self.table.lap_activated.connect(lambda i: on_compare(self.table.selected_lap_ids()))
        rl.addWidget(self.table, 1)
        hint = _title("Označi više krugova (Ctrl / Shift + klik) pa klikni „Usporedi odabrane”.", "Dim")
        rl.addWidget(hint)
        splitter.addWidget(right)
        splitter.setSizes([430, 900])

    def refresh(self):
        selected = self._current_session_id()
        self.sessions = self.db.sessions(self.filters.track_value, self.filters.car_value)
        self.list.setSortingEnabled(False)
        self.list.setRowCount(len(self.sessions))
        for row, s in enumerate(self.sessions):
            items = [
                SortItem(f"{fmt_date(s.started_at)}\n{SESSION_TYPES.get(s.session_type, '?')}", s.started_at),
                SortItem(f"{pretty_name(s.track)}\n{pretty_name(s.car)}", s.track),
                SortItem(fmt_lap(s.best_lap_ms), s.best_lap_ms or 10 ** 9),
            ]
            items[1].setToolTip(f"{s.lap_count} krugova")
            items[2].setFont(theme_mono())
            items[2].setForeground(QColor(theme.PURPLE))
            for col, it in enumerate(items):
                it.setData(Qt.ItemDataRole.UserRole + 1, s.id)
                self.list.setItem(row, col, it)
        self.list.resizeRowsToContents()

        row = next((i for i, s in enumerate(self.sessions) if s.id == selected), 0 if self.sessions else -1)
        if row >= 0:
            self.list.selectRow(row)
            self._session_selected()
        else:
            self._show_session(None)

    def _current_session_id(self):
        rows = self.list.selectionModel().selectedRows() if self.list.selectionModel() else []
        if not rows:
            return None
        return self.list.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole + 1)

    def _session_selected(self):
        sid = self._current_session_id()
        self._show_session(next((s for s in self.sessions if s.id == sid), None))

    def _show_session(self, session):
        self.delete_btn.setEnabled(session is not None)
        if session is None:
            self.title.setText("Nema sesija")
            self.subtitle.setText("Odvozi par krugova u ACC-u i ovdje će se pojaviti.")
            self.table.set_laps([])
            self.chart.set_laps([])
            for c in (self.c_best, self.c_theo, self.c_avg, self.c_cons):
                c.set("-")
            return
        laps = self.db.laps_for_session(session.id)
        if self.filters.valid_only.isChecked():
            laps = [l for l in laps if l.valid]
        self.title.setText(f"{pretty_name(session.track)} — {SESSION_TYPES.get(session.session_type, '')}")
        self.subtitle.setText(f"{pretty_name(session.car)} · {fmt_date(session.started_at)} · "
                              f"{session.lap_count} krugova")
        best = session.best_lap_ms
        theo = analysis.theoretical_best(laps)
        avg = analysis.average_lap(laps)
        cons = analysis.consistency(laps)
        self.c_best.set(fmt_lap(best), "", theme.PURPLE if best else None)
        self.c_theo.set(fmt_lap(theo), f"{fmt_delta(theo - best)} s" if theo and best else "")
        self.c_avg.set(fmt_lap(avg), f"{fmt_delta(avg - best)} s" if avg and best else "")
        self.c_cons.set(f"±{cons:.3f}s" if cons is not None else "-")
        self.table.set_laps(laps)
        self.chart.set_laps(laps)

    def _delete(self):
        sid = self._current_session_id()
        if sid is None:
            return
        answer = QMessageBox.question(self, "Brisanje sesije",
                                      "Sigurno obrisati ovu sesiju i sve njene krugove?")
        if answer == QMessageBox.StandardButton.Yes:
            self.db.delete_session(sid)
            self.refresh()


class LapsPage(QWidget):
    def __init__(self, db: Database, filters: Filters, on_compare):
        super().__init__()
        self.db, self.filters = db, filters
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        head = QHBoxLayout()
        self.info = _title("", "Dim")
        head.addWidget(self.info)
        head.addStretch()
        self.compare_btn = QPushButton("Usporedi odabrane")
        self.compare_btn.setObjectName("Primary")
        self.compare_btn.setEnabled(False)
        self.compare_btn.clicked.connect(lambda: on_compare(self.table.selected_lap_ids()))
        head.addWidget(self.compare_btn)
        lay.addLayout(head)
        self.table = LapTable()
        self.table.selection_changed_laps.connect(self._selection)
        self.table.lap_activated.connect(lambda i: on_compare(self.table.selected_lap_ids()))
        lay.addWidget(self.table, 1)

    def _selection(self, ids):
        self.compare_btn.setEnabled(len(ids) >= 2)
        self.compare_btn.setText(f"Usporedi odabrane ({len(ids)})" if ids else "Usporedi odabrane")

    def refresh(self):
        laps = self.db.laps(self.filters.track_value, self.filters.car_value, self.filters.valid_only.isChecked())
        self.table.set_laps(laps)
        self.info.setText(f"{len(laps)} krugova, sortirano po vremenu. Klikni zaglavlje stupca za drugačije "
                          f"sortiranje, Ctrl/Shift + klik za odabir više krugova.")


class RecordsPage(QWidget):
    def __init__(self, db: Database, on_compare):
        super().__init__()
        self.db = db
        self.on_compare = on_compare
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(_title("Osobni rekordi za svaku kombinaciju staze i auta. "
                             "Dvoklik uspoređuje rekord sa sljedeća 2 najbolja kruga.", "Dim"))
        self.table = QTableWidget()
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSortingEnabled(True)
        self.table.itemDoubleClicked.connect(self._open)
        lay.addWidget(self.table, 1)

    def refresh(self):
        pbs = self.db.personal_bests()
        cols = ["Staza", "Auto", "Rekord", "Teoretski", "S1", "S2", "S3", "Krugova", "Postavljen"]
        self.table.setSortingEnabled(False)
        self.table.clear()
        self.table.setColumnCount(len(cols))
        self.table.setHorizontalHeaderLabels(cols)
        self.table.setRowCount(len(pbs))
        mono = theme_mono()
        for row, pb in enumerate(pbs):
            laps = self.db.laps(pb.track, pb.car)
            theo = analysis.theoretical_best(laps)
            items = [
                SortItem(pretty_name(pb.track)), SortItem(pretty_name(pb.car)),
                SortItem(fmt_lap(pb.lap_time_ms), pb.lap_time_ms),
                SortItem(fmt_lap(theo), theo or 0),
            ]
            for i in range(3):
                t = pb.sectors[i] if i < len(pb.sectors) else None
                items.append(SortItem(theme.fmt_sector(t), t or 0))
            items += [SortItem(str(len(laps)), len(laps)), SortItem(fmt_date(pb.recorded_at), pb.recorded_at)]
            items[2].setForeground(QColor(theme.PURPLE))
            for col, it in enumerate(items):
                it.setData(Qt.ItemDataRole.UserRole + 1, (pb.track, pb.car))
                if 2 <= col <= 6:
                    it.setFont(mono)
                self.table.setItem(row, col, it)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.table.setSortingEnabled(True)

    def _open(self, item):
        track, car = item.data(Qt.ItemDataRole.UserRole + 1)
        laps = [l for l in self.db.laps(track, car, valid_only=True)][:3]
        self.on_compare([l.id for l in laps])


def theme_mono() -> QFont:
    return QFont(theme.MONO)


# ---------------------------------------------------------------- window

class Dashboard(QMainWindow):
    PAGES = [
        ("overview", "Pregled", "Pregled"),
        ("sessions", "Sesije", "Sesije"),
        ("tracks", "Staze", "Staze"),
        ("laps", "Svi krugovi", "Svi krugovi"),
        ("compare", "Usporedba", "Usporedba krugova"),
        ("records", "Rekordi", "Osobni rekordi"),
    ]

    def __init__(self, db: Database, demo: bool = False):
        super().__init__()
        self.db = db
        self.setWindowTitle("ACC Tracker")
        self.resize(1400, 880)
        self.setMinimumSize(1100, 700)

        root = QWidget()
        self.setCentralWidget(root)
        rl = QHBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)

        # sidebar
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(10, 0, 10, 16)
        sl.setSpacing(4)
        title = QLabel("ACC <span style='color:%s'>Tracker</span>" % theme.ACCENT)
        title.setObjectName("AppTitle")
        sl.addWidget(title)
        sub = QLabel("Assetto Corsa Competizione")
        sub.setObjectName("AppSubtitle")
        sl.addWidget(sub)

        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        self.nav_buttons = {}
        for i, (key, label, _t) in enumerate(self.PAGES):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.nav.addButton(btn, i)
            self.nav_buttons[key] = btn
            sl.addWidget(btn)
        sl.addStretch()

        self.hud_button = QPushButton("HUD: uključen")
        self.hud_button.setCheckable(True)
        self.hud_button.setChecked(True)
        self.hud_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hud_button.toggled.connect(
            lambda on: self.hud_button.setText("HUD: uključen" if on else "HUD: isključen")
        )
        sl.addWidget(self.hud_button)
        sl.addSpacing(8)

        self.status = QLabel()
        self.status.setObjectName("StatusPill")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sl.addWidget(self.status)
        self.status_detail = QLabel("")
        self.status_detail.setObjectName("Dim")
        self.status_detail.setWordWrap(True)
        self.status_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sl.addWidget(self.status_detail)
        if demo:
            d = QLabel("DEMO NAČIN")
            d.setObjectName("Dim")
            d.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sl.addWidget(d)
        rl.addWidget(sidebar)

        # content
        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(28, 22, 22, 22)
        cl.setSpacing(16)
        header = QHBoxLayout()
        self.page_title = _title("", "PageTitle")
        header.addWidget(self.page_title)
        header.addStretch()
        self.filters = Filters(db, self.refresh)
        header.addWidget(self.filters)
        cl.addLayout(header)

        self.stack = QStackedWidget()
        self.compare = ComparePage(db)
        self.pages = {
            "overview": OverviewPage(db, self.filters, self.open_compare),
            "sessions": SessionsPage(db, self.filters, self.open_compare),
            "tracks": TracksPage(db, self.open_compare),
            "laps": LapsPage(db, self.filters, self.open_compare),
            "compare": self.compare,
            "records": RecordsPage(db, self.open_compare),
        }
        for key, _l, _t in self.PAGES:
            self.stack.addWidget(self.pages[key])
        cl.addWidget(self.stack, 1)
        rl.addWidget(content, 1)

        self.nav.idClicked.connect(self.show_page)
        self.set_live_status("off")
        self.show_page(0)

    def show_page(self, index: int):
        key, _label, title = self.PAGES[index]
        self.nav_buttons[key].setChecked(True)
        self.stack.setCurrentIndex(index)
        self.page_title.setText(title)
        self.filters.setVisible(key not in ("compare", "records", "tracks"))
        self._refresh_page(key)

    def _refresh_page(self, key: str):
        page = self.pages[key]
        if hasattr(page, "refresh"):
            page.refresh()

    def refresh(self):
        self.filters.reload()
        key = self.PAGES[self.stack.currentIndex()][0]
        self._refresh_page(key)

    def open_compare(self, lap_ids: list[int]):
        if len(lap_ids) < 2:
            QMessageBox.information(self, "Usporedba", "Odaberi barem 2 kruga za usporedbu.")
            return
        self.compare.load(lap_ids)
        self.show_page([p[0] for p in self.PAGES].index("compare"))

    def on_lap_saved(self, _lap):
        # don't rebuild the compare view while someone is looking at it
        if self.PAGES[self.stack.currentIndex()][0] != "compare":
            self.refresh()
        else:
            self.filters.reload()

    def set_live_status(self, state: str, detail: str = ""):
        styles = {
            "off": ("ACC nije pokrenut", theme.TEXT_DIM),
            "menu": ("ACC u izborniku", theme.YELLOW),
            "live": ("● Snimam", theme.GREEN),
            "pause": ("Pauza", theme.YELLOW),
        }
        text, color = styles.get(state, styles["off"])
        c = QColor(color)
        self.status.setText(text)
        self.status.setStyleSheet(
            f"color: {color}; background: rgba({c.red()},{c.green()},{c.blue()},40);"
        )
        self.status_detail.setText(detail)
