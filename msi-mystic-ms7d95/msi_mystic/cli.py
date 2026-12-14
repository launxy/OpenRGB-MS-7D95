"""Interfaz de linea de comandos: detect | status | set | off | rainbow | breathing | pulse | blink."""

from __future__ import annotations

import argparse
import colorsys
import math
import sys
import time

from .superio import detectar, SuperIO, es_root, info_placa, SuperIOError, PUERTOS_BASE
from .controller import MSIRGB, ColorRGB

DEFAULT_PUERTOS = PUERTOS_BASE


def _parse_puerto(valor: str | None) -> int | None:
    if not valor:
        return None
    p = int(valor, 16) if valor.lower().startswith("0x") else int(valor)
    if p not in PUERTOS_BASE:
        raise SystemExit(f"ERROR: puerto invalido {valor!r}, usa 0x4E o 0x2E")
    return p


def _resolver_superio(args) -> tuple[SuperIO, int]:
    puerto_req = _parse_puerto(getattr(args, "port", None))
    puertos = (puerto_req,) if puerto_req is not None else DEFAULT_PUERTOS
    det = detectar(puertos=puertos, dry_run=args.dry_run, force=getattr(args, "force", False))
    if det is None:
        if getattr(args, "force", False):
            p = puertos[0]
            return SuperIO(p, dry_run=args.dry_run), p
        raise SuperIOError(
            "No se detecto NCT6795/NCT6797 en 0x4E/0x2E. "
            "Comprueba permisos (sudo) o usa --force si conoces el puerto."
        )
    return SuperIO(det.puerto, dry_run=args.dry_run), det.puerto


def _detect(args) -> int:
    if not args.dry_run and not es_root():
        print("ERROR: se necesita root para leer /dev/port (usa sudo o --dry-run).", file=sys.stderr)
        return 1
    puerto_req = _parse_puerto(getattr(args, "port", None))
    puertos = (puerto_req,) if puerto_req is not None else DEFAULT_PUERTOS
    det = detectar(puertos=puertos, dry_run=args.dry_run, force=args.force)
    if args.verbose:
        placa = info_placa()
        print(f"Placa DMI: {placa.get('vendor') or '?'} {placa.get('board') or '?'}")
    if det is None:
        print("No se detecto NCT6795/NCT6797 en 0x4E/0x2E.")
        return 1
    prefijo = "[dry-run] " if args.dry_run else ""
    print(f"{prefijo}SuperIO detectado en 0x{det.puerto:02X}: {det.chip_nombre} (chip_id=0x{det.chip_id:04X})")
    if args.verbose:
        with SuperIO(det.puerto, dry_run=args.dry_run) as sio:
            est = MSIRGB(sio, dry_run=args.dry_run).leer_estado()
        print(
            f"  Pines 0x09/0x2C=0x{est.pin_2c:02X} ({'habilitados' if est.pines_habilitados else 'deshabilitados'}), "
            f"E0=0x{est.reg_e0:02X}, E4=0x{est.reg_e4:02X}, FF=0x{est.reg_ff:02X}, "
            f"color=#" + est.color.a_hex()
        )
    return 0


def _status(args) -> int:
    if not args.dry_run and not es_root():
        print("ERROR: se necesita root para leer /dev/port (usa sudo o --dry-run).", file=sys.stderr)
        return 1
    sio, puerto = _resolver_superio(args)
    with sio:
        est = MSIRGB(sio, dry_run=args.dry_run).leer_estado()
    prefijo = "[dry-run] " if args.dry_run else ""
    print(f"{prefijo}Puerto 0x{puerto:02X} | Pines RGB (0x09/0x2C): 0x{est.pin_2c:02X} "
          f"({'OK' if est.pines_habilitados else 'DESHABILITADOS'})")
    print(f"  Estado: {'ACTIVO' if est.activo else 'APAGADO'} | Color actual: #{est.color.a_hex()} | "
          f"Pulso={est.pulse} | Blink={est.blink} | Duracion={est.duracion}")
    print(f"  Registros banco 0x12: E0=0x{est.reg_e0:02X} E4=0x{est.reg_e4:02X} "
          f"FD=0x{est.reg_fd:02X} FE=0x{est.reg_fe:02X} FF=0x{est.reg_ff:02X}")
    return 0


