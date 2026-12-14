"""Acceso de bajo nivel al SuperIO via /dev/port.

Protocolo (msi-rgb / OpenRGB):
  - Entrar en modo avanzado: outb(base, 0x87) x2
  - Salir: outb(base, 0xAA)
  - Seleccionar dispositivo logico: outb(base, 0x07) ; outb(base+1, dev)
  - Leer/escribir registro: outb(base, reg) ; inb/outb(base+1, ...)
  - ID chip: regs 0x20/0x21 -> 0xD350 (NCT6795) / 0xD450 (NCT6797)

Solo se toca el banco 0x12 (RGB) y el bit 0x10 de 0x09/0x2C.
No tocar otros bancos: riesgo de brick si se escriben registros equivocados.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass

PUERTOS_BASE = (0x4E, 0x2E)

REG_DEVID_MSB = 0x20
REG_DEVID_LSB = 0x21

CHIPS_VALIDOS = {
    0xD350: "NCT6795",
    0xD450: "NCT6797",
}

MASCARA_ID = 0xFFF0

# Lock global para evitar escrituras intercaladas en /dev/port entre hilos.
_PORT_LOCK = threading.RLock()


class SuperIOError(RuntimeError):
    """Error de acceso al SuperIO."""


def leer_dmi(campo: str) -> str:
    """Lee /sys/class/dmi/id/<campo>. Devuelve '' si no se puede."""
    try:
        with open("/sys/class/dmi/id/" + campo, "r", encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def info_placa() -> dict:
    return {
        "vendor": leer_dmi("board_vendor"),
        "board": leer_dmi("board_name"),
        "version": leer_dmi("board_version"),
        "bios": leer_dmi("bios_version"),
    }


def es_root() -> bool:
    return os.geteuid() == 0


@dataclass
class Deteccion:
    puerto: int
    chip_id: int
    chip_nombre: str


class SuperIO:
    """Maneja /dev/port para un puerto base (0x2E o 0x4E).

    Uso:
        with SuperIO(0x4E) as sio:
            chip = sio.leer_id()
            sio.seleccionar(0x12)
            ...

    Si dry_run=True no toca hardware: usa registros simulados en memoria.
    Sirve para probar la app sin root / sin placa MSI.
    """

    def __init__(self, base: int, dry_run: bool = False):
        if base not in PUERTOS_BASE:
            raise ValueError(f"puerto base invalido: {base:#x}, usa 0x2E o 0x4E")
        self.base = base
        self.dry_run = dry_run
        self._f = None
        self._dev_seleccionado = None
        self._avanzado = False
        self._fake: dict[int, dict[int, int]] = {}
        self._fake_dev: int | None = None
        self._fake_reg: int | None = None

    def __enter__(self):
        _PORT_LOCK.acquire()
        try:
            if self.dry_run:
                self.entrar_avanzado()
                return self
            try:
                self._f = open("/dev/port", "r+b", buffering=0)
            except PermissionError as e:
                raise SuperIOError(
                    "No se pudo abrir /dev/port (permiso denegado). "
                    "Ejecuta como root: sudo msi-mystic ..."
                ) from e
            except FileNotFoundError as e:
                raise SuperIOError(
                    "No existe /dev/port. ¿Kernel sin CONFIG_DEVPORT?"
                ) from e
            self.entrar_avanzado()
            return self
        except Exception:
            _PORT_LOCK.release()
            raise

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            if self.dry_run:
                if self._avanzado:
                    self.salir_avanzado()
            elif self._f is not None:
                try:
                    if self._avanzado:
                        self.salir_avanzado()
                finally:
                    self._f.close()
        finally:
            self._f = None
            self._avanzado = False
            self._dev_seleccionado = None
            _PORT_LOCK.release()
        return False

    # -- operaciones de puerto -------------------------------------------
    def outb(self, puerto: int, dato: int) -> None:
        dato &= 0xFF
        if self.dry_run:
            self._dry_outb(puerto, dato)
            return
        if self._f is None:
            raise SuperIOError("SuperIO no esta abierto (usa 'with SuperIO(...)').")
        self._f.seek(puerto)
        self._f.write(bytes([dato]))

    def inb(self, puerto: int) -> int:
        if self.dry_run:
            return self._dry_inb(puerto)
        if self._f is None:
            raise SuperIOError("SuperIO no esta abierto (usa 'with SuperIO(...)').")
        self._f.seek(puerto)
        leido = self._f.read(1)
        if not leido:
            raise SuperIOError(f"Lectura vacia en puerto 0x{puerto:02X}")
        return leido[0]

    def entrar_avanzado(self) -> None:
        self.outb(self.base, 0x87)
        self.outb(self.base, 0x87)
        self._avanzado = True

    def salir_avanzado(self) -> None:
        self.outb(self.base, 0xAA)
        self._avanzado = False

    def seleccionar(self, dev: int) -> None:
        self.outb(self.base, 0x07)
        self.outb(self.base + 1, dev & 0xFF)
        self._dev_seleccionado = dev & 0xFF

    def leer_reg(self, reg: int) -> int:
        self.outb(self.base, reg & 0xFF)
        return self.inb(self.base + 1)

    def escribir_reg(self, reg: int, valor: int) -> None:
        self.outb(self.base, reg & 0xFF)
        self.outb(self.base + 1, valor & 0xFF)

    def leer_id(self) -> int:
        """Lee ID del chip (0x20/0x21). No necesita seleccionar banco."""
        msb = self.leer_reg(REG_DEVID_MSB)
        lsb = self.leer_reg(REG_DEVID_LSB)
        return (msb << 8) | lsb

    def nombre_chip(self, chip_id: int) -> str | None:
        return CHIPS_VALIDOS.get(chip_id & MASCARA_ID)

    # -- dry-run (sin hardware) ------------------------------------------
    def _dry_outb(self, puerto: int, dato: int) -> None:
        dato &= 0xFF
        if puerto == self.base:
            if dato in (0x87, 0xAA):
                self._fake_reg = None
                return
            self._fake_reg = dato
            return
        if puerto == self.base + 1:
            if self._fake_reg == 0x07:
                self._fake_dev = dato
            elif self._fake_reg is not None:
                dev_key = self._fake_dev if self._fake_dev is not None else -1
                self._fake.setdefault(dev_key, {})[self._fake_reg] = dato

    def _dry_inb(self, puerto: int) -> int:
        if puerto == self.base + 1 and self._fake_reg is not None:
            # Simula NCT6795D-M (0xD352) en 0x4E y vacio (0xFF) en 0x2E.
            if self._fake_reg == REG_DEVID_MSB:
                return 0xD3 if self.base == 0x4E else 0xFF
            if self._fake_reg == REG_DEVID_LSB:
                return 0x52 if self.base == 0x4E else 0xFF
            dev_key = self._fake_dev if self._fake_dev is not None else -1
            return self._fake.get(dev_key, {}).get(self._fake_reg, 0)
        return 0xFF


def detectar(puertos=PUERTOS_BASE, dry_run: bool = False, force: bool = False) -> Deteccion | None:
    """Prueba puertos en el orden indicado (0x4E primero, luego 0x2E). Devuelve Deteccion o None."""
    for base in puertos:
        try:
            with SuperIO(base, dry_run=dry_run) as sio:
                cid = sio.leer_id()
                nombre = sio.nombre_chip(cid)
                if nombre is not None:
                    return Deteccion(puerto=base, chip_id=cid, chip_nombre=nombre)
                if force and cid not in (0x0000, 0xFFFF):
                    return Deteccion(puerto=base, chip_id=cid, chip_nombre=f"Desconocido(0x{cid:04X})")
        except (SuperIOError, OSError):
            continue
    return None
