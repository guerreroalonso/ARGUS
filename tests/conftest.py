"""Configuración común de las pruebas de ARGUS."""

from __future__ import annotations

import gc
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

CORPUS = ROOT / "tests" / "corpus"

# Los ajustes (colores, recientes, elección de .in...) de las pruebas van a un .ini temporal: las pruebas
# los borran y no deben tocar los del usuario (en Windows, en el registro).
if not os.environ.get("ARGUS_SETTINGS"):
    import tempfile

    os.environ["ARGUS_SETTINGS"] = str(Path(tempfile.mkdtemp(prefix="argus-tests-")) / "argus.ini")
# Y su carpeta de datos (los materiales personalizados, 0.16.0): una temporal, no la del usuario.
if not os.environ.get("ARGUS_DATA_DIR"):
    import tempfile

    os.environ["ARGUS_DATA_DIR"] = tempfile.mkdtemp(prefix="argus-tests-datos-")

# 0.23.0 (ADR-036): PENHAN of ARGUS only where a test puts it (ARGUS_PENHAN_HOME would change what the Run dialog
# chooses by default in the other tests). A real PENHAN 2026.5 folder for the tests that run it: ARGUS_TEST_PENHAN_HOME
# (ARGUS_PENHAN_HOME, if it was set, is moved there).
if os.environ.get("ARGUS_PENHAN_HOME"):
    os.environ.setdefault("ARGUS_TEST_PENHAN_HOME", os.environ["ARGUS_PENHAN_HOME"])
    del os.environ["ARGUS_PENHAN_HOME"]
