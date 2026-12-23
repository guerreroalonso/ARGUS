"""Los resultados de una carpeta: qué ficheros hay, de qué .in son y cómo va la simulación.

Se buscan los ficheros de resultados por su contenido (:mod:`catalog`), el .in
que los produjo (el que tiene el mismo título que ``penhmain-res.dat``, o el
único .in de la carpeta) y las subcarpetas con resultados de otras ejecuciones
(simulaciones en paralelo o variantes de una campaña, con o sin el manifiesto
que escribe ARGUS al prepararlas).

El estado de la simulación se deduce de los ficheros, porque ARGUS no lanza
penhmain:

* ``terminada``: ya tiene las lluvias de NSIMSH (o el tiempo de TIME), o
  penhmain ha escrito «END» en su registro o en la salida en pantalla;
* ``simulando``: hay resultados que se han escrito hace poco (penhmain los
  vuelve a escribir cada DUMPP segundos);
* ``parada``: hay resultados pero hace mucho que no cambian;
* ``error``: la salida en pantalla (run.log) acaba con un error de penhmain;
* ``empezando``: aún no hay resultados, pero penhmain ya ha escrito su
  registro (se está inicializando);
* ``vacia``: nada de lo anterior.
"""

from __future__ import annotations

import json
import math
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

from ..core.numfmt import fmt_count, fmt_num, plural, plural_word
from .catalog import KINDS, Identified, identify
from .data import PARTICLE_NAMES
from .formats import read_head

MANIFEST_NAMES = ("argus-parallel.json", "argus-campaign.json",
                  "argus-paralelo.json", "argus-campana.json")  # the last two: their names before 0.18.0
_PARALLEL_JOB = re.compile(r"parallel job with\s+(\d+)\s+processes", re.I)
_LOST_WORKERS = re.compile(r"only\s+(\d+)\s+of\s+(\d+)\s+workers ended normally", re.I)  # (PENHAN 2026.5, -j N)
STALE_MARGIN = 120.0  # s: margen sobre DUMPP para dar por parada una simulación
PENHMAIN_DUMPP = 2.0e9  # DUMPP de penhmain si el .in no lo dice
NO_DUMPS = 1.0e10  # con DUMPP de 1e10 o más, penhmain solo escribe los resultados al acabar
LEGACY_ERROR_MARK = "ARGUS: penhmain ha terminado con el codigo de salida"  # written by the scripts before 0.18.0
# Palabras clave que cambian de una ejecución a otra del mismo caso (simulaciones en paralelo).
RUN_KEYWORDS = frozenset({"RSEED", "NSIMSH", "TIME", "DUMPP", "DUMPTO", "RESUME"})
_ID_CACHE: dict[tuple[str, int, int], Identified | None] = {}
_CASE_CACHE: dict[tuple[str, int, int], tuple | None] = {}
_LAST_ID: dict[str, Identified] = {}  # lo último que fue cada fichero reconocido


def kind_of(key: str) -> str:
    """El tipo de resultado de una clave («spc-impdet#2@1~copia.dat» → «spc-impdet»)."""
    return re.split(r"[#@~]", key, maxsplit=1)[0]


def dump_period(dumpp: float | None) -> float | None:
    """Cada cuántos segundos vuelca penhmain sus resultados (None: solo al acabar), como en penhmain.f."""
    d = PENHMAIN_DUMPP if dumpp is None else float(dumpp)
    if d >= NO_DUMPS:
        return None
    return min(max(d, 30.0), 86400.0)


@dataclass
class OutputFile:
    path: Path
    ident: Identified
    size: int
    mtime: float
    copy: bool = False  # hay otro fichero del mismo resultado en la carpeta y este no es el de penhmain
    twin: bool = False  # hay varios ficheros de este resultado (el rótulo lleva el nombre del fichero)

    @property
    def kind(self) -> str:
        return self.ident.kind

    @property
    def family(self) -> str:
        return KINDS[self.kind].family

    @property
    def base_key(self) -> str:
        k = self.kind
        if self.ident.detector is not None:
            k += f"#{self.ident.detector}"
        if self.ident.particle is not None:
            k += f"@{self.ident.particle}"
        return k

    @property
    def key(self) -> str:
        """Identificador del resultado dentro de su carpeta (el mismo en todas las ejecuciones). Una copia (otro
        fichero del mismo resultado, p. ej. «E100_depth-dose.dat» junto a «depth-dose.dat») lleva su nombre."""
        return self.base_key + (f"~{self.path.name}" if self.copy else "")

    @property
    def label(self) -> str:
        text = self._label()
        return f"{text} ({self.path.name})" if self.twin else text

    def _label(self) -> str:
        kind = KINDS[self.kind]
        det, kp = self.ident.detector, self.ident.particle
        if self.kind == "trk":
            return f"Tracks of {PARTICLE_NAMES.get(kp, 'particles of unknown type')}"
        if self.kind == "polar-angle":
            return f"Polar angle of emerging {PARTICLE_NAMES.get(kp, 'particles')}"
        if self.kind == "energy-equivalence":
            return "Energy equivalences of " + ("protons" if kp == 4 else "alphas")
        if det is not None and self.kind in ("spc-impdet", "fln-impdet", "age-impdet", "spc-angdet", "spc-enddet",
                                             "psf"):
            return f"{kind.title} #{det}"
        return kind.title

    @property
    def renamed(self) -> bool:
        default = KINDS[self.kind].default_name
        if "*" in default or "##" in default:
            pat = re.escape(default).replace(r"\#\#", r"\d+").replace(r"\*", ".*")
            return re.fullmatch(pat, self.path.name) is None
        return self.path.name != default

    @property
    def hidden(self) -> bool:
        return KINDS[self.kind].hidden


