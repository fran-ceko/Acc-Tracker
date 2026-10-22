"""
ACC Tracker

    python main.py            normal mode, reads ACC shared memory
    python main.py --demo     fake data, for testing without the game

While you are driving (ACC focused) the HUD shows in the top right corner.
The dashboard window is for looking at laps afterwards. Closing it only
hides it to the tray, so laps keep being recorded.
"""
import argparse
import signal
import sys

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from core.accReader import AccReader, STATUS_LIVE, STATUS_OFF, STATUS_PAUSE
from core.db import DEFAULT_DB_PATH, Database
from core.focusChecker import is_acc_focused, is_acc_running
from core.lapRecorder import LapRecorder
from core.simulator import Simulator
from UI import theme
from UI.dashboard import Dashboard
from UI.overlay import HudOverlay
from UI.theme import pretty_name

TICK_MS = 50
FOCUS_CHECK_EVERY = 10    # ticks -> 0.5 s
PROCESS_CHECK_EVERY = 60  # ticks -> 3 s


def app_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(theme.ACCENT))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    p.setPen(QColor("white"))
    font = QFont(theme.FONT)
    font.setPixelSize(30)
    font.setBold(True)
    p.setFont(font)
    p.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "A")
    p.end()
    return QIcon(pix)


class TrackerApp:
    def __init__(self, app: QApplication, demo: bool, db_path):
        self.app = app
        self.demo = demo
        self.db = Database(db_path)
        self.source = Simulator() if demo else AccReader()

        self.dashboard = Dashboard(self.db, demo=demo)
        self.dashboard.setWindowIcon(app_icon())
        self.dashboard.closeEvent = self._dashboard_close
        self.hud = HudOverlay()
        self.hud_enabled = True

        self.recorder = LapRecorder(self.db, on_lap_saved=self.dashboard.on_lap_saved)

        self._tick_count = 0
        self._focused = demo
        self._running = demo
        self._tray_hint_shown = False

        self._setup_tray()

        self.timer = QTimer()
        self.timer.timeout.connect(self.tick)
        self.timer.start(TICK_MS)

        self.dashboard.show()

    def _setup_tray(self):
        self.tray = QSystemTrayIcon(app_icon())
        self.tray.setToolTip("ACC Tracker")
        menu = QMenu()
        open_action = QAction("Otvori aplikaciju", menu)
        open_action.triggered.connect(self.show_dashboard)
        self.hud_action = QAction("Prikaži HUD u igri", menu)
        self.hud_action.setCheckable(True)
        self.hud_action.setChecked(True)
        self.hud_action.toggled.connect(self._toggle_hud)
        self.dashboard.hud_button.toggled.connect(self._toggle_hud)
        quit_action = QAction("Izlaz", menu)
        quit_action.triggered.connect(self.quit)
        menu.addAction(open_action)
        menu.addAction(self.hud_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.show_dashboard() if reason == QSystemTrayIcon.ActivationReason.Trigger else None
        )
        self.tray.show()

    def show_dashboard(self):
        self.dashboard.showNormal()
        self.dashboard.raise_()
        self.dashboard.activateWindow()
        self.dashboard.refresh()

    def _toggle_hud(self, on: bool):
        self.hud_enabled = on
        # keep the tray menu and the dashboard button in sync
        self.hud_action.setChecked(on)
        self.dashboard.hud_button.setChecked(on)
        if not on:
            self.hud.hide()

    def _dashboard_close(self, event):
        event.ignore()
        self.dashboard.hide()
        if not self._tray_hint_shown:
            self.tray.showMessage("ACC Tracker", "Tracker i dalje radi u pozadini. Desni klik na ikonu → Izlaz.",
                                  app_icon(), 4000)
            self._tray_hint_shown = True

    def quit(self):
        self.timer.stop()
        self.tray.hide()
        self.hud.close()
        self.db.close()
        self.app.quit()

    def tick(self):
        self._tick_count += 1
        snap = self.source.step(TICK_MS / 1000) if self.demo else self.source.read()
        self.recorder.update(snap)

        if not self.demo:
            if self._tick_count % FOCUS_CHECK_EVERY == 0:
                self._focused = is_acc_focused()
            if self._tick_count % PROCESS_CHECK_EVERY == 1:
                self._running = is_acc_running()

        show_hud = self.hud_enabled and snap.status in (STATUS_LIVE, STATUS_PAUSE) and self._focused
        if show_hud:
            if not self.hud.isVisible():
                self.hud.move_to_corner()
                self.hud.show()
            self.hud.update_data(snap, self.recorder)
        elif self.hud.isVisible():
            self.hud.hide()

        if self._tick_count % 10 == 0:
            self._update_status(snap)

    def _update_status(self, snap):
        if not self._running and snap.status == STATUS_OFF:
            self.dashboard.set_live_status("off")
        elif snap.status == STATUS_LIVE:
            self.dashboard.set_live_status("live", f"{pretty_name(snap.track)}\n{pretty_name(snap.car)}")
        elif snap.status == STATUS_PAUSE:
            self.dashboard.set_live_status("pause")
        else:
            self.dashboard.set_live_status("menu")


def main():
    parser = argparse.ArgumentParser(description="Assetto Corsa Competizione lap tracker")
    parser.add_argument("--demo", action="store_true", help="use fake data instead of the game")
    parser.add_argument("--db", default=None, help="path to the sqlite database")
    args = parser.parse_args()

    db_path = args.db or (DEFAULT_DB_PATH.with_name("demo.db") if args.demo else DEFAULT_DB_PATH)

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("ACC Tracker")
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(theme.STYLESHEET)
    font = QFont(theme.FONT)
    font.setPixelSize(13)
    app.setFont(font)

    tracker = TrackerApp(app, args.demo, db_path)
    # Ctrl+C in the console closes the app (the tick timer lets python see the signal)
    signal.signal(signal.SIGINT, lambda *_: tracker.quit())
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
