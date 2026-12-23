"""Los ajustes de ARGUS (colores, ficheros recientes, elección de .in, vistas...)."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QSettings

from ..penhan.programs import PenhanSetup


def app_settings() -> QSettings:
    """Los ajustes del usuario (en Windows, en el registro).

    Con la variable de entorno ``ARGUS_SETTINGS=<fichero.ini>`` se usan los de ese
    fichero: las pruebas lo hacen para no tocar (ni borrar) los del usuario.
    """
    ini = os.environ.get("ARGUS_SETTINGS")
    if ini:
        return QSettings(ini, QSettings.Format.IniFormat)
    return QSettings("ARGUS", "ARGUS")


# penhmain con la corrección de CTTRACK (DEE = EORIG − E; ADR-010 y ADR-011): no hace falta partir los tejidos de
# un TAC por densidad ni avisar.
CTTRACK_KEY = "penhmain/cttrack_corregido"


def cttrack_fixed(settings: QSettings | None = None) -> bool:
    """¿Ha dicho el usuario que su penhmain tiene corregido CTTRACK?"""
    s = settings or app_settings()
    return str(s.value(CTTRACK_KEY, "false")).lower() in ("true", "1")


def set_cttrack_fixed(value: bool, settings: QSettings | None = None) -> None:
    s = settings or app_settings()
    s.setValue(CTTRACK_KEY, "true" if value else "false")
    s.sync()


# Los programas de penhan del usuario (ADR-013). «sim/database» y «sim/penhmain» son los de «Preparar la carpeta de
# simulación» (0.8.0): se comparten.
PENHAN_DB_KEY = "sim/database"
PENHMAIN_KEY = "sim/penhmain"
PENHMAT_KEY = "sim/penhmat"
PENHMAT_OFF_KEY = "sim/penhmat_no_hace_falta"
ENDF_KEY = "sim/endf"  # la carpeta de los ficheros ENDF (0.16.0; vacío: database/ENDF_data)


def penhan_setup(settings: QSettings | None = None) -> PenhanSetup:
    """Dónde están la base de datos de penhan, penhmat y penhmain del usuario (o que no hace falta penhmat) y la
    carpeta de los ENDF."""
    s = settings or app_settings()

    def path(key: str) -> Path | None:
        v = str(s.value(key, "") or "").strip()
        return Path(v) if v else None

    off = str(s.value(PENHMAT_OFF_KEY, "false")).lower() in ("true", "1")
    return PenhanSetup(path(PENHAN_DB_KEY), path(PENHMAT_KEY), path(PENHMAIN_KEY), off, path(ENDF_KEY))


def effective_penhan_setup(settings: QSettings | None = None) -> PenhanSetup:
    """0.23.0 (ADR-036): what ARGUS uses to generate .mat files and find the database: the user's choices, with
    PENHAN of ARGUS for what they have not chosen (its penhmat if they have not chosen theirs nor said that it is not
    needed; its database if they have not chosen one). ``penhan_setup`` stays what the user chose (the dialog
    «penhan programs» shows and saves that)."""
    from ..penhan.bundle import find_bundle

    setup = penhan_setup(settings)
    b = find_bundle()
    if b is None or not b.ok:
        return setup
    out = PenhanSetup(setup.database, setup.penhmat, setup.penhmain, setup.penhmat_off, setup.endf)
    if not setup.configured:
        out.penhmat = b.penhmat
        out.bundled_penhmat = True
        out.database = b.database  # (the one its penhmat reads)
    elif setup.database is None:
        out.database = b.database
    return out


def save_penhan_setup(setup: PenhanSetup, settings: QSettings | None = None) -> None:
    """Guarda dónde está todo. La carpeta de los ENDF que es la ENDF_data de la base de datos se guarda vacía («la
    de la base de datos»): así sigue a la base de datos si esta cambia (revisión de 0.16)."""
    s = settings or app_settings()
    if setup.endf is not None and setup.database is not None:
        try:
            same = Path(setup.endf).resolve() == (Path(setup.database) / "ENDF_data").resolve()
        except OSError:
            same = False
        if same:
            setup = PenhanSetup(setup.database, setup.penhmat, setup.penhmain, setup.penhmat_off, None)
    for key, value in ((PENHAN_DB_KEY, setup.database), (PENHMAT_KEY, setup.penhmat), (PENHMAIN_KEY, setup.penhmain),
                       (ENDF_KEY, setup.endf)):
        s.setValue(key, str(value) if value else "")
    s.setValue(PENHMAT_OFF_KEY, "true" if setup.penhmat_off else "false")
    s.sync()


# Carpetas de simulación preparadas para cada .in (las más recientes primero): «Ver los resultados de este caso»
# las busca ahí además de en la carpeta del propio .in.
SIM_FOLDERS_KEY = "resultados/carpetas_de_simulacion"
_MAX_PER_INPUT = 8
_MAX_INPUTS = 200
_RESULT_MARKS = ("penhmain-res.dat", "penhmain.dat")


def _norm(p: Path) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def _sim_folders_map(s: QSettings) -> dict[str, list[str]]:
    import json

    try:
        data = json.loads(str(s.value(SIM_FOLDERS_KEY, "") or "{}"))
    except ValueError:
        return {}
    return {str(k): [str(x) for x in v] for k, v in data.items() if isinstance(v, list)} if isinstance(data, dict) \
        else {}


def remember_sim_folder(settings: QSettings | None, in_path: Path, dest: Path) -> None:
    import json

    s = settings or app_settings()
    data = _sim_folders_map(s)
    key = _norm(in_path)
    lst = [d for d in data.pop(key, []) if _norm(Path(d)) != _norm(dest)]
    data[key] = [str(dest)] + lst[:_MAX_PER_INPUT - 1]
    while len(data) > _MAX_INPUTS:  # los más antiguos fuera (el diccionario conserva el orden de inserción)
        data.pop(next(iter(data)))
    s.setValue(SIM_FOLDERS_KEY, json.dumps(data))
    s.sync()


def sim_folders_for(settings: QSettings | None, in_path: Path) -> list[Path]:
    s = settings or app_settings()
    return [Path(d) for d in _sim_folders_map(s).get(_norm(in_path), [])]


def _results_time(folder: Path) -> float:
    """Fecha del resultado más reciente de penhmain en la carpeta o en sus subcarpetas (ejecuciones en paralelo)."""
    best = 0.0
    try:
        subs = [folder] + [d for d in folder.iterdir() if d.is_dir()]
    except OSError:
        return 0.0
    for d in subs[:200]:
        for name in _RESULT_MARKS:
            try:
                best = max(best, (d / name).stat().st_mtime)
            except OSError:
                pass
    return best


def results_folder_for(settings: QSettings | None, in_path: Path) -> Path:
    """Dónde mirar los resultados de un .in: la carpeta (la suya o una de simulación preparada para él) con los
    resultados más recientes; si ninguna tiene aún, la última carpeta de simulación preparada o la del .in."""
    sims = [d for d in sim_folders_for(settings, in_path) if d.is_dir()]
    cands = sims + [in_path.parent]
    times = [(_results_time(d), -i, d) for i, d in enumerate(cands)]
    t, _i, best = max(times, key=lambda x: (x[0], x[1]))
    if t > 0:
        return best
    return sims[0] if sims else in_path.parent


# Colores de los materiales: los que eligió el usuario para cada geometría (por su ruta), sobre los de por defecto.
def colors_key(session) -> str | None:
    """Clave de los colores de una geometría (su sesión o su ruta)."""
    path = getattr(session, "path", session)
    if path is None:
        return None
    return "colors/" + os.path.normcase(os.path.abspath(str(path))).replace("\\", "/")


def default_material_colors(session) -> dict[int, str]:
    """Colores por defecto que no son los de la paleta: los trozos de un tejido partido por densidad al importar un
    TAC llevan el de su primer material (según la ficha del TAC)."""
    from ..pengeom.ct import ct_families
    from ..render.colors import material_color

    geo = getattr(session, "geo", None) if session is not None else None
    ct = getattr(geo, "ct", None) if geo is not None and getattr(geo, "ok", False) else None
    if ct is None:
        return {}
    groups: dict[str, list[int]] = {}
    for n, fam in ct_families(ct).items():
        groups.setdefault(fam, []).append(int(n))
    out: dict[int, str] = {}
    for nums in groups.values():
        if len(nums) > 1:
            n0 = min(nums)
            out.update({n: material_color(n0) for n in nums if n != n0})
    return out


def saved_material_colors(session, settings: QSettings | None = None) -> dict[int, str]:
    """Los colores por defecto (:func:`default_material_colors`) con los que ha elegido el usuario encima."""
    import json

    colors = default_material_colors(session)
    key = colors_key(session)
    if key is None:
        return colors
    s = settings or app_settings()
    raw = s.value(key, "")
    try:
        colors.update({int(k): str(v) for k, v in json.loads(raw).items()} if raw else {})
    except (ValueError, TypeError, AttributeError):
        pass
    return colors


# 0.23.0 (ADR-036): which program runs the simulations (Rafael, 14-12-2026: «elegir si usar la ruta de penhan, penhan
# CPU o penhan GPU»): «own» (the user's penhmain), «cpu» or «gpu» (PENHAN of ARGUS); its processes and the version of
# the GPU program («fast» or «exact»).
RUN_ENGINE_KEY = "run/engine"
RUN_JOBS_KEY = "run/jobs"
RUN_GPU_KEY = "run/gpu"


def run_engine(settings: QSettings | None = None, bundle=None) -> str:
    """The program chosen last time; the first time, PENHAN of ARGUS on the CPU if it is installed and the user has
    not chosen a penhmain of their own (and their own penhmain otherwise)."""
    from ..penhan import bundle as bd

    s = settings or app_settings()
    v = str(s.value(RUN_ENGINE_KEY, "") or "")
    if v in bd.ENGINES:
        return v
    b = bundle if bundle is not None else bd.find_bundle()
    if b is None or penhan_setup(s).penhmain is not None:
        return bd.ENGINE_OWN
    # 0.23.1 (ADR-037): the first time, what suits this computer: the NVIDIA card when the test of PENHAN ran on it
    # (penhan/machine.py; the installer does it), the processors otherwise.
    from ..penhan import machine

    prof = machine.load_profile()
    return prof.recommended_engine() if prof is not None else bd.ENGINE_CPU


def run_database(settings: QSettings | None = None) -> Path | None:
    """0.23.2: the database that penhmain reads by itself when the case is run with PENHAN of ARGUS (the program chosen
    in the Run window, or the one ARGUS would choose); None with the user's own penhmain, which reads the ENDF files
    in the folder of the case."""
    from ..penhan import bundle as bd

    b = bd.find_bundle()
    if b is None or not b.ok or run_engine(settings, b) == bd.ENGINE_OWN:
        return None
    return b.database


def ct_density_fixed(settings: QSettings | None = None) -> bool:
    """0.23.3 (ADR-039): does the penhmain that will run the case use the density of each voxel inside a CT? With PENHAN
    of ARGUS, its version says it (2026.6 or later); with the user's own one, what they said (``cttrack_fixed``)."""
    from ..penhan.bundle import ct_fixed, version_of_database

    db = run_database(settings)
    return cttrack_fixed(settings) if db is None else ct_fixed(version_of_database(db))