@dataclass
class InputInfo:
    path: Path
    title: str = ""
    nsimsh: float | None = None
    time_limit: float | None = None
    dumpp: float | None = None
    dumpto: str | None = None
    resume: str | None = None
    kparp: int | None = None
    nuclide: str | None = None
    geomfn: str | None = None
    ltrack: int | None = None
    ok: bool = True
    beam_cos: float | None = None  # coseno z del eje del haz (0.22.2, para las medidas en profundidad; None: no hay)


def read_input_info(path: str | os.PathLike) -> InputInfo | None:
    from ..penhan import sections as sc
    from ..penhan.inputfile import parse_in_text

    p = Path(path)
    try:
        doc = parse_in_text(p.read_bytes().decode("latin-1"), str(p))
    except (OSError, ValueError):
        return None
    info = InputInfo(p, title=(doc.model.title or "").rstrip(), ok=doc.ok)

    def first(key):
        v = sc.value(doc, key)
        return float(v[0]) if v else None

    info.nsimsh = first("NSIMSH")
    info.time_limit = first("TIME")
    info.dumpp = first("DUMPP")
    info.dumpto = sc.text(doc, "DUMPTO")
    info.resume = sc.text(doc, "RESUME")
    k = first("SKPAR")
    info.kparp = int(k) if k is not None else 1
    info.nuclide = sc.text(doc, "SRNUCL")
    info.geomfn = sc.text(doc, "GEOMFN")
    lt = first("LTRACK")
    info.ltrack = int(lt) if lt is not None else None
    if sc.psf_files(doc):
        info.kparp = None
    from .metrics import beam_cosine

    info.beam_cos = beam_cosine(doc.model.source) if doc.model is not None else None
    return info


def _title_of_res(path: Path) -> str:
    lines = read_head(path, 2048).splitlines()
    for i, ln in enumerate(lines):
        if ln.strip().lower().startswith("date and time"):
            for nxt in lines[i + 1:]:
                if nxt.strip():
                    return nxt.strip()
    return ""


def _mark_copies(files: list[OutputFile]) -> None:
    """Si hay varios ficheros del mismo resultado (una copia renombrada de una simulación anterior, «E100_penhmain-res
    .dat», junto al de ahora), el de penhmain es el que tiene su nombre (o, si ninguno lo tiene, el más reciente); los
    demás son copias, con su propia clave."""
    groups: dict[str, list[OutputFile]] = {}
    for f in files:
        f.copy = f.twin = False
        groups.setdefault(f.base_key, []).append(f)
    for group in groups.values():
        if len(group) < 2:
            continue
        named = [f for f in group if not f.renamed]
        main = named[0] if named else max(group, key=lambda f: f.mtime)
        for f in group:
            f.twin = True
            f.copy = f is not main


# -- ¿Son ejecuciones del mismo caso? ------------------------------------------------------------------------------

def _cached(path: Path, fn):
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_size, int(st.st_mtime_ns))
    if key not in _CASE_CACHE:
        if len(_CASE_CACHE) > 5000:
            _CASE_CACHE.clear()
        _CASE_CACHE[key] = fn(path)
    return _CASE_CACHE[key]


