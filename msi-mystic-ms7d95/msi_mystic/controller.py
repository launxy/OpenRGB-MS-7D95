"""Controlador MSI-RGB (SuperIO banco 0x09/0x2C + banco 0x12).

Replica la logica de:
  - nagisa/msi-rgb (Rust): habilitacion de pines en 0x09/0x2C bit 0x10 + banco 0x12
  - OpenRGB MSIRGBController: enable 0xE0 (bits 7..5), CFG_3 0xFF=0b11100010, FD=0x00

Registros:
  Banco 0x09:
    2C: bit4 (0x10) = 1 habilita salida RGB en los pines de la placa (JRGB1 / LEDs)

  Banco 0x12:
    E0: enable (bits 7..5 = 1 => RGB activo; preserva bits 4..0)
    E4: bit0=disable, bit3=pulso suave, bits2..0=blink ((blink+1)&7, 0=siempre on)
    F0-F3: rojo, 4 bytes x 2 nibbles = 8 frames
    F4-F7: verde, F8-FB: azul. Cada nibble 0x0-0xF (4 bits por color).
    FE: duracion paso bits 7..0
    FF: bit0=duracion bit8, bit1=1 (header on), bits4..2=invert b/g/r,
        bits7..5=fade (1=sin fade, 0=fade en ese canal)
    FD: 0x00 desactiva modo rainbow hardware (OpenRGB)

MS-7D95 (PRO B550M-P GEN3): invert=False segun tabla OpenRGB.
"""

from __future__ import annotations

from dataclasses import dataclass

from .superio import SuperIO

BANCO_PIN_RGB = 0x09
REG_PIN_RGB = 0x2C
BIT_PIN_RGB = 0x10

BANCO_RGB = 0x12

REG_ENABLE = 0xE0
REG_CFG1 = 0xE4
REG_RED = 0xF0
REG_GREEN = 0xF4
REG_BLUE = 0xF8
REG_FD = 0xFD
REG_FE = 0xFE
REG_FF = 0xFF

MASCARA_ENABLE = 0xE0  # bits 7..5 = 1 => RGB activo


def _expandir_nibble(n: int) -> int:
    n &= 0xF
    return n * 0x11111111


def _u32_a_bytes(valor: int) -> tuple[int, int, int, int]:
    return (
        (valor >> 24) & 0xFF,
        (valor >> 16) & 0xFF,
        (valor >> 8) & 0xFF,
        valor & 0xFF,
    )


@dataclass
class ColorRGB:
    r: int
    g: int
    b: int

    def __post_init__(self):
        for v in (self.r, self.g, self.b):
            if not (0 <= v <= 255):
                raise ValueError("cada canal debe estar en 0..255")

    @classmethod
    def desde_hex(cls, s: str) -> "ColorRGB":
        s = s.strip().lstrip("#")
        if len(s) != 6:
            raise ValueError(f"color hex invalido: {s!r}, usa RRGGBB (ej. FF0000)")
        try:
            r = int(s[0:2], 16)
            g = int(s[2:4], 16)
            b = int(s[4:6], 16)
        except ValueError as e:
            raise ValueError(f"color hex invalido: {s!r}, usa RRGGBB (ej. FF0000)") from e
        return cls(r, g, b)

    def a_hex(self) -> str:
        return f"{self.r:02X}{self.g:02X}{self.b:02X}"

    def cuantizado_hw(self) -> "ColorRGB":
        """Devuelve el color equivalente en 4 bits/canal que ve el hardware."""
        return ColorRGB(
            ((self.r >> 4) & 0xF) * 17,
            ((self.g >> 4) & 0xF) * 17,
            ((self.b >> 4) & 0xF) * 17,
        )


@dataclass
class EstadoHardware:
    pin_2c: int
    pines_habilitados: bool
    reg_e0: int
    reg_e4: int
    reg_fd: int
    reg_fe: int
    reg_ff: int
    activo: bool
    color: ColorRGB
    pulse: bool
    blink: int
    duracion: int
    invert: tuple[bool, bool, bool]


