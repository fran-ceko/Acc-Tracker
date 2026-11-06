"""
In-game HUD. Small translucent window in the top right corner that is
always on top and ignores the mouse, so it never gets in the way.
Note: ACC has to run in borderless / windowed mode for it to be visible.
"""
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

from core.accReader import AccSnapshot
from core.db import LAP_KIND_LABELS
from UI import theme
from UI.theme import fmt_delta, fmt_lap, fmt_sector

WIDTH = 300
HEIGHT = 384
MARGIN = 20
PAD = 14
DELTA_RANGE_MS = 2000
BG_ALPHA = 242        # 0-255, how much the game shows through the HUD background
LABEL = "#a7aebd"     # labels, a bit brighter than the app's dim text so they read over the game


def _font(size: int, bold: bool = False, mono: bool = False) -> QFont:
    f = QFont(theme.MONO if mono else theme.FONT)
    f.setPixelSize(size)
    f.setBold(bold)
    return f


class HudOverlay(QWidget):
    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(WIDTH, HEIGHT)

        self.snap = AccSnapshot()
        self.delta_pb = None
        self.pb_ms = None
        self.session_best_ms = None
        self.sector_times = []
        self.pb_sectors = []
        self.session_best_sectors = []
        self.in_battle = False
        self.recording = False
        self.lap_kind = ""

        self.move_to_corner()

    def move_to_corner(self):
        screen = QApplication.primaryScreen().geometry()
        self.move(screen.right() - WIDTH - MARGIN, screen.top() + MARGIN)

    def update_data(self, snap: AccSnapshot, recorder):
        self.snap = snap
        self.delta_pb = recorder.delta_to_pb_ms(snap)
        self.pb_ms = recorder.pb_time_ms
        self.session_best_ms = recorder.session_best_ms
        self.sector_times = recorder.current_sector_times()
        self.pb_sectors = recorder.pb_sectors
        self.session_best_sectors = recorder.session_best_sectors
        self.in_battle = recorder.combat.in_battle
        self.recording = recorder.is_recording
        self.lap_kind = recorder.current_lap_kind
        self.update()

    # ---------- painting ----------

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # only the background is see-through, text is drawn fully opaque so it stays readable
        bg = QPainterPath()
        bg.addRoundedRect(QRectF(0.5, 0.5, WIDTH - 1, HEIGHT - 1), 14, 14)
        p.fillPath(bg, QColor(10, 11, 14, BG_ALPHA))
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawPath(bg)

        # accent strip on top, red while in a battle
        strip = QPainterPath()
        strip.addRoundedRect(QRectF(PAD, 0, WIDTH - 2 * PAD, 3), 1.5, 1.5)
        p.fillPath(strip, QColor(theme.ACCENT if self.in_battle else theme.BORDER))

        s = self.snap
        y = PAD + 4

        # --- header: lap, position, valid
        p.setFont(_font(11, True))
        p.setPen(QColor(LABEL))
        p.drawText(QRectF(PAD, y, 120, 16), Qt.AlignmentFlag.AlignLeft, f"KRUG {s.completed_laps + 1}")
        if s.position > 0:
            p.drawText(QRectF(0, y, WIDTH, 16), Qt.AlignmentFlag.AlignHCenter, f"P{s.position}")
        valid = s.is_valid_lap and not s.in_pit_lane
        if self.lap_kind in LAP_KIND_LABELS:
            self._pill(p, WIDTH - PAD, y - 1, LAP_KIND_LABELS[self.lap_kind].upper(), theme.YELLOW)
        else:
            self._pill(p, WIDTH - PAD, y - 1, "VALIDAN" if valid else "NEVALIDAN",
                       theme.GREEN if valid else theme.RED)
        y += 22

        # --- current lap time + gear/speed
        p.setFont(_font(34, True, mono=True))
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(PAD, y, 200, 40), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   fmt_lap(s.current_time_ms))
        p.setFont(_font(26, True, mono=True))
        p.setPen(QColor(theme.ACCENT))
        p.drawText(QRectF(WIDTH - PAD - 60, y - 4, 60, 30), Qt.AlignmentFlag.AlignRight, s.gear_label)
        p.setFont(_font(11, mono=True))
        p.setPen(QColor(LABEL))
        p.drawText(QRectF(WIDTH - PAD - 80, y + 25, 80, 16), Qt.AlignmentFlag.AlignRight,
                   f"{s.speed_kmh:.0f} km/h")
        y += 48

        # --- delta to PB
        delta = self.delta_pb
        label = "Δ PB"
        if delta is None and s.best_time_ms > 0:
            delta, label = s.delta_ms, "Δ SESIJA"
        # tinted panel in the delta colour so it can be read with a quick glance
        panel = QPainterPath()
        panel.addRoundedRect(QRectF(PAD - 6, y - 2, WIDTH - 2 * PAD + 12, 32), 8, 8)
        tint = QColor(theme.delta_color(delta))
        tint.setAlpha(40)
        p.fillPath(panel, tint)
        p.setFont(_font(12, True))
        p.setPen(QColor(LABEL))
        p.drawText(QRectF(PAD, y, 90, 28), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)
        p.setFont(_font(26, True, mono=True))
        p.setPen(QColor(theme.delta_color(delta)))
        p.drawText(QRectF(PAD, y, WIDTH - 2 * PAD, 28), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   fmt_delta(delta))
        y += 34
        self._delta_bar(p, y, delta)
        y += 18

        # --- times grid
        predicted = self.pb_ms + self.delta_pb if self.pb_ms and self.delta_pb is not None else None
        cells = [
            ("ZADNJI", fmt_lap(s.last_time_ms), theme.TEXT),
            ("NAJBOLJI", fmt_lap(self.session_best_ms or s.best_time_ms), theme.GREEN),
            ("OSOBNI REKORD", fmt_lap(self.pb_ms), theme.PURPLE),
            ("PREDVIĐENI", fmt_lap(predicted), theme.TEXT),
        ]
        col_w = (WIDTH - 2 * PAD) / 2
        for i, (name, value, color) in enumerate(cells):
            cx = PAD + (i % 2) * col_w
            cy = y + (i // 2) * 38
            p.setFont(_font(10, True))
            p.setPen(QColor(LABEL))
            p.drawText(QRectF(cx, cy, col_w, 14), Qt.AlignmentFlag.AlignLeft, name)
            p.setFont(_font(17, True, mono=True))
            p.setPen(QColor(color))
            p.drawText(QRectF(cx, cy + 14, col_w, 20), Qt.AlignmentFlag.AlignLeft, value)
        y += 80

        # --- sectors
        sectors = max(s.sector_count, 3)
        gap = 6
        box_w = (WIDTH - 2 * PAD - gap * (sectors - 1)) / sectors
        for i in range(sectors):
            bx = PAD + i * (box_w + gap)
            rect = QRectF(bx, y, box_w, 34)
            t = self.sector_times[i] if i < len(self.sector_times) else None
            color = self._sector_color(i, t)
            path = QPainterPath()
            path.addRoundedRect(rect, 7, 7)
            p.fillPath(path, QColor(theme.SURFACE_2))
            if i == s.current_sector and t is None:
                p.setPen(QPen(QColor(LABEL), 1))
                p.drawPath(path)
            if t is not None:
                bar = QPainterPath()
                bar.addRoundedRect(QRectF(bx, y + 31, box_w, 3), 1.5, 1.5)
                p.fillPath(bar, QColor(color))
            p.setFont(_font(9, True))
            p.setPen(QColor(LABEL))
            p.drawText(QRectF(bx + 7, y + 3, box_w, 12), Qt.AlignmentFlag.AlignLeft, f"S{i + 1}")
            p.setFont(_font(14, True, mono=True))
            p.setPen(QColor(color if t is not None else LABEL))
            p.drawText(QRectF(bx, y + 12, box_w - 7, 18), Qt.AlignmentFlag.AlignRight, fmt_sector(t))
        y += 44

        # --- fuel
        p.setFont(_font(10, True))
        p.setPen(QColor(LABEL))
        p.drawText(QRectF(PAD, y, 80, 14), Qt.AlignmentFlag.AlignLeft, "GORIVO")
        p.setFont(_font(13, True, mono=True))
        laps_left = s.fuel_laps_left
        fuel_color = theme.RED if 0 < laps_left < 2 else theme.TEXT
        p.setPen(QColor(fuel_color))
        p.drawText(QRectF(PAD, y + 14, 140, 18), Qt.AlignmentFlag.AlignLeft, f"{s.fuel:.1f} L")
        p.setPen(QColor(LABEL))
        p.setFont(_font(11, mono=True))
        p.drawText(QRectF(PAD, y + 34, 140, 16), Qt.AlignmentFlag.AlignLeft, f"{laps_left:.1f} krugova")
        p.drawText(QRectF(PAD, y + 50, 140, 16), Qt.AlignmentFlag.AlignLeft, f"{s.fuel_per_lap:.2f} L/krug")

        # --- tyres 2x2 in the right corner
        tx = WIDTH - PAD - 110
        tw, th = 52, 34
        for i in range(4):
            rx = tx + (i % 2) * (tw + 6)
            ry = y - 2 + (i // 2) * (th + 4)
            self._tyre(p, QRectF(rx, ry, tw, th), s.tyre_temp[i], s.tyre_pressure[i])

        # --- footer
        fy = HEIGHT - PAD - 14
        p.setFont(_font(10, True))
        if self.in_battle:
            p.setPen(QColor(theme.ACCENT))
            p.drawText(QRectF(PAD, fy, 120, 14), Qt.AlignmentFlag.AlignLeft, "⚔ BORBA")
        else:
            p.setPen(QColor(LABEL))
            p.drawText(QRectF(PAD, fy, 140, 14), Qt.AlignmentFlag.AlignLeft,
                       f"TC {s.tc}  ABS {s.abs}  MAP {s.engine_map}")
        p.setPen(QColor(theme.RED if self.recording else LABEL))
        p.drawText(QRectF(PAD, fy, WIDTH - 2 * PAD, 14), Qt.AlignmentFlag.AlignRight,
                   "● REC" if self.recording else "○ čekam početak kruga")
        p.end()

    def _pill(self, p: QPainter, right: float, y: float, text: str, color: str):
        p.setFont(_font(9, True))
        w = p.fontMetrics().horizontalAdvance(text) + 16
        rect = QRectF(right - w, y, w, 17)
        path = QPainterPath()
        path.addRoundedRect(rect, 8.5, 8.5)
        c = QColor(color)
        c.setAlpha(45)
        p.fillPath(path, c)
        p.setPen(QColor(color))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _delta_bar(self, p: QPainter, y: float, delta):
        w = WIDTH - 2 * PAD
        track = QPainterPath()
        track.addRoundedRect(QRectF(PAD, y, w, 6), 3, 3)
        p.fillPath(track, QColor(theme.SURFACE_2))
        center = PAD + w / 2
        if delta is not None:
            frac = max(-1.0, min(1.0, delta / DELTA_RANGE_MS))
            length = abs(frac) * w / 2
            x = center if frac > 0 else center - length
            bar = QPainterPath()
            bar.addRoundedRect(QRectF(x, y, length, 6), 3, 3)
            p.fillPath(bar, QColor(theme.delta_color(delta)))
        p.fillRect(QRectF(center - 1, y - 3, 2, 12), QColor(theme.TEXT))

    def _sector_color(self, i: int, t):
        if t is None:
            return theme.TEXT_DIM
        if i < len(self.pb_sectors) and t <= self.pb_sectors[i]:
            return theme.PURPLE
        if i >= len(self.session_best_sectors) or t <= self.session_best_sectors[i]:
            return theme.GREEN
        return theme.YELLOW

    def _tyre(self, p: QPainter, rect: QRectF, temp: float, pressure: float):
        path = QPainterPath()
        path.addRoundedRect(rect, 6, 6)
        p.fillPath(path, QColor(theme.SURFACE_2))
        side = QPainterPath()
        side.addRoundedRect(QRectF(rect.x(), rect.y(), 4, rect.height()), 2, 2)
        p.fillPath(side, QColor(theme.tyre_temp_color(temp)))
        p.setFont(_font(12, True, mono=True))
        p.setPen(QColor(theme.tyre_temp_color(temp)))
        p.drawText(QRectF(rect.x() + 4, rect.y() + 2, rect.width() - 4, 16),
                   Qt.AlignmentFlag.AlignHCenter, f"{temp:.0f}°")
        p.setFont(_font(10, mono=True))
        p.setPen(QColor(theme.tyre_pressure_color(pressure)))
        p.drawText(QRectF(rect.x() + 4, rect.y() + 17, rect.width() - 4, 14),
                   Qt.AlignmentFlag.AlignHCenter, f"{pressure:.1f}")