def _file_hash(path: Path) -> str | None:
    import hashlib

    try:
        return hashlib.sha1(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _log_case(path: Path) -> tuple | None:
    """Lo que penhmain dice en su registro (penhmain.dat) que va a simular, hasta «Job characteristics» y sin la
    fecha, el fichero de geometría y las semillas con que empieza; None si aún no lo ha escrito."""
    i, m, head = -1, None, ""
    for size in (65536, 1 << 20):
        head = read_head(path, size)
        i = head.find(">>>>>>  Job characteristics")
        m = re.search(r"Random-number generator seeds\s*=\s*(-?\d+)\s*,\s*(-?\d+)", head[i:]) if i >= 0 else None
        if m is not None or len(head) < size:
            break
    if i < 0 or m is None:
        return None
    case = "\n".join(ln.rstrip() for ln in head[:i].splitlines() if not ln.strip().lower().startswith("date and time"))
    g = re.search(r"PENGEOM's geometry file:\s*(\S+)", head[:i])
    return case, (int(m.group(1)), int(m.group(2))), g.group(1) if g else None


def _in_case(path: Path) -> tuple | None:
    """Lo que define el caso en un .in: todas sus líneas salvo las de cada ejecución (semillas, lluvias, tiempo y
    volcados), las semillas y el fichero de geometría."""
    from ..penhan.inputfile import parse_in_text

    try:
        doc = parse_in_text(path.read_bytes().decode("latin-1"), str(path))
    except (OSError, ValueError):
        return None
    case, seeds, geo = [], [], None
    for ln in doc.lines:
        if ln.is_comment:
            continue
        kw = ln.kw.strip().upper()
        if kw == "RSEED":
            seeds.append(tuple(ln.values))
        elif kw not in RUN_KEYWORDS:
            case.append((kw, tuple(ln.values), ln.text.strip(), ln.label, ln.kb))
        if kw == "GEOMFN" and geo is None:
            geo = ln.text.strip() or None
    return tuple(case), tuple(seeds), geo


def replica_problem(runs: list[ResultsFolder]) -> str | None:
    """None si las carpetas son ejecuciones del mismo caso con semillas distintas (se pueden combinar); si no, por
    qué no se combinan.

    Lo que penhmain va a simular se mira en su registro (penhmain.dat, hasta «Job characteristics») o, si alguna aún
    no lo tiene, en su .in, sin las palabras clave de cada ejecución (RSEED, NSIMSH, TIME, DUMPP, DUMPTO y RESUME); y
    la geometría, en el fichero de cada carpeta. Como penhmain-sum, que suma los volcados de ejecuciones «que solo se
    diferencian en las semillas», pero comprobándolo.
    """
    if len(runs) < 2:
        return None
    logs = []
    for r in runs:
        f = r.find("log")
        logs.append(_cached(f.path, _log_case) if f is not None else None)
    if all(x is not None for x in logs):
        sigs = logs
    else:
        sigs = [_cached(r.input.path, _in_case) if r.input is not None else None for r in runs]
        if any(x is None for x in sigs):
            return ("cannot check that they are the same case: the .in or the penhmain log (penhmain.dat) is "
                    "missing in one of them")
    geos = []
    for r, s in zip(runs, sigs):
        name = s[2]
        path = r.path / name if name else None
        if path is None or not path.is_file():
            path = r.path / "geometry.rep"
        geos.append(_cached(path, _file_hash) if path.is_file() else None)
    if len({s[0] for s in sigs}) > 1:
        return ("they do not simulate the same case (their .in files differ, apart from the seeds, the number of "
                "primary particles, the time and the dumps)")
    if len(set(geos)) > 1:
        return "they do not simulate the same case (their geometries differ)"
    seeds = [s[1] for s in sigs]
    if len(set(seeds)) < len(seeds):
        return "several start with the same seeds; they are the same simulation repeated, not independent runs"
    return None


@dataclass
class RunState:
    status: str  # 'vacia', 'empezando', 'simulando', 'terminada', 'parada', 'error', 'resultados'
    text: str
    showers: float = 0.0
    target: float | None = None
    progress: float | None = None  # 0..1
    eta: float | None = None  # s
    speed: float | None = None  # lluvias/s (de CPU, la de penhmain)
    updated: float | None = None  # fecha del último resumen (s desde 1970)
    error: str | None = None
    decays: bool = False  # fuente radiactiva (KPARP = 0): lo que se cuenta son desintegraciones


def count_text(n: float, decays: bool = False) -> str:
    """«1 partícula», «300 desintegraciones»… (con una fuente radiactiva, penhmain cuenta desintegraciones)."""
    if decays:
        return f"{fmt_count(n)} {plural_word(n, 'decay')}"
    return f"{fmt_count(n)} {plural_word(n, 'primary particle')}"


# Los volcados del resumen que se han visto (de cualquier ResultsFolder de esta sesión): con dos de la misma
# ejecución, la velocidad es la de verdad (lluvias por segundo de reloj entre los dos) y se sabe cuánto ha tardado la
# inicialización. Resumen -> [(fecha de la ejecución, lluvias, tiempo de cálculo, tiempo de CPU)], los dos últimos.
_DUMPS: dict[str, list[tuple[str, float, float, float]]] = {}


def _previous_dump(path: Path, s) -> tuple[str, float, float, float] | None:
    """Guarda este volcado del resumen ``s`` y devuelve el anterior de la misma ejecución (None si no se vio)."""
    key = str(path)
    cur = (s.date, float(s.showers), float(s.time_total), float(s.time_cpu))
    seen = _DUMPS.get(key, [])
    if seen and (seen[-1][0] != cur[0] or cur[1] < seen[-1][1] or cur[2] < seen[-1][2]):
        seen = []  # otra ejecución (o se ha vuelto a empezar)
    if not seen or (cur[1], cur[2]) != (seen[-1][1], seen[-1][2]):
        seen = (seen + [cur])[-2:]
    if len(_DUMPS) > 5000:
        _DUMPS.clear()
    _DUMPS[key] = seen
    prev = seen[-2] if len(seen) >= 2 else None
    return prev if prev is not None and prev[1] < cur[1] and prev[2] < cur[2] else None


def simulation_clock(s, prev: tuple | None, tlimit: float) -> tuple[float, float | None]:
    """(Tiempo que lleva simulando penhmain sin la inicialización, lluvias por segundo de reloj).

    TIME cuenta desde que acaba la inicialización (TSECA = TIME + TSECIN, penhmain.f), pero el «Calculation time» del
    resumen la incluye (PEINIT/PHINIT; minutos con protones y datos nucleares), y penhmain no la escribe. El tiempo
    de CPU de la simulación («Effective (CPU) simulation time») no la incluye, pero es menor que el de reloj si el
    ordenador está ocupado. Con dos volcados de la misma ejecución, el reloj por segundo de CPU entre ellos da las
    dos cosas; con uno solo: el tiempo total mientras no pase de TIME (nada dice que la inicialización haya sido
    larga), y si no, el de CPU; la velocidad, la de penhmain (de CPU).
    """
    total, cpu = float(s.time_total), float(s.time_cpu)
    rate = s.showers / cpu if cpu > 0 else None
    if prev is not None:
        dt, dcpu, dn = total - prev[2], cpu - prev[3], s.showers - prev[1]
        if dt > 0 and dn > 0:
            rate = dn / dt
            if dcpu > 0:
                return min(total, max(cpu, cpu * dt / dcpu)), rate
    return (total if total < tlimit else min(cpu, total)), rate


def _log_date(path: Path) -> str | None:
    """La fecha en que empezó la ejecución que escribió este penhmain.dat («Date and time: …», la misma que lleva su
    penhmain-res.dat: PDATET al empezar, penhmain.f 2447)."""
    for line in read_head(path, 2048).splitlines()[:12]:
        if line.strip().lower().startswith("date and time:"):
            return line.split(":", 1)[1].strip()
    return None


def _fmt_period(t: float) -> str:
    """El periodo de los volcados (DUMPP), sin redondear: «90 s», «150 s», «2 h», «1 día» (duodécima revisión:
    90 y 150 s eran los dos «2 min»)."""
    if t >= 86400:
        return _fmt_duration(t)
    if t >= 3600:
        return f"{fmt_num(t / 3600, 3)} h"
    return f"{fmt_num(t, 6)} s"


def _fmt_duration(t: float) -> str:
    """«2 min», «1,5 h», «6,8 días» (con coma decimal, como el resto de la interfaz)."""
    if t >= 86400:
        v = round(t / 86400, 1)
        return f"{v:.1f}".removesuffix(".0") + (" day" if v == 1 else " days")
    if t >= 3600:
        return f"{t / 3600:.1f}".removesuffix(".0") + " h"
    if t >= 60:
        return f"{t / 60:.0f} min"
    return f"{t:.0f} s"


def log_error(text: str) -> str | None:
    """Mensaje de error de penhmain en su salida en pantalla (o None)."""
    low = text.lower()
    if "iretrn =" in low:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        for i in range(len(lines) - 1, -1, -1):
            if lines[i].lower().startswith("iretrn ="):
                reason = lines[i - 1] if i > 0 else ""
                return f"{reason} ({lines[i]})".strip()
    m = re.search(r"(at line \d+ of file [^\n]+)\n(fortran runtime error: [^\n]+)", text, re.I)
    if m:
        return f"{m.group(2).strip()} ({m.group(1).strip()})"
    m = re.search(r"(fortran runtime error: [^\n]+)", text, re.I)
    if m:
        return m.group(1).strip()
    if "segmentation fault" in low or "sigsegv" in low:
        return "penhmain stopped because of a memory fault (segmentation fault)"
    # penhmain no ha llegado a empezar (lo dice el cargador del sistema o la orden del guion).
    m = re.search(r"error while loading shared libraries: ([^:\s]+)", text, re.I)
    if m:
        return (f"penhmain does not start: the library {m.group(1)} is missing (on Linux or WSL, install it in the "
                "distribution: “sudo apt install libgfortran5” if it is the gfortran one)")
    if "exec format error" in low or "cannot execute binary file" in low:
        return "penhmain does not start: it is not an executable for this system (compile it on this computer)"
    if "illegal instruction" in low or "sigill" in low:
        return ("penhmain stopped: illegal instruction (compiled for another processor; compile it on this "
                "computer)")
    from ..penhan.run import ERROR_MARK

    # The mark that the run scripts write before the exit code (also the one of the scripts made before 0.18.0).
    marks = dict.fromkeys((ERROR_MARK, LEGACY_ERROR_MARK))
    m = re.search("(?:" + "|".join(re.escape(k) for k in marks) + r") (-?\d+)", text)
    if m:
        if "permission denied" in low:
            return "penhmain does not start: it has no execute permission"
        return f"penhmain ended with exit code {m.group(1)}"
    return None


class ResultsFolder:
    """Una carpeta con resultados de penhmain."""

    def __init__(self, path: str | os.PathLike, input_path: str | os.PathLike | None = None, *, runs: bool = True):
        self.path = Path(path)
        self.forced_input = Path(input_path) if input_path else None
        self.look_for_runs = runs
        self.files: list[OutputFile] = []
        self.inputs: list[Path] = []
        self.input: InputInfo | None = None
        self.runs: list[ResultsFolder] = []
        self.label = ""  # nombre de la ejecución o de la variante (del índice de ARGUS)
        self.manifest: dict | None = None
        self.not_replicas: str | None = None  # por qué sus subcarpetas no se combinan (casos distintos…)
        self.scanned_at = 0.0
        self.scan()

    # -- búsqueda ----------------------------------------------------------------
    def scan(self) -> None:
        files: list[OutputFile] = []
        inputs: list[Path] = []
        subdirs: list[Path] = []
        manifest = None
        try:
            entries = sorted(self.path.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            entries = []
        for p in entries:
            try:
                if p.is_dir():
                    subdirs.append(p)
                    continue
                if not p.is_file():
                    continue
                st = p.stat()
            except OSError:
                continue
            name = p.name.lower()
            if name.endswith(".in"):
                inputs.append(p)
                continue
            if name in MANIFEST_NAMES:
                try:
                    manifest = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    manifest = None
                if not isinstance(manifest, dict):
                    manifest = None
                continue
            key = (str(p), st.st_size, int(st.st_mtime_ns))
            if key in _ID_CACHE:
                ident = _ID_CACHE[key]
            else:
                ident = identify(p)
                if len(_ID_CACHE) > 20000:
                    _ID_CACHE.clear()
                _ID_CACHE[key] = ident
            if ident is not None:
                if len(_LAST_ID) > 20000:
                    _LAST_ID.clear()
                _LAST_ID[str(p)] = ident
            elif time.time() - st.st_mtime <= STALE_MARGIN and str(p) in _LAST_ID:
                # penhmain lo está reescribiendo (vacío o con la cabecera a medias): sigue siendo lo que era.
                ident = _LAST_ID[str(p)]
            elif st.st_size == 0 and name == "penhmain.dat":
                # El registro recién abierto: gfortran no escribe nada al disco hasta llenar su búfer (duodécima
                # revisión: mientras se inicializaba, la carpeta salía «vacía»).
                ident = Identified("log")
            if ident is not None:
                files.append(OutputFile(p, ident, st.st_size, st.st_mtime))
        _mark_copies(files)
        self.files = files
        self.inputs = inputs
        self.manifest = manifest
        self.input = self._choose_input()
        if self.look_for_runs:
            # En una campaña, cada variante puede tener a su vez ejecuciones en paralelo.
            nested = bool(self.manifest and self.manifest.get("kind") == "campana")
            runs = []
            for d, label in self._run_dirs(subdirs):
                try:
                    r = ResultsFolder(d, runs=nested)
                except OSError:
                    continue
                r.label = label
                runs.append(r)
            # Con el índice de ARGUS se ven todas, también las que aún no han empezado.
            self.runs = runs if self.manifest else [r for r in runs if r.files]
            # Sin el índice de ARGUS, solo se combinan si son ejecuciones del mismo caso con semillas distintas.
            self.not_replicas = None if self.manifest else replica_problem(self.runs)
        self.scanned_at = time.time()

    def _run_dirs(self, subdirs: list[Path]) -> list[tuple[Path, str]]:
        if self.manifest and isinstance(self.manifest.get("runs"), list):
            out = []
            for r in self.manifest["runs"]:
                folder = r.get("folder") if isinstance(r, dict) else r
                label = str(r.get("label", "")) if isinstance(r, dict) else ""
                if isinstance(folder, str) and folder and ".." not in Path(folder).parts:
                    out.append((self.path / folder, label or Path(folder).name))
            return out
        from ..penhan.run import is_stash

        out = []
        for d in subdirs:
            res = d / "penhmain-res.dat"
            if res.is_file() and "penhmain-sum" in read_head(res, 600):
                continue  # resultados ya combinados con penhmain-sum: no son otra ejecución
            if is_stash(d):
                continue  # resultados anteriores que ARGUS guardó al volver a ejecutar: no son otra ejecución
            if res.is_file() or (d / "penhmain.dat").is_file():
                out.append((d, d.name))
        return out

    def leaves(self) -> list[ResultsFolder]:
        """Las carpetas donde simula penhmain (las ejecuciones; en una campaña, las de cada variante)."""
        if not self.runs:
            return [self]
        return [leaf for r in self.runs for leaf in r.leaves()]

    @property
    def parameters(self) -> list[dict]:
        """Los parámetros de una campaña (del índice de ARGUS)."""
        if not self.is_campaign:
            return []
        ps = self.manifest.get("parameters")
        return [p for p in ps if isinstance(p, dict)] if isinstance(ps, list) else []

    def variant_values(self, i: int) -> dict:
        """Valores de los parámetros de la variante ``i`` de una campaña."""
        runs = self.manifest.get("runs") if self.manifest else None
        if not isinstance(runs, list) or not 0 <= i < len(runs) or not isinstance(runs[i], dict):
            return {}
        v = runs[i].get("values")
        return dict(v) if isinstance(v, dict) else {}

    def _choose_input(self) -> InputInfo | None:
        if self.forced_input is not None:
            return read_input_info(self.forced_input)
        res = self.find("res")
        if res is not None:
            title = _title_of_res(res.path)
            # 0.23.2: with two .in files with the same TITLE (a copy of the case with other values), the first one in
            # alphabetical order was taken: «30 primary particles of 2e9». The run launched from ARGUS says which one.
            ran = self._launched_input(res.mtime)
            for p in ([ran] if ran is not None else []) + self.inputs:
                info = read_input_info(p)
                if info is not None and info.title.strip() == title.strip() and title:
                    return info
        if len(self.inputs) == 1:
            return read_input_info(self.inputs[0])
        ran = self._launched_input(math.inf) if res is None else None  # (it has not written any results yet)
        return read_input_info(ran) if ran is not None else None

    def _launched_input(self, since: float) -> Path | None:
        """The .in of the run launched from ARGUS that wrote the results of ``since`` (``argus-run.json``)."""
        from ..penhan.execution import read_record

        rec = read_record(self.path)
        if rec is None or rec.kind != "run" or not rec.input or rec.launched > since + 2.0:
            return None
        return next((p for p in self.inputs if p.name == rec.input), None)

    def _asked_to_end(self, since: float) -> bool:
        """Was the run that wrote the results of ``since`` stopped from ARGUS in an orderly way (``penhmain.stop``)?"""
        from ..penhan.execution import read_record

        rec = read_record(self.path)
        return (rec is not None and rec.kind == "run" and rec.bundled and rec.stopped is not None
                and rec.launched <= since + 2.0)

    # -- consultas -----------------------------------------------------------------
    def find(self, key: str) -> OutputFile | None:
        """El fichero con esa clave (``kind#detector@partícula``) o, si no lo hay, el primero de ese tipo
        (``kind``) que no sea una copia."""
        for f in self.files:
            if f.key == key:
                return f
        for f in self.files:
            if f.kind == key and not f.copy:
                return f
        return None

    def visible(self) -> list[OutputFile]:
        return [f for f in self.files if not f.hidden]

    def signature(self) -> tuple:
        """Cambia si cambia algún resultado (para volver a leer)."""
        own = tuple((f.path.name, f.size, f.mtime) for f in self.files)
        return own + tuple(r.signature() for r in self.runs)

    @property
    def writing(self) -> bool:
        """penhmain está volcando sus resultados: el resumen, que es lo último que cierra, es reciente y está a
        medias (los demás ficheros también pueden estarlo)."""
        from .summary import summary_complete

        res = self.find("res")
        if res is None or time.time() - res.mtime > STALE_MARGIN:
            return False
        return not summary_complete(res.path)

    @property
    def is_sum(self) -> bool:
        """Resultados combinados con penhmain-sum."""
        res = self.find("res")
        return res is not None and "penhmain-sum" in read_head(res.path, 600)

    @property
    def is_campaign(self) -> bool:
        return bool(self.manifest and self.manifest.get("kind") == "campana")

    @property
    def combines(self) -> bool:
        """Sus resultados son los de sus ejecuciones combinadas (en paralelo, del mismo caso; sin resultados
        propios)."""
        return bool(self.runs) and not self.files and not self.is_campaign and self.not_replicas is None

    @property
    def is_group(self) -> bool:
        """Subcarpetas con resultados que no se combinan: casos distintos (o copias con las mismas semillas)."""
        return bool(self.runs) and not self.files and not self.is_campaign and self.not_replicas is not None

    @property
    def is_parallel(self) -> bool:
        return bool(self.manifest and self.manifest.get("kind") == "paralelo") or (
            len(self.runs) >= 2 and self.combines)

    # -- estado de la simulación ---------------------------------------------------------
    def _parallel_state(self, run_log: OutputFile, log_text: str, res: OutputFile | None, target: float,
                        info: InputInfo | None, now: float) -> RunState | None:
        """0.23.2: a run of PENHAN 2026.5 with several processes («-j N») that goes on. It writes its results only when
        it ends, but every minute at most it says on the screen how many showers it has. With RESUME (the results of
        before stay in the folder), ARGUS said «No changes for 2 h. Has penhmain stopped?» while it was simulating."""
        from ..penhan.execution import parse_output

        if now - run_log.mtime > STALE_MARGIN or (res is not None and res.mtime > run_log.mtime):
            return None
        out = parse_output(log_text)
        m = _PARALLEL_JOB.search(log_text)
        workers = out.workers or (int(m.group(1)) if m else 0)  # (it says how many are running a little later)
        if not workers or out.finished or out.phase not in ("waiting", "initializing", "simulating"):
            return None
        n = out.reports[-1][0] if out.reports else 0.0
        decays = info is not None and info.kparp == 0
        what = f"with {plural(workers, 'process', 'processes')}"
        text = (f"Simulating {what}: {count_text(n, decays)} of {fmt_count(target)}" if n else
                f"penhmain is initializing {what}")
        text += "; the results are written when it ends"
        text += " (the ones here are from before)." if res is not None else "."
        return RunState("simulando" if n else "empezando", text, showers=n, target=target,
                        progress=min(n / target, 1.0) if target else None, updated=run_log.mtime, decays=decays)

    def state(self, now: float | None = None) -> RunState:
        from .summary import read_summary

        now = time.time() if now is None else now
        info = self.input
        known = info is not None
        # Como penhmain: NSIMSH < 1 son 2e9 lluvias; TIME < 1, 100 s (sin TIME, 2e9 s).
        target = info.nsimsh if info and info.nsimsh is not None and info.nsimsh >= 1.0 else 2.0e9
        tlimit = 2.0e9 if not info or info.time_limit is None else max(info.time_limit, 0.0)
        if tlimit < 1.0:
            tlimit = 100.0
        time_left = None  # con RESUME: lo que le queda de TIME a esta ejecución (desde su registro)
        if info and info.resume:
            # TIME cuenta desde que empieza esta ejecución, pero el tiempo del resumen suma el de las anteriores
            # (TIMET = TSEC + TIMETA en penhmain.f): el final por tiempo solo se sabe por el «END» del registro. Lo que
            # queda sí se sabe por el registro (penhmain.dat), que penhmain escribe al empezar y no vuelve a tocar
            # hasta el final (duodécima revisión: con TIME 50, «faltan unos 4,2 días»).
            time_left = tlimit
            tlimit = float("inf")
        period = dump_period(info.dumpp if info else None)
        run_log = next((f for f in self.files if f.kind == "run-log" and f.ident.variant != "sum" and not f.copy),
                       None)
        log_text = ""
        if run_log is not None:
            try:
                log_text = run_log.path.read_text(encoding="latin-1", errors="replace")[-20000:]
            except OSError:
                log_text = ""
        err = log_error(log_text) if log_text else None
        ended = bool(log_text) and "*** end ***" in log_text.lower()
        from ..penhan.execution import STOP_MARK

        killed = bool(log_text) and STOP_MARK in log_text  # stopped from ARGUS (0.19.0)
        pen_log = self.find("log")
        if pen_log is not None and not ended:
            try:
                with open(pen_log.path, "rb") as fh:
                    fh.seek(max(pen_log.size - 4096, 0))
                    ended = b"***  END  ***" in fh.read()
            except OSError:
                pass
        res = self.find("res")
        if run_log is not None and not (killed or err):  # (penhmain.dat may be that of the run of before: ``ended``)
            st = self._parallel_state(run_log, log_text, res, target, info, now)
            if st is not None:
                return st
        if res is None:
            if killed:
                return RunState("parada", "penhmain was stopped from ARGUS before it wrote any results.",
                                target=target)
            if err:
                return RunState("error", f"penhmain has stopped: {err}", error=err)
            if pen_log is not None or run_log is not None:
                return RunState("empezando", "penhmain is initializing or has not written any results yet.",
                                target=target)
            return RunState("vacia", "There are no penhmain results in this folder.", target=target)
        try:
            s = read_summary(res.path)
        except (OSError, ValueError):
            return RunState("simulando", "The summary is being written.", target=target, updated=res.mtime)
        n = s.showers
        decays = (info is not None and info.kparp == 0) or s.kparp == 0
        # Lo que cuenta para TIME es el tiempo desde que acabó la inicialización, no el «Calculation time».
        sim_time, rate = simulation_clock(s, _previous_dump(res.path, s), tlimit)
        progress = min(max(n / target, sim_time / tlimit), 1.0) if target else None
        eta = (target - n) / rate if rate and target > n else None
        # ¿De qué ejecución es el registro (penhmain.dat)? Lleva la fecha en que empezó la suya, como el resumen; pero
        # gfortran no lo escribe al disco hasta llenar su búfer o acabar: mientras simula suele estar vacío, con la
        # fecha (de modificación) de cuando lo abrió, al empezar. Vacío y anterior al resumen: es de la ejecución que
        # escribió el resumen; vacío y posterior, o con otra fecha y posterior: de otra que empieza.
        log_date = _log_date(pen_log.path) if pen_log is not None and pen_log.size > 0 else None
        log_empty = pen_log is not None and log_date is None  # (vacío, o solo con la cabecera: sin la fecha aún)
        same_run = pen_log is not None and bool(s.date) and (
            (log_empty and pen_log.mtime < res.mtime) or (log_date is not None and log_date == s.date))
        new_run = pen_log is not None and bool(s.date) and pen_log.mtime >= res.mtime and (
            log_empty or (log_date is not None and log_date != s.date))
        if math.isfinite(tlimit) and tlimit > sim_time and (eta is None or tlimit - sim_time < eta):
            eta = tlimit - sim_time  # TIME acabará antes que NSIMSH
        elif time_left is not None and same_run:
            # TIME cuenta desde que acaba la inicialización de esta ejecución; el registro se abre al empezarla (lo
            # que queda, como mucho esto).
            left = max(time_left - (now - pen_log.mtime), 0.0)
            if eta is None or left < eta:
                eta = left
        base = dict(showers=n, target=target, progress=progress, eta=eta, speed=s.speed or None,
                    updated=res.mtime, decays=decays)
        count = count_text(n, decays) + (f" of {fmt_count(target)}" if info and info.nsimsh else "")
        # ¿Lo escribió penhmain al acabar? Los volcados parciales solo se escriben pasados DUMPP segundos desde el
        # principio (TSECAD = 0 al empezar a simular) y mientras no se ha acabado el tiempo de TIME (el de CPU de la
        # simulación nunca pasa del de reloj): sin volcados, o con un tiempo total que no llega a DUMPP o uno de CPU
        # que ya llega a TIME, el resumen es el del final.
        final = period is None or s.time_total <= period or s.time_cpu >= tlimit
        by_time = math.isfinite(tlimit) and n < target and (s.time_cpu >= tlimit or (final and s.time_total >= tlimit))
        if self.is_sum:
            # 0.23.2: a process of a parallel run that fails leaves its showers out, and only the Terminal said it.
            m = _LOST_WORKERS.search(log_text)
            lost = f" Only {m.group(1)} of its {m.group(2)} processes ended normally (see the Terminal)." if m else ""
            early = " (it was asked to end early)" if n < target and self._asked_to_end(res.mtime) else ""
            return RunState("terminada", f"Results combined with penhmain-sum: {count}{early}.{lost}",
                            **{**base, "progress": None, "eta": None, "target": None})
        if not known and not ended:
            fresh = now - res.mtime <= STALE_MARGIN or not s.complete
            text = (f"{count}; the number requested is unknown (the .in was not found)."
                    + (" It was written recently; penhmain may still be simulating." if fresh else ""))
            return RunState("simulando" if fresh else "resultados", text,
                            **{**base, "progress": None, "eta": None, "target": None})
        if n >= target or by_time or ended:
            # 0.23.2: PENHAN 2026.5 ended with penhmain.stop (the «Stop» button of ARGUS): it said «Finished» as if
            # the .in had asked for no more.
            asked = "stop file found" in log_text.lower() or self._asked_to_end(res.mtime)
            why = "" if n >= target else (" (it was asked to end early)" if asked else
                                          " (the allotted time, TIME, ran out)"
                                          if by_time or (math.isfinite(tlimit) and s.time_total >= tlimit) else "")
            return RunState("terminada", f"Finished: {count}{why}.", **{**base, "progress": 1.0, "eta": None})
        if killed:
            return RunState("parada", f"Stopped from ARGUS after {count} (the results of its last dump).",
                            **{**base, "eta": None})
        if err:
            return RunState("error", f"penhmain stopped after {count}: {err}", error=err, **base)
        if new_run and now - pen_log.mtime <= (period or PENHMAIN_DUMPP) + STALE_MARGIN:
            # El registro es de otra ejecución, posterior al resumen: penhmain ha vuelto a empezar (con RESUME siempre
            # hay resultados de antes) y aún no ha escrito el primer volcado (DUMPP segundos tras el arranque, contando
            # la inicialización). Duodécima revisión: decía «parada».
            what = ("is resuming the simulation" if info and info.resume else "has started again")
            return RunState("empezando", f"penhmain {what} and has not written new results yet; the ones here "
                            f"are from before ({count}).", **{**base, "eta": None})
        age = now - res.mtime
        if not s.complete or period is None or age <= period + STALE_MARGIN:
            text = f"Simulating: {count}"
            if eta is not None:
                text += f"; about {_fmt_duration(eta)} left"
            if period is not None:
                text += f" (results every {_fmt_period(period)})"
            return RunState("simulando", text + ".", **base)
        # Sin el registro de penhmain no se sabe si acabó por TIME (el tiempo total incluye la inicialización).
        maybe = (" or finished because the allotted time (TIME) ran out"
                 if math.isfinite(tlimit) and s.time_total >= tlimit else "")
        return RunState("parada", f"No changes for {_fmt_duration(age)}: {count}. Has penhmain "
                                  f"stopped{maybe}?", **base)


def aggregate_state(folder: ResultsFolder, now: float | None = None) -> RunState:
    """Estado de todas las ejecuciones de una carpeta en paralelo o de una campaña, juntas."""
    leaves = folder.leaves()
    if leaves == [folder]:
        return folder.state(now)
    states = [f.state(now) for f in leaves]
    counts: dict[str, int] = {}
    for st in states:
        counts[st.status] = counts.get(st.status, 0) + 1
    showers = sum(st.showers for st in states)
    target = sum(st.target or 0 for st in states)
    what = "variant" if folder.is_campaign else "case" if folder.is_group else "run"
    parts = ", ".join(f"{n} {_STATUS_WORDS.get(k, k)}" for k, n in counts.items())
    n_var = plural(len(folder.runs), what) + (f" ({plural(len(leaves), 'run')})" if folder.is_campaign and
                                              len(leaves) != len(folder.runs) else "")
    decays = bool(states) and all(st.decays for st in states if st.showers) and any(st.showers for st in states)
    text = f"{n_var}: {parts}; {count_text(showers, decays)}" + (f" of {fmt_count(target)}" if target else "")
    etas = [st.eta for st in states if st.eta]
    running = counts.get("simulando", 0) + counts.get("empezando", 0)
    if etas and running:
        text += f"; about {_fmt_duration(max(etas))} left"
    err = next((st for st in states if st.status == "error"), None)
    if err is not None:
        text += f". Error in a run: {err.error}"
    if folder.is_group:
        text += f". Not combined: {folder.not_replicas}"
    status = "simulando" if running else ("error" if err is not None else
                                          "terminada" if counts.get("terminada") == len(states) else "parada"
                                          if counts.get("parada") else "resultados")
    prog = showers / target if target else None
    return RunState(status, text, showers, target or None, prog, max(etas) if etas and running else None,
                    error=err.error if err is not None else None, decays=decays)


_STATUS_WORDS = {"vacia": "not started", "empezando": "starting", "simulando": "simulating", "terminada": "finished",
                 "parada": "stopped", "error": "with errors", "resultados": "with results"}

__all__ = ["InputInfo", "MANIFEST_NAMES", "OutputFile", "RUN_KEYWORDS", "ResultsFolder", "RunState", "aggregate_state",
           "count_text", "dump_period", "kind_of", "log_error", "read_input_info", "replica_problem",
           "simulation_clock"]