def _color(args) -> ColorRGB:
    try:
        return ColorRGB.desde_hex(args.color)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        raise SystemExit(1)


def _invert(args) -> tuple[bool, bool, bool]:
    inv = getattr(args, "invert", None)
    if not inv:
        return (False, False, False)
    partes = [p.strip().lower() for p in inv.split(",")]
    if all(p in ("r", "g", "b") for p in partes if p):
        return ("r" in partes, "g" in partes, "b" in partes)
    vals = [p in ("1", "true", "si", "sí", "yes") for p in partes]
    if len(vals) == 1:
        return (vals[0], vals[0], vals[0])
    while len(vals) < 3:
        vals.append(False)
    return (vals[0], vals[1], vals[2])


def _comprobar_permisos(args) -> None:
    if not args.dry_run and not es_root():
        print("ERROR: se necesita root para escribir en /dev/port (usa sudo o --dry-run).", file=sys.stderr)
        raise SystemExit(1)


def _aplicar_estatico(args) -> int:
    _comprobar_permisos(args)
    color = _color(args)
    sio, puerto = _resolver_superio(args)
    with sio:
        rgb = MSIRGB(sio, dry_run=args.dry_run)
        rgb._aplicar(
            color,
            enable=True,
            pulse=getattr(args, "pulse", False),
            blink=getattr(args, "blink", 0),
            duracion=getattr(args, "duracion", 0),
            invert=_invert(args),
        )
    if args.dry_run:
        print(f"[dry-run] Color se establecera en 0x{puerto:02X}: #{color.a_hex()}")
    else:
        print(f"Color establecido en 0x{puerto:02X}: #{color.a_hex()}")
    return 0


def _loop_efecto(args, *, efecto: str) -> int:
    _comprobar_permisos(args)
    color = _color(args)
    sio, puerto = _resolver_superio(args)
    invert = _invert(args)
    modo = "arcoiris" if efecto == "rainbow" else "respiracion"
    prefijo = "[dry-run] " if args.dry_run else ""
    print(f"{prefijo}{modo} activo en 0x{puerto:02X} (Ctrl+C para parar)")
    try:
        i = 0
        with sio:
            rgb = MSIRGB(sio, dry_run=args.dry_run)
            while True:
                if efecto == "rainbow":
                    r, g, b = colorsys.hsv_to_rgb((i / 180) % 1.0, 1.0, 1.0)
                    c = ColorRGB(int(r * 255), int(g * 255), int(b * 255))
                else:
                    k = (math.sin(i / 20) + 1) / 2
                    c = ColorRGB(int(color.r * k), int(color.g * k), int(color.b * k))
                rgb.set_color(c, invert=invert)
                time.sleep(0.033)
                i = (i + 1) % 360
    except KeyboardInterrupt:
        print()
    return 0


def _off(args) -> int:
    _comprobar_permisos(args)
    sio, puerto = _resolver_superio(args)
    with sio:
        rgb = MSIRGB(sio, dry_run=args.dry_run)
        rgb.off()
    if args.dry_run:
        print(f"[dry-run] LEDs se apagarian en 0x{puerto:02X}.")
    else:
        print(f"LEDs apagados en 0x{puerto:02X}.")
    return 0


def _subparser_comunes(sub):
    sub.add_argument("--dry-run", action="store_true", help="simula sin tocar hardware")
    sub.add_argument("--verbose", action="store_true", help="salida detallada")
    sub.add_argument("--force", action="store_true", help="fuerza aunque no haya placa detectada")
    sub.add_argument("--port", help="puerto SuperIO explicito (0x4E o 0x2E)")


