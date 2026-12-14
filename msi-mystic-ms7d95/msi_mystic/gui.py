"""GUI Qt6 (PySide6) para MSI Mystic Light MS-7D95.

Interfaz clara y minimalista (con tema claro/oscuro persistente): vista previa
del color, zona, tono, brillo, colores guardados y efecto, con panel de
diagnostico SuperIO.

Ejecutar sin sudo (el lanzador eleva solo conservando el display):
  ./msi-mystic --gui
"""

from __future__ import annotations

import colorsys
import json
import math
import os
import pwd
import sys
import threading
import time

from PySide6.QtCore import (
    QObject,
    QPointF,
    QRegularExpression,
    Qt,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRegularExpressionValidator,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .controller import ColorRGB, EstadoHardware, MSIRGB
from .superio import SuperIO, SuperIOError, detectar, es_root, info_placa

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(PACKAGE_DIR)
MAX_PERSONALIZADOS = 7

PRESETS = [
    ("Rojo", "FF0000"),
    ("Naranja", "FF6D00"),
    ("Amarillo", "FFD600"),
    ("Verde MSI", "00E676"),
    ("Cian", "00E5FF"),
    ("Azul", "0077FF"),
    ("Indigo", "536DFE"),
    ("Violeta", "9D4EDD"),
    ("Magenta", "FF00AA"),
    ("Blanco", "FFFFFF"),
]

MODOS = [
    ("static", "Fijo", "Color fijo"),
    ("pulse", "Pulso HW", "Suave en chip"),
    ("blink", "Parpadeo HW", "Ritmo en chip"),
    ("breathing", "Respirar", "Efecto suave SW"),
    ("rainbow", "Ciclo", "Espectro continuo"),
    ("off", "Apagado", "Desactiva LEDs"),
]

COLORES_INICIALES = [
    "D9534F",
    "E29431",
    "7DBB50",
    "1E9E70",
    "2D85C9",
    "7F77DD",
]

PALETAS = {
    "claro": {
        "bg": "#ffffff",
        "surface": "#ffffff",
        "surface_alt": "#f7f7f9",
        "border": "#e6e6ea",
        "track": "#ededf0",
        "text": "#17171a",
        "label": "#35363c",
        "control_text": "#3a3b41",
        "muted": "#6c6d75",
        "soft": "#9a9ba3",
        "header_info": "#5f6067",
        "ink": "#141416",
        "ink_fg": "#ffffff",
        "ink_hover": "#29292e",
        "ink_pressed": "#000000",
        "input_border": "#e0e0e5",
        "input_focus": "#b9b9c2",
        "ghost_text": "#55565e",
        "ghost_border": "#e0e0e5",
        "ghost_hover": "#c7c7cf",
        "danger": "#d1343f",
        "danger_border": "#f0cdd0",
        "danger_hover_bg": "#fdf3f4",
        "danger_hover_border": "#e0a3a8",
        "ok": "#178a4c",
        "warn": "#b45309",
        "err": "#d1343f",
        "slot_empty": "#cfd0d6",
        "slot_plus": "#9a9ba3",
        "slot_hover": "#d7d7dd",
        "orb_off_ring": "#c9c9d1",
        "orb_off_fill": "#f1f1f3",
        "handle_border": "#e3e3e8",
        "handle_fill": "#ffffff",
        "combo_sel": "#f1f1f4",
        "check_border": "#cfcfd6",
        "scrollbar": "#dcdce2",
        "tooltip_bg": "#17171a",
        "tooltip_fg": "#ffffff",
    },
    "oscuro": {
        "bg": "#0e0f13",
        "surface": "#15161c",
        "surface_alt": "#1c1e25",
        "border": "#2a2c36",
        "track": "#2b2d37",
        "text": "#f1f2f6",
        "label": "#d7dae2",
        "control_text": "#c8ccd6",
        "muted": "#9a9eac",
        "soft": "#6d7280",
        "header_info": "#a8acb9",
        "ink": "#f1f2f6",
        "ink_fg": "#14151a",
        "ink_hover": "#dcdee6",
        "ink_pressed": "#ffffff",
        "input_border": "#2f323d",
        "input_focus": "#4b4f60",
        "ghost_text": "#c2c6d1",
        "ghost_border": "#2f323d",
        "ghost_hover": "#474b5a",
        "danger": "#ff7a86",
        "danger_border": "#4a262c",
        "danger_hover_bg": "#24161a",
        "danger_hover_border": "#6f343c",
        "ok": "#4cd48a",
        "warn": "#f0a35e",
        "err": "#ff7a86",
        "slot_empty": "#4a4d5a",
        "slot_plus": "#8e93a3",
        "slot_hover": "#4a4d5a",
        "orb_off_ring": "#3a3d49",
        "orb_off_fill": "#23252e",
        "handle_border": "#3b3e4a",
        "handle_fill": "#ffffff",
        "combo_sel": "#262832",
        "check_border": "#454957",
        "scrollbar": "#3a3d49",
        "tooltip_bg": "#f1f2f6",
        "tooltip_fg": "#14151a",
    },
}

ZONAS = [
    ("todo", "Todo"),
    ("ventiladores", "Ventiladores"),
    ("ram", "RAM"),
    ("placa", "Placa"),
]

EFECTOS = [
    ("static", "Fijo"),
    ("breathing", "Respirar"),
    ("rainbow", "Ciclo"),
]

def construir_qss(p: dict) -> str:
    BG = p["bg"]
    SURFACE = p["surface"]
    SURFACE_ALT = p["surface_alt"]
    BORDER = p["border"]
    TRACK = p["track"]
    TEXT = p["text"]
    LABEL = p["label"]
    CONTROL_TEXT = p["control_text"]
    MUTED = p["muted"]
    SOFT = p["soft"]
    HEADER_INFO = p["header_info"]
    BLACK = p["ink"]
    INK_FG = p["ink_fg"]
    INK_HOVER = p["ink_hover"]
    INK_PRESSED = p["ink_pressed"]
    INPUT_BORDER = p["input_border"]
    INPUT_FOCUS = p["input_focus"]
    GHOST_TEXT = p["ghost_text"]
    GHOST_BORDER = p["ghost_border"]
    GHOST_HOVER = p["ghost_hover"]
    DANGER = p["danger"]
    DANGER_BORDER = p["danger_border"]
    DANGER_HOVER_BG = p["danger_hover_bg"]
    DANGER_HOVER_BORDER = p["danger_hover_border"]
    COMBO_SEL = p["combo_sel"]
    CHECK_BORDER = p["check_border"]
    SCROLLBAR = p["scrollbar"]
    HANDLE_FILL = p["handle_fill"]
    HANDLE_BORDER = p["handle_border"]
    TOOLTIP_BG = p["tooltip_bg"]
    TOOLTIP_FG = p["tooltip_fg"]
    return f"""
* {{
    font-family: "Inter", "Noto Sans", "Segoe UI", sans-serif;
    font-size: 13px;
    color: {TEXT};
}}
QMainWindow, QWidget#root, QScrollArea, QWidget#scrollContent {{
    background: {BG};
    border: none;
}}
QScrollBar:vertical {{
    background: {BG};
    width: 9px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {SCROLLBAR};
    border-radius: 4px;
    min-height: 28px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QLabel {{
    background: transparent;
}}
QLabel#appTitle {{
    font-size: 24px;
    font-weight: 600;
    letter-spacing: -0.3px;
}}
QLabel#headerInfo {{
    color: {HEADER_INFO};
    font-size: 15px;
}}
QLabel#fieldLabel {{
    color: {LABEL};
    font-size: 15px;
    font-weight: 500;
}}
QLabel#valueLabel {{
    color: {LABEL};
    font-size: 15px;
}}
QLabel#rgbText {{
    color: {MUTED};
    font-size: 15px;
}}
QLabel#muted {{
    color: {MUTED};
    font-size: 12px;
}}
QLabel#mono {{
    font-family: "JetBrains Mono", "Fira Code", monospace;
    color: {MUTED};
    font-size: 12px;
}}
QLabel#sectionTitle {{
    color: {SOFT};
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.1px;
}}
QLineEdit#hexDisplay {{
    background: transparent;
    border: none;
    border-bottom: 1px solid transparent;
    border-radius: 0;
    padding: 2px 0;
    color: {TEXT};
    font-size: 22px;
    font-weight: 600;
}}
QLineEdit#hexDisplay:focus {{
    border-bottom: 1px solid {INPUT_FOCUS};
}}
QFrame#card {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 26px;
}}
QFrame#subcard {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QLabel#statusPill {{
    background: {SURFACE_ALT};
    border: 1px solid {BORDER};
    border-radius: 14px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 500;
    color: {MUTED};
}}
QPushButton#segBtn {{
    background: {SURFACE};
    color: {CONTROL_TEXT};
    border: 1px solid {GHOST_BORDER};
    border-radius: 20px;
    padding: 10px 20px;
    font-size: 13px;
    font-weight: 500;
}}
QPushButton#segBtn:hover {{
    border-color: {GHOST_HOVER};
}}
QPushButton#segBtn:checked {{
    background: {BLACK};
    border-color: {BLACK};
    color: {INK_FG};
}}
QPushButton#apply {{
    background: {BLACK};
    color: {INK_FG};
    border: 1px solid {BLACK};
    border-radius: 12px;
    padding: 12px 18px;
    font-size: 15px;
    font-weight: 600;
}}
QPushButton#apply:hover {{
    background: {INK_HOVER};
    border-color: {INK_HOVER};
}}
QPushButton#apply:pressed {{
    background: {INK_PRESSED};
}}
QPushButton#ghost {{
    background: {SURFACE};
    border: 1px solid {GHOST_BORDER};
    color: {GHOST_TEXT};
    border-radius: 10px;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton#ghost:hover {{
    color: {TEXT};
    border-color: {GHOST_HOVER};
}}
QPushButton#danger {{
    background: {SURFACE};
    border: 1px solid {DANGER_BORDER};
    color: {DANGER};
    border-radius: 10px;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton#danger:hover {{
    background: {DANGER_HOVER_BG};
    border-color: {DANGER_HOVER_BORDER};
}}
QPushButton {{
    background: {SURFACE};
    color: {CONTROL_TEXT};
    border: 1px solid {GHOST_BORDER};
    border-radius: 9px;
    padding: 7px 12px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton:hover {{
    border-color: {GHOST_HOVER};
}}
QLineEdit, QComboBox, QSpinBox, QTextEdit {{
    background: {SURFACE};
    color: {TEXT};
    border: 1px solid {INPUT_BORDER};
    border-radius: 9px;
    padding: 6px 10px;
    selection-background-color: {BLACK};
    selection-color: {INK_FG};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border: 1px solid {INPUT_FOCUS};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    selection-background-color: {COMBO_SEL};
    selection-color: {TEXT};
    outline: none;
}}
QCheckBox {{
    spacing: 7px;
    color: {CONTROL_TEXT};
    font-size: 12px;
}}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid {CHECK_BORDER};
    background: {SURFACE};
}}
QCheckBox::indicator:checked {{
    background: {BLACK};
    border: 1px solid {BLACK};
}}
QSlider::groove:horizontal {{
    height: 6px;
    border-radius: 3px;
    background: {TRACK};
}}
QSlider::handle:horizontal {{
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border-radius: 8px;
    background: {HANDLE_FILL};
    border: 2px solid {BLACK};
}}
QTextEdit#log {{
    font-family: "JetBrains Mono", "Fira Code", monospace;
    font-size: 11px;
    color: {MUTED};
}}
QToolTip {{
    background: {TOOLTIP_BG};
    color: {TOOLTIP_FG};
    border: none;
    padding: 5px 8px;
    border-radius: 6px;
    font-size: 12px;
}}
QMenu {{
    background: {SURFACE};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 6px;
}}
QMenu::item {{
    padding: 7px 18px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background: {SURFACE_ALT};
    color: {TEXT};
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER};
    margin: 4px 8px;
}}
"""


def _resolver_usuario_real() -> tuple[int, int, str]:
    """Devuelve (uid, gid, home_dir) del usuario real aunque corra con pkexec/sudo."""
    uid_str = os.environ.get("PKEXEC_UID") or os.environ.get("SUDO_UID")
    if uid_str and uid_str.isdigit():
        uid = int(uid_str)
        try:
            pw = pwd.getpwuid(uid)
            return pw.pw_uid, pw.pw_gid, pw.pw_dir
        except KeyError:
            pass
    uid = os.geteuid()
    gid = os.getegid()
    return uid, gid, os.path.expanduser("~")


def _config_dir() -> str:
    env_dir = os.environ.get("MSI_MYSTIC_CONFIG_DIR")
    if env_dir:
        return env_dir
    _, _, home = _resolver_usuario_real()
    return os.path.join(home, ".config", "msi-mystic")


def _asegurar_propiedad(ruta: str) -> None:
    if os.geteuid() != 0:
        return
    uid, gid, _ = _resolver_usuario_real()
    try:
        os.chown(ruta, uid, gid)
    except OSError:
        pass


def _colores_por_defecto() -> list[str]:
    return (COLORES_INICIALES + [""] * MAX_PERSONALIZADOS)[:MAX_PERSONALIZADOS]


def cargar_personalizados() -> list[str]:
    """Lee los slots de colores personalizados."""
    cfg_dir = _config_dir()
    path = os.path.join(cfg_dir, "colores.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            datos = json.load(f)
        if isinstance(datos, list):
            out: list[str] = []
            for c in datos[:MAX_PERSONALIZADOS]:
                s = str(c).strip().lstrip("#").upper()
                if len(s) == 6:
                    try:
                        ColorRGB.desde_hex(s)
                        out.append(s)
                        continue
                    except ValueError:
                        pass
                out.append("")
            while len(out) < MAX_PERSONALIZADOS:
                out.append("")
            return out
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        pass
    return _colores_por_defecto()


def guardar_personalizados(colores: list[str]) -> None:
    """Persiste los colores personalizados preservando permisos del usuario real."""
    cfg_dir = _config_dir()
    os.makedirs(cfg_dir, exist_ok=True)
    _asegurar_propiedad(cfg_dir)
    path = os.path.join(cfg_dir, "colores.json")
    datos = (colores + [""] * MAX_PERSONALIZADOS)[:MAX_PERSONALIZADOS]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)
    _asegurar_propiedad(path)


def cargar_tema() -> str:
    """Lee el tema guardado ('claro' u 'oscuro')."""
    path = os.path.join(_config_dir(), "tema.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            datos = json.load(f)
        tema = datos.get("tema") if isinstance(datos, dict) else datos
        if tema in PALETAS:
            return tema
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        pass
    return "claro"


def guardar_tema(tema: str) -> None:
    """Persiste la preferencia de tema preservando permisos del usuario real."""
    try:
        cfg_dir = _config_dir()
        os.makedirs(cfg_dir, exist_ok=True)
        _asegurar_propiedad(cfg_dir)
        path = os.path.join(cfg_dir, "tema.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"tema": tema}, f, ensure_ascii=False, indent=2)
        _asegurar_propiedad(path)
    except OSError:
        pass


def icono_app() -> QIcon:
    """Carga el icono SVG desde el repo o desde hicolor."""
    candidatos = [
        os.path.join(REPO_DIR, "icons", "msi-mystic.svg"),
        os.path.join(
            _resolver_usuario_real()[2],
            ".local",
            "share",
            "icons",
            "hicolor",
            "scalable",
            "apps",
            "msi-mystic.svg",
        ),
    ]
    for ruta in candidatos:
        if os.path.exists(ruta):
            return QIcon(ruta)
    return QIcon.fromTheme("msi-mystic")


# ---------------------------------------------------------------------------
# Widgets graficos personalizados
# ---------------------------------------------------------------------------
class ColorOrb(QWidget):
    """Circulo plano con el color activo, con un anillo tenue alrededor."""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(380, 380)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Clic para abrir la paleta de color")
        self._color = QColor(127, 119, 221)
        self._off = False
        self._off_ring = QColor("#c9c9d1")
        self._off_fill = QColor("#f1f1f3")

    def set_tema(self, p: dict) -> None:
        self._off_ring = QColor(p["orb_off_ring"])
        self._off_fill = QColor(p["orb_off_fill"])
        self.update()

    def set_color(self, color: ColorRGB, *, off: bool = False) -> None:
        self._color = QColor(color.r, color.g, color.b)
        self._off = off
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        outer_r = min(self.width(), self.height()) / 2.0 - 2.0
        inner_r = outer_r - 30.0

        ring = QColor(self._off_ring) if self._off else QColor(self._color)
        ring.setAlpha(95)
        p.setPen(QPen(ring, 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx, cy), outer_r, outer_r)

        fill = QColor(self._off_fill) if self._off else self._color
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawEllipse(QPointF(cx, cy), inner_r, inner_r)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit()


class GradientSlider(QWidget):
    """Deslizador horizontal dibujado: degradado de tono o relleno de brillo."""

    valueChanged = Signal(float)

    HUE_STOPS = [
        (0.00, "#f0483e"),
        (0.10, "#f27a32"),
        (0.22, "#efc23c"),
        (0.36, "#9fc84a"),
        (0.50, "#3dbb70"),
        (0.62, "#22b3a2"),
        (0.72, "#3a95e0"),
        (0.82, "#6c6fd8"),
        (0.92, "#a95bd2"),
        (1.00, "#e2579a"),
    ]

    def __init__(self, mode: str = "fill", parent=None):
        super().__init__(parent)
        self._mode = mode
        self._value = 1.0
        self._color = QColor("#7F77DD")
        self._dragging = False
        self._track_color = QColor("#ededf0")
        self._handle_border = QColor("#e3e3e8")
        self._handle_fill = QColor("#ffffff")
        self.setFixedHeight(38)
        self.setMinimumWidth(220)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)

    def set_tema(self, p: dict) -> None:
        self._track_color = QColor(p["track"])
        self._handle_border = QColor(p["handle_border"])
        self._handle_fill = QColor(p["handle_fill"])
        self.update()

    def set_value(self, value: float) -> None:
        self._value = max(0.0, min(1.0, float(value)))
        self.update()

    def set_color(self, color: QColor) -> None:
        self._color = QColor(color)
        self.update()

    def _geom(self) -> tuple[float, float]:
        return 17.0, float(self.width()) - 17.0

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        left, right = self._geom()
        width = max(1.0, right - left)
        h = 12.0
        y = (self.height() - h) / 2.0
        radius = h / 2.0

        track = QPainterPath()
        track.addRoundedRect(left, y, width, h, radius, radius)
        if self._mode == "hue":
            grad = QLinearGradient(left, 0.0, right, 0.0)
            for pos, col in self.HUE_STOPS:
                grad.setColorAt(pos, QColor(col))
            p.fillPath(track, grad)
        else:
            p.fillPath(track, QColor(self._track_color))
            fill_w = width * self._value
            if fill_w > 0.5:
                fill = QPainterPath()
                fill.addRoundedRect(left, y, fill_w, h, radius, radius)
                p.fillPath(fill, self._color)

        x = left + width * self._value
        cy = self.height() / 2.0
        p.setPen(QPen(QColor(self._handle_border), 1.2))
        p.setBrush(QColor(self._handle_fill))
        p.drawEllipse(QPointF(x, cy), 15.0, 15.0)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._color))
        p.drawEllipse(QPointF(x, cy), 8.0, 8.0)

    def _set_from_x(self, x: float) -> None:
        left, right = self._geom()
        if right <= left:
            return
        v = max(0.0, min(1.0, (x - left) / (right - left)))
        if abs(v - self._value) < 1e-6:
            return
        self._value = v
        self.update()
        self.valueChanged.emit(v)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._dragging = True
            self._set_from_x(event.position().x())

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._set_from_x(event.position().x())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._dragging = False


