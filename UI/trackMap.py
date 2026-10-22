"""
Track map with the driven racing lines drawn on it.
Lines can be shown per lap, coloured by speed or coloured by where
time is gained / lost against the reference lap.
"""
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from core import analysis
from UI import theme

MODE_LAPS = "laps"
MODE_SPEED = "speed"
MODE_DELTA = "delta"

SPEED_CMAP = pg.ColorMap([0.0, 0.35, 0.7, 1.0], [QColor("#4ea8ff"), QColor("#2fd27a"),
                                                  QColor("#f2c94c"), QColor("#ff5c5c")])
# real ACC tracks are ~10-15 m wide, we don't know the exact width so use an average
TRACK_HALF_WIDTH_M = 6.0
LABEL_OFFSET_M = 40.0

DELTA_CMAP = pg.ColorMap([0.0, 0.5, 1.0], [QColor(theme.GREEN), QColor("#5a6070"), QColor(theme.RED)])


class TrackMap(pg.PlotWidget):
    hovered = Signal(float)   # position on track in %

    def __init__(self):
        super().__init__()
        self.setAspectLocked(True)
        self.hideAxis("left")
        self.hideAxis("bottom")
        self.setMenuEnabled(False)
        self.hideButtons()
        self.setMinimumHeight(420)
        self.mirror = QSettings("AccTracker", "AccTracker").value("map_mirror", False, type=bool)

        self._laps = []        # (label, color, resampled)
        self._reports = []
        self._mode = MODE_LAPS
        self._ref_xy = None
        self._cursor = pg.ScatterPlotItem(size=11, pen=pg.mkPen("white", width=1.5))
        self._cursor.setZValue(20)
        self.scene().sigMouseMoved.connect(self._mouse_moved)
        self.scene().sigMouseClicked.connect(self._clicked)

    def _xy(self, res: dict):
        x, z = res["x"], res["z"]
        return (-x if self.mirror else x), z

    def set_mirror(self, on: bool):
        self.mirror = on
        QSettings("AccTracker", "AccTracker").setValue("map_mirror", on)
        self._redraw()

    def set_laps(self, laps: list[tuple[str, str, dict]], reports: list | None = None):
        self._laps = [l for l in laps if analysis.has_line(l[2])]
        self._reports = reports or []
        self._redraw()
        self.reset_view()

    def set_mode(self, mode: str):
        self._mode = mode
        self._redraw()

    @property
    def has_data(self) -> bool:
        return bool(self._laps)

    # ---------- drawing ----------

    def _redraw(self):
        self.clear()
        if not self._laps:
            self._ref_xy = None
            return
        ref = self._laps[0][2]
        rx, rz = self._xy(ref)
        self._ref_xy = np.column_stack([rx, rz])

        # the track itself, drawn in real meters so the lines can be judged against its width
        self._draw_track_band(rx, rz)

        if self._mode == MODE_SPEED:
            self._colored(rx, rz, ref["speed"], SPEED_CMAP, ref["speed"].min(), ref["speed"].max())
        elif self._mode == MODE_DELTA and len(self._laps) > 1:
            lap = self._laps[1][2]
            lx, lz = self._xy(lap)
            # time lost per meter, smoothed - red where this lap loses, green where it gains
            delta = analysis.time_delta(lap, ref)
            rate = np.gradient(delta)
            kernel = np.ones(15) / 15
            rate = np.convolve(rate, kernel, mode="same")
            limit = max(np.percentile(np.abs(rate), 95), 1e-6)
            self._colored(lx, lz, rate, DELTA_CMAP, -limit, limit)
            self.plot(rx, rz, pen=pg.mkPen(theme.LAP_COLORS[0], width=1, style=Qt.PenStyle.DashLine))
        else:
            for i, (_label, color, res) in enumerate(reversed(self._laps)):
                x, z = self._xy(res)
                width = 2.4 if i == len(self._laps) - 1 else 1.8
                self.plot(x, z, pen=pg.mkPen(color, width=width))

        # start / finish line
        sf = pg.ScatterPlotItem([rx[0]], [rz[0]], symbol="s", size=10,
                                brush=pg.mkBrush("white"), pen=pg.mkPen(theme.BG))
        sf.setZValue(15)
        self.addItem(sf)

        self._draw_corners(ref, rx, rz)
        self.addItem(self._cursor)

    def _draw_track_band(self, rx, rz):
        dx, dz = np.gradient(rx), np.gradient(rz)
        length = np.hypot(dx, dz)
        length[length == 0] = 1
        nx, nz = -dz / length, dx / length
        half = TRACK_HALF_WIDTH_M
        left = pg.PlotCurveItem(np.append(rx + nx * half, rx[0] + nx[0] * half),
                                np.append(rz + nz * half, rz[0] + nz[0] * half),
                                pen=pg.mkPen(QColor(theme.BORDER), width=1))
        right = pg.PlotCurveItem(np.append(rx - nx * half, rx[0] - nx[0] * half),
                                 np.append(rz - nz * half, rz[0] - nz[0] * half),
                                 pen=pg.mkPen(QColor(theme.BORDER), width=1))
        self.addItem(left)
        self.addItem(right)
        fill = pg.FillBetweenItem(left, right, brush=pg.mkBrush(QColor(theme.SURFACE_2)))
        fill.setZValue(-2)
        self.addItem(fill)
        # when zoomed out the band is too thin to see, so also draw a wide line under it
        under = pg.PlotDataItem(np.append(rx, rx[0]), np.append(rz, rz[0]),
                                pen=pg.mkPen(QColor(theme.SURFACE_2), width=10))
        under.setZValue(-3)
        self.addItem(under)

    def _colored(self, x, z, values, cmap: pg.ColorMap, vmin: float, vmax: float):
        span = vmax - vmin if vmax > vmin else 1
        colors = cmap.map(np.clip((values - vmin) / span, 0, 1), mode="qcolor")
        dots = pg.ScatterPlotItem(x, z, size=4, pen=None, brush=[pg.mkBrush(c) for c in colors])
        dots.setZValue(5)
        self.addItem(dots)

    def _draw_corners(self, ref, rx, rz):
        corners = [r.corner for r in self._reports] or analysis.find_corners(ref)
        lost = {r.corner.number: r.time_lost for r in self._reports}
        cx, cz = np.mean(rx), np.mean(rz)
        for c in corners:
            x, z = rx[c.apex], rz[c.apex]
            # push the label a bit away from the middle of the track so it doesn't cover the line
            dx, dz = x - cx, z - cz
            d = max(np.hypot(dx, dz), 1)
            off = LABEL_OFFSET_M
            t = lost.get(c.number)
            color = theme.RED if t is not None and t > 0.05 else (theme.YELLOW if t is not None and t > 0.02
                                                                   else theme.TEXT_DIM)
            label = pg.TextItem(str(c.number), color=color, anchor=(0.5, 0.5),
                                border=pg.mkPen(color), fill=pg.mkBrush(theme.BG))
            label.setPos(x + dx / d * off, z + dz / d * off)
            label.setZValue(18)
            self.addItem(label)

    # ---------- interaction ----------

    def reset_view(self):
        if self._ref_xy is not None:
            self.autoRange(padding=0.08)

    def zoom_to(self, index: int, radius_m: float = 110):
        if self._ref_xy is None:
            return
        x, z = self._ref_xy[index]
        self.setRange(xRange=(x - radius_m, x + radius_m), yRange=(z - radius_m, z + radius_m), padding=0)

    def set_cursor(self, pct: float):
        if not self._laps:
            return
        spots = []
        for _label, color, res in self._laps:
            n = len(res["pos"])
            i = int(np.clip(round(pct / 100 * (n - 1)), 0, n - 1))
            x, z = self._xy(res)
            spots.append({"pos": (x[i], z[i]), "brush": pg.mkBrush(color)})
        self._cursor.setData(spots)

    def _nearest_pct(self, scene_pos):
        if self._ref_xy is None or not self.sceneBoundingRect().contains(scene_pos):
            return None
        p = self.plotItem.vb.mapSceneToView(scene_pos)
        d = np.hypot(self._ref_xy[:, 0] - p.x(), self._ref_xy[:, 1] - p.y())
        i = int(d.argmin())
        # only react when the mouse is close to the track
        view_w = self.plotItem.vb.viewRange()[0]
        if d[i] > (view_w[1] - view_w[0]) * 0.04:
            return None
        return 100 * i / (len(self._ref_xy) - 1)

    def _mouse_moved(self, pos):
        pct = self._nearest_pct(pos)
        if pct is not None:
            self.set_cursor(pct)
            self.hovered.emit(pct)

    def _clicked(self, ev):
        if ev.double():
            self.reset_view()


