"""MSI Mystic Light para MS-7D95 (PRO B550M-P GEN3) en Linux.

Backend SuperIO NCT6795/NCT6797, banco 0x12.
Puerto desde msi-rgb (nagisa) + MSIRGBController (OpenRGB).
"""

from .superio import SuperIO, detectar, SuperIOError, leer_dmi  # noqa: F401
from .controller import MSIRGB, ColorRGB  # noqa: F401

__all__ = (
    "SuperIO",
    "detectar",
    "SuperIOError",
    "leer_dmi",
    "MSIRGB",
    "ColorRGB",
)

__version__ = "1.0.0"


# detect_superio es un alias conservador de detectar para compatibilidad.
def detect_superio(*args, **kwargs):
    return detectar(*args, **kwargs)
