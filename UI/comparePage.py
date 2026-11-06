"""
Lap comparison - overlays telemetry of the selected laps on track position
and shows where time was won or lost.
"""
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QScrollArea, QTableWidget, QVBoxLayout, QWidget,
)

from core import analysis
from core.db import LAP_KIND_LABELS, Database, Lap
from UI import theme
from UI.theme import fmt_delta, fmt_lap, fmt_sector, pretty_name
from UI.trackMap import MODE_DELTA, TrackMapPanel
from UI.widgets import SortItem, fmt_date

MAX_LAPS = len(theme.LAP_COLORS)

pg.setConfigOptions(antialias=True, background=theme.SURFACE, foreground=theme.TEXT_DIM)

# (key, title, unit, height, scale)
CHARTS = [
    ("delta", "Delta vremena", "s", 170, 1),
    ("speed", "Brzina", "km/h", 230, 1),
    ("gas", "Gas", "%", 120, 100),
    ("brake", "Kočnica", "%", 120, 100),
    ("gear", "Brzina mjenjača", "", 110, 1),
    ("steer", "Volan", "", 120, 1),
]


class CompareCharts(pg.GraphicsLayoutWidget):
    def __init__(self):
        super().__init__()
        self.ci.setSpacing(6)
        self.plots = {}
        self._lines = []
        self._data = []  # (lap label, color, resampled)
        self.hover_label = None

        first = None
        for row, (key, title, unit, height, _scale) in enumerate(CHARTS):
            plot = self.addPlot(row=row, col=0)
            plot.setTitle(f"<span style='color:{theme.TEXT};font-size:11pt'>{title}</span>"
                          + (f"<span style='color:{theme.TEXT_DIM}'>  {unit}</span>" if unit else ""),
                          justify="left")
            plot.showGrid(x=True, y=True, alpha=0.12)
            plot.setMouseEnabled(x=True, y=False)
            plot.setMenuEnabled(False)
            plot.hideButtons()
            plot.getAxis("left").setWidth(48)
            plot.setFixedHeight(height)
            plot.layout.setContentsMargins(0, 0, 8, 0)
            if first is None:
                first = plot
            else:
                plot.setXLink(first)
            if key != CHARTS[-1][0]:
                plot.getAxis("bottom").setStyle(showValues=False)
            else:
                plot.setLabel("bottom", "Pozicija na stazi", units="%")
            line = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen(theme.TEXT_DIM, width=1))
            plot.addItem(line, ignoreBounds=True)
            self._lines.append(line)
            self.plots[key] = plot

        self.plots["delta"].addLine(y=0, pen=pg.mkPen(theme.BORDER, width=1))
        self.scene().sigMouseMoved.connect(self._mouse_moved)

    def set_laps(self, data: list[tuple[str, str, dict]], reference: dict):
        self._data = data
        for plot in self.plots.values():
            for item in list(plot.listDataItems()):
                plot.removeItem(item)

        for label, color, res in data:
            x = res["pos"] * 100
            pen = pg.mkPen(color, width=1.6)
            for key, _title, _unit, _h, scale in CHARTS:
                if key == "delta":
                    y = analysis.time_delta(res, reference)
                    self.plots[key].plot(x, y, pen=pen)
                elif key in res:
                    y = res[key] * scale
                    self.plots[key].plot(x, y, pen=pen, stepMode=None)
        self.plots["delta"].enableAutoRange()
        self.plots["speed"].setXRange(0, 100, padding=0.01)

    def _mouse_moved(self, pos):
        for plot in self.plots.values():
            if plot.sceneBoundingRect().contains(pos):
                x = plot.vb.mapSceneToView(pos).x()
                for line in self._lines:
                    line.setPos(x)
                if self.hover_label is not None:
                    self.hover_label(x)
                return

    def values_at(self, x_pct: float) -> list[tuple[str, str, dict]]:
        out = []
        for label, color, res in self._data:
            i = int(np.clip(round(x_pct / 100 * (len(res["pos"]) - 1)), 0, len(res["pos"]) - 1))
            out.append((label, color, {k: float(v[i]) for k, v in res.items()}))
        return out


