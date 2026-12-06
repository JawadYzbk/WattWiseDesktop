"""Colours, fonts and the (scoped) stylesheet: same palette as the WattWise phone app."""
import os
import sys

from PyQt6.QtGui import QColor, QFont

APP_NAME = "WattWise"
APP_ID = "WattWise.Desktop"  # Windows AppUserModelID: taskbar grouping + toast sender name

# Tailwind zinc + accents, as in the phone app (lib/ui/theme.dart).
BG = QColor("#09090b")
PANEL = QColor("#131316")
INSET = QColor("#0c0c0e")
BORDER = QColor("#27272a")
TEXT = QColor("#f4f4f5")
MUTED = QColor("#a1a1aa")
FAINT = QColor("#71717a")
BATTERY = QColor("#34d399")
DANGER = QColor("#f87171")
SOLAR = QColor("#fbbf24")
LOAD = QColor("#a78bfa")
GRID = QColor("#38bdf8")
GRID_ON = QColor("#38bdf8")
GRID_OFF = QColor("#5b2a30")
GENERATOR = QColor("#facc15")  # grid-on time the user marked as a genset run
NO_DATA = QColor("#27272a")


def hexs(c):
    return c.name()


def asset(name):
    """Path to a bundled asset (works from source and from a PyInstaller build)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    if hasattr(sys, "_MEIPASS"):
        base = os.path.join(base, "wattwise_desktop")
    return os.path.join(base, "assets", name)


def font(px, weight=QFont.Weight.Normal):
    f = QFont("Segoe UI Variable Text")
    if not f.exactMatch():
        f = QFont("Segoe UI")
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def display_font(px, weight=QFont.Weight.DemiBold):
    f = QFont("Segoe UI Variable Display")
    if not f.exactMatch():
        f = QFont("Segoe UI")
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


# Window surfaces over the acrylic blur (MainWindow applies this on top of
# STYLESHEET when the blur is on): translucent instead of solid.
GLASS_TINT = (14, 14, 18, 0x60)  # accent tint, only if the native acrylic is unavailable
GLASS_STYLESHEET = """
QWidget#Root { background: rgba(14, 14, 18, 0.55); }
QWidget#Page { background: transparent; }
QFrame#NavBar { background: rgba(0, 0, 0, 0.14); }
QFrame#Panel {
    background: rgba(255, 255, 255, 0.045);
    border: 1px solid rgba(255, 255, 255, 0.09);
}
QFrame#Inset { background: rgba(0, 0, 0, 0.28); }
QTableView {
    background: rgba(255, 255, 255, 0.04); border: 1px solid rgba(255, 255, 255, 0.09);
    alternate-background-color: rgba(255, 255, 255, 0.02);
}
QHeaderView::section {
    background: rgba(255, 255, 255, 0.03); border-bottom: 1px solid rgba(255, 255, 255, 0.09);
}
"""

# Only our own cards/labels are styled; native controls keep the Windows 11 style.
STYLESHEET = f"""
QWidget#Root, QWidget#Page {{ background: {hexs(BG)}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QFrame#Panel {{
    background: {hexs(PANEL)};
    border: 1px solid {hexs(BORDER)};
    border-radius: 14px;
}}
QFrame#Inset {{ background: {hexs(INSET)}; border-radius: 10px; }}
QFrame#Banner {{
    background: rgba(248, 113, 113, 0.10);
    border: 1px solid rgba(248, 113, 113, 0.35);
    border-radius: 14px;
}}
QLabel {{ color: {hexs(TEXT)}; background: transparent; }}
QLabel[role="muted"] {{ color: {hexs(MUTED)}; }}
QLabel[role="faint"] {{ color: {hexs(FAINT)}; }}
QLabel[role="section"] {{ color: {hexs(MUTED)}; font-size: 11px; letter-spacing: 0.5px; }}
QLabel[role="title"] {{ font-size: 14px; font-weight: 600; }}
QLabel[role="h1"] {{ font-size: 24px; font-weight: 600; }}
QFrame#NavBar {{ background: transparent; }}
QPushButton#NavItem {{
    text-align: left; padding: 9px 12px; border-radius: 8px; border: none;
    color: {hexs(MUTED)}; background: transparent; font-size: 14px;
}}
QPushButton#NavItem:hover {{ background: rgba(255, 255, 255, 0.05); color: {hexs(TEXT)}; }}
QPushButton#NavItem:checked {{ background: rgba(255, 255, 255, 0.08); color: {hexs(TEXT)}; }}
QTableView::item {{ padding-left: 10px; }}
QTableView {{
    background: {hexs(PANEL)}; border: 1px solid {hexs(BORDER)}; border-radius: 12px;
    gridline-color: transparent; selection-background-color: rgba(255,255,255,0.06);
    selection-color: {hexs(TEXT)};
}}
QHeaderView::section {{
    background: {hexs(PANEL)}; color: {hexs(MUTED)}; border: none;
    border-bottom: 1px solid {hexs(BORDER)}; padding: 8px 10px; font-size: 12px;
}}
"""