class MSIRGB:
    def __init__(self, sio: SuperIO, dry_run: bool = False):
        self.sio = sio
        self.dry_run = dry_run
        self._color = ColorRGB(0, 0, 0)
        self._activo = False

    # -- bajo nivel --------------------------------------------------------
    def asegurar_pines_rgb(self) -> tuple[int, int]:
        """Habilita bit 0x10 en banco 0x09 reg 0x2C para conectar los pines RGB."""
        self.sio.seleccionar(BANCO_PIN_RGB)
        antes = self.sio.leer_reg(REG_PIN_RGB)
        despues = antes | BIT_PIN_RGB
        if not (antes & BIT_PIN_RGB):
            self.sio.escribir_reg(REG_PIN_RGB, despues)
        return antes, despues

    def _seleccionar_banco(self) -> None:
        self.sio.seleccionar(BANCO_RGB)

    def _escribir_frames(self, color: ColorRGB) -> None:
        """Escribe los 8 frames (2 nibbles por byte) de cada canal."""
        for base_reg, canal in zip((REG_RED, REG_GREEN, REG_BLUE), (color.r, color.g, color.b)):
            nibble = (canal >> 4) & 0xF
            byte_val = (nibble << 4) | nibble
            for offset in range(4):
                self.sio.escribir_reg(base_reg + offset, byte_val)

    def _aplicar(
        self,
        color: ColorRGB,
        *,
        enable: bool,
        pulse: bool = False,
        blink: int = 0,
        duracion: int = 0,
        invert: tuple[bool, bool, bool] = (False, False, False),
    ) -> None:
        # 1. Conectar/habilitar pines RGB en el SuperIO (0x09 / 0x2C bit 0x10).
        self.asegurar_pines_rgb()

        # 2. Configurar banco RGB 0x12.
        self._seleccionar_banco()
        e0_actual = self.sio.leer_reg(REG_ENABLE)

        if not enable:
            self._escribir_frames(ColorRGB(0, 0, 0))
            self.sio.escribir_reg(REG_FD, 0x00)
            self.sio.escribir_reg(REG_CFG1, 0x01)  # bit0 = disable
            self.sio.escribir_reg(REG_ENABLE, e0_actual & ~MASCARA_ENABLE)
            self._activo = False
            self._color = ColorRGB(0, 0, 0)
            return

        # E4: bit0=disable, bit3=pulso suave, bits2..0=(blink+1)&7 (0=siempre on)
        cfg = 0x00
        if pulse:
            cfg |= 0x08
        if blink and 1 <= blink <= 6:
            cfg |= (blink + 1) & 0x07
        self.sio.escribir_reg(REG_CFG1, cfg)

        # Frames de color F0..FB
        self._escribir_frames(color)

        # FE duracion bits 7..0; bit 8 va en FF bit 0
        dur = max(0, min(511, int(duracion)))
        self.sio.escribir_reg(REG_FE, dur & 0xFF)

        # FF: bit0=duracion bit8, bit1=1 header on, bits4..2 invert r/g/b, bits7..5=1 sin fade
        ff = 0x02 | 0xE0
        if dur & 0x100:
            ff |= 0x01
        inv_r, inv_g, inv_b = invert
        if inv_r:
            ff |= 0x04
        if inv_g:
            ff |= 0x08
        if inv_b:
            ff |= 0x10
        self.sio.escribir_reg(REG_FF, ff)

        # FD = 0x00 desactiva modo rainbow hardware
        self.sio.escribir_reg(REG_FD, 0x00)

        # Enable (bits 7..5 = 1, preservando bits 4..0)
        self.sio.escribir_reg(REG_ENABLE, e0_actual | MASCARA_ENABLE)
        self._activo = True
        self._color = color

    def leer_estado(self) -> EstadoHardware:
        """Lee el estado actual de los registros RGB desde el SuperIO."""
        self.sio.seleccionar(BANCO_PIN_RGB)
        pin_2c = self.sio.leer_reg(REG_PIN_RGB)

        self._seleccionar_banco()
        e0 = self.sio.leer_reg(REG_ENABLE)
        e4 = self.sio.leer_reg(REG_CFG1)
        r_b = self.sio.leer_reg(REG_RED)
        g_b = self.sio.leer_reg(REG_GREEN)
        b_b = self.sio.leer_reg(REG_BLUE)
        fd = self.sio.leer_reg(REG_FD)
        fe = self.sio.leer_reg(REG_FE)
        ff = self.sio.leer_reg(REG_FF)

        color = ColorRGB(
            (r_b & 0xF) * 17,
            (g_b & 0xF) * 17,
            (b_b & 0xF) * 17,
        )
        pines_ok = bool(pin_2c & BIT_PIN_RGB)
        activo = pines_ok and ((e0 & MASCARA_ENABLE) == MASCARA_ENABLE) and not (e4 & 0x01)
        pulse = bool(e4 & 0x08)
        blink_raw = e4 & 0x07
        blink = (blink_raw - 1) if 2 <= blink_raw <= 7 else 0
        dur = fe | ((ff & 0x01) << 8)
        invert = (bool(ff & 0x04), bool(ff & 0x08), bool(ff & 0x10))
        self._activo = activo
        self._color = color
        return EstadoHardware(
            pin_2c=pin_2c,
            pines_habilitados=pines_ok,
            reg_e0=e0,
            reg_e4=e4,
            reg_fd=fd,
            reg_fe=fe,
            reg_ff=ff,
            activo=activo,
            color=color,
            pulse=pulse,
            blink=blink,
            duracion=dur,
            invert=invert,
        )

    # -- API publica -------------------------------------------------------
    def set_color(
        self,
        color: ColorRGB,
        *,
        duracion: int = 0,
        invert: tuple[bool, bool, bool] = (False, False, False),
    ) -> None:
        self._aplicar(color, enable=True, duracion=duracion, invert=invert)

    def off(self) -> None:
        self._aplicar(ColorRGB(0, 0, 0), enable=False)

    def pulse(
        self,
        color: ColorRGB,
        duracion: int = 0,
        *,
        invert: tuple[bool, bool, bool] = (False, False, False),
    ) -> None:
        self._aplicar(color, enable=True, pulse=True, duracion=duracion, invert=invert)

    def blink(
        self,
        color: ColorRGB,
        blink: int = 1,
        duracion: int = 0,
        *,
        invert: tuple[bool, bool, bool] = (False, False, False),
    ) -> None:
        self._aplicar(color, enable=True, blink=blink, duracion=duracion, invert=invert)

    @property
    def color(self) -> ColorRGB:
        return self._color

    @property
    def activo(self) -> bool:
        return self._activo
