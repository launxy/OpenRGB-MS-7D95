"""GUI Qt6 (PySide6) para MSI Mystic Light MS-7D95.

Diseno oscuro minimalista con rueda de color HSV, preview en vivo,
modos por hardware/software, presets, 6 slots personalizados y diagnostico
de pines SuperIO (0x09/0x2C + banco 0x12).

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
    QSize,
    Qt,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QFont,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
    QRegularExpressionValidator,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .controller import ColorRGB, EstadoHardware, MSIRGB
from .superio import SuperIO, SuperIOError, detectar, es_root, info_placa

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(PACKAGE_DIR)
MAX_PERSONALIZADOS = 6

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
    ("static", "Estatico", "Color fijo JRGB1"),
    ("pulse", "Pulso HW", "Suave en chip"),
    ("blink", "Parpadeo HW", "Ritmo 1-6 en chip"),
    ("breathing", "Respiracion", "Efecto suave SW"),
    ("rainbow", "Arcoiris", "Espectro continuo"),
    ("off", "Apagado", "Desactiva LEDs"),
]

BG = "#08090c"
SURFACE = "#101218"
SURFACE_ALT = "#161922"
BORDER = "#222634"
TEXT = "#f3f4f8"
MUTED = "#8a92a6"
ACCENT = "#00e676"
DANGER = "#ff5c6c"
WARN = "#fbbf24"

QSS = f"""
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
    width: 8px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QLabel {{
    background: transparent;
}}
QLabel#title {{
    font-size: 19px;
    font-weight: 700;
    letter-spacing: -0.2px;
}}
QLabel#subtitle {{
    color: {MUTED};
    font-size: 12px;
}}
QLabel#sectionTitle {{
    color: {MUTED};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.9px;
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
QFrame#card {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 16px;
}}
QFrame#subcard {{
    background: {SURFACE_ALT};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QLabel#statusPill {{
    background: {SURFACE_ALT};
    border: 1px solid {BORDER};
    border-radius: 14px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 600;
}}
QLineEdit, QComboBox, QSpinBox, QTextEdit {{
    background: {SURFACE_ALT};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 6px 10px;
    selection-background-color: {ACCENT};
    selection-color: #04150c;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border: 1px solid {ACCENT};
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QPushButton {{
    background: {SURFACE_ALT};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 8px 14px;
    font-weight: 600;
}}
QPushButton:hover {{
    border: 1px solid #384057;
    background: #1c202c;
}}
QPushButton:pressed {{
    background: #13161f;
}}
QPushButton:disabled {{
    color: #555c70;
    border-color: #191c26;
}}
QPushButton#primary {{
    background: {ACCENT};
    color: #03150b;
    border: 1px solid {ACCENT};
    font-weight: 700;
}}
QPushButton#primary:hover {{
    background: #2ef28f;
    border-color: #2ef28f;
}}
QPushButton#danger {{
    background: #1f1216;
    color: {DANGER};
    border: 1px solid #3f1d24;
}}
QPushButton#danger:hover {{
    background: #2c161c;
    border-color: {DANGER};
}}
QPushButton#ghost {{
    background: transparent;
    border: 1px solid {BORDER};
    color: {MUTED};
    padding: 6px 12px;
    font-size: 12px;
}}
QPushButton#ghost:hover {{
    color: {TEXT};
    border-color: #384057;
}}
QPushButton#modeBtn {{
    text-align: left;
    padding: 10px 12px;
    border-radius: 12px;
    background: {SURFACE_ALT};
    border: 1px solid {BORDER};
}}
QPushButton#modeBtn:hover {{
    border: 1px solid #3a435c;
}}
QPushButton#modeBtn:checked {{
    background: #0d231a;
    border: 1px solid {ACCENT};
    color: {TEXT};
}}
QPushButton#presetBtn {{
    padding: 6px 8px;
    border-radius: 10px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#slotBtn {{
    min-width: 38px;
    max-width: 38px;
    min-height: 38px;
    max-height: 38px;
    border-radius: 19px;
    padding: 0px;
    font-size: 16px;
    font-weight: 700;
}}
QCheckBox {{
    spacing: 8px;
    color: {TEXT};
}}
QCheckBox::indicator {{
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1px solid {BORDER};
    background: {SURFACE_ALT};
}}
QCheckBox::indicator:checked {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
}}
QSlider::groove:horizontal {{
    height: 6px;
    border-radius: 3px;
    background: #1d212d;
}}
QSlider::handle:horizontal {{
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border-radius: 8px;
    background: #ffffff;
    border: 2px solid #0b0d12;
}}
QSlider#slR::groove:horizontal {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #1d1518, stop:1 #ef4444); }}
QSlider#slG::groove:horizontal {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #121f18, stop:1 #22c55e); }}
QSlider#slB::groove:horizontal {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #131a26, stop:1 #3b82f6); }}
QToolTip {{
    background: {SURFACE_ALT};
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 5px 8px;
    border-radius: 6px;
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


def cargar_personalizados() -> list[str]:
    """Lee los 6 slots de colores personalizados."""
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
    return [""] * MAX_PERSONALIZADOS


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
class ColorWheel(QWidget):
    """Rueda de color HSV interactiva pintada con QPainter."""

    hsvChanged = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(216, 216)
        self.setCursor(Qt.CrossCursor)
        self._h = 0.42
        self._s = 1.0
        self._v = 1.0
        self._cache: QImage | None = None
        self._cache_v = -1.0
        self._dragging = False

    def set_hsv(self, h: float, s: float, v: float) -> None:
        self._h = h % 1.0
        self._s = max(0.0, min(1.0, s))
        v = max(0.0, min(1.0, v))
        if abs(v - self._v) > 0.005:
            self._v = v
            self._cache = None
        self.update()

    def _rebuild_cache(self) -> None:
        w, h = self.width(), self.height()
        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        cx, cy = w / 2.0, h / 2.0
        radius = min(w, h) / 2.0 - 6.0

        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)

        # Conical hue gradient + radial white-to-transparent saturation overlay
        conic = QConicalGradient(cx, cy, 0.0)
        for step in range(7):
            frac = step / 6.0
            c = QColor.fromHsvF((1.0 - frac) % 1.0, 1.0, max(0.15, self._v))
            conic.setColorAt(frac, c)
        p.setPen(Qt.NoPen)
        p.setBrush(conic)
        p.drawEllipse(QPointF(cx, cy), radius, radius)

        rad = QRadialGradient(cx, cy, radius)
        v_int = int(max(0.15, self._v) * 255)
        rad.setColorAt(0.0, QColor(v_int, v_int, v_int, 255))
        rad.setColorAt(1.0, QColor(v_int, v_int, v_int, 0))
        p.setBrush(rad)
        p.drawEllipse(QPointF(cx, cy), radius, radius)

        # Subtle outer ring
        p.setPen(QPen(QColor(BORDER), 1.5))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx, cy), radius, radius)
        p.end()

        self._cache = img
        self._cache_v = self._v

    def paintEvent(self, event):
        if self._cache is None or abs(self._cache_v - self._v) > 0.005:
            self._rebuild_cache()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self._cache is not None:
            p.drawImage(0, 0, self._cache)

        cx, cy = self.width() / 2.0, self.height() / 2.0
        radius = min(self.width(), self.height()) / 2.0 - 6.0
        angle = self._h * 2.0 * math.pi
        px = cx + math.cos(angle) * self._s * radius
        py = cy - math.sin(angle) * self._s * radius

        p.setPen(QPen(QColor("#000000"), 3.0))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(px, py), 7.0, 7.0)
        p.setPen(QPen(QColor("#ffffff"), 2.0))
        p.drawEllipse(QPointF(px, py), 7.0, 7.0)

    def _pick(self, pos: QPointF) -> None:
        cx, cy = self.width() / 2.0, self.height() / 2.0
        radius = min(self.width(), self.height()) / 2.0 - 6.0
        dx = pos.x() - cx
        dy = cy - pos.y()
        dist = math.hypot(dx, dy)
        s = min(1.0, dist / radius) if radius > 0 else 0.0
        angle = math.atan2(dy, dx)
        if angle < 0:
            angle += 2.0 * math.pi
        h = angle / (2.0 * math.pi)
        self._h = h
        self._s = s
        self.update()
        self.hsvChanged.emit(h, s)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._dragging = True
            self._pick(event.position())

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._pick(event.position())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._dragging = False


