"""Punto de entrada de la aplicación ARGUS."""

from __future__ import annotations

import argparse
import os
import sys

REPORT_NAME = "argus_check.txt"  # the one of argus.comprobar (not imported here: the help must not load Qt)


def _english_numbers() -> None:
    """Numbers in Qt widgets with a decimal point and without thousands separators, whatever the language of the
    system (0.18.0: the interface is in English; on a Spanish Windows a spin box would show "12,5")."""
    from PySide6.QtCore import QLocale

    QLocale.setDefault(QLocale.c())


def frozen_setup() -> None:
    """Ajustes del ejecutable de ARGUS (PyInstaller, 0.17.0); con ARGUS ejecutado desde su código no hace nada.

    * La caché de Numba va a la carpeta de cachés del usuario (``NUMBA_CACHE_DIR``, si no se ha dado otra): la
      carpeta del programa puede no admitir escritura (instalado para todos) y en macOS escribir dentro de
      ARGUS.app estropea su firma.
    * Por lo mismo, Python no escribe ``__pycache__`` (los núcleos de Numba van en el paquete como código fuente).
    """
    if not getattr(sys, "frozen", False):
        return
    from .core.userdata import user_cache_dir

    sys.dont_write_bytecode = True
    os.environ.setdefault("NUMBA_CACHE_DIR", str(user_cache_dir() / "numba"))


def clean_argv(argv: list[str]) -> list[str]:
    """Los argumentos sin el «-psn_0_12345» que el Finder de macOS añadía (versiones antiguas) al abrir la app."""
    return [a for a in argv if not a.startswith("-psn_")]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="argus",
        description="ARGUS: viewer and editor of PENGEOM geometry definition files (.geo) and penhmain input files "
                    "(.in)")
    parser.add_argument("file", nargs="?", help=".in input file or .geo geometry file to open")
    parser.add_argument("--cpu3d", action="store_true",
                        help="3D view without the graphics card (ray tracing on the CPU, slower)")
    parser.add_argument("--check", "--comprobar", dest="check", nargs="?", const="", default=None, metavar="REPORT",
                        help="checks the installation (opens ARGUS without asking anything, tests Numba, reading CT "
                             f"series, plots...) and writes a report (by default, {REPORT_NAME} in the current "
                             "folder)")
    # 0.23.1 (ADR-037): the installer of Windows runs it at the end (ARGUS also does it by itself when needed).
    parser.add_argument("--machine", "--equipo", dest="machine", nargs="?", const="", default=None, metavar="REPORT",
                        help="examines this computer for PENHAN of ARGUS (processors, NVIDIA card, a short test of "
                             "each), saves what it found for the Run window and writes it (also to REPORT)")
    return parser


def main(argv: list[str] | None = None) -> int:
    frozen_setup()  # antes de importar Numba
    args = build_parser().parse_args(clean_argv(argv if argv is not None else sys.argv[1:]))
    if args.machine is not None:  # (without Qt: the installer waits for it)
        from .penhan.machine import main as machine_main

        return machine_main(args.machine or None)
    if args.cpu3d:
        os.environ["ARGUS_3D"] = "cpu"
    if sys.platform == "win32":  # que la barra de tareas muestre el icono de ARGUS y no el de Python
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ARGUS.ARGUS")
        except (AttributeError, OSError):  # pragma: no cover - solo Windows
            pass

    from PySide6.QtCore import QCoreApplication, Qt, QTimer
    from PySide6.QtGui import QSurfaceFormat
    from PySide6.QtWidgets import QApplication

    from .ui.file_open import ArgusApplication
    from .ui.gpu_tracer import surface_format
    from .ui.main_window import MainWindow

    # OpenGL 4.1 core para la vista 3D: hay que pedirlo antes de crear la aplicación (macOS).
    QSurfaceFormat.setDefaultFormat(surface_format())
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
    app = QApplication.instance() or ArgusApplication(sys.argv[:1])
    app.setApplicationName("ARGUS")
    app.setOrganizationName("ARGUS")
    app.setStyle("Fusion")
    _english_numbers()
    from .ui.errors import install_excepthook

    install_excepthook()  # los errores inesperados se anotan y se avisan (en Windows la consola no se ve)
    from .ui.icons import argus_icon

    app.setWindowIcon(argus_icon())
    if args.check is not None:
        from .comprobar import run_checks

        return run_checks(app, args.check or None)
    # Compilar LOCATE y el trazador de rayos (Numba) en segundo plano mientras se abre la ventana.
    import threading

    from .pengeom import locate_fast
    from .render import raytrace

    def warmup() -> None:
        locate_fast.warmup()
        raytrace.warmup()

    threading.Thread(target=warmup, name="argus-warmup", daemon=True).start()
    # 0.23.1 (ADR-037): PENHAN of ARGUS prepared for this computer again if PENHAN, the processors, the NVIDIA cards
    # or their driver changed since it was examined (on Linux, the first time: it has no installer).
    from .penhan.machine import ensure_profile_in_background

    ensure_profile_in_background()
    win = MainWindow()
    win.show()
    requests = getattr(app, "file_open_requests", None)  # macOS: lo que se abre desde el Finder
    if requests is not None:
        requests.set_opener(win.open_in_tab)  # (0.20.0: each one in its tab)
    if args.file:
        win.open_in_tab(args.file)
    # The simulations launched from ARGUS that kept running while it was closed (0.19.0), looked for in another thread
    # and shown in their Terminal, and the files of the last session (0.20.0): not offered when ARGUS was opened to
    # open a file (the command line, or the Finder on macOS).
    QTimer.singleShot(300, lambda: win.start_session(
        opened=bool(args.file) or bool(getattr(requests, "requested", None))))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
