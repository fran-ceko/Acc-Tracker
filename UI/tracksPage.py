"""
Everything about one track - record line on the map, records per car and
the corners where you lose the most time on average compared to your record.
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QScrollArea, QTableWidget, QVBoxLayout, QWidget,
)

from core import analysis
from core.db import Database, Lap
from UI import theme
from UI.theme import fmt_delta, fmt_lap, pretty_name
from UI.comparePage import CornerRow
from UI.trackMap import MODE_SPEED, TrackMapPanel
from UI.widgets import SortItem, StatCard, fmt_date

# how many recent laps are used for the "where do I lose time" table
LAPS_FOR_AVERAGE = 30


def _label(text: str, obj: str = "Dim") -> QLabel:
    label = QLabel(text)
    label.setObjectName(obj)
    label.setWordWrap(True)
    return label


def _table() -> QTableWidget:
    t = QTableWidget()
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(34)
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    t.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return t


def average_corner_losses(record: dict, laps: list[dict]) -> list[analysis.CornerReport]:
    """Average every corner over many laps against the record lap."""
    corners = analysis.find_corners(record)
    all_reports = [analysis.compare_corners(lap, record, corners) for lap in laps]
    if not all_reports:
        return []

    def avg(values):
        values = [v for v in values if v is not None]
        return sum(values) / len(values) if values else None

    result = []
    for i, c in enumerate(corners):
        reps = [r[i] for r in all_reports]
        result.append(analysis.CornerReport(
            corner=c,
            time_lost=avg([r.time_lost for r in reps]),
            min_speed_diff=avg([r.min_speed_diff for r in reps]),
            brake_diff_m=avg([r.brake_diff_m for r in reps]),
            throttle_diff_m=avg([r.throttle_diff_m for r in reps]),
            apex_offset_m=avg([r.apex_offset_m for r in reps]),
            entry_offset_m=avg([r.entry_offset_m for r in reps]),
        ))
    return result


class TracksPage(QWidget):
    def __init__(self, db: Database, on_compare):
        super().__init__()
        self.db = db
        self.on_compare = on_compare
        self.track = None
        self.top_laps: list[Lap] = []

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(18)

        # ---- left: list of tracks
        left = QVBoxLayout()
        left.setSpacing(8)
        self.list = QListWidget()
        self.list.setFixedWidth(260)
        self.list.setStyleSheet(
            f"QListWidget {{ background: {theme.SURFACE}; border: 1px solid {theme.BORDER}; border-radius: 10px;"
            f" padding: 6px; }}"
            f"QListWidget::item {{ padding: 10px; border-radius: 8px; margin-bottom: 2px; }}"
            f"QListWidget::item:selected {{ background: {theme.SURFACE_2}; color: {theme.TEXT};"
            f" border-left: 3px solid {theme.ACCENT}; }}"
            f"QListWidget::item:hover {{ background: {theme.SURFACE_2}; }}"
        )
        self.list.currentItemChanged.connect(self._track_selected)
        left.addWidget(self.list)
        lay.addLayout(left)

        # ---- right: details in a scroll area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        scroll.setWidget(body)
        rl = QVBoxLayout(body)
        rl.setContentsMargins(0, 0, 12, 12)
        rl.setSpacing(14)
        lay.addWidget(scroll, 1)

        head = QHBoxLayout()
        self.title = _label("", "SectionTitle")
        self.title.setStyleSheet("font-size: 20px;")
        head.addWidget(self.title)
        head.addStretch()
        head.addWidget(QLabel("Auto"))
        self.car = QComboBox()
        self.car.currentIndexChanged.connect(self._show)
        head.addWidget(self.car)
        self.compare_btn = QPushButton("Usporedi 3 najbolja")
        self.compare_btn.setObjectName("Primary")
        self.compare_btn.clicked.connect(lambda: self.on_compare([l.id for l in self.top_laps[:3]]))
        head.addWidget(self.compare_btn)
        rl.addLayout(head)

        cards = QHBoxLayout()
        cards.setSpacing(14)
        self.c_best = StatCard("Rekord")
        self.c_theo = StatCard("Teoretski najbolji")
        self.c_avg = StatCard("Prosjek")
        self.c_laps = StatCard("Krugova")
        for c in (self.c_best, self.c_theo, self.c_avg, self.c_laps):
            cards.addWidget(c)
        rl.addLayout(cards)

        row = QHBoxLayout()
        row.setSpacing(14)
        self.map_panel = TrackMapPanel("Rekordna linija", allow_delta=False)
        self.map_panel.map.setMinimumHeight(480)
        row.addWidget(self.map_panel, 3)

        corners = QFrame()
        corners.setObjectName("Card")
        cl = QVBoxLayout(corners)
        cl.setContentsMargins(16, 12, 16, 12)
        cl.addWidget(_label("Gdje u prosjeku gubiš", "SectionTitle"))
        self.corner_info = _label("")
        cl.addWidget(self.corner_info)
        self.corner_list = QVBoxLayout()
        self.corner_list.setSpacing(6)
        cl.addLayout(self.corner_list)
        cl.addStretch()
        row.addWidget(corners, 2)
        rl.addLayout(row)

        rl.addWidget(_label("Rekordi po autima", "SectionTitle"))
        self.cars_table = _table()
        self.cars_table.itemDoubleClicked.connect(self._car_double_clicked)
        rl.addWidget(self.cars_table)

        self.empty = _label("Još nema odvoženih krugova. Kad odvoziš par krugova u ACC-u, "
                            "ovdje će se pojaviti svaka staza na kojoj si vozio.")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        rl.addWidget(self.empty)
        self._corner_reports = []

    # ---------- data ----------

    def refresh(self):
        current = self.track
        self.list.blockSignals(True)
        self.list.clear()
        bests = {}
        for pb in self.db.personal_bests():
            if pb.track not in bests or pb.lap_time_ms < bests[pb.track].lap_time_ms:
                bests[pb.track] = pb
        for track in self.db.tracks():
            laps = self.db.laps(track)
            if not laps:
                continue
            best = bests.get(track)
            item = QListWidgetItem(f"{pretty_name(track)}\n{len(laps)} krugova · "
                                   f"{fmt_lap(best.lap_time_ms) if best else '-'}")
            item.setData(Qt.ItemDataRole.UserRole, track)
            self.list.addItem(item)
        self.list.blockSignals(False)

        has_tracks = self.list.count() > 0
        self.empty.setVisible(not has_tracks)
        for w in (self.title, self.car, self.compare_btn, self.map_panel, self.cars_table):
            w.setVisible(has_tracks)
        if not has_tracks:
            self.track = None
            return

        row = 0
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.ItemDataRole.UserRole) == current:
                row = i
        self.list.setCurrentRow(row)
        self._track_selected()

    def _track_selected(self, *_):
        item = self.list.currentItem()
        if item is None:
            return
        self.track = item.data(Qt.ItemDataRole.UserRole)
        self.title.setText(pretty_name(self.track))

        # cars driven here, the one with the most laps first
        laps = self.db.laps(self.track)
        counts = {}
        for l in laps:
            counts[l.car] = counts.get(l.car, 0) + 1
        current = self.car.currentData()
        self.car.blockSignals(True)
        self.car.clear()
        for car in sorted(counts, key=lambda c: -counts[c]):
            self.car.addItem(pretty_name(car), car)
        idx = self.car.findData(current)
        self.car.setCurrentIndex(max(idx, 0))
        self.car.blockSignals(False)

        self._fill_cars_table(laps)
        self._show()

    def _show(self):
        car = self.car.currentData()
        if not self.track or not car:
            return
        laps = self.db.laps(self.track, car)
        valid = sorted([l for l in laps if l.valid], key=lambda l: l.lap_time_ms)
        self.top_laps = valid

        best = valid[0].lap_time_ms if valid else None
        theo = analysis.theoretical_best(laps)
        avg = analysis.average_lap(laps)
        self.c_best.set(fmt_lap(best), fmt_date(valid[0].recorded_at) if valid else "", theme.PURPLE if best else None)
        self.c_theo.set(fmt_lap(theo), f"{fmt_delta(theo - best)} s do rekorda" if theo and best else "")
        self.c_avg.set(fmt_lap(avg), f"{fmt_delta(avg - best)} s od rekorda" if avg and best else "")
        self.c_laps.set(str(len(laps)), f"{len(valid)} validnih")
        self.compare_btn.setEnabled(len(valid) >= 2)

        # map: record lap + next two best, record first
        full = [self.db.lap(l.id) for l in valid[:3]]
        resampled = [analysis.resample(l.telemetry) for l in full if l.telemetry]
        data = [(f"Krug {l.lap_number}", theme.LAP_COLORS[i], r) for i, (l, r) in enumerate(zip(full, resampled))]

        self._corner_reports = []
        if resampled:
            recent = sorted(valid[1:], key=lambda l: l.recorded_at, reverse=True)[:LAPS_FOR_AVERAGE]
            others = []
            for l in recent:
                lap = self.db.lap(l.id)
                if lap and lap.telemetry:
                    others.append(analysis.resample(lap.telemetry))
            self._corner_reports = average_corner_losses(resampled[0], others)
            self.corner_info.setText(
                f"Prosjek zadnjih {len(others)} validnih krugova u odnosu na tvoj rekord. "
                f"Klikni zavoj da ga vidiš na karti."
                if others else "Treba barem 2 validna kruga za usporedbu."
            )
        self.map_panel.set_laps(data, self._corner_reports, mode=MODE_SPEED)
        self._fill_corner_list()

    def _fill_corner_list(self):
        while self.corner_list.count():
            w = self.corner_list.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        for r in sorted(self._corner_reports, key=lambda r: -r.time_lost):
            self.corner_list.addWidget(CornerRow(r, self._corner_clicked))

    def _fill_cars_table(self, laps: list[Lap]):
        by_car = {}
        for l in laps:
            by_car.setdefault(l.car, []).append(l)
        cols = ["Auto", "Rekord", "Teoretski", "Prosjek", "Krugova", "Zadnji put"]
        t = self.cars_table
        t.setSortingEnabled(False)
        t.clear()
        t.setColumnCount(len(cols))
        t.setHorizontalHeaderLabels(cols)
        t.setRowCount(len(by_car))
        mono = QFont(theme.MONO)
        for row, (car, car_laps) in enumerate(sorted(by_car.items())):
            valid = [l.lap_time_ms for l in car_laps if l.valid]
            best = min(valid) if valid else None
            theo = analysis.theoretical_best(car_laps)
            avg = analysis.average_lap(car_laps)
            last = max(l.recorded_at for l in car_laps)
            items = [
                SortItem(pretty_name(car)),
                SortItem(fmt_lap(best), best or 10 ** 9),
                SortItem(fmt_lap(theo), theo or 10 ** 9),
                SortItem(fmt_lap(avg), avg or 10 ** 9),
                SortItem(str(len(car_laps)), len(car_laps)),
                SortItem(fmt_date(last), last),
            ]
            items[1].setForeground(QColor(theme.PURPLE))
            for col, it in enumerate(items):
                if 1 <= col <= 3:
                    it.setFont(mono)
                it.setData(Qt.ItemDataRole.UserRole + 1, car)
                t.setItem(row, col, it)
        header = t.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        t.setSortingEnabled(True)
        t.setFixedHeight(44 + 34 * max(len(by_car), 1))

    def _corner_clicked(self, rep: analysis.CornerReport):
        self.map_panel.map.zoom_to(rep.corner.apex)

    def _car_double_clicked(self, item):
        idx = self.car.findData(item.data(Qt.ItemDataRole.UserRole + 1))
        if idx >= 0:
            self.car.setCurrentIndex(idx)