class BrightnessBar(QWidget):
    """Barra vertical de brillo (Value) para acompañar la rueda de color."""

    valueChanged = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(26, 216)
        self.setCursor(Qt.SizeVerCursor)
        self._h = 0.42
        self._s = 1.0
        self._v = 1.0
        self._dragging = False

    def set_hsv(self, h: float, s: float, v: float) -> None:
        self._h = h % 1.0
        self._s = max(0.0, min(1.0, s))
        self._v = max(0.0, min(1.0, v))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        margin = 6.0
        bar_rect_x = 5.0
        bar_w = self.width() - 10.0
        bar_h = self.height() - 2.0 * margin

        top_color = QColor.fromHsvF(self._h, self._s, 1.0)
        grad = QLinearGradient(0, margin, 0, margin + bar_h)
        grad.setColorAt(0.0, top_color)
        grad.setColorAt(1.0, QColor("#050507"))

        p.setPen(QPen(QColor(BORDER), 1.0))
        p.setBrush(grad)
        p.drawRoundedRect(bar_rect_x, margin, bar_w, bar_h, 7, 7)

        y = margin + (1.0 - self._v) * bar_h
        p.setPen(QPen(QColor("#000000"), 2.5))
        p.setBrush(QColor("#ffffff"))
        p.drawRoundedRect(2.0, y - 4.0, self.width() - 4.0, 8.0, 4, 4)

    def _pick(self, pos: QPointF) -> None:
        margin = 6.0
        bar_h = self.height() - 2.0 * margin
        v = 1.0 - (pos.y() - margin) / bar_h
        v = max(0.0, min(1.0, v))
        self._v = v
        self.update()
        self.valueChanged.emit(v)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._dragging = True
            self._pick(event.position())

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._pick(event.position())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._dragging = False