# Interfaz sin pantalla, salvo que se pida probar la GPU (ARGUS_TEST_GPU=1 con una pantalla de verdad). La pantalla
# de mentira, de 1920 × 1080 (la de «offscreen» es de 800 × 800 y las ventanas se ajustan a la pantalla).
if not os.environ.get("ARGUS_TEST_GPU"):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
    import tempfile

    _screen = Path(tempfile.mkdtemp(prefix="argus-tests-")) / "pantalla.json"
    _screen.write_text(json.dumps({"screens": [{"name": "ARGUS", "x": 0, "y": 0, "width": 1920, "height": 1080,
                                                "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}))
    if ":" not in str(_screen):  # en Windows («C:\…»), los «:» separarían los argumentos de la plataforma
        os.environ["QT_QPA_PLATFORM"] = f"offscreen:configfile={_screen}"
# On Windows, Qt's «offscreen» platform finds no fonts (Qt no longer ships any) and falls back to one much wider than
# any real one: with it the main window with a case open measured 1225 px wide (959 with Segoe UI, as on Linux), more
# than the small screen of test_small_screen, and two tests that put the focus in a field of the window timed out.
# With the fonts of Windows they pass (0.22.1, ADR-032).
if os.name == "nt" and not os.environ.get("QT_QPA_FONTDIR"):
    _fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    if _fonts.is_dir():
        os.environ["QT_QPA_FONTDIR"] = str(_fonts)
try:  # el formato OpenGL de la vista 3D se fija antes de crear la aplicación, como en app.py
    from PySide6.QtGui import QSurfaceFormat

    from argus.ui.gpu_tracer import surface_format

    QSurfaceFormat.setDefaultFormat(surface_format())
except ImportError:  # pragma: no cover
    pass


# Lo que no va en el repositorio público de ARGUS (ADR-022, .gitignore): los ejemplos de PENELOPE, PenGeomJar y
# penhan (no se pueden redistribuir) y los casos del usuario. Sin ellos, las pruebas que los usan se omiten.
PRIVATE_CORPUS = ("pengeomjar", "ornl", "penhan", "usuario")
MISSING_CORPUS = tuple(name for name in PRIVATE_CORPUS if not (CORPUS / name).is_dir())
_CORPUS_REFS = {  # cómo los nombran las pruebas: CORPUS / "penhan" / "stack", CORPUS / "usuario/100Mev15-174"...
    "pengeomjar": r"pengeomjar",
    "ornl": r"\bornl\b",
    "penhan": r"CORPUS\s*/\s*[\"']penhan\b|[\"']penhan/|corpus[/\\]penhan",
    "usuario": r"CORPUS\s*/\s*[\"']usuario\b|[\"']usuario/|corpus[/\\]usuario",
}


def load_manifest() -> list[dict]:
    """Las geometrías del corpus que están (sin el corpus privado, solo las de los resultados)."""
    entries = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))["geometries"]
    return [g for g in entries if (CORPUS / g["path"]).exists()]


def modules_needing(missing: tuple[str, ...], folder: Path) -> set[str]:
    """Los módulos de pruebas de ``folder`` que nombran algo de ``missing`` o importan de uno que lo nombra
    (``from test_gui_modules import window``: su ventana abre un caso del usuario)."""
    import re

    if not missing:
        return set()
    refs = re.compile("|".join(_CORPUS_REFS[name] for name in missing))
    imports = re.compile(r"^\s*(?:from\s+(\w+)\s+import|import\s+(\w+))", re.MULTILINE)
    texts = {p.stem: p.read_text(encoding="utf-8") for p in folder.glob("*.py") if p.stem != "conftest"}
    needing = {name for name, text in texts.items() if refs.search(text)}
    while True:
        more = {name for name, text in texts.items() if name not in needing
                and any((a or b) in needing for a, b in imports.findall(text))}
        if not more:
            return needing
        needing |= more


def pytest_collection_modifyitems(config, items):
    """Sin el corpus privado (un clon del repositorio público), se omiten las pruebas que lo necesitan."""
    needing = modules_needing(MISSING_CORPUS, Path(__file__).parent)
    if not needing:
        return
    skip = pytest.mark.skip(reason="faltan ficheros de tests/corpus que no van en el repositorio público ("
                            + ", ".join(MISSING_CORPUS) + ")")
    for item in items:
        if Path(str(item.fspath)).stem in needing:
            item.add_marker(skip)


MANIFEST = load_manifest()
MANIFEST_IDS = [g["path"] for g in MANIFEST]


@pytest.fixture(scope="session")
def probe_available() -> bool:
    from argus.oracle.probe import find_probe

    return find_probe() is not None


@pytest.fixture
def need_probe(probe_available):
    if not probe_available:
        pytest.skip("Sonda PENGEOM no compilada (python tools/build_probe.py)")


@pytest.fixture
def need_sim_probe():
    from argus.oracle.probe import find_sim_probe

    if find_sim_probe() is None:
        pytest.skip("Sonda de PMRDR no compilada (python tools/build_probe.py --penhmain ...)")


# So that the tests also pass on Windows (0.22.1, ADR-032): a geometry that was read from a file is written back with
# ``newline=""`` (or with ``write_geo_file``), because ``write_geo_text`` keeps the line ends of the file and
# ``Path.write_text`` would turn the «\r\n» of a file written there into «\r\r\n».


@pytest.fixture
def no_penhan_nearby(monkeypatch):
    """penhan is not found by itself (0.22.1). ARGUS looks for its database around the case and around its own
    folder (``materials.find_material_list``): on a computer with penhan next to ARGUS (…/ProgramasBase/penhan, as
    on its author's) the tests that need the ENDF files to be missing found them there and failed."""
    from argus.penhan import materials, matgen

    for module in (materials, matgen):
        monkeypatch.setattr(module, "find_material_list", lambda *start: None)
    try:
        from argus.ui import materials_panel
    except ImportError:  # pragma: no cover
        return
    monkeypatch.setattr(materials_panel, "find_material_list", lambda *start: None)


@pytest.fixture(autouse=True)
def _qt_leftovers_in_the_gui_thread(request):
    """Lo que deja una prueba de interfaz se destruye al acabarla, en el hilo de la interfaz.

    pytest-qt cierra los widgets de la prueba con ``deleteLater``, que solo se cumple al volver al bucle de eventos.
    Un diálogo sin padre (de Python) en un ciclo de referencias lo recogería después el recolector de Python en
    cualquier hilo: p. ej. en el que lee un TAC en la prueba siguiente, y el destructor de Qt fuera del hilo de la
    interfaz es un fallo de segmentación al azar. En ARGUS los diálogos y menús tienen padre (la ventana)."""
    yield
    if "qtbot" not in request.fixturenames:
        return
    from PySide6.QtCore import QCoreApplication, QEvent

    if QCoreApplication.instance() is None:
        return
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    gc.collect()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