class SlotButton(QPushButton):
    """Circulo de color guardado (o '+' discontinuo si esta vacio)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(50, 50)
        self.setCursor(Qt.PointingHandCursor)
        self.setFlat(True)
        self.setStyleSheet("background: transparent; border: none;")
        self._color: QColor | None = None
        self._selected = False
        self._hover = False
        self._empty = QColor("#cfd0d6")
        self._plus = QColor("#9a9ba3")
        self._hover_ring = QColor("#d7d7dd")
        self._selected_ring = QColor("#141416")

    def set_tema(self, p: dict) -> None:
        self._empty = QColor(p["slot_empty"])
        self._plus = QColor(p["slot_plus"])
        self._hover_ring = QColor(p["slot_hover"])
        self._selected_ring = QColor(p["ink"])
        self.update()

    def set_color_hex(self, hexv: str) -> None:
        self._color = QColor(f"#{hexv}") if hexv else None
        self.update()

    def set_selected(self, selected: bool) -> None:
        if self._selected != selected:
            self._selected = bool(selected)
            self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0

        if self._color is None:
            pen = QPen(self._empty, 1.3)
            pen.setDashPattern([3.0, 3.0])
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), 20.0, 20.0)
            p.setPen(QPen(self._plus, 1.7))
            p.drawLine(QPointF(cx - 8.0, cy), QPointF(cx + 8.0, cy))
            p.drawLine(QPointF(cx, cy - 8.0), QPointF(cx, cy + 8.0))
            return

        if self._selected or self._hover:
            ring = self._selected_ring if self._selected else self._hover_ring
            p.setPen(QPen(ring, 2.0))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), 24.0, 24.0)

        p.setPen(Qt.NoPen)
        p.setBrush(self._color)
        p.drawEllipse(QPointF(cx, cy), 20.0, 20.0)


# ---------------------------------------------------------------------------
# Puente thread-safe
# ---------------------------------------------------------------------------
class Puente(QObject):
    color_efecto = Signal(str)
    log = Signal(str)
    estado_hw = Signal(str, str)  # (texto, nivel: ok|warn|err)
    deteccion_lista = Signal(object, object)  # (Deteccion|None, EstadoHardware|None)


# ---------------------------------------------------------------------------
# Ventana principal
# ---------------------------------------------------------------------------
class Ventana(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MSI Mystic Light · MS-7D95")
        self.resize(1080, 760)
        self.setMinimumSize(980, 700)

        self.puente = Puente()
        self.puente.color_efecto.connect(self._on_color_efecto)
        self.puente.log.connect(self._on_log)
        self.puente.estado_hw.connect(self._on_estado_hw)
        self.puente.deteccion_lista.connect(self._on_deteccion_lista)

        self.color_actual = ColorRGB.desde_hex("7F77DD")
        self._h, self._s, self._v = colorsys.rgb_to_hsv(
            self.color_actual.r / 255.0,
            self.color_actual.g / 255.0,
            self.color_actual.b / 255.0,
        )
        self.modo_actual = "static"
        self._syncing_ui = False
        self._zona = "todo"
        self._slots: list[str] = [""] * MAX_PERSONALIZADOS
        self.tema = cargar_tema()
        self._estado_texto = "Detectando placa..."
        self._estado_nivel: str | None = None

        self.efecto_activo = False
        self._efecto_stop = threading.Event()
        self._efecto_hilo: threading.Thread | None = None

        self._puerto_detectado: int | None = None
        self._chip_detectado: str | None = None
        self._simulacion = (
            os.environ.get("MSI_MYSTIC_SIMULACION") == "1"
            or "--modo-simulacion" in sys.argv
        )
        self._modo_seguro = self._simulacion

        self._live_timer = QTimer(self)
        self._live_timer.setSingleShot(True)
        self._live_timer.setInterval(45)
        self._live_timer.timeout.connect(self._enviar_actual_a_hw)

        self._construir_ui()
        self._aplicar_tema(self.tema, guardar=False)
        self._cargar_personalizados_en_ui()
        self._sincronizar_ui_desde_color(self.color_actual)
        self._refrescar_botones_modo()

        if self._simulacion:
            self._log("Modo simulacion activado (sin acceso a /dev/port).")
            self._on_estado_hw("Modo simulacion", "warn")
        else:
            self._detectar_placa()

    # ------------------------------------------------------------------ UI
    def _construir_ui(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll)
        self.scroll = scroll

        content = QWidget()
        content.setObjectName("scrollContent")
        scroll.setWidget(content)

        main_lay = QVBoxLayout(content)
        main_lay.setContentsMargins(28, 22, 28, 20)
        main_lay.setSpacing(14)

        card = QFrame()
        card.setObjectName("card")
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(36, 28, 36, 30)
        card_lay.setSpacing(22)
        main_lay.addWidget(card, 1)

        # ---- Cabecera ------------------------------------------------------
        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        lbl_t = QLabel("Luces")
        lbl_t.setObjectName("appTitle")
        lbl_info = QLabel("Placa base, RAM y ventiladores")
        lbl_info.setObjectName("headerInfo")
        hdr.addWidget(lbl_t)
        hdr.addStretch(1)
        hdr.addWidget(lbl_info)
        card_lay.addLayout(hdr)

        # ---- Cuerpo en 2 columnas -----------------------------------------
        body = QHBoxLayout()
        body.setSpacing(36)
        card_lay.addLayout(body, 1)

        # -- Columna izquierda: vista previa --------------------------------
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addStretch(1)

        self.orb = ColorOrb()
        self.orb.clicked.connect(self._abrir_dialogo_color)
        left.addWidget(self.orb, 0, Qt.AlignHCenter)

        self.ent_hex = QLineEdit(f"#{self.color_actual.a_hex()}")
        self.ent_hex.setObjectName("hexDisplay")
        self.ent_hex.setAlignment(Qt.AlignCenter)
        self.ent_hex.setMaxLength(7)
        self.ent_hex.setFixedWidth(220)
        self.ent_hex.setValidator(
            QRegularExpressionValidator(QRegularExpression("^#?[0-9A-Fa-f]{0,6}$"))
        )
        self.ent_hex.editingFinished.connect(self._aplicar_desde_hex)
        left.addWidget(self.ent_hex, 0, Qt.AlignHCenter)

        self.lbl_rgb = QLabel("RGB 0, 0, 0")
        self.lbl_rgb.setObjectName("rgbText")
        self.lbl_rgb.setAlignment(Qt.AlignCenter)
        left.addWidget(self.lbl_rgb)

        left.addStretch(1)
        body.addLayout(left, 6)

        # -- Columna derecha: controles -------------------------------------
        right = QVBoxLayout()
        right.setSpacing(8)
        right.setContentsMargins(0, 4, 0, 0)

        lbl_zona = QLabel("Zona")
        lbl_zona.setObjectName("fieldLabel")
        right.addWidget(lbl_zona)

        zona_row = QHBoxLayout()
        zona_row.setSpacing(10)
        self.zona_buttons: dict[str, QPushButton] = {}
        for zid, zname in ZONAS:
            btn = QPushButton(zname)
            btn.setObjectName("segBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(40)
            btn.setChecked(zid == "todo")
            btn.clicked.connect(lambda _, z=zid: self._seleccionar_zona(z))
            self.zona_buttons[zid] = btn
            zona_row.addWidget(btn)
        zona_row.addStretch(1)
        right.addLayout(zona_row)

        self.lbl_zona_nota = QLabel("En esta placa solo hay un canal (JRGB1).")
        self.lbl_zona_nota.setObjectName("muted")
        self.lbl_zona_nota.setVisible(False)
        right.addWidget(self.lbl_zona_nota)

        right.addSpacing(10)

        lbl_tono = QLabel("Tono")
        lbl_tono.setObjectName("fieldLabel")
        right.addWidget(lbl_tono)
        self.hue_slider = GradientSlider("hue")
        self.hue_slider.valueChanged.connect(self._on_hue)
        right.addWidget(self.hue_slider)

        right.addSpacing(10)

        brillo_row = QHBoxLayout()
        lbl_brillo = QLabel("Brillo")
        lbl_brillo.setObjectName("fieldLabel")
        self.lbl_brillo_val = QLabel("100%")
        self.lbl_brillo_val.setObjectName("valueLabel")
        self.lbl_brillo_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        brillo_row.addWidget(lbl_brillo)
        brillo_row.addStretch(1)
        brillo_row.addWidget(self.lbl_brillo_val)
        right.addLayout(brillo_row)

        self.brillo_slider = GradientSlider("fill")
        self.brillo_slider.valueChanged.connect(self._on_brillo)
        right.addWidget(self.brillo_slider)

        right.addSpacing(10)

        lbl_guardados = QLabel("Guardados")
        lbl_guardados.setObjectName("fieldLabel")
        right.addWidget(lbl_guardados)

        slots_row = QHBoxLayout()
        slots_row.setSpacing(10)
        self.btn_personal: list[SlotButton] = []
        for i in range(MAX_PERSONALIZADOS):
            btn = SlotButton()
            btn.clicked.connect(lambda _, s=i: self._click_slot(s))
            btn.setContextMenuPolicy(Qt.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda pos, s=i: self._menu_slot(s, pos)
            )
            self.btn_personal.append(btn)
            slots_row.addWidget(btn)
        slots_row.addStretch(1)
        right.addLayout(slots_row)

        right.addSpacing(10)

        lbl_efecto = QLabel("Efecto")
        lbl_efecto.setObjectName("fieldLabel")
        right.addWidget(lbl_efecto)

        efecto_row = QHBoxLayout()
        efecto_row.setSpacing(10)
        self.effect_buttons: dict[str, QPushButton] = {}
        for eid, ename in EFECTOS:
            btn = QPushButton(ename)
            btn.setObjectName("segBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(40)
            btn.clicked.connect(lambda _, m=eid: self._seleccionar_modo(m))
            self.effect_buttons[eid] = btn
            efecto_row.addWidget(btn)
        efecto_row.addStretch(1)
        right.addLayout(efecto_row)

        right.addStretch(1)

        self.btn_aplicar = QPushButton("Aplicar")
        self.btn_aplicar.setObjectName("apply")
        self.btn_aplicar.setMinimumHeight(52)
        self.btn_aplicar.setCursor(Qt.PointingHandCursor)
        self.btn_aplicar.clicked.connect(self._enviar_actual_a_hw)
        right.addWidget(self.btn_aplicar)

        body.addLayout(right, 5)

        # ---- Pie: estado, presets y diagnostico ---------------------------
        foot = QHBoxLayout()
        foot.setSpacing(10)

        self.lbl_status = QLabel("Detectando placa...")
        self.lbl_status.setObjectName("statusPill")
        foot.addWidget(self.lbl_status)

        self.chk_live = QCheckBox("Aplicar en vivo")
        self.chk_live.setChecked(False)
        foot.addWidget(self.chk_live)
        foot.addStretch(1)

        self.btn_tema = QPushButton("Modo oscuro")
        self.btn_tema.setObjectName("ghost")
        self.btn_tema.setCursor(Qt.PointingHandCursor)
        self.btn_tema.clicked.connect(self._alternar_tema)
        foot.addWidget(self.btn_tema)

        self.btn_presets = QPushButton("Presets")
        self.btn_presets.setObjectName("ghost")
        self.btn_presets.setCursor(Qt.PointingHandCursor)
        self.btn_presets.clicked.connect(self._menu_presets)
        foot.addWidget(self.btn_presets)

        self.btn_diag_toggle = QPushButton("Diagnóstico  ▾")
        self.btn_diag_toggle.setObjectName("ghost")
        self.btn_diag_toggle.setCheckable(True)
        self.btn_diag_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_diag_toggle.clicked.connect(self._toggle_diagnostico)
        foot.addWidget(self.btn_diag_toggle)

        self.btn_apagar = QPushButton("Apagar LEDs")
        self.btn_apagar.setObjectName("danger")
        self.btn_apagar.setCursor(Qt.PointingHandCursor)
        self.btn_apagar.clicked.connect(self._apagar)
        foot.addWidget(self.btn_apagar)

        main_lay.addLayout(foot)

        # ---- Panel colapsable: Pines SuperIO & Diagnostico ----------------
        self.panel_diag = QFrame()
        self.panel_diag.setObjectName("card")
        self.panel_diag.setVisible(False)
        d_lay = QVBoxLayout(self.panel_diag)
        d_lay.setContentsMargins(24, 20, 24, 20)
        d_lay.setSpacing(12)

        top_diag = QHBoxLayout()
        top_diag.setSpacing(10)

        top_diag.addWidget(QLabel("Puerto SuperIO:"))
        self.cmb_puerto = QComboBox()
        self.cmb_puerto.addItems(["0x4E", "0x2E"])
        self.cmb_puerto.setCurrentText("0x4E")
        top_diag.addWidget(self.cmb_puerto)

        self.chk_inv_r = QCheckBox("Invertir R")
        self.chk_inv_g = QCheckBox("Invertir G")
        self.chk_inv_b = QCheckBox("Invertir B")
        for chk in (self.chk_inv_r, self.chk_inv_g, self.chk_inv_b):
            chk.stateChanged.connect(self._on_modo_opt_cambiado)
            top_diag.addWidget(chk)

        top_diag.addStretch(1)

        self.btn_habilitar_pines = QPushButton("Conectar pines RGB (0x09/0x2C)")
        self.btn_habilitar_pines.clicked.connect(self._forzar_pines_rgb)
        top_diag.addWidget(self.btn_habilitar_pines)

        self.btn_leer_regs = QPushButton("Leer registros")
        self.btn_leer_regs.clicked.connect(self._leer_registros_hw)
        top_diag.addWidget(self.btn_leer_regs)

        d_lay.addLayout(top_diag)

        modo_row = QHBoxLayout()
        modo_row.setSpacing(10)
        modo_row.addWidget(QLabel("Modo HW:"))
        self.cmb_modo_hw = QComboBox()
        self.cmb_modo_hw.addItems(["Fijo (estático)", "Pulso HW", "Parpadeo HW"])
        self.cmb_modo_hw.setFixedWidth(180)
        self.cmb_modo_hw.currentIndexChanged.connect(self._on_modo_hw_combo)
        modo_row.addWidget(self.cmb_modo_hw)
        modo_row.addStretch(1)
        d_lay.addLayout(modo_row)

        self.box_modo_opts = QWidget()
        self.box_modo_opts.setVisible(False)
        opt_lay = QHBoxLayout(self.box_modo_opts)
        opt_lay.setContentsMargins(0, 0, 0, 0)
        opt_lay.setSpacing(10)

        self.lbl_vel = QLabel("Duración paso HW:")
        self.lbl_vel.setObjectName("muted")
        self.sl_duracion = QSlider(Qt.Horizontal)
        self.sl_duracion.setRange(0, 511)
        self.sl_duracion.setValue(120)
        self.sl_duracion.setMinimumWidth(150)
        self.sl_duracion.valueChanged.connect(self._on_duracion_cambiada)
        self.lbl_duracion_val = QLabel("120")
        self.lbl_duracion_val.setObjectName("mono")
        self.lbl_duracion_val.setFixedWidth(36)
        self.lbl_duracion_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self.lbl_blink = QLabel("Parpadeo:")
        self.lbl_blink.setObjectName("muted")
        self.cmb_blink = QComboBox()
        self.cmb_blink.addItems([str(n) for n in range(1, 7)])
        self.cmb_blink.setCurrentText("2")
        self.cmb_blink.currentIndexChanged.connect(self._on_modo_opt_cambiado)
        self.cmb_blink.setFixedWidth(60)

        opt_lay.addWidget(self.lbl_vel)
        opt_lay.addWidget(self.sl_duracion, 1)
        opt_lay.addWidget(self.lbl_duracion_val)
        opt_lay.addWidget(self.lbl_blink)
        opt_lay.addWidget(self.cmb_blink)

        d_lay.addWidget(self.box_modo_opts)

        log_hdr = QHBoxLayout()
        lbl_log = QLabel("REGISTRO DE ACTIVIDAD")
        lbl_log.setObjectName("sectionTitle")
        log_hdr.addWidget(lbl_log)
        log_hdr.addStretch(1)
        btn_clear = QPushButton("Limpiar")
        btn_clear.setObjectName("ghost")
        btn_clear.clicked.connect(lambda: self.txt_log.clear())
        log_hdr.addWidget(btn_clear)
        d_lay.addLayout(log_hdr)

        self.txt_log = QTextEdit()
        self.txt_log.setObjectName("log")
        self.txt_log.setReadOnly(True)
        self.txt_log.setFixedHeight(130)
        d_lay.addWidget(self.txt_log)

        main_lay.addWidget(self.panel_diag)

    # -------------------------------------------------------------- Logging
    def _log(self, msg: str):
        self.puente.log.emit(msg)

    @Slot(str)
    def _on_log(self, msg: str):
        ts = time.strftime("%H:%M:%S")
        self.txt_log.append(f"[{ts}] {msg}")

    @Slot(str, str)
    def _on_estado_hw(self, texto: str, nivel: str):
        self._estado_texto = texto
        self._estado_nivel = nivel
        self._pintar_estado()

    def _pintar_estado(self):
        p = PALETAS[self.tema]
        nivel = self._estado_nivel or "warn"
        color = p["ok"] if nivel == "ok" else (p["warn"] if nivel == "warn" else p["err"])
        self.lbl_status.setText(f"●  {self._estado_texto}")
        self.lbl_status.setStyleSheet(
            f"QLabel#statusPill {{ color: {color}; border: 1px solid {color}; "
            f"background: {p['surface_alt']}; border-radius: 14px; padding: 5px 12px; "
            f"font-size: 12px; font-weight: 500; }}"
        )

    # ------------------------------------------------------------ Tema
    def _aplicar_tema(self, tema: str, guardar: bool = True):
        self.tema = tema if tema in PALETAS else "claro"
        p = PALETAS[self.tema]
        self.setStyleSheet(construir_qss(p))
        self.orb.set_tema(p)
        self.hue_slider.set_tema(p)
        self.brillo_slider.set_tema(p)
        for btn in self.btn_personal:
            btn.set_tema(p)
        self.btn_tema.setText("Modo claro" if self.tema == "oscuro" else "Modo oscuro")
        if self._estado_nivel is not None:
            self._pintar_estado()
        if guardar:
            guardar_tema(self.tema)

    def _alternar_tema(self):
        self._aplicar_tema("oscuro" if self.tema == "claro" else "claro")
        self._log(f"Tema: {self.tema}.")

    @Slot(str)
    def _on_color_efecto(self, hexv: str):
        try:
            c = ColorRGB.desde_hex(hexv)
        except ValueError:
            return
        self._sincronizar_ui_desde_color(c)

    # ------------------------------------------------------------ Deteccion
    def _puerto_activo(self) -> int:
        try:
            return int(self.cmb_puerto.currentText(), 16)
        except ValueError:
            return self._puerto_detectado or 0x4E

    def _detectar_placa(self):
        self._on_estado_hw("Detectando placa...", "warn")

        def _run():
            if not es_root():
                self._modo_seguro = True
                self.puente.estado_hw.emit("Sin root (modo simulacion)", "warn")
                self.puente.log.emit(
                    "Ejecutado sin permisos de root: /dev/port requiere root. Usa ./msi-mystic --gui."
                )
                self.puente.deteccion_lista.emit(None, None)
                return
            try:
                det = detectar(puertos=(0x4E, 0x2E), dry_run=False)
            except SuperIOError as e:
                self._modo_seguro = True
                self.puente.estado_hw.emit("Sin acceso a /dev/port", "err")
                self.puente.log.emit(f"Error SuperIO: {e}")
                self.puente.deteccion_lista.emit(None, None)
                return
            except Exception as e:
                self._modo_seguro = True
                self.puente.estado_hw.emit("Error de deteccion", "err")
                self.puente.log.emit(f"Error inesperado: {e}")
                self.puente.deteccion_lista.emit(None, None)
                return

            if det is None:
                self._modo_seguro = True
                self.puente.estado_hw.emit("SuperIO no detectado (simulacion)", "err")
                self.puente.log.emit("No se detecto NCT6795/NCT6797 en 0x4E ni 0x2E.")
                self.puente.deteccion_lista.emit(None, None)
                return

            estado = None
            try:
                with SuperIO(det.puerto, dry_run=False) as sio:
                    rgb = MSIRGB(sio, dry_run=False)
                    antes, despues = rgb.asegurar_pines_rgb()
                    if antes != despues:
                        self.puente.log.emit(
                            f"Pines RGB conectados en 0x09/0x2C: 0x{antes:02X} -> 0x{despues:02X}"
                        )
                    estado = rgb.leer_estado()
            except Exception as e:
                self.puente.log.emit(f"Aviso leyendo estado inicial: {e}")

            self._modo_seguro = False
            self.puente.deteccion_lista.emit(det, estado)

        threading.Thread(target=_run, daemon=True).start()

    @Slot(object, object)
    def _on_deteccion_lista(self, det, estado: EstadoHardware | None):
        if det is None:
            return
        self._puerto_detectado = det.puerto
        self._chip_detectado = det.chip_nombre
        self.cmb_puerto.setCurrentText(f"0x{det.puerto:02X}")

        placa = info_placa()
        board = placa.get("board") or "MS-7D95"
        self._on_estado_hw(
            f"{det.chip_nombre} @ 0x{det.puerto:02X} · Pines JRGB1 OK", "ok"
        )
        self._log(
            f"Placa: {placa.get('vendor', '?')} {board} | "
            f"Chip {det.chip_nombre} (0x{det.chip_id:04X}) en 0x{det.puerto:02X}"
        )

        if estado is not None:
            self._log(
                f"Estado inicial HW: pines 0x09/0x2C=0x{estado.pin_2c:02X}, "
                f"E0=0x{estado.reg_e0:02X}, E4=0x{estado.reg_e4:02X}, FF=0x{estado.reg_ff:02X}, "
                f"color=#{estado.color.a_hex()}"
            )
            self._syncing_ui = True
            try:
                self.chk_inv_r.setChecked(estado.invert[0])
                self.chk_inv_g.setChecked(estado.invert[1])
                self.chk_inv_b.setChecked(estado.invert[2])
                if estado.duracion > 0:
                    self.sl_duracion.setValue(estado.duracion)
                    self.lbl_duracion_val.setText(str(estado.duracion))
                if not estado.activo:
                    self.modo_actual = "off"
                elif estado.blink:
                    self.modo_actual = "blink"
                    self.cmb_blink.setCurrentText(str(estado.blink))
                elif estado.pulse:
                    self.modo_actual = "pulse"
                else:
                    self.modo_actual = "static"
                if estado.color.a_hex() != "000000":
                    self._sincronizar_ui_desde_color(estado.color)
            finally:
                self._syncing_ui = False
            self._refrescar_botones_modo()

    # ------------------------------------------------------------ Sincronia color
    def _sincronizar_ui_desde_color(self, color: ColorRGB) -> None:
        self._syncing_ui = True
        try:
            self.color_actual = color
            h, s, v = colorsys.rgb_to_hsv(
                color.r / 255.0, color.g / 255.0, color.b / 255.0
            )
            # Preservar tono/saturacion previos cuando el brillo baja a 0
            if v > 0.005:
                if s > 0.005 and abs(h - self._h) > 0.0015:
                    self._h = h
                self._s = s
            self._v = v

            self.orb.set_color(color, off=(self.modo_actual == "off"))
            self.ent_hex.setText(f"#{color.a_hex()}")
            self.lbl_rgb.setText(f"RGB {color.r}, {color.g}, {color.b}")

            self.hue_slider.set_value(self._h)
            self.hue_slider.set_color(
                QColor.fromHsvF(self._h, max(self._s, 0.45), 1.0)
            )
            self.brillo_slider.set_value(self._v)
            if self._v < 0.02:
                self.brillo_slider.set_color(
                    QColor.fromHsvF(self._h, max(self._s, 0.35), 1.0)
                )
            else:
                self.brillo_slider.set_color(QColor(color.r, color.g, color.b))
            self.lbl_brillo_val.setText(f"{round(self._v * 100)}%")
            self._marcar_slot_actual(color.a_hex())
        finally:
            self._syncing_ui = False

    def _color_desde_hsv(self) -> ColorRGB:
        r, g, b = colorsys.hsv_to_rgb(self._h, self._s, self._v)
        return ColorRGB(int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))

    @Slot(float)
    def _on_hue(self, h: float):
        if self._syncing_ui:
            return
        self._h = h % 1.0
        if self._v < 0.05:
            self._v = 1.0
        self._cuando_cambia_color_usuario(self._color_desde_hsv())

    @Slot(float)
    def _on_brillo(self, v: float):
        if self._syncing_ui:
            return
        self._v = max(0.0, min(1.0, v))
        self._cuando_cambia_color_usuario(self._color_desde_hsv())

    def _cuando_cambia_color_usuario(self, color: ColorRGB):
        if self.modo_actual in ("off", "rainbow"):
            self._seleccionar_modo("static", aplicar=False)
        self._sincronizar_ui_desde_color(color)
        if self.chk_live.isChecked():
            if self.modo_actual == "breathing" and self.efecto_activo:
                self._iniciar_efecto("breathing")
            else:
                self._live_timer.start()

    def _aplicar_desde_hex(self):
        if self._syncing_ui:
            return
        texto = self.ent_hex.text().strip().lstrip("#").upper()
        actual = self.color_actual.a_hex()
        if len(texto) != 6:
            self.ent_hex.setText(f"#{actual}")
            return
        try:
            c = ColorRGB.desde_hex(texto)
        except ValueError:
            self.ent_hex.setText(f"#{actual}")
            return
        if texto == actual:
            self.ent_hex.setText(f"#{actual}")
            return
        if self.modo_actual in ("off", "rainbow"):
            self._seleccionar_modo("static", aplicar=False)
        self._sincronizar_ui_desde_color(c)
        self._enviar_actual_a_hw()

    def _aplicar_preset(self, hexv: str):
        c = ColorRGB.desde_hex(hexv)
        if self.modo_actual in ("off", "rainbow"):
            self._seleccionar_modo("static", aplicar=False)
        self._sincronizar_ui_desde_color(c)
        self._enviar_actual_a_hw()

    def _abrir_dialogo_color(self):
        init = QColor(self.color_actual.r, self.color_actual.g, self.color_actual.b)
        qc = QColorDialog.getColor(init, self, "Seleccionar color RGB")
        if qc.isValid():
            c = ColorRGB(qc.red(), qc.green(), qc.blue())
            if self.modo_actual in ("off", "rainbow"):
                self._seleccionar_modo("static", aplicar=False)
            self._sincronizar_ui_desde_color(c)
            self._enviar_actual_a_hw()

    # ------------------------------------------------------------ Modos y HW
    def _refrescar_botones_modo(self):
        self._syncing_ui = True
        try:
            for mid, btn in self.effect_buttons.items():
                btn.setChecked(mid == self.modo_actual)
            idx = {"static": 0, "pulse": 1, "blink": 2}.get(self.modo_actual)
            if idx is not None:
                self.cmb_modo_hw.setCurrentIndex(idx)
            self._actualizar_controles_modo()
        finally:
            self._syncing_ui = False
        self.orb.set_color(self.color_actual, off=(self.modo_actual == "off"))

    def _seleccionar_modo(self, modo: str, aplicar: bool = True):
        self.modo_actual = modo
        self._refrescar_botones_modo()
        if aplicar:
            self._enviar_actual_a_hw()

    def _actualizar_controles_modo(self):
        m = self.modo_actual
        usa_vel = m in ("pulse", "blink", "breathing", "rainbow")
        usa_blink = m == "blink"
        self.box_modo_opts.setVisible(usa_vel)
        self.lbl_blink.setVisible(usa_blink)
        self.cmb_blink.setVisible(usa_blink)
        if m in ("pulse", "blink"):
            self.lbl_vel.setText("Duración paso HW:")
        elif m in ("breathing", "rainbow"):
            self.lbl_vel.setText("Velocidad efecto SW:")

    def _seleccionar_zona(self, zona: str):
        self._zona = zona
        if zona in self.zona_buttons:
            self.zona_buttons[zona].setChecked(True)
        self.lbl_zona_nota.setVisible(zona != "todo")

    def _on_modo_hw_combo(self, idx: int):
        if self._syncing_ui:
            return
        if 0 <= idx <= 2:
            self._seleccionar_modo(("static", "pulse", "blink")[idx])

    def _on_duracion_cambiada(self, val: int):
        self.lbl_duracion_val.setText(str(val))
        if not self._syncing_ui and self.chk_live.isChecked():
            if self.modo_actual in ("pulse", "blink"):
                self._live_timer.start()

    def _on_modo_opt_cambiado(self):
        if not self._syncing_ui and self.chk_live.isChecked():
            self._live_timer.start()

    def _inverts_actuales(self) -> tuple[bool, bool, bool]:
        return (
            self.chk_inv_r.isChecked(),
            self.chk_inv_g.isChecked(),
            self.chk_inv_b.isChecked(),
        )

    def _enviar_actual_a_hw(self):
        m = self.modo_actual
        if m == "off":
            self._apagar()
            return
        if m in ("rainbow", "breathing"):
            self._iniciar_efecto(m)
            return

        self._detener_efecto(silencioso=True)
        color = self.color_actual
        pulse = m == "pulse"
        blink = int(self.cmb_blink.currentText()) if m == "blink" else 0
        dur = self.sl_duracion.value()
        invert = self._inverts_actuales()

        if self._modo_seguro:
            self._log(
                f"[simulacion] Modo={m} zona={self._zona} color=#{color.a_hex()} "
                f"dur={dur} blink={blink}"
            )
            return

        puerto = self._puerto_activo()

        def _run():
            try:
                with SuperIO(puerto, dry_run=False) as sio:
                    rgb = MSIRGB(sio, dry_run=False)
                    rgb._aplicar(
                        color,
                        enable=True,
                        pulse=pulse,
                        blink=blink,
                        duracion=dur,
                        invert=invert,
                    )
                self.puente.log.emit(
                    f"Aplicado #{color.a_hex()} (modo={m}, zona={self._zona}, "
                    f"puerto=0x{puerto:02X})"
                )
            except SuperIOError as e:
                self._modo_seguro = True
                self.puente.estado_hw.emit("Error de acceso hardware", "err")
                self.puente.log.emit(f"Error hardware: {e}")
            except Exception as e:
                self.puente.log.emit(f"Error inesperado: {e}")

        threading.Thread(target=_run, daemon=True).start()

    def _apagar(self):
        self._detener_efecto(silencioso=True)
        self.modo_actual = "off"
        self._refrescar_botones_modo()

        if self._modo_seguro:
            self._log("[simulacion] LEDs apagados.")
            return

        puerto = self._puerto_activo()

        def _run():
            try:
                with SuperIO(puerto, dry_run=False) as sio:
                    MSIRGB(sio, dry_run=False).off()
                self.puente.log.emit(f"LEDs apagados en 0x{puerto:02X}.")
            except SuperIOError as e:
                self.puente.log.emit(f"Error al apagar: {e}")

        threading.Thread(target=_run, daemon=True).start()

    # ------------------------------------------------------------ Efectos SW
    def _detener_efecto(self, silencioso: bool = False):
        self.efecto_activo = False
        self._efecto_stop.set()
        if self._efecto_hilo is not None and self._efecto_hilo.is_alive():
            self._efecto_hilo.join(timeout=1.0)
        self._efecto_hilo = None
        if not silencioso:
            self._log("Efecto software detenido.")

    def _iniciar_efecto(self, tipo: str):
        self._detener_efecto(silencioso=True)
        self.efecto_activo = True
        self._efecto_stop.clear()
        color_base = self.color_actual
        puerto = self._puerto_activo()
        invert = self._inverts_actuales()

        def _bucle():
            fase = 0.0
            while self.efecto_activo and not self._efecto_stop.is_set():
                dur_val = self.sl_duracion.value()
                # Mapear 0..511 a paso de velocidad (mayor duracion = mas lento, o invertido suave)
                vel = 0.6 + (511 - dur_val) / 140.0
                if tipo == "rainbow":
                    r, g, b = colorsys.hsv_to_rgb((fase / 360.0) % 1.0, 1.0, 1.0)
                    c = ColorRGB(int(r * 255), int(g * 255), int(b * 255))
                else:
                    k = (math.sin(fase * 0.08) + 1.0) / 2.0
                    c = ColorRGB(
                        int(color_base.r * k),
                        int(color_base.g * k),
                        int(color_base.b * k),
                    )
                self.puente.color_efecto.emit(c.a_hex())
                if not self._modo_seguro:
                    try:
                        with SuperIO(puerto, dry_run=False) as sio:
                            MSIRGB(sio, dry_run=False).set_color(c, invert=invert)
                    except SuperIOError as e:
                        self._modo_seguro = True
                        self.puente.estado_hw.emit("Error en efecto", "err")
                        self.puente.log.emit(f"Error efecto: {e}")
                        break
                fase = (fase + vel) % 36000.0
                if self._efecto_stop.wait(0.033):
                    break

        self._efecto_hilo = threading.Thread(target=_bucle, daemon=True)
        self._efecto_hilo.start()
        self._log(f"Efecto software iniciado: {tipo}")

    # ------------------------------------------------------------ Slots pers.
    def _cargar_personalizados_en_ui(self):
        self._slots = cargar_personalizados()
        for i, btn in enumerate(self.btn_personal):
            hexv = self._slots[i] if i < len(self._slots) else ""
            if hexv:
                btn.set_color_hex(hexv)
                btn.setToolTip(
                    f"Slot {i + 1}: #{hexv}\nClic: aplicar · Clic derecho: opciones"
                )
            else:
                btn.set_color_hex("")
                btn.setToolTip(
                    f"Slot {i + 1} vacío\nClic para guardar el color actual"
                )
        self._marcar_slot_actual(self.color_actual.a_hex())

    def _marcar_slot_actual(self, hexv: str):
        objetivo = hexv.upper()
        seleccionado = None
        for i, guardado in enumerate(self._slots):
            if guardado and guardado.upper() == objetivo:
                seleccionado = i
                break
        for i, btn in enumerate(self.btn_personal):
            btn.set_selected(i == seleccionado)

    def _click_slot(self, slot: int):
        colores = list(self._slots)
        if slot < len(colores) and colores[slot]:
            c = ColorRGB.desde_hex(colores[slot])
            if self.modo_actual in ("off", "rainbow"):
                self._seleccionar_modo("static", aplicar=False)
            self._sincronizar_ui_desde_color(c)
            self._enviar_actual_a_hw()
            self._log(f"Slot {slot + 1} aplicado: #{colores[slot]}")
        else:
            hexv = self.color_actual.a_hex()
            colores[slot] = hexv
            guardar_personalizados(colores)
            self._cargar_personalizados_en_ui()
            self._log(f"Color #{hexv} guardado en slot {slot + 1}")

    def _menu_slot(self, slot: int, pos):
        colores = list(self._slots)
        btn = self.btn_personal[slot]
        menu = QMenu(self)
        if colores[slot]:
            act_apply = menu.addAction(f"Aplicar #{colores[slot]}")
            act_save = menu.addAction(f"Sobrescribir con #{self.color_actual.a_hex()}")
            act_del = menu.addAction("Borrar slot")
            chosen = menu.exec(btn.mapToGlobal(pos))
            if chosen == act_apply:
                self._click_slot(slot)
            elif chosen == act_save:
                colores[slot] = self.color_actual.a_hex()
                guardar_personalizados(colores)
                self._cargar_personalizados_en_ui()
            elif chosen == act_del:
                colores[slot] = ""
                guardar_personalizados(colores)
                self._cargar_personalizados_en_ui()
                self._log(f"Slot {slot + 1} borrado")
        else:
            act_save = menu.addAction(f"Guardar #{self.color_actual.a_hex()}")
            if menu.exec(btn.mapToGlobal(pos)) == act_save:
                self._click_slot(slot)

    def _menu_presets(self):
        menu = QMenu(self)
        for nom, hexv in PRESETS:
            act = menu.addAction(f"{nom}  ·  #{hexv}")
            act.triggered.connect(lambda _, h=hexv: self._aplicar_preset(h))
        menu.exec(self.btn_presets.mapToGlobal(self.btn_presets.rect().bottomLeft()))

    # ------------------------------------------------------------ Diagnostico
    def _toggle_diagnostico(self):
        vis = self.btn_diag_toggle.isChecked()
        self.panel_diag.setVisible(vis)
        self.btn_diag_toggle.setText("Diagnóstico  ▴" if vis else "Diagnóstico  ▾")
        if vis:
            QTimer.singleShot(
                0, lambda: self.scroll.ensureWidgetVisible(self.panel_diag)
            )

    def _forzar_pines_rgb(self):
        if self._modo_seguro:
            self._log("[simulacion] Pines 0x09/0x2C bit 0x10 habilitados.")
            return
        puerto = self._puerto_activo()

        def _run():
            try:
                with SuperIO(puerto, dry_run=False) as sio:
                    rgb = MSIRGB(sio, dry_run=False)
                    antes, despues = rgb.asegurar_pines_rgb()
                    est = rgb.leer_estado()
                self.puente.log.emit(
                    f"Pines RGB (0x09/0x2C): antes=0x{antes:02X}, despues=0x{despues:02X} | "
                    f"E0=0x{est.reg_e0:02X}, FF=0x{est.reg_ff:02X}"
                )
            except SuperIOError as e:
                self.puente.log.emit(f"Error habilitando pines: {e}")

        threading.Thread(target=_run, daemon=True).start()

    def _leer_registros_hw(self):
        if self._modo_seguro:
            self._log("[simulacion] Sin lectura de registros reales.")
            return
        puerto = self._puerto_activo()

        def _run():
            try:
                with SuperIO(puerto, dry_run=False) as sio:
                    cid = sio.leer_id()
                    est = MSIRGB(sio, dry_run=False).leer_estado()
                self.puente.log.emit(
                    f"Diagnostico @ 0x{puerto:02X} (chip=0x{cid:04X}): "
                    f"0x09/0x2C=0x{est.pin_2c:02X} ({'OK' if est.pines_habilitados else 'OFF'}), "
                    f"E0=0x{est.reg_e0:02X}, E4=0x{est.reg_e4:02X}, "
                    f"FD=0x{est.reg_fd:02X}, FE=0x{est.reg_fe:02X}, FF=0x{est.reg_ff:02X}, "
                    f"color=#{est.color.a_hex()}"
                )
            except SuperIOError as e:
                self.puente.log.emit(f"Error leyendo registros: {e}")

        threading.Thread(target=_run, daemon=True).start()

    def closeEvent(self, event):
        self._detener_efecto(silencioso=True)
        super().closeEvent(event)


def main():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    app.setApplicationName("MSI Mystic Light")
    app.setDesktopFileName("msi-mystic")
    app.setWindowIcon(icono_app())
    ventana = Ventana()
    ventana.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