def _subparser_hw_opts(sub):
    sub.add_argument("--invert", help="invierte canales: ej. r,g,b o 1,0,0")


def construir_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="msi-mystic",
        description="Controla el Mystic Light del MSI MS-7D95 via SuperIO.",
    )
    sub = p.add_subparsers(dest="comando", required=True)

    s_det = sub.add_parser("detect", help="detecta el SuperIO NCT6795/NCT6797")
    _subparser_comunes(s_det)
    s_det.set_defaults(func=_detect)

    s_st = sub.add_parser("status", help="muestra el estado actual de los pines y registros RGB")
    _subparser_comunes(s_st)
    s_st.set_defaults(func=_status)

    s_set = sub.add_parser("set", help="fija un color estatico (RRGGBB)")
    _subparser_comunes(s_set)
    _subparser_hw_opts(s_set)
    s_set.add_argument("--color", required=True, help="color RRGGBB (ej. 00E676)")
    s_set.add_argument("--pulse", action="store_true", help="activa pulso suave por hardware")
    s_set.add_argument("--blink", type=int, default=0, help="velocidad parpadeo hardware (1-6)")
    s_set.add_argument("--duracion", type=int, default=0, help="duracion de paso hardware (0-511)")
    s_set.set_defaults(func=_aplicar_estatico)

    s_off = sub.add_parser("off", help="apaga los LEDs")
    _subparser_comunes(s_off)
    s_off.set_defaults(func=_off)

    s_rain = sub.add_parser("rainbow", help="efecto arcoiris (software)")
    _subparser_comunes(s_rain)
    _subparser_hw_opts(s_rain)
    s_rain.add_argument("--color", default="FFFFFF", help="color base RRGGBB")
    s_rain.set_defaults(func=lambda a: _loop_efecto(a, efecto="rainbow"))

    s_bre = sub.add_parser("breathing", help="efecto respiracion (software)")
    _subparser_comunes(s_bre)
    _subparser_hw_opts(s_bre)
    s_bre.add_argument("--color", default="FFFFFF", help="color base RRGGBB")
    s_bre.set_defaults(func=lambda a: _loop_efecto(a, efecto="breathing"))

    s_pul = sub.add_parser("pulse", help="pulso suave por hardware")
    _subparser_comunes(s_pul)
    _subparser_hw_opts(s_pul)
    s_pul.add_argument("--color", default="FFFFFF")
    s_pul.add_argument("--duracion", type=int, default=120)
    s_pul.set_defaults(func=lambda a: _aplicar_hw(a, pulse=True))

    s_bli = sub.add_parser("blink", help="parpadeo por hardware (1-6)")
    _subparser_comunes(s_bli)
    _subparser_hw_opts(s_bli)
    s_bli.add_argument("--color", default="FFFFFF")
    s_bli.add_argument("--blink", type=int, default=2)
    s_bli.add_argument("--duracion", type=int, default=120)
    s_bli.set_defaults(func=lambda a: _aplicar_hw(a, blink=a.blink))

    return p


def _aplicar_hw(args, *, pulse: bool = False, blink: int = 0) -> int:
    _comprobar_permisos(args)
    color = _color(args)
    sio, puerto = _resolver_superio(args)
    with sio:
        rgb = MSIRGB(sio, dry_run=args.dry_run)
        rgb._aplicar(
            color,
            enable=True,
            pulse=pulse,
            blink=blink,
            duracion=args.duracion,
            invert=_invert(args),
        )
    if args.dry_run:
        print(f"[dry-run] Color se establecera en 0x{puerto:02X}: #{color.a_hex()}")
    else:
        print(f"Color establecido en 0x{puerto:02X}: #{color.a_hex()}")
    return 0


def main(argv=None) -> int:
    parser = construir_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except SuperIOError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