class RgbPreviewOrb(QWidget):
    """Indicador circular luminoso del color RGB activo."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(94, 94)
        self._color = QColor(0, 230, 118)
        self._off = False

    def set_color(self, color: ColorRGB, *, off: bool = False) -> None:
        self._color = QColor(color.r, color.g, color.b)
        self._off = off
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        outer_r = min(self.width(), self.height()) / 2.0 - 2.0
        inner_r = outer_r - 11.0

        if not self._off:
            glow = QRadialGradient(cx, cy, outer_r)
            c1 = QColor(self._color)
            c1.setAlpha(135)
            c2 = QColor(self._color)
            c2.setAlpha(0)
            glow.setColorAt(0.45, c1)
            glow.setColorAt(1.0, c2)
            p.setPen(Qt.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QPointF(cx, cy), outer_r, outer_r)

        fill = QColor("#0d0f14") if self._off else self._color
        p.setPen(QPen(QColor(BORDER), 2.0))
        p.setBrush(fill)
        p.drawEllipse(QPointF(cx, cy), inner_r, inner_r)

        # Hex text inside orb with auto contrast
        lum = 0.299 * fill.red() + 0.587 * fill.green() + 0.114 * fill.blue()
        txt_color = QColor("#07090d") if lum > 145 else QColor("#f3f4f8")
        p.setPen(txt_color)
        f = QFont("JetBrains Mono", 9)
        f.setBold(True)
        p.setFont(f)
        label = "OFF" if self._off else f"#{fill.name()[1:].upper()}"
        p.drawText(self.rect(), Qt.AlignCenter, label)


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
        self.resize(920, 670)
        self.setMinimumSize(780, 560)

        self.puente = Puente()
        self.puente.color_efecto.connect(self._on_color_efecto)
        self.puente.log.connect(self._on_log)
        self.puente.estado_hw.connect(self._on_estado_hw)
        self.puente.deteccion_lista.connect(self._on_deteccion_lista)

        self.color_actual = ColorRGB(0, 230, 118)
        self._h, self._s, self._v = colorsys.rgb_to_hsv(
            self.color_actual.r / 255.0,
            self.color_actual.g / 255.0,
            self.color_actual.b / 255.0,
        )
        self.modo_actual = "static"
        self._syncing_ui = False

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
        self.setStyleSheet(QSS)
        self._cargar_personalizados_en_ui()
        self._sincronizar_ui_desde_color(self.color_actual)
        self._actualizar_controles_modo()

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

        content = QWidget()
        content.setObjectName("scrollContent")
        scroll.setWidget(content)

        main_lay = QVBoxLayout(content)
        main_lay.setContentsMargins(22, 18, 22, 18)
        main_lay.setSpacing(14)

        # ---- Header -------------------------------------------------------
        hdr = QHBoxLayout()
        hdr.setSpacing(12)

        ico_lbl = QLabel()
        ico = icono_app()
        if not ico.isNull():
            ico_lbl.setPixmap(ico.pixmap(QSize(38, 38)))
        ico_lbl.setFixedSize(38, 38)
        hdr.addWidget(ico_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        lbl_t = QLabel("MSI Mystic Light")
        lbl_t.setObjectName("title")
        lbl_s = QLabel("PRO B550M-P GEN3 (MS-7D95)  ·  Pines JRGB1 12V  ·  SuperIO Banco 0x12")
        lbl_s.setObjectName("subtitle")
        title_col.addWidget(lbl_t)
        title_col.addWidget(lbl_s)
        hdr.addLayout(title_col, 1)

        self.lbl_status = QLabel("Detectando placa...")
        self.lbl_status.setObjectName("statusPill")
        hdr.addWidget(self.lbl_status)

        self.btn_redetectar = QPushButton("Reintentar")
        self.btn_redetectar.setObjectName("ghost")
        self.btn_redetectar.setVisible(False)
        self.btn_redetectar.clicked.connect(self._detectar_placa)
        hdr.addWidget(self.btn_redetectar)

        main_lay.addLayout(hdr)

        # ---- Cuerpo en 2 columnas -----------------------------------------
        cols = QHBoxLayout()
        cols.setSpacing(14)
        main_lay.addLayout(cols, 1)

        # -- Columna izquierda: Color Studio --------------------------------
        card_color = QFrame()
        card_color.setObjectName("card")
        c_lay = QVBoxLayout(card_color)
        c_lay.setContentsMargins(18, 16, 18, 16)
        c_lay.setSpacing(14)

        sec_c = QLabel("SELECTOR DE COLOR")
        sec_c.setObjectName("sectionTitle")
        c_lay.addWidget(sec_c)

        # Rueda + Barra de brillo + Preview
        wheel_row = QHBoxLayout()
        wheel_row.setSpacing(12)

        self.wheel = ColorWheel()
        self.wheel.hsvChanged.connect(self._on_wheel_hsv)
        wheel_row.addWidget(self.wheel)

        self.bar_v = BrightnessBar()
        self.bar_v.valueChanged.connect(self._on_bar_v)
        wheel_row.addWidget(self.bar_v)

        preview_col = QVBoxLayout()
        preview_col.setSpacing(8)
        preview_col.setAlignment(Qt.AlignCenter)

        self.orb = RgbPreviewOrb()
        preview_col.addWidget(self.orb, 0, Qt.AlignCenter)

        self.lbl_hw_hex = QLabel("HW 4-bit: #00E070")
        self.lbl_hw_hex.setObjectName("mono")
        self.lbl_hw_hex.setAlignment(Qt.AlignCenter)
        self.lbl_hw_hex.setToolTip(
            "El chip NCT6795/97 tiene resolucion de 4 bits por canal (16 niveles por color)"
        )
        preview_col.addWidget(self.lbl_hw_hex)

        self.btn_qt_picker = QPushButton("Paleta Qt...")
        self.btn_qt_picker.setObjectName("ghost")
        self.btn_qt_picker.clicked.connect(self._abrir_dialogo_color)
        preview_col.addWidget(self.btn_qt_picker)
        preview_col.addStretch()

        wheel_row.addLayout(preview_col, 1)
        c_lay.addLayout(wheel_row)

        # HEX input
        hex_row = QHBoxLayout()
        hex_row.setSpacing(8)
        lbl_hex = QLabel("HEX #")
        lbl_hex.setObjectName("muted")
        self.ent_hex = QLineEdit()
        self.ent_hex.setMaxLength(6)
        self.ent_hex.setPlaceholderText("00E676")
        self.ent_hex.setValidator(
            QRegularExpressionValidator(QRegularExpression("^[0-9A-Fa-f]{0,6}$"))
        )
        self.ent_hex.returnPressed.connect(self._aplicar_desde_hex)
        self.btn_hex = QPushButton("Fijar HEX")
        self.btn_hex.clicked.connect(self._aplicar_desde_hex)
        hex_row.addWidget(lbl_hex)
        hex_row.addWidget(self.ent_hex, 1)
        hex_row.addWidget(self.btn_hex)
        c_lay.addLayout(hex_row)

        # Sliders + SpinBoxes R / G / B
        rgb_grid = QGridLayout()
        rgb_grid.setHorizontalSpacing(10)
        rgb_grid.setVerticalSpacing(8)
        self.sliders: dict[str, QSlider] = {}
        self.spins: dict[str, QSpinBox] = {}
        for row, (label, key, obj_name, dot_col) in enumerate([
            ("R", "r", "slR", "#ef4444"),
            ("G", "g", "slG", "#22c55e"),
            ("B", "b", "slB", "#3b82f6"),
        ]):
            lbl_ch = QLabel(label)
            lbl_ch.setStyleSheet(f"color: {dot_col}; font-weight: 700;")
            lbl_ch.setFixedWidth(16)

            sl = QSlider(Qt.Horizontal)
            sl.setObjectName(obj_name)
            sl.setRange(0, 255)
            sl.valueChanged.connect(lambda val, c=key: self._on_rgb_control(c, val))

            sp = QSpinBox()
            sp.setRange(0, 255)
            sp.setFixedWidth(68)
            sp.valueChanged.connect(lambda val, c=key: self._on_rgb_control(c, val))

            self.sliders[key] = sl
            self.spins[key] = sp
            rgb_grid.addWidget(lbl_ch, row, 0)
            rgb_grid.addWidget(sl, row, 1)
            rgb_grid.addWidget(sp, row, 2)

        c_lay.addLayout(rgb_grid)

        self.chk_live = QCheckBox("Aplicar en tiempo real al mover controles")
        self.chk_live.setChecked(True)
        c_lay.addWidget(self.chk_live)
        c_lay.addStretch()

        cols.addWidget(card_color, 5)

        # -- Columna derecha: Modos, Presets y Slots ------------------------
        card_ctrl = QFrame()
        card_ctrl.setObjectName("card")
        r_lay = QVBoxLayout(card_ctrl)
        r_lay.setContentsMargins(18, 16, 18, 16)
        r_lay.setSpacing(13)

        sec_m = QLabel("MODO DE ILUMINACION")
        sec_m.setObjectName("sectionTitle")
        r_lay.addWidget(sec_m)

        mode_grid = QGridLayout()
        mode_grid.setSpacing(8)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_buttons: dict[str, QPushButton] = {}
        for idx, (mid, m_title, m_sub) in enumerate(MODOS):
            btn = QPushButton(f"{m_title}\n{m_sub}")
            btn.setObjectName("modeBtn")
            btn.setCheckable(True)
            btn.setChecked(mid == self.modo_actual)
            btn.clicked.connect(lambda _, m=mid: self._seleccionar_modo(m))
            self.mode_group.addButton(btn)
            self.mode_buttons[mid] = btn
            mode_grid.addWidget(btn, idx // 3, idx % 3)
        r_lay.addLayout(mode_grid)

        # Ajustes contextuales del modo
        self.box_modo_opts = QFrame()
        self.box_modo_opts.setObjectName("subcard")
        opt_lay = QGridLayout(self.box_modo_opts)
        opt_lay.setContentsMargins(12, 10, 12, 10)
        opt_lay.setHorizontalSpacing(10)
        opt_lay.setVerticalSpacing(8)

        self.lbl_vel = QLabel("Duracion paso HW:")
        self.lbl_vel.setObjectName("muted")
        self.sl_duracion = QSlider(Qt.Horizontal)
        self.sl_duracion.setRange(0, 511)
        self.sl_duracion.setValue(120)
        self.sl_duracion.valueChanged.connect(self._on_duracion_cambiada)
        self.lbl_duracion_val = QLabel("120")
        self.lbl_duracion_val.setObjectName("mono")
        self.lbl_duracion_val.setFixedWidth(36)
        self.lbl_duracion_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self.lbl_blink = QLabel("Parpadeo (1-6):")
        self.lbl_blink.setObjectName("muted")
        self.cmb_blink = QComboBox()
        self.cmb_blink.addItems([str(n) for n in range(1, 7)])
        self.cmb_blink.setCurrentText("2")
        self.cmb_blink.currentIndexChanged.connect(self._on_modo_opt_cambiado)

        opt_lay.addWidget(self.lbl_vel, 0, 0)
        opt_lay.addWidget(self.sl_duracion, 0, 1)
        opt_lay.addWidget(self.lbl_duracion_val, 0, 2)
        opt_lay.addWidget(self.lbl_blink, 1, 0)
        opt_lay.addWidget(self.cmb_blink, 1, 1, 1, 2)
        r_lay.addWidget(self.box_modo_opts)

        # Presets
        sec_p = QLabel("PRESETS RAPIDOS")
        sec_p.setObjectName("sectionTitle")
        r_lay.addWidget(sec_p)

        preset_grid = QGridLayout()
        preset_grid.setSpacing(7)
        for idx, (nom, hexv) in enumerate(PRESETS):
            btn = QPushButton(nom)
            btn.setObjectName("presetBtn")
            btn.setToolTip(f"#{hexv}")
            btn.setStyleSheet(
                f"QPushButton#presetBtn {{ border-left: 6px solid #{hexv}; }}"
            )
            btn.clicked.connect(lambda _, h=hexv: self._aplicar_preset(h))
            preset_grid.addWidget(btn, idx // 5, idx % 5)
        r_lay.addLayout(preset_grid)

        # Colores personalizados
        pers_hdr = QHBoxLayout()
        sec_s = QLabel("COLORES PERSONALIZADOS (CLIC: USAR/GUARDAR · CLIC DER.: BORRAR)")
        sec_s.setObjectName("sectionTitle")
        pers_hdr.addWidget(sec_s)
        pers_hdr.addStretch()
        r_lay.addLayout(pers_hdr)

        slots_row = QHBoxLayout()
        slots_row.setSpacing(10)
        self.btn_personal: list[QPushButton] = []
        for i in range(MAX_PERSONALIZADOS):
            btn = QPushButton("+")
            btn.setObjectName("slotBtn")
            btn.clicked.connect(lambda _, s=i: self._click_slot(s))
            btn.setContextMenuPolicy(Qt.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda pos, s=i: self._menu_slot(s, pos)
            )
            self.btn_personal.append(btn)
            slots_row.addWidget(btn)
        slots_row.addStretch()
        r_lay.addLayout(slots_row)

        r_lay.addStretch()

        # Botones principales
        act_row = QHBoxLayout()
        act_row.setSpacing(10)
        self.btn_aplicar = QPushButton("Aplicar al hardware")
        self.btn_aplicar.setObjectName("primary")
        self.btn_aplicar.setMinimumHeight(40)
        self.btn_aplicar.clicked.connect(self._enviar_actual_a_hw)

        self.btn_apagar = QPushButton("Apagar LEDs")
        self.btn_apagar.setObjectName("danger")
        self.btn_apagar.setMinimumHeight(40)
        self.btn_apagar.clicked.connect(self._apagar)

        act_row.addWidget(self.btn_aplicar, 2)
        act_row.addWidget(self.btn_apagar, 1)
        r_lay.addLayout(act_row)

        cols.addWidget(card_ctrl, 6)

        # ---- Panel colapsable: Pines SuperIO & Diagnostico ----------------
        adv_bar = QHBoxLayout()
        self.btn_diag_toggle = QPushButton("Pines SuperIO, inversion y diagnostico  ▾")
        self.btn_diag_toggle.setObjectName("ghost")
        self.btn_diag_toggle.setCheckable(True)
        self.btn_diag_toggle.clicked.connect(self._toggle_diagnostico)
        adv_bar.addWidget(self.btn_diag_toggle)
        adv_bar.addStretch()
        main_lay.addLayout(adv_bar)

        self.panel_diag = QFrame()
        self.panel_diag.setObjectName("card")
        self.panel_diag.setVisible(False)
        d_lay = QVBoxLayout(self.panel_diag)
        d_lay.setContentsMargins(16, 14, 16, 14)
        d_lay.setSpacing(10)

        top_diag = QHBoxLayout()
        top_diag.setSpacing(12)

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

        top_diag.addStretch()

        self.btn_habilitar_pines = QPushButton("Conectar pines RGB (0x09/0x2C)")
        self.btn_habilitar_pines.clicked.connect(self._forzar_pines_rgb)
        top_diag.addWidget(self.btn_habilitar_pines)

        self.btn_leer_regs = QPushButton("Leer registros")
        self.btn_leer_regs.clicked.connect(self._leer_registros_hw)
        top_diag.addWidget(self.btn_leer_regs)

        d_lay.addLayout(top_diag)

        log_hdr = QHBoxLayout()
        lbl_log = QLabel("REGISTRO DE ACTIVIDAD")
        lbl_log.setObjectName("sectionTitle")
        log_hdr.addWidget(lbl_log)
        log_hdr.addStretch()
        btn_clear = QPushButton("Limpiar")
        btn_clear.setObjectName("ghost")
        btn_clear.clicked.connect(lambda: self.txt_log.clear())
        log_hdr.addWidget(btn_clear)
        d_lay.addLayout(log_hdr)

        self.txt_log = QTextEdit()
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
        color = ACCENT if nivel == "ok" else (WARN if nivel == "warn" else DANGER)
        self.lbl_status.setText(f"●  {texto}")
        self.lbl_status.setStyleSheet(
            f"QLabel#statusPill {{ color: {color}; border-color: {color}; }}"
        )
        self.btn_redetectar.setVisible(nivel == "err")

    @Slot(str)
    def _on_color_efecto(self, hexv: str):
        try:
            c = ColorRGB.desde_hex(hexv)
        except ValueError:
            return
        self.color_actual = c
        self.orb.set_color(c, off=False)
        q = c.cuantizado_hw()
        self.lbl_hw_hex.setText(f"HW 4-bit: #{q.a_hex()}")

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
                if self.modo_actual in self.mode_buttons:
                    self.mode_buttons[self.modo_actual].setChecked(True)
                if estado.color.a_hex() != "000000":
                    self._sincronizar_ui_desde_color(estado.color)
            finally:
                self._syncing_ui = False
            self._actualizar_controles_modo()

    # ------------------------------------------------------------ Sincronia color
    def _sincronizar_ui_desde_color(self, color: ColorRGB) -> None:
        self._syncing_ui = True
        try:
            self.color_actual = color
            h, s, v = colorsys.rgb_to_hsv(color.r / 255.0, color.g / 255.0, color.b / 255.0)
            # Preservar tono/saturacion previos cuando el brillo baja a 0
            if v > 0.005:
                if s > 0.005:
                    self._h = h
                self._s = s
            self._v = v

            self.wheel.set_hsv(self._h, self._s, self._v)
            self.bar_v.set_hsv(self._h, self._s, self._v)
            self.orb.set_color(color, off=(self.modo_actual == "off"))
            q = color.cuantizado_hw()
            self.lbl_hw_hex.setText(f"HW 4-bit: #{q.a_hex()}")

            self.ent_hex.setText(color.a_hex())
            for canal in ("r", "g", "b"):
                val = getattr(color, canal)
                self.sliders[canal].setValue(val)
                self.spins[canal].setValue(val)
        finally:
            self._syncing_ui = False

    def _color_desde_hsv(self) -> ColorRGB:
        r, g, b = colorsys.hsv_to_rgb(self._h, self._s, self._v)
        return ColorRGB(int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))

    @Slot(float, float)
    def _on_wheel_hsv(self, h: float, s: float):
        if self._syncing_ui:
            return
        self._h = h
        self._s = s
        if self._v < 0.05:
            self._v = 1.0
        c = self._color_desde_hsv()
        self._cuando_cambia_color_usuario(c)

    @Slot(float)
    def _on_bar_v(self, v: float):
        if self._syncing_ui:
            return
        self._v = v
        c = self._color_desde_hsv()
        self._cuando_cambia_color_usuario(c)

    def _on_rgb_control(self, canal: str, val: int):
        if self._syncing_ui:
            return
        self._syncing_ui = True
        self.sliders[canal].setValue(val)
        self.spins[canal].setValue(val)
        self._syncing_ui = False
        c = ColorRGB(
            self.sliders["r"].value(),
            self.sliders["g"].value(),
            self.sliders["b"].value(),
        )
        self._cuando_cambia_color_usuario(c)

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
        texto = self.ent_hex.text().strip()
        if len(texto) != 6:
            QMessageBox.warning(self, "HEX invalido", "Introduce 6 caracteres hexadecimales (ej. 00E676).")
            return
        try:
            c = ColorRGB.desde_hex(texto)
        except ValueError as e:
            QMessageBox.warning(self, "HEX invalido", str(e))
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
    def _seleccionar_modo(self, modo: str, aplicar: bool = True):
        self.modo_actual = modo
        if modo in self.mode_buttons:
            self.mode_buttons[modo].setChecked(True)
        self._actualizar_controles_modo()
        self.orb.set_color(self.color_actual, off=(modo == "off"))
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
            self.lbl_vel.setText("Duracion paso HW (0-511):")
        elif m in ("breathing", "rainbow"):
            self.lbl_vel.setText("Velocidad efecto SW:")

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
            self._log(f"[simulacion] Modo={m} color=#{color.a_hex()} dur={dur} blink={blink}")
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
                    f"Aplicado #{color.a_hex()} (modo={m}, puerto=0x{puerto:02X})"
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
        self.mode_buttons["off"].setChecked(True)
        self._actualizar_controles_modo()
        self.orb.set_color(self.color_actual, off=True)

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
        colores = cargar_personalizados()
        for i, btn in enumerate(self.btn_personal):
            hexv = colores[i] if i < len(colores) else ""
            if hexv:
                c = ColorRGB.desde_hex(hexv)
                lum = 0.299 * c.r + 0.587 * c.g + 0.114 * c.b
                fg = "#07090d" if lum > 145 else "#ffffff"
                btn.setText("")
                btn.setStyleSheet(
                    f"QPushButton#slotBtn {{ background: #{hexv}; color: {fg}; border: 2px solid {BORDER}; }}"
                    f"QPushButton#slotBtn:hover {{ border: 2px solid #ffffff; }}"
                )
                btn.setToolTip(f"Slot {i + 1}: #{hexv}\nClic: aplicar · Clic derecho: opciones")
            else:
                btn.setText("+")
                btn.setStyleSheet(
                    f"QPushButton#slotBtn {{ background: {SURFACE_ALT}; color: {MUTED}; border: 1px dashed {BORDER}; }}"
                    f"QPushButton#slotBtn:hover {{ border: 1px dashed {ACCENT}; color: {ACCENT}; }}"
                )
                btn.setToolTip(f"Slot {i + 1} vacio\nClic para guardar el color actual")

    def _click_slot(self, slot: int):
        colores = cargar_personalizados()
        if colores[slot]:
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
        colores = cargar_personalizados()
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

    # ------------------------------------------------------------ Diagnostico
    def _toggle_diagnostico(self):
        vis = self.btn_diag_toggle.isChecked()
        self.panel_diag.setVisible(vis)
        self.btn_diag_toggle.setText(
            "Pines SuperIO, inversion y diagnostico  ▴"
            if vis
            else "Pines SuperIO, inversion y diagnostico  ▾"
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