def isotope_limit(settings: QSettings | None = None) -> int:
    """0.23.2: how many isotopes with ENDF data the penhmain that will run the case accepts among all the materials: 30
    (MNIS), or 400 with PENHAN of ARGUS (up to 300 in one material)."""
    from ..penhan.materials import MNIS, MNIS_PENHAN

    return MNIS if run_database(settings) is None else MNIS_PENHAN[1]


def run_engine_chosen(settings: QSettings | None = None) -> bool:
    """0.23.1: has the user chosen a program already (if not, ARGUS chooses what suits this computer and the case)?"""
    from ..penhan import bundle as bd

    s = settings or app_settings()
    return str(s.value(RUN_ENGINE_KEY, "") or "") in bd.ENGINES


def run_jobs(settings: QSettings | None = None, default: int = 1) -> int:
    """Processes of PENHAN of ARGUS on the CPU chosen last time (``default`` the first time)."""
    s = settings or app_settings()
    try:
        return max(int(s.value(RUN_JOBS_KEY, default)), 1)
    except (TypeError, ValueError):
        return max(int(default), 1)


def run_gpu(settings: QSettings | None = None) -> str:
    s = settings or app_settings()
    v = str(s.value(RUN_GPU_KEY, "") or "")
    return v if v in ("fast", "exact") else "fast"


def save_run_choice(engine: str, jobs: int, gpu: str, settings: QSettings | None = None) -> None:
    s = settings or app_settings()
    s.setValue(RUN_ENGINE_KEY, engine)
    s.setValue(RUN_JOBS_KEY, int(jobs))
    s.setValue(RUN_GPU_KEY, gpu)
    s.sync()
