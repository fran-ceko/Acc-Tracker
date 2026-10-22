"""Colors, fonts and the stylesheet shared by the HUD and the dashboard."""

BG = "#0f1115"
SURFACE = "#171a21"
SURFACE_2 = "#1f232c"
BORDER = "#2a2f3a"
TEXT = "#e6e8ee"
TEXT_DIM = "#8b92a3"
ACCENT = "#ff4d2e"     # ACC-ish red/orange

PURPLE = "#b36bff"     # overall best
GREEN = "#2fd27a"      # faster / personal best
YELLOW = "#f2c94c"     # slower
RED = "#ff5c5c"
BLUE = "#4ea8ff"

# colors of laps in the comparison charts
LAP_COLORS = ["#ff4d2e", "#4ea8ff", "#2fd27a", "#f2c94c", "#b36bff", "#ff8fd0"]

FONT = "Segoe UI"
MONO = "Consolas"

STYLESHEET = f"""
QWidget {{
    background: {BG};
    color: {TEXT};
    font-family: "{FONT}";
    font-size: 13px;
}}
QLabel {{ background: transparent; }}

#Sidebar {{
    background: {SURFACE};
    border-right: 1px solid {BORDER};
}}
#Sidebar QPushButton {{
    text-align: left;
    padding: 10px 18px;
    border: none;
    border-radius: 8px;
    color: {TEXT_DIM};
    font-size: 14px;
    background: transparent;
}}
#Sidebar QPushButton:hover {{ background: {SURFACE_2}; color: {TEXT}; }}
#Sidebar QPushButton:checked {{
    background: {SURFACE_2};
    color: {TEXT};
    border-left: 3px solid {ACCENT};
}}
#AppTitle {{ font-size: 18px; font-weight: 700; padding: 18px 18px 4px 18px; }}
#AppSubtitle {{ color: {TEXT_DIM}; padding: 0 18px 16px 18px; font-size: 11px; }}

#PageTitle {{ font-size: 22px; font-weight: 700; }}
#SectionTitle {{ font-size: 15px; font-weight: 600; color: {TEXT}; }}
#Dim {{ color: {TEXT_DIM}; }}

#Card {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
#CardValue {{ font-size: 22px; font-weight: 700; font-family: "{MONO}"; }}
#CardLabel {{ color: {TEXT_DIM}; font-size: 11px; text-transform: uppercase; }}

#StatusPill {{
    border-radius: 11px;
    padding: 3px 12px;
    font-size: 12px;
    font-weight: 600;
}}

QPushButton {{
    background: {SURFACE_2};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 14px;
}}
QPushButton:hover {{ border-color: {TEXT_DIM}; }}
QPushButton:disabled {{ color: {TEXT_DIM}; }}
QPushButton#Primary {{
    background: {ACCENT};
    border: none;
    color: white;
    font-weight: 600;
}}
QPushButton#Primary:hover {{ background: #ff6a50; }}
QPushButton#Primary:disabled {{ background: {SURFACE_2}; color: {TEXT_DIM}; }}

QComboBox {{
    background: {SURFACE_2};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 10px;
    min-width: 150px;
}}
QComboBox QAbstractItemView {{
    background: {SURFACE_2};
    border: 1px solid {BORDER};
    selection-background-color: {ACCENT};
}}
QCheckBox {{ spacing: 8px; }}

QTableWidget, QTableView {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 10px;
    gridline-color: transparent;
    selection-background-color: #3a2a2a;
    selection-color: {TEXT};
    alternate-background-color: #1a1d25;
}}
QTableWidget::item {{ padding: 6px; border: none; }}
QTableWidget::item:selected {{ background: #3a2a2a; }}
QHeaderView::section {{
    background: {SURFACE};
    color: {TEXT_DIM};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 8px 6px;
    font-size: 11px;
    font-weight: 600;
}}
QTableCornerButton::section {{ background: {SURFACE}; border: none; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}

QSplitter::handle {{ background: {BORDER}; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
"""


def fmt_lap(ms: int | None) -> str:
    """92481 -> 1:32.481"""
    if ms is None or ms <= 0:
        return "-:--.---"
    minutes, rest = divmod(int(ms), 60000)
    return f"{minutes}:{rest / 1000:06.3f}"


def fmt_sector(ms: int | None) -> str:
    if ms is None or ms <= 0:
        return "--.---"
    if ms >= 60000:
        return fmt_lap(ms)
    return f"{ms / 1000:.3f}"


def fmt_delta(ms: int | float | None, seconds: bool = False) -> str:
    if ms is None:
        return "-.---"
    value = ms if seconds else ms / 1000
    return f"{value:+.3f}"


def delta_color(ms) -> str:
    if ms is None:
        return TEXT_DIM
    return GREEN if ms <= 0 else RED


def pretty_name(raw: str) -> str:
    """ferrari_296_gt3 -> Ferrari 296 Gt3"""
    if not raw:
        return "-"
    return " ".join(p.upper() if p.lower() in ("gt3", "gt4", "gt2", "amg", "evo", "bmw") else p.capitalize()
                    for p in raw.replace("_", " ").split())


def tyre_temp_color(t: float) -> str:
    if t <= 0:
        return TEXT_DIM
    if t < 70:
        return BLUE
    if t <= 90:
        return GREEN
    if t <= 100:
        return YELLOW
    return RED


def tyre_pressure_color(p: float) -> str:
    # GT3 dry target is ~27.0 - 28.0 psi hot
    if p <= 0:
        return TEXT_DIM
    if p < 26.5:
        return BLUE
    if p <= 28.3:
        return GREEN
    return RED