def _dim(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("Dim")
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.RichText)
    return label


class CornerRow(QFrame):
    """One corner in the coaching list - time lost and what to do better."""

    def __init__(self, rep: analysis.CornerReport, on_click):
        super().__init__()
        self.rep = rep
        self.on_click = on_click
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lost = rep.time_lost
        color = theme.RED if lost > 0.05 else theme.YELLOW if lost > 0.01 else theme.GREEN
        self.setStyleSheet(f"CornerRow {{ background: {theme.SURFACE_2}; border-radius: 8px; "
                           f"border-left: 3px solid {color}; }} CornerRow:hover {{ background: #262b35; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(2)
        head = QLabel(
            f"<b>Zavoj {rep.corner.number}</b> &nbsp;<span style='color:{theme.TEXT_DIM}'>"
            f"{rep.corner.min_speed:.0f} km/h</span>"
            f"<span style='float:right'> &nbsp; <span style='color:{color};font-family:{theme.MONO}'>"
            f"{lost:+.3f} s</span></span>"
        )
        head.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(head)
        tips = rep.tips() if lost > 0.01 else []
        if lost <= 0.01:
            text = "brži ili jednak referenci 👍"
        else:
            text = " · ".join(tips)
        if text:
            lay.addWidget(_dim(text))

    def mousePressEvent(self, event):
        self.on_click(self.rep)
        super().mousePressEvent(event)


class ComparePage(QWidget):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.laps: list[Lap] = []
        self.resampled = []
        self.focus = 1          # index of the lap we analyse against the reference (laps[0])
        self.reports = []       # corner reports of the focused lap

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)

        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 12, 12)
        lay.setSpacing(14)

        self.empty = QLabel(
            "Odaberi 2 ili više krugova u tablici (Ctrl/Shift + klik) i klikni „Usporedi odabrane”.\n"
            "Najbrži krug se uzima kao referenca."
        )
        self.empty.setObjectName("Dim")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setMinimumHeight(300)
        lay.addWidget(self.empty)

        self.content = QWidget()
        clay = QVBoxLayout(self.content)
        clay.setContentsMargins(0, 0, 0, 0)
        clay.setSpacing(14)
        lay.addWidget(self.content)

        # verdict + where the time went
        top = QHBoxLayout()
        top.setSpacing(14)
        verdict_frame, self.verdict = self._card()
        zones_frame, self.zones = self._card()
        top.addWidget(verdict_frame, 3)
        top.addWidget(zones_frame, 2)
        clay.addLayout(top)

        # which lap to analyse when more than 2 are compared
        pick = QHBoxLayout()
        self.focus_label = QLabel("Analiziraj krug:")
        pick.addWidget(self.focus_label)
        self.focus_combo = QComboBox()
        self.focus_combo.currentIndexChanged.connect(self._focus_changed)
        pick.addWidget(self.focus_combo)
        pick.addWidget(_dim("u odnosu na najbrži (referentni) krug"))
        pick.addStretch()
        clay.addLayout(pick)

        # racing line map + corner by corner coaching
        line_row = QHBoxLayout()
        line_row.setSpacing(14)
        self.map_panel = TrackMapPanel("Linija vožnje")
        self.map_panel.map.setMinimumHeight(520)
        self.map_panel.map.hovered.connect(self._map_hovered)
        line_row.addWidget(self.map_panel, 3)

        coach_frame = QFrame()
        coach_frame.setObjectName("Card")
        cl = QVBoxLayout(coach_frame)
        cl.setContentsMargins(16, 12, 16, 12)
        title = QLabel("Zavoj po zavoj")
        title.setObjectName("SectionTitle")
        cl.addWidget(title)
        cl.addWidget(_dim("Klikni zavoj da ga vidiš na karti i grafovima."))
        self.corner_list = QVBoxLayout()
        self.corner_list.setSpacing(6)
        cl.addLayout(self.corner_list)
        cl.addStretch()
        line_row.addWidget(coach_frame, 2)
        clay.addLayout(line_row)

        # sector table
        title = QLabel("Sektori")
        title.setObjectName("SectionTitle")
        clay.addWidget(title)
        self.table = QTableWidget()
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.verticalHeader().setDefaultSectionSize(34)
        clay.addWidget(self.table)

        # charts
        head = QHBoxLayout()
        title = QLabel("Telemetrija")
        title.setObjectName("SectionTitle")
        head.addWidget(title)
        head.addStretch()
        self.hover = QLabel("")
        self.hover.setObjectName("Dim")
        self.hover.setTextFormat(Qt.TextFormat.RichText)
        head.addWidget(self.hover)
        clay.addLayout(head)

        chart_frame = QFrame()
        chart_frame.setObjectName("Card")
        fl = QVBoxLayout(chart_frame)
        fl.setContentsMargins(8, 8, 8, 8)
        self.charts = CompareCharts()
        self.charts.hover_label = self._chart_hovered
        self.charts.setMinimumHeight(sum(c[3] for c in CHARTS) + 80)
        fl.addWidget(self.charts)
        hint = QLabel("Kotačić miša = zoom, povuci = pomicanje, dvoklik = reset")
        hint.setObjectName("Dim")
        fl.addWidget(hint)
        self.charts.scene().sigMouseClicked.connect(self._chart_clicked)
        clay.addWidget(chart_frame)

        self.content.hide()

    def _card(self) -> tuple[QFrame, QLabel]:
        frame = QFrame()
        frame.setObjectName("Card")
        l = QVBoxLayout(frame)
        l.setContentsMargins(18, 14, 18, 14)
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        l.addWidget(label)
        return frame, label

    def _chart_clicked(self, ev):
        if ev.double():
            for plot in self.charts.plots.values():
                plot.enableAutoRange(axis="y")
            self.charts.plots["speed"].setXRange(0, 100, padding=0.01)

    # ---------- loading ----------

    def load(self, lap_ids: list[int]):
        laps = [self.db.lap(i) for i in lap_ids[:MAX_LAPS]]
        laps = [l for l in laps if l is not None and l.telemetry]
        laps.sort(key=lambda l: (not l.valid, l.lap_time_ms))
        self.laps = laps

        if len(laps) < 2:
            self.content.hide()
            self.empty.show()
            return

        self.empty.hide()
        self.content.show()

        self.resampled = [analysis.resample(l.telemetry) for l in laps]
        reference = self.resampled[0]
        data = [(self._lap_label(l), theme.LAP_COLORS[i], r) for i, (l, r) in enumerate(zip(laps, self.resampled))]
        self.charts.set_laps(data, reference)

        self.focus_combo.blockSignals(True)
        self.focus_combo.clear()
        for i, lap in enumerate(laps[1:], start=1):
            self.focus_combo.addItem(f"{self._lap_label(lap)}  ({fmt_delta(lap.lap_time_ms - laps[0].lap_time_ms)} s)", i)
        self.focus_combo.blockSignals(False)
        multi = len(laps) > 2
        self.focus_combo.setVisible(multi)
        self.focus_label.setVisible(multi)
        self.focus = 1

        self._fill_verdict()
        self._fill_table()
        self._analyse_focus()

    def _focus_changed(self):
        if self.focus_combo.currentData() is not None:
            self.focus = self.focus_combo.currentData()
            self._analyse_focus()

    def _analyse_focus(self):
        ref, lap = self.resampled[0], self.resampled[self.focus]
        self.reports = analysis.compare_corners(lap, ref)
        self._fill_zones()
        self._fill_corner_list()

        # map: reference first, analysed lap second (the delta colouring uses that one)
        order = [0, self.focus] + [i for i in range(1, len(self.laps)) if i != self.focus]
        data = [(self._lap_label(self.laps[i]), theme.LAP_COLORS[i], self.resampled[i]) for i in order]
        self.map_panel.set_laps(data, self.reports, mode=MODE_DELTA)

    def _fill_corner_list(self):
        while self.corner_list.count():
            w = self.corner_list.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        if not self.reports:
            self.corner_list.addWidget(_dim("Nisu pronađeni zavoji (premalo podataka)."))
            return
        color = theme.LAP_COLORS[self.focus]
        self.corner_list.addWidget(_dim(
            f"<span style='color:{color}'>Krug {self.laps[self.focus].lap_number}</span> u odnosu na "
            f"<span style='color:{theme.LAP_COLORS[0]}'>krug {self.laps[0].lap_number}</span>, "
            f"sortirano po izgubljenom vremenu"))
        for rep in sorted(self.reports, key=lambda r: -r.time_lost):
            self.corner_list.addWidget(CornerRow(rep, self._corner_clicked))

    def _corner_clicked(self, rep):
        c = rep.corner
        self.map_panel.map.zoom_to(c.apex)
        n = len(self.resampled[0]["pos"]) - 1
        a, b = max(c.start - 40, 0) / n * 100, min(c.end + 40, n) / n * 100
        self.charts.plots["speed"].setXRange(a, b, padding=0)
        for plot in self.charts.plots.values():
            plot.enableAutoRange(axis="y")
        self._chart_hovered(c.apex / n * 100, move_lines=True)

    def _map_hovered(self, pct: float):
        self._chart_hovered(pct, move_lines=True, from_map=True)

    def _chart_hovered(self, pct: float, move_lines: bool = False, from_map: bool = False):
        if move_lines:
            for line in self.charts._lines:
                line.setPos(pct)
        if not from_map:
            self.map_panel.map.set_cursor(pct)
        self._update_hover(pct)

    @staticmethod
    def _lap_label(lap: Lap) -> str:
        return f"Krug {lap.lap_number} · {fmt_date(lap.recorded_at, False)}"

    def _fill_verdict(self):
        best = self.laps[0]
        lines = [
            f"<div style='color:{theme.TEXT_DIM};font-size:11px'>NAJBOLJI KRUG</div>",
            f"<div style='font-size:24px;font-weight:700;color:{theme.PURPLE};font-family:{theme.MONO}'>"
            f"{fmt_lap(best.lap_time_ms)}</div>",
            f"<div style='margin-bottom:10px'>{self._lap_label(best)} · {pretty_name(best.track)} · "
            f"{pretty_name(best.car)}</div>",
        ]
        tracks = {l.track for l in self.laps}
        if len(tracks) > 1:
            lines.append(f"<div style='color:{theme.YELLOW}'>⚠ Krugovi su s različitih staza, "
                         f"usporedba telemetrije nema puno smisla.</div>")
        for i, lap in enumerate(self.laps):
            color = theme.LAP_COLORS[i]
            diff = "referenca" if i == 0 else fmt_delta(lap.lap_time_ms - best.lap_time_ms) + " s"
            extra = []
            if lap.kind in LAP_KIND_LABELS:
                extra.append(f"<span style='color:{theme.YELLOW}'>{LAP_KIND_LABELS[lap.kind].lower()} krug</span>")
            elif not lap.valid:
                extra.append(f"<span style='color:{theme.RED}'>nevalidan</span>")
            if lap.battle_pct >= 5:
                extra.append(f"<span style='color:{theme.ACCENT}'>borba {lap.battle_pct:.0f}%</span>")
            lines.append(
                f"<div style='margin-top:4px'><span style='color:{color};font-size:16px'>━━</span>&nbsp; "
                f"<b>{self._lap_label(lap)}</b> &nbsp;<span style='font-family:{theme.MONO}'>"
                f"{fmt_lap(lap.lap_time_ms)}</span> &nbsp;<span style='color:{theme.TEXT_DIM}'>{diff}</span>"
                f"{' &nbsp;' + ' · '.join(extra) if extra else ''}</div>"
            )
        self.verdict.setText("".join(lines))

    def _fill_zones(self):
        if self.reports:
            self._fill_corner_summary()
            return
        ref, second = self.resampled[0], self.resampled[self.focus]
        delta = analysis.time_delta(second, ref)
        zones = analysis.gain_loss_zones(delta)
        lost = [z for z in zones if z[2] > 0.01][:4]
        gained = [z for z in reversed(zones) if z[2] < -0.01][:3]

        html = [f"<div style='color:{theme.TEXT_DIM};font-size:11px'>GDJE "
                f"<span style='color:{theme.LAP_COLORS[self.focus]}'>KRUG {self.laps[self.focus].lap_number}</span> "
                f"GUBI VRIJEME</div>"]
        if not lost:
            html.append("<div>Nigdje značajno.</div>")
        for a, b, s in lost:
            html.append(f"<div style='margin-top:4px'><span style='color:{theme.RED};font-family:{theme.MONO}'>"
                        f"+{s:.3f}s</span> &nbsp;na {a * 100:.0f}–{b * 100:.0f}% staze "
                        f"{self._zone_hint(a, b)}</div>")
        if gained:
            html.append(f"<div style='color:{theme.TEXT_DIM};font-size:11px;margin-top:10px'>GDJE JE BRŽI</div>")
            for a, b, s in gained:
                html.append(f"<div style='margin-top:4px'><span style='color:{theme.GREEN};"
                            f"font-family:{theme.MONO}'>{s:.3f}s</span> &nbsp;na {a * 100:.0f}–{b * 100:.0f}%"
                            f" staze</div>")
        self.zones.setText("".join(html))

    def _fill_corner_summary(self):
        focus = self.laps[self.focus]
        total = (focus.lap_time_ms - self.laps[0].lap_time_ms) / 1000
        worst = [r for r in sorted(self.reports, key=lambda r: -r.time_lost) if r.time_lost > 0.01][:3]
        html = [f"<div style='color:{theme.TEXT_DIM};font-size:11px'>GDJE "
                f"<span style='color:{theme.LAP_COLORS[self.focus]}'>KRUG {focus.lap_number}</span> "
                f"GUBI VRIJEME &nbsp;({total:+.3f} s ukupno)</div>"]
        if not worst:
            html.append("<div style='margin-top:6px'>Nigdje značajno – krug je jednako dobar kao referenca.</div>")
        for r in worst:
            tips = r.tips()
            html.append(
                f"<div style='margin-top:8px'><span style='color:{theme.RED};font-family:{theme.MONO}'>"
                f"{r.time_lost:+.3f}s</span> &nbsp;<b>Zavoj {r.corner.number}</b></div>"
                f"<div style='color:{theme.TEXT_DIM}'>{tips[0] if tips else ''}</div>"
            )
        if worst:
            potential = sum(r.time_lost for r in worst)
            what = "ovaj zavoj" if len(worst) == 1 else f"ova {len(worst)} zavoja"
            html.append(f"<div style='margin-top:10px;color:{theme.GREEN}'>Ako popraviš {what}, "
                        f"dobivaš do {potential:.2f} s po krugu.</div>")
        self.zones.setText("".join(html))

    def _zone_hint(self, a: float, b: float) -> str:
        """Short reason why the second lap was slower in that zone."""
        ref, other = self.resampled[0], self.resampled[self.focus]
        n = len(ref["pos"])
        sl = slice(int(a * (n - 1)), int(b * (n - 1)) + 1)
        min_ref, min_other = ref["speed"][sl].min(), other["speed"][sl].min()
        brake_ref, brake_other = (ref["brake"][sl] > 0.1).sum(), (other["brake"][sl] > 0.1).sum()
        if min_other < min_ref - 3:
            return f"<span style='color:{theme.TEXT_DIM}'>(sporije kroz zavoj, -{min_ref - min_other:.0f} km/h)</span>"
        if brake_other > brake_ref * 1.2 + 2:
            return f"<span style='color:{theme.TEXT_DIM}'>(ranije / duže kočenje)</span>"
        gas_ref, gas_other = ref["gas"][sl].mean(), other["gas"][sl].mean()
        if gas_other < gas_ref - 0.05:
            return f"<span style='color:{theme.TEXT_DIM}'>(manje gasa na izlazu)</span>"
        return ""

    def _fill_table(self):
        sector_count = max(len(l.sectors) for l in self.laps)
        cols = ["", "Krug"] + [f"S{i + 1}" for i in range(sector_count)] + ["Vrijeme", "Δ", "V max", "Gorivo"]
        self.table.clear()
        self.table.setColumnCount(len(cols))
        self.table.setHorizontalHeaderLabels(cols)
        self.table.setRowCount(len(self.laps))

        best_sec = []
        for i in range(sector_count):
            vals = [l.sectors[i] for l in self.laps if i < len(l.sectors)]
            best_sec.append(min(vals) if vals else None)
        mono = QFont(theme.MONO)
        best = self.laps[0].lap_time_ms

        for row, lap in enumerate(self.laps):
            swatch = SortItem("━━")
            swatch.setForeground(QColor(theme.LAP_COLORS[row]))
            items = [swatch, SortItem(self._lap_label(lap))]
            for i in range(sector_count):
                t = lap.sectors[i] if i < len(lap.sectors) else None
                item = SortItem(fmt_sector(t))
                if t is not None and t == best_sec[i]:
                    item.setForeground(QColor(theme.PURPLE))
                elif t is not None and best_sec[i]:
                    item.setText(f"{fmt_sector(t)}  ({fmt_delta(t - best_sec[i])})")
                items.append(item)
            items += [
                SortItem(fmt_lap(lap.lap_time_ms)),
                SortItem("—" if row == 0 else fmt_delta(lap.lap_time_ms - best)),
                SortItem(f"{lap.max_speed:.0f} km/h"),
                SortItem(f"{lap.fuel_used:.2f} L"),
            ]
            if row == 0:
                items[2 + sector_count].setForeground(QColor(theme.PURPLE))
            for col, item in enumerate(items):
                if col >= 2:
                    item.setFont(mono)
                self.table.setItem(row, col, item)

        # theoretical best from these laps
        if all(b is not None for b in best_sec) and len({len(l.sectors) for l in self.laps}) == 1:
            self.table.setRowCount(len(self.laps) + 1)
            r = len(self.laps)
            items = [SortItem(""), SortItem("Teoretski najbolji")]
            items += [SortItem(fmt_sector(b)) for b in best_sec]
            theo = sum(best_sec)
            items += [SortItem(fmt_lap(theo)), SortItem(fmt_delta(theo - best)), SortItem(""), SortItem("")]
            for col, item in enumerate(items):
                item.setForeground(QColor(theme.TEXT_DIM))
                if col >= 2:
                    item.setFont(mono)
                self.table.setItem(r, col, item)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.table.setFixedHeight(40 + 34 * self.table.rowCount())

    def _update_hover(self, x_pct: float):
        if not self.laps:
            return
        parts = [f"<span style='color:{theme.TEXT}'>{x_pct:.1f}%</span>"]
        ref_t = None
        for label, color, v in self.charts.values_at(x_pct):
            if ref_t is None:
                ref_t = v["t"]
                d = ""
            else:
                d = f" {fmt_delta(v['t'] - ref_t)}"
            parts.append(
                f"<span style='color:{color}'>■</span> {v['speed']:.0f} km/h · G{int(round(v['gear']))}"
                f"<span style='color:{theme.TEXT_DIM}'>{d}</span>"
            )
        self.hover.setText(" &nbsp; ".join(parts))
