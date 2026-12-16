"""CLI y punto de entrada principal de arch-updater."""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys

from . import __version__
from .services import status as status_service
from .services.checker import Report, collect_updates
from .services.holds import HoldsStore
from .services.upgrade import (
    build_aur_command,
    build_repo_command,
    detect_aur_helper,
    run_interactive,
)
from .services.util import have


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="arch-updater",
        description=(
            "Actualizador para Arch Linux: lista actualizaciones de repos "
            "oficiales y AUR, permite poner paquetes en espera y lanzar la "
            "actualización completa."
        ),
    )
    parser.add_argument("--version", action="version", version=f"arch-updater {__version__}")

    view = parser.add_argument_group("consultar")
    view.add_argument("-l", "--list", action="store_true", help="muestra la tabla de actualizaciones")
    view.add_argument(
        "--status-json",
        nargs="?",
        const="-",
        metavar="RUTA",
        help="salida JSON para Waybar; si se indica RUTA, guarda además el informe completo",
    )
    view.add_argument(
        "--check-only",
        action="store_true",
        help="solo comprueba: código 0 sin updates, 1 con updates, 2 si hay error",
    )
    view.add_argument(
        "--notify",
        action="store_true",
        help="envía una notificación de escritorio si hay actualizaciones",
    )

    act = parser.add_argument_group("acciones")
    act.add_argument("--upgrade-repos", action="store_true", help="lanza 'sudo pacman -Syu'")
    act.add_argument("--upgrade-aur", action="store_true", help="lanza la actualización de AUR")
    act.add_argument("--dry-run", action="store_true", help="solo muestra los comandos que se ejecutarían")
    act.add_argument("--hold", action="append", default=[], metavar="PAQUETE", help="pone un paquete en espera")
    act.add_argument("--unhold", action="append", default=[], metavar="PAQUETE", help="libera un paquete en espera")

    return parser


def _print_report(report: Report) -> None:
    headers = ["NOMBRE", "PAGINA", "VERSION ACTUAL", "VERSION NUEVA", "FUENTE", "ESTADO"]
    rows: list[list[str]] = []
    for item in report.items:
        rows.append(
            [
                item.name,
                item.url,
                item.current,
                item.new,
                item.source,
                item.state,
            ]
        )

    widths = [len(header) for header in headers]
    for row in rows:
        for column, value in enumerate(row):
            widths[column] = max(widths[column], len(value))

    print("  ".join(header.ljust(widths[i]) for i, header in enumerate(headers)))
    print("  ".join("-" * width for width in widths))
    for row in rows:
        print("  ".join(value.ljust(widths[i]) for i, value in enumerate(row)))

    if not rows:
        print("(sin actualizaciones)")

    print()
    print(
        f"{report.total} actualizaciones: "
        f"{report.repo_count} repos, {report.aur_count} AUR, "
        f"{report.held_count} en espera."
    )
    if report.tools.get("aur_helper"):
        print(f"Helper de AUR: {report.tools['aur_helper']}")
    else:
        print("Helper de AUR: no instalado (yay/paru). La pestaña AUR será de solo lectura.")

    for warning in report.errors:
        print(f"aviso: {warning}", file=sys.stderr)


def _cmd_check(report: Report) -> int:
    if report.fatal:
        for warning in report.errors:
            print(f"error: {warning}", file=sys.stderr)
        return 2
    print(report.total)
    return 1 if report.items else 0


def _cmd_notify(report: Report) -> int:
    if not report.items or not have("notify-send"):
        return 0
    summary = f"{report.total} actualizaciones disponibles"
    body = (
        f"{report.repo_count} repos · {report.aur_count} AUR · "
        f"{report.held_count} en espera"
    )
    subprocess.run(
        [
            "notify-send",
            "-a",
            "Actualizador de Arch",
            "-i",
            "system-software-update",
            summary,
            body,
        ],
        check=False,
    )
    return 0


def _cmd_status_json(report: Report, target: str) -> int:
    payload = status_service.waybar_output(report)
    if target and target != "-":
        saved = status_service.write_status(report, target)
        print(f"Informe guardado en {saved}", file=sys.stderr)
    else:
        try:
            status_service.write_status(report)
        except OSError:
            pass
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def _cmd_upgrade(repo: bool, aur: bool, dry_run: bool) -> int:
    holds = HoldsStore().load()
    exit_code = 0

    if repo:
        command = build_repo_command(holds)
        print(f"Comando: {shlex.join(['sudo'] + command)}")
        if not dry_run:
            exit_code = run_interactive(command, needs_sudo=True)

    if aur:
        helper = detect_aur_helper()
        command = build_aur_command(holds, helper)
        if not command:
            print(
                "error: no hay helper de AUR instalado (yay/paru/pikaur).",
                file=sys.stderr,
            )
            return 2
        print(f"Comando: {shlex.join(command)}")
        if not dry_run:
            exit_code = run_interactive(command, needs_sudo=False)

    if holds:
        print("En espera (no se actualizan): " + ", ".join(sorted(holds)))
    return exit_code


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    store = HoldsStore()
    changed = False
    for name in args.hold:
        store.add(name)
        print(f"En espera: {name}")
        changed = True
    for name in args.unhold:
        store.remove(name)
        print(f"Liberado: {name}")
        changed = True

    if args.upgrade_repos or args.upgrade_aur:
        return _cmd_upgrade(args.upgrade_repos, args.upgrade_aur, args.dry_run)

    wants_data = args.list or args.status_json is not None or args.check_only or args.notify
    if wants_data:
        report = collect_updates(store.load())
        if args.list or changed:
            _print_report(report)
        if args.notify:
            _cmd_notify(report)
        if args.status_json is not None:
            return _cmd_status_json(report, args.status_json)
        if args.check_only:
            return _cmd_check(report)
        return 0

    if changed:
        return 0

    # Sin argumentos: interfaz gráfica.
    if not have("pacman"):
        print("error: este programa requiere pacman (Arch Linux).", file=sys.stderr)
        return 2
    try:
        from .ui.app import run_gui
    except ImportError as exc:
        print(
            "error: no se pudo cargar la interfaz gráfica (PySide6).\n"
            "Instala con:  sudo pacman -S pyside6\n"
            f"Detalle: {exc}",
            file=sys.stderr,
        )
        return 1
    return run_gui()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