class TrackMapPanel(QFrame):
    """Map with a small toolbar (colour mode, mirror, reset) and a legend."""

    def __init__(self, title: str = "Linija vožnje", allow_delta: bool = True):
        super().__init__()
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 10)
        lay.setSpacing(8)

        bar = QHBoxLayout()
        t = QLabel(title)
        t.setObjectName("SectionTitle")
        bar.addWidget(t)
        bar.addStretch()
        self.mode = QComboBox()
        self.mode.addItem("Boja po krugu", MODE_LAPS)
        self.mode.addItem("Boja po brzini", MODE_SPEED)
        if allow_delta:
            self.mode.addItem("Gdje gubim / dobivam", MODE_DELTA)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        bar.addWidget(self.mode)
        self.mirror = QPushButton("⇋")
        self.mirror.setToolTip("Zrcali kartu (ako je staza okrenuta naopako)")
        self.mirror.setCheckable(True)
        self.mirror.setFixedWidth(40)
        reset = QPushButton("⟲")
        reset.setToolTip("Prikaži cijelu stazu")
        reset.setFixedWidth(40)
        bar.addWidget(self.mirror)
        bar.addWidget(reset)
        lay.addLayout(bar)

        self.map = TrackMap()
        self.mirror.setChecked(self.map.mirror)
        self.mirror.toggled.connect(self.map.set_mirror)
        reset.clicked.connect(self.map.reset_view)
        lay.addWidget(self.map, 1)

        self.empty = QLabel("Za ove krugove nema snimljene pozicije auta.\n"
                            "Linije se snimaju za sve nove krugove.")
        self.empty.setObjectName("Dim")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setMinimumHeight(200)
        lay.addWidget(self.empty)

        self.legend = QLabel()
        self.legend.setObjectName("Dim")
        self.legend.setTextFormat(Qt.TextFormat.RichText)
        self.legend.setWordWrap(True)
        lay.addWidget(self.legend)

    def set_laps(self, laps, reports=None, mode: str | None = None):
        if mode is not None:
            idx = self.mode.findData(mode)
            if idx >= 0:
                self.mode.blockSignals(True)
                self.mode.setCurrentIndex(idx)
                self.mode.blockSignals(False)
                self.map._mode = mode
        self.map.set_laps(laps, reports)
        self.map.setVisible(self.map.has_data)
        self.empty.setVisible(not self.map.has_data)
        self._update_legend()

    def _mode_changed(self):
        self.map.set_mode(self.mode.currentData())
        self._update_legend()

    def _update_legend(self):
        mode = self.mode.currentData()
        hint = ("Brojevi = zavoji (crveno = tu gubiš najviše). Siva traka = približna širina staze. "
                "Kotačić = zoom, dvoklik = cijela staza.")
        if mode == MODE_SPEED:
            text = (f"<span style='color:#4ea8ff'>■</span> sporo &nbsp;<span style='color:{theme.GREEN}'>■</span>"
                    f" &nbsp;<span style='color:{theme.YELLOW}'>■</span> &nbsp;<span style='color:{theme.RED}'>■"
                    f"</span> brzo")
        elif mode == MODE_DELTA:
            text = (f"<span style='color:{theme.RED}'>■</span> ovdje gubiš vrijeme &nbsp; "
                    f"<span style='color:{theme.GREEN}'>■</span> ovdje dobivaš &nbsp; "
                    f"<span style='color:{theme.LAP_COLORS[0]}'>- -</span> referentna linija")
        else:
            text = ""
        self.legend.setText(f"{text}<br>{hint}" if text else hint)
