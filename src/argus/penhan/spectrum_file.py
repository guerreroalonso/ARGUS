"""Source energy spectrum from a file: the ARGUS format, tables and penhmain outputs.

What is read becomes the SPECTR (continuous spectrum) or SLINES (discrete lines) rows of penhmain: at most 250
(MISPEC, MLINE). If there are more, neighboring bins are merged, keeping the probability of each region.

**ARGUS format** (text, written by :func:`format_spectrum`; lines starting with "#" are comments, and those of the
form "# key: value" say how to read the numbers; only the first word of the value counts)::

    # Source energy spectrum for penhmain (ARGUS)
    # unit: MeV               eV, keV, MeV or GeV
    # type: continuous        continuous (SPECTR) or lines (SLINES)
    # energy: lower end       lower end of each bin (as in SPECTR), center, or edges (three columns: Emin, Emax, value)
    # value: probability      probability of each bin, density (per unit energy) or counts
    # E (MeV)  P
    90      0.10
    95      0.25
    100     -1                in a continuous spectrum, the last row is the upper end (its value is not used)

Files written before 0.18.0, with Spanish keys and values ("# unidad:", "# tipo: continuo|líneas",
"# energía: borde|centro|bordes", "# valor: probabilidad|densidad|cuentas"), are still read.

**Also read**, without that header:

* tables of two columns (energy and value) or of three with both ends of each bin and its value ("Emin Emax P"),
  from a spreadsheet or text (tabs, ";", commas or blanks; decimal point or comma). The unit is looked for in the
  column titles ("E (keV)", "Energy [MeV]"…); if the title of the second column is per unit energy ("/keV",
  "keV^-1", "per MeV", "density"), the values are densities, at the centers of the bins;
* SPECTR or SLINES lines of another .in (in eV);
* penhmain outputs with an energy spectrum (``spc-impdet``, ``spc-angdet``, ``energy-up``/``energy-down``,
  ``psource``, ``usource``…), for the chosen particle: the spectrum that reaches a detector in one simulation can
  be the source of another.
"""

from __future__ import annotations

import codecs
import heapq
import math
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..core.numfmt import fmt_int, lower_first, plural
from .sections import MAX_SPECTRUM

UNITS = {"eV": 1.0, "keV": 1e3, "MeV": 1e6, "GeV": 1e9}
KIND_NAMES = {"continuous": "continuous (SPECTR)", "lines": "discrete lines (SLINES)"}
POSITION_NAMES = {"edge": "lower end of each bin", "center": "center of each bin",
                  "edges": "both ends (columns 1 and 2)"}
VALUE_NAMES = {"probability": "probability of each bin", "density": "density (per unit energy)",
               "counts": "counts or weights of each bin"}
PARTICLE_NAMES = {1: "electrons", 2: "photons", 3: "positrons", 4: "protons", 5: "alphas", 6: "neutrons"}
EDGE_TOL = 1e-6  # bordes que coinciden (relativo a la energía más alta)


def decode_text(raw: bytes) -> str:
    """Texto de un fichero hecho en Windows: UTF-8 (con o sin BOM), UTF-16 («Texto Unicode» de Excel) o cp1252."""
    if raw.startswith(codecs.BOM_UTF8):
        return raw[len(codecs.BOM_UTF8):].decode("utf-8", errors="replace")
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


# ---------------------------------------------------------------------------------------------------------------------
# Lo leído
# ---------------------------------------------------------------------------------------------------------------------

@dataclass
class SpectrumData:
    """Un fichero de espectro leído, antes de pasarlo a filas SPECTR o SLINES."""

    name: str
    what: str  # qué es: «Espectro de ARGUS», «Tabla de 2 columnas», «Salida de penhmain: …»
    columns: list[np.ndarray] = field(default_factory=list)  # tabla: columnas numéricas (NaN: celda vacía)
    unit: str | None = None  # lo que dice el fichero (None: no lo dice)
    kind: str | None = None
    position: str | None = None
    value: str | None = None
    edges: np.ndarray | None = None  # salida de penhmain: bordes de los intervalos (eV)
    series: list[tuple[str, int | None, np.ndarray]] = field(default_factory=list)  # (nombre, partícula, por eV)
    value_unit: str = ""  # unidad de la salida de penhmain («1/(eV·partícula)»)
    notes: list[str] = field(default_factory=list)
    # Como SPECTR: la fila de la energía más alta es la energía máxima, tenga el valor que tenga (líneas de un .in,
    # el formato de ARGUS o «# energía: borde»). En otras tablas, si tiene valor, su intervalo mide como el anterior.
    last_is_max: bool = False

    @property
    def from_penhmain(self) -> bool:
        return self.edges is not None

    @property
    def ncols(self) -> int:
        return len(self.columns)

    @property
    def nrows(self) -> int:
        return len(self.columns[0]) if self.columns else (len(self.edges) - 1 if self.edges is not None else 0)


@dataclass
class ImportOptions:
    unit: str = "MeV"
    kind: str = "continuous"
    position: str = "edge"
    value: str = "probability"
    series: int = 0
    max_rows: int = MAX_SPECTRUM


@dataclass
class Converted:
    rows: list[tuple[float, float]]  # (energía en eV, probabilidad): las líneas SPECTR o SLINES
    lines: bool
    notes: list[str] = field(default_factory=list)
    error: str | None = None
    particle: int | None = None  # la de la serie elegida de una salida de penhmain


# ---------------------------------------------------------------------------------------------------------------------
# Leer
# ---------------------------------------------------------------------------------------------------------------------

def read_spectrum_file(path: str | Path) -> SpectrumData:
    """Lee un fichero de espectro: salida de penhmain (por su contenido) o tabla de texto (``ValueError`` si no)."""
    p = Path(path)
    data = _from_penhmain(p)
    if data is not None:
        return data
    raw = p.read_bytes()
    if b"\x00" in raw[:4096] and not raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        raise ValueError(f"{p.name} is not a text file (an Excel workbook? Save it as CSV or text)")
    return parse_table_text(decode_text(raw), p.name)


def _from_penhmain(p: Path) -> SpectrumData | None:
    """La salida de penhmain (reconocida por su contenido), o None si no lo es (se lee como tabla)."""
    from ..results.catalog import KINDS, identify
    from ..results.data import Curves
    from ..results.readers import IncompleteFile, read_output

    ident = identify(p)
    if ident is None:
        return None
    try:
        c = read_output(p, ident)
    except IncompleteFile as exc:
        raise ValueError(f"penhmain is still writing {p.name}; try again when it finishes") from exc
    except (OSError, ValueError) as exc:  # FormatError es un ValueError
        raise ValueError(f"Cannot read {p.name}: {exc}") from exc
    if isinstance(c, Curves) and c.kind == "psource" and c.discrete and c.series:
        # La fuente de líneas (SLINES) que simuló penhmain: la probabilidad de cada línea.
        y = np.asarray(c.series[0].y, dtype=np.float64)
        return SpectrumData(p.name, "penhmain output: source spectrum (discrete lines)",
                            [np.asarray(c.x, dtype=np.float64), y], unit="eV", kind="lines", position="edge",
                            value="probability")
    if not isinstance(c, Curves) or c.x_unit != "eV" or c.edges is None or not c.series \
            or len(c.edges) != len(c.x) + 1:
        raise ValueError(f"{p.name} is a penhmain output, but not an energy spectrum")
    edges = np.asarray(c.edges, dtype=np.float64)
    if not np.all(np.isfinite(edges)) or edges[0] < 0 or np.any(np.diff(edges) < 0):
        raise ValueError(f"{p.name}: the energies are not in increasing order or are negative (is the file damaged?)")
    kind = KINDS.get(c.kind)
    title = kind.title if kind is not None else c.title
    series = [(s.name, s.particle, np.asarray(s.y, dtype=np.float64)) for s in c.series
              if s.unit is None or s.unit == c.y_unit]
    data = SpectrumData(p.name, f"penhmain output: {lower_first(title) if title else c.kind}", edges=np.asarray(c.edges,
                        dtype=np.float64), series=series, value_unit=c.y_unit, kind="continuous", value="density",
                        unit="eV")
    if c.kind == "fln-impdet":
        data.notes.append("This is the energy distribution of particle fluence (track length of the particles), not "
                          "the number of particles that enter; as the spectrum of a source, it is not the same.")
    elif c.kind == "spc-enddet":
        data.notes.append("This is the deposited-energy spectrum (pulse height) of the detector, not the spectrum of "
                          "the particles.")
    return data


_NUM = re.compile(r"^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?$")
_THOUSANDS_DOT = re.compile(r"^[-+]?\d{1,3}(?:\.\d{3})+$")
_THOUSANDS_COMMA = re.compile(r"^[-+]?\d{1,3}(?:,\d{3})+$")
_UNIT = re.compile(r"(?<![A-Za-z/])(gev|mev|kev|ev)(?![A-Za-z])", re.IGNORECASE)
_PER_UNIT = re.compile(r"(?:/\s*\(?|per\s+|por\s+|1/\(?)(gev|mev|kev|ev)(?![A-Za-z])|(gev|mev|kev|ev)\s*(?:\^?-1|⁻¹)",
                       re.IGNORECASE)
_UNIT_NAMES = {"ev": "eV", "kev": "keV", "mev": "MeV", "gev": "GeV"}


def _plain(text: str) -> str:
    """Sin tildes y en minúsculas (para las claves de la cabecera)."""
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if not unicodedata.combining(ch)).lower()


def _tokens(line: str, tabular: bool, csv: bool = False) -> list[str]:
    if ";" in line or "\t" in line:
        return [t.strip() for t in re.split(r"[;\t]", line)]
    if csv:  # CSV con la coma como separador (en todo el fichero: «20,1» son dos números)
        return [t.strip() for t in line.split(",")]
    if not tabular and "," in line and " " not in line.strip() and re.search(r"[.eEdD]", line):
        return [t.strip() for t in line.split(",")]  # «1e6,0.5,0.01»: la coma separa
    return [t for t in re.split(r"\s+", line.replace(", ", " ").strip()) if t]


def comma_separated(lines: list[str]) -> bool:
    """¿Un CSV con la coma como separador? Sin «;» ni tabuladores, todas las filas de números tienen comas, ningún
    blanco por dentro y el mismo número de comas (con coma decimal harían falta otros separadores)."""
    data = [ln.strip() for ln in lines if ln.strip() and re.match(r"^\s*[-+]?[\d.]", ln)]
    if not data or any(";" in ln or "\t" in ln for ln in lines):
        return False
    counts = {ln.count(",") for ln in data}
    return len(counts) == 1 and counts != {0} and not any(re.search(r"\S\s+\S", ln) for ln in data)


def _column_titles(line: str, tabular: bool, csv: bool) -> list[str]:
    """Los títulos de las columnas de una línea de cabecera («E (keV)  P», «Energy [MeV];Fluence [1/MeV]»…)."""
    t = line.strip().lstrip("#!%").strip()
    if not t:
        return []
    if tabular:
        parts = re.split(r"[;\t]", t)
    elif csv or ("," in t and not re.search(r"\d,\d", t)):
        parts = t.split(",")
    else:
        parts = re.split(r"\s{2,}", t)
        if len(parts) < 2:
            parts = t.split()
    return [x.strip() for x in parts if x.strip()]


def _energy_unit(title: str) -> str | None:
    """La unidad de energía en el título de la columna de la energía: «E (keV)», «E/MeV», «E_kin/MeV»,
    «Energie/keV» (lo que va tras «/» en este título es su unidad, no una densidad)."""
    t = re.sub(r"(?i)/\s*\(?\s*(gev|mev|kev|ev)\b", r" [\1]", title)
    u = _UNIT.search(t)
    return _UNIT_NAMES[u.group(1).lower()] if u else None


def _directive(line: str, info: dict) -> bool:
    """Una línea «# clave: valor» de la cabecera de ARGUS (o de otro programa): la anota en ``info``."""
    m = re.match(r"^\s*[#!%]+\s*([^:=]{1,40}?)\s*[:=]\s*(.+?)\s*$", line)
    if not m:
        return False
    key, val = _plain(m.group(1)).strip(), _plain(m.group(2))
    # Cuenta la primera palabra del valor: detrás puede venir una explicación («continuo  (o líneas)»).
    first = (re.findall(r"[a-z0-9/]+", val) or [""])[0]
    if key in ("unidad", "unidades", "unit", "units", "unidad de energia", "energy unit"):
        u = _UNIT.search(val)
        if u:
            info["unit"] = _UNIT_NAMES[u.group(1).lower()]
            return True
    if key in ("tipo", "type", "kind", "espectro", "spectrum"):
        if re.match(r"line|linea|slines|discret", first):
            info["kind"] = "lines"
            return True
        if re.match(r"contin|spectr|histog|interval", first):
            info["kind"] = "continuous"
            return True
    if key in ("energia", "energy", "posicion", "position", "columna 1", "column 1", "e"):
        if re.match(r"bordes|edges|emin", first):
            info["position"] = "edges"
        elif re.match(r"centr|center|centre|medio|mid", first):
            info["position"] = "center"
        elif re.match(r"borde|inferior|lower|edge|low", first):
            info["position"] = "edge"
        return "position" in info
    if key in ("valor", "valores", "value", "values", "columna 2", "column 2", "p", "y"):
        if re.match(r"densi|/", first) or val.startswith(("por unidad", "per unit")):
            info["value"] = "density"
        elif re.match(r"cuenta|count|peso|weight", first):
            info["value"] = "counts"
        elif re.match(r"prob", first):
            info["value"] = "probability"
        return "value" in info
    return False


def parse_table_text(text: str, name: str = "") -> SpectrumData:
    """Una tabla de texto: el formato de ARGUS, dos o tres columnas, o líneas SPECTR/SLINES de un .in."""
    raws = text.lstrip("\ufeff").replace("\r", "\n").split("\n")
    tabular = any(";" in r or "\t" in r for r in raws)
    csv = comma_separated([r for r in raws if not r.lstrip().startswith(("#", "!", "%"))])
    info: dict = {}
    header: list[str] = []
    rows: list[list[str]] = []
    keyword_rows = False
    for raw in raws:
        line = raw.strip(" \n\ufeff")
        if not line.strip():
            continue
        if line.lstrip().startswith(("#", "!", "%")):
            if not _directive(line, info) and not rows:
                header.append(line)
            continue
        # Como penhmain: la palabra clave en las columnas 1 a 6 y los datos desde la 8 (A6,1X,A120). Con blancos
        # delante es un comentario.
        head = raw.lstrip("\ufeff")[:6]
        if head in ("SPECTR", "SLINES"):
            kind = "lines" if head == "SLINES" else "continuous"
            if not keyword_rows:
                rows = []  # en un .in solo cuentan sus líneas de espectro
                keyword_rows = True
                info["kind"] = kind
            elif kind != info["kind"]:  # penhmain no admite las dos
                info["mixed"] = True
                continue
            body = raw.lstrip("\ufeff")[7:127].split("[", 1)[0]
            rows.append([t for t in re.split(r"[\s,]+", body.strip()) if t][:2])
            continue
        if keyword_rows:
            continue  # el resto del .in
        toks = _tokens(line.split("#", 1)[0], tabular, csv)
        if toks and _looks_numeric(toks[0]):
            rows.append(toks)
        elif not rows:
            header.append(line)
    if keyword_rows:
        info.update(unit="eV", position="edge", value="probability")
    # ¿Coma o punto decimal?
    dec_comma = dec_point = 0
    for toks in rows:
        for t in toks[:3]:
            if re.fullmatch(r"[-+]?\d*,\d+(?:[eEdD][-+]?\d+)?", t) and not _THOUSANDS_COMMA.match(t):
                dec_comma += 1
            elif re.fullmatch(r"[-+]?\d*\.\d+(?:[eEdD][-+]?\d+)?", t) and not _THOUSANDS_DOT.match(t):
                dec_point += 1
    spanish = dec_comma > 0 and dec_point == 0
    english = dec_point > 0 and dec_comma == 0

    def number(tok: str) -> float:
        t = tok.strip().strip('"').strip("'").replace("D", "E").replace("d", "e")
        if not t:
            return math.nan
        if "," in t and "." in t:
            t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
        elif "," in t:
            t = t.replace(",", "") if english and _THOUSANDS_COMMA.match(t) else t.replace(",", ".")
        elif spanish and _THOUSANDS_DOT.match(t):
            t = t.replace(".", "")
        if not _NUM.match(t):
            return math.nan
        v = float(t)
        return v if math.isfinite(v) else math.nan

    values = [[number(t) for t in toks] for toks in rows]
    unread = sum(1 for v in values if not v or not math.isfinite(v[0]))
    values = [v for v in values if v and math.isfinite(v[0])]
    if not values:
        raise ValueError(f"{name or 'The text'} has no rows that start with a number (energy and value)")
    notes = [f"{plural(unread, 'row')} whose energy cannot be read: not used."] \
        if unread else []
    if info.get("mixed"):
        first = "SLINES" if info["kind"] == "lines" else "SPECTR"
        other = "SPECTR" if first == "SLINES" else "SLINES"
        notes.append(f"The file has both {first} and {other} lines: penhmain does not accept both (it would not read "
                     f"the {other} lines that come later and would stop with an error). The {first} lines, which come "
                     "first, are used.")
    ncols = max(len(v) for v in values)
    # Columnas que de verdad tienen números (una tercera columna de comentarios no cuenta).
    cols = [np.array([v[i] if i < len(v) else math.nan for v in values], dtype=np.float64) for i in range(ncols)]
    while len(cols) > 1 and not np.isfinite(cols[-1]).any():
        cols.pop()
    # Lo que dicen los títulos: primero la última línea de la cabecera (los títulos de las columnas); la unidad, del
    # título de la columna de la energía; densidad, solo si lo dice el título de la columna del valor.
    titles = _column_titles(header[-1], tabular, csv) if header else []
    if titles and "unit" not in info:
        u = _energy_unit(titles[0])
        if u:
            info["unit"] = u
    value_titles = titles[1:]
    if len(value_titles) >= 2 and _energy_unit(value_titles[0]) and not _PER_UNIT.search(value_titles[0]):
        value_titles = value_titles[1:]  # «Emin Emax valor»: la segunda columna es otra energía
    vtitle = value_titles[0] if value_titles else ""
    if "value" not in info and vtitle and (_PER_UNIT.search(vtitle) or re.search(r"densi|dn/de|d\s*n\s*/\s*d\s*e",
                                                                                  _plain(vtitle))):
        info["value"] = "density"
        if "unit" not in info:
            m = _PER_UNIT.search(vtitle)
            if m:
                info["unit"] = _UNIT_NAMES[(m.group(1) or m.group(2)).lower()]
    free = " ".join(header)
    if "unit" not in info:  # en las demás líneas de la cabecera, de la más cercana a los números hacia arriba
        for h in reversed(header):
            u = _energy_unit(h)
            if u:
                info["unit"] = u
                break
    if "value" not in info and not titles and (_PER_UNIT.search(free) or
                                               re.search(r"densi|dn/de|d\s*n\s*/\s*d\s*e", _plain(free))):
        info["value"] = "density"
    if "kind" not in info and re.search(r"slines|lineas|discret", _plain(free)):
        info["kind"] = "lines"
    if "position" not in info and len(cols) >= 3 and re.search(
            r"e_?min\b.*e_?max\b|\bmin\b.*\bmax\b|\blow(er)?\b.*\b(high|upper)\b|inferior.*superior|desde.*hasta",
            _plain(free)):
        info["position"] = "edges"
    if "position" not in info and re.search(r"centr|center|centre|midpoint", _plain(free)):
        info["position"] = "center"
    argus = any("argus" in h.lower() for h in header)
    if argus:
        what = "ARGUS spectrum"
    elif keyword_rows:
        what = "SPECTR/SLINES lines of a .in"
    else:
        what = f"Table with {plural(len(cols), 'column')}"
    data = SpectrumData(name, what, cols, info.get("unit"), info.get("kind"), info.get("position"),
                        info.get("value"), notes=notes)
    data.last_is_max = keyword_rows or argus or info.get("position") == "edge"
    return data


def _looks_numeric(tok: str) -> bool:
    t = tok.strip().replace(",", ".").replace("D", "E").replace("d", "e")
    return bool(re.match(r"^[-+]?(?:\d|\.\d)", t))


# ---------------------------------------------------------------------------------------------------------------------
# Opciones por defecto
# ---------------------------------------------------------------------------------------------------------------------

def default_options(data: SpectrumData, particle: int | None = None) -> ImportOptions:
    """Lo que dice el fichero y, si no lo dice, lo más probable (se puede cambiar en la vista previa)."""
    opt = ImportOptions()
    if data.from_penhmain:
        opt.unit, opt.kind, opt.position, opt.value = "eV", "continuous", "edges", "density"
        opt.series = default_series(data, particle)
        return opt
    e = data.columns[0]
    emax = float(np.nanmax(np.abs(e))) if np.isfinite(e).any() else 1.0
    if data.unit:
        opt.unit = data.unit
    elif emax >= 1e4:
        opt.unit = "eV"
    elif particle in (1, 2, 3):
        opt.unit = "MeV" if emax <= 20.0 else "keV"
    else:
        opt.unit = "MeV" if emax <= 1000.0 else "keV"
    opt.kind = data.kind or "continuous"
    opt.value = data.value or "probability"
    if data.position:
        opt.position = data.position
    elif data.ncols >= 3 and _looks_like_edges(data.columns[0], data.columns[1]):
        opt.position = "edges"
    else:
        last = data.columns[1][-1] if data.ncols >= 2 else math.nan
        signature = not math.isfinite(last) or last < 0  # la última fila de SPECTR
        opt.position = "edge" if signature or opt.value != "density" else "center"
    if opt.position == "edges" and data.ncols < 3:
        opt.position = "edge"
    return opt


def default_series(data: SpectrumData, particle: int | None) -> int:
    """La serie de la partícula de la fuente si tiene algo; si no, la total o la que más tiene."""
    if not data.series:
        return 0
    w = np.diff(data.edges)
    tot = [float(np.nansum(np.clip(y, 0, None) * w)) for _n, _p, y in data.series]
    for i, (_n, p, _y) in enumerate(data.series):
        if particle is not None and p == particle and tot[i] > 0:
            return i
    # In psource.dat, the defined spectrum (the sampled one is noisy); series names of the readers, Spanish or English.
    for want in (("total",), ("definido", "defined"), ("muestreado", "sampled")):
        for i, (n, p, _y) in enumerate(data.series):
            if p is None and tot[i] > 0 and n in want:
                return i
    return int(np.argmax(tot))


def _looks_like_edges(a: np.ndarray, b: np.ndarray) -> bool:
    """¿Columnas «Emin Emax»? La segunda es siempre mayor que la primera y los intervalos no se solapan (uno
    empieza donde acaba el anterior, o más arriba)."""
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 1 or not np.all(b[ok] > a[ok]):
        return False
    if ok.sum() == 1:
        return True
    aa, bb = a[ok], b[ok]
    order = np.argsort(aa, kind="stable")
    aa, bb = aa[order], bb[order]
    scale = max(float(np.max(np.abs(bb))), 1e-30)
    return bool(np.all(aa[1:] >= bb[:-1] - EDGE_TOL * scale))


# ---------------------------------------------------------------------------------------------------------------------
# Convertir en filas SPECTR o SLINES
# ---------------------------------------------------------------------------------------------------------------------

def convert(data: SpectrumData, opt: ImportOptions) -> Converted:
    """Las filas SPECTR (continuo) o SLINES (líneas) del espectro, con lo que se ha hecho para llegar a ellas."""
    notes = list(data.notes)
    try:
        if data.from_penhmain:
            if not data.series:
                raise ValueError("The output has no series")
            i = min(max(int(opt.series), 0), len(data.series) - 1)
            name, particle, y = data.series[i]
            # penhmain divide entre la anchura de cada intervalo, o entre 1e-15 si es menor (la energía exacta de un
            # SPECTR con dos energías iguales, en psource.dat: FACT = 1e15).
            w = np.diff(data.edges)
            p = np.where(np.isfinite(y), y, 0.0) * np.where(w > 1e-15, w, 1e-15)
            rows = _continuous_rows(data.edges[:-1].copy(), data.edges[1:].copy(), p, opt.max_rows, notes)
            return Converted(rows, False, notes, particle=particle)
        f = UNITS[opt.unit]
        cols = data.columns
        if opt.kind == "lines":
            if data.ncols < 2:
                raise ValueError("Two columns are needed: the energy of each line and its probability")
            if opt.value == "density":
                notes.append("In a spectrum of discrete lines, the second column is the probability of each line (not "
                             "a density).")
            return Converted(_line_rows(cols[0] * f, cols[1], opt.max_rows, notes), True, notes)
        if opt.position == "edges":
            if data.ncols < 3:
                raise ValueError("With both ends of each bin, three columns are needed: Emin, Emax and value")
            lo, hi, v = cols[0] * f, cols[1] * f, cols[2]
            lo, hi, v = _with_gaps(lo, hi, v, notes)
            p = _bin_values(v, hi - lo, opt.value, notes)
        elif opt.position == "center":
            if data.ncols < 2:
                raise ValueError("Two columns are needed: energy and value")
            e, v = _sorted_pairs(cols[0] * f, cols[1], notes)
            if len(e) < 2:
                raise ValueError("With the centers of the bins, at least two rows are needed")
            if e[0] < 0:  # (con todos los centros >= 0, solo el primer borde puede salir negativo)
                raise ValueError(f"There are negative energies (the first one is {_fmt_e(float(e[0]))})")
            edges = edges_from_centers(e)
            lo, hi = edges[:-1], edges[1:]
            if lo[0] < 0:
                lo[0] = 0.0
                notes.append("The first bin would start at a negative energy; it starts at 0.")
            p = _bin_values(v, hi - lo, opt.value, notes)
        else:  # borde inferior, como SPECTR
            if data.ncols < 2:
                raise ValueError("Two columns are needed: energy and value (the value of the last row may be missing)")
            lo, hi, v = _lower_edges(cols[0] * f, cols[1], notes, data.last_is_max)
            p = _bin_values(v, hi - lo, opt.value, notes)
        rows = _continuous_rows(lo, hi, p, opt.max_rows, notes)
        return Converted(rows, False, notes)
    except ValueError as exc:
        return Converted([], opt.kind == "lines" and not data.from_penhmain, notes, error=str(exc))


def edges_from_centers(c: np.ndarray) -> np.ndarray:
    """Bordes de unos intervalos a partir de sus centros: uniformes, logarítmicos (como penhmain) o, si no son
    ninguna de las dos cosas, a mitad de camino entre centros."""
    from ..results.formats import centers_to_edges

    c = np.asarray(c, dtype=np.float64)
    if len(c) < 3:
        return centers_to_edges(c)[0]
    d = np.diff(c)
    uniform = float(np.max(np.abs(d - d.mean())) / (abs(d.mean()) or 1.0)) < 1e-3
    log = False
    if np.all(c > 0):
        r = c[1:] / c[:-1]
        log = float(np.max(np.abs(r - r.mean())) / r.mean()) < 1e-3 and r.mean() > 1.0 + 1e-9
    if uniform or log:
        return centers_to_edges(c, log=log and not uniform)[0]
    mid = 0.5 * (c[1:] + c[:-1])
    return np.concatenate([[c[0] - (mid[0] - c[0])], mid, [c[-1] + (c[-1] - mid[-1])]])


def _sorted_pairs(e: np.ndarray, v: np.ndarray, notes: list[str]) -> tuple[np.ndarray, np.ndarray]:
    ok = np.isfinite(e)
    e, v = e[ok], v[ok]
    if np.any(np.diff(e) < 0):
        notes.append("The energies were not in increasing order; they have been sorted.")
    order = np.argsort(e, kind="stable")
    e, v = e[order], v[order]
    if np.any(np.diff(e) == 0):
        raise ValueError("There are repeated energies; with the centers of the bins, each energy must appear only once")
    return e, v


def _lower_edges(e: np.ndarray, v: np.ndarray, notes: list[str], last_is_max: bool = False
                 ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Bordes inferiores (como SPECTR): la fila de la energía más alta (la última de las iguales, como ordena
    penhmain) es el final del espectro si su valor falta o es negativo, o siempre con ``last_is_max`` (lo que hace
    penhmain); si no, su intervalo mide lo mismo que el anterior."""
    ok = np.isfinite(e)
    e, v = e[ok], v[ok]
    if len(e) == 0:
        raise ValueError("There are no energies")
    if np.any(np.diff(e) < 0):
        notes.append("The energies were not in increasing order; they have been sorted (penhmain also sorts them).")
    order = np.argsort(e, kind="stable")
    e, v = e[order], v[order]
    if last_is_max or not math.isfinite(v[-1]) or v[-1] < 0:
        hi_end = e[-1]
        if math.isfinite(v[-1]) and v[-1] >= 0 and len(e) > 1:
            notes.append(f"The last row ({_fmt_e(hi_end)}) is the upper end of the spectrum, as in SPECTR: its value "
                         f"({v[-1]:g}) does not count (penhmain does not use it either).")
        e, v = e[:-1], v[:-1]
        if len(e) == 0:
            raise ValueError("There is only the upper end of the spectrum; at least one bin is needed")
    else:
        if len(e) < 2:
            raise ValueError("A single energy with its value gives no bin; use a monoenergetic source (SENERG) or a "
                             "discrete line")
        width = e[-1] - e[-2]
        if width <= 0:
            raise ValueError("The two highest energies are equal; the upper end of the spectrum is missing")
        hi_end = e[-1] + width
        notes.append("The last row had a value: its bin is assumed to be as wide as the previous one (the spectrum "
                     f"ends at {_fmt_e(hi_end)}). In SPECTR, the last row is the upper end of the spectrum.")
    hi = np.append(e[1:], hi_end)
    return e, hi, v


def _with_gaps(lo: np.ndarray, hi: np.ndarray, v: np.ndarray, notes: list[str]
               ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Intervalos «Emin Emax valor» en orden y sin huecos (un hueco es un intervalo de probabilidad 0)."""
    ok = np.isfinite(lo) & np.isfinite(hi)
    lo, hi, v = lo[ok], hi[ok], v[ok]
    if len(lo) == 0:
        raise ValueError("There are no bins")
    bad = np.nonzero(hi <= lo)[0]
    if len(bad):
        raise ValueError(f"Row {int(bad[0]) + 1}: the upper end is not greater than the lower end")
    order = np.argsort(lo, kind="stable")
    lo, hi, v = lo[order], hi[order], v[order]
    scale = max(float(np.max(np.abs(hi))), 1e-30)
    tol = EDGE_TOL * scale  # la misma tolerancia con que se reconocen las columnas «Emin Emax»
    out_lo, out_hi, out_v = [lo[0]], [hi[0]], [v[0]]
    gaps = 0
    for a, b, x in zip(lo[1:], hi[1:], v[1:]):
        if a < out_hi[-1] - tol:
            raise ValueError(f"The bins overlap (one starts at {_fmt_e(a)}, before the previous one ends at "
                             f"{_fmt_e(out_hi[-1])})")
        if a > out_hi[-1] + tol:
            out_lo.append(out_hi[-1])
            out_hi.append(a)
            out_v.append(0.0)
            gaps += 1
        out_lo.append(out_hi[-1] if abs(a - out_hi[-1]) <= tol else a)
        out_hi.append(b)
        out_v.append(x)
    if gaps:
        notes.append(f"{plural(gaps, 'gap')} between bins (given probability 0).")
    return np.array(out_lo), np.array(out_hi), np.array(out_v, dtype=np.float64)


def _bin_values(v: np.ndarray, width: np.ndarray, what: str, notes: list[str]) -> np.ndarray:
    v = np.asarray(v, dtype=np.float64).copy()
    missing = ~np.isfinite(v)
    if missing.any():
        notes.append(f"{plural(int(missing.sum()), 'bin')} without a value (given probability 0).")
        v[missing] = 0.0
    if np.any(v < 0):
        notes.append(f"{plural(int(np.sum(v < 0)), 'negative value')}: penhmain takes negative values as 0.")
        v = np.clip(v, 0.0, None)
    if what != "density":
        return v
    top = float(v.max()) if len(v) else 0.0
    if top > 0.0:
        v = v / top  # (solo importan las proporciones: así v·ΔE no se desborda; décima revisión)
    return v * width


def _continuous_rows(lo: np.ndarray, hi: np.ndarray, p: np.ndarray, max_rows: int,
                     notes: list[str]) -> list[tuple[float, float]]:
    p = np.clip(np.where(np.isfinite(p), p, 0.0), 0.0, None)
    if not np.any(p > 0):
        raise ValueError("All the probabilities are zero")
    nz = np.nonzero(p > 0)[0]
    first, last = int(nz[0]), int(nz[-1])
    if first > 0 or last < len(p) - 1:
        parts = []
        if first:
            parts.append(f"{first} at the start")
        if last < len(p) - 1:
            parts.append(f"{len(p) - 1 - last} at the end")
        notes.append("Empty bins at the ends have been removed (" + " and ".join(parts) + ").")
    lo, hi, p = lo[first:last + 1], hi[first:last + 1], p[first:last + 1]
    p = p / float(p.max())  # (solo importan las proporciones: así la suma no se desborda)
    n0 = len(p)
    lo, hi, p = regroup_bins(lo, hi, p, max(max_rows - 1, 1))
    if len(p) < n0:
        notes.append(f"There were {fmt_int(n0)} bins and penhmain accepts at most {max_rows} rows; neighboring "
                     f"low-probability bins have been merged until {len(p)} remain, keeping the probability of each "
                     "region.")
    total = float(p.sum())
    rows = [(float(a), float(x / total)) for a, x in zip(lo, p)]
    rows.append((float(hi[-1]), -1.0))
    return rows


def _line_rows(e: np.ndarray, v: np.ndarray, max_rows: int, notes: list[str]) -> list[tuple[float, float]]:
    ok = np.isfinite(e)
    e, v = e[ok], np.asarray(v, dtype=np.float64)[ok]
    missing = ~np.isfinite(v)
    if missing.any():
        notes.append(f"{plural(int(missing.sum()), 'line')} without a probability: not used.")
        e, v = e[~missing], v[~missing]
    if np.any(v < 0):
        notes.append(f"{plural(int(np.sum(v < 0)), 'negative probability')}: penhmain takes negative "
                     "probabilities as 0.")
        v = np.clip(v, 0.0, None)
    if len(e) == 0 or not np.any(v > 0):
        raise ValueError("No line has a probability greater than 0")
    keep = v > 0
    if not keep.all():
        notes.append(f"{plural(int((~keep).sum()), 'line')} with probability 0: removed.")
        e, v = e[keep], v[keep]
    v = v / float(v.max())  # (solo importan las proporciones: así las sumas no se desbordan)
    order = np.argsort(e, kind="stable")
    e, v = e[order], v[order]
    # Energías repetidas: una sola línea con la suma.
    ue, inv = np.unique(e, return_inverse=True)
    if len(ue) < len(e):
        notes.append("Repeated energies have been merged into one line with the sum of their probabilities.")
        e, v = ue, np.bincount(inv, weights=v)
    n0 = len(e)
    e, v = merge_lines(e, v, max_rows)
    if len(e) < n0:
        notes.append(f"There were {fmt_int(n0)} lines and penhmain accepts at most {max_rows}; the closest ones have "
                     "been merged (at the mean energy of the two, with the sum of their probabilities).")
    total = float(v.sum())
    return [(float(a), float(x / total)) for a, x in zip(e, v)]


# ---------------------------------------------------------------------------------------------------------------------
# Agrupar
# ---------------------------------------------------------------------------------------------------------------------

def regroup_bins(lo: np.ndarray, hi: np.ndarray, p: np.ndarray, max_bins: int
                 ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Junta intervalos vecinos, primero los de menos probabilidad, hasta que quedan ``max_bins``.

    La probabilidad de cada zona se conserva; los picos conservan su detalle y
    se ensanchan los intervalos donde casi no hay nada.
    """
    lo, hi, p = (np.asarray(a, dtype=np.float64).copy() for a in (lo, hi, p))
    n = len(p)
    if n <= max_bins:
        return lo, hi, p
    left = list(range(-1, n - 1))
    right = list(range(1, n + 1))
    right[-1] = -1
    alive = [True] * n
    ver = [0] * n
    gl, gh, gp = lo.tolist(), hi.tolist(), p.tolist()
    heap = [(gp[i] + gp[i + 1], i, i + 1, 0, 0) for i in range(n - 1)]
    heapq.heapify(heap)
    count = n
    while count > max_bins and heap:
        _s, i, j, vi, vj = heapq.heappop(heap)
        if not (alive[i] and alive[j] and ver[i] == vi and ver[j] == vj and right[i] == j):
            continue
        gh[i] = gh[j]
        gp[i] += gp[j]
        alive[j] = False
        ver[i] += 1
        r = right[j]
        right[i] = r
        if r != -1:
            left[r] = i
        count -= 1
        li = left[i]
        if li != -1:
            heapq.heappush(heap, (gp[li] + gp[i], li, i, ver[li], ver[i]))
        if r != -1:
            heapq.heappush(heap, (gp[i] + gp[r], i, r, ver[i], ver[r]))
    idx = [k for k in range(n) if alive[k]]
    return np.array([gl[k] for k in idx]), np.array([gh[k] for k in idx]), np.array([gp[k] for k in idx])


def merge_lines(e: np.ndarray, v: np.ndarray, max_rows: int) -> tuple[np.ndarray, np.ndarray]:
    """Junta las líneas más próximas (en energía relativa) hasta que quedan ``max_rows``: la nueva línea está en la
    energía media de las dos (pesada con su probabilidad) y tiene la suma de las probabilidades."""
    e, v = np.asarray(e, dtype=np.float64).copy(), np.asarray(v, dtype=np.float64).copy()
    n = len(e)
    if n <= max_rows:
        return e, v
    ge, gv = e.tolist(), v.tolist()
    left = list(range(-1, n - 1))
    right = list(range(1, n + 1))
    right[-1] = -1
    alive = [True] * n
    ver = [0] * n

    def gap(i: int, j: int) -> float:
        return (ge[j] - ge[i]) / max(abs(ge[j]), 1e-30)

    heap = [(gap(i, i + 1), i, i + 1, 0, 0) for i in range(n - 1)]
    heapq.heapify(heap)
    count = n
    while count > max_rows and heap:
        _g, i, j, vi, vj = heapq.heappop(heap)
        if not (alive[i] and alive[j] and ver[i] == vi and ver[j] == vj and right[i] == j):
            continue
        w = gv[i] + gv[j]
        ge[i] = ge[i] + (ge[j] - ge[i]) * (gv[j] / w if w > 0 else 0.5)  # (sin desbordarse)
        gv[i] = w
        alive[j] = False
        ver[i] += 1
        r = right[j]
        right[i] = r
        if r != -1:
            left[r] = i
        count -= 1
        li = left[i]
        if li != -1:
            heapq.heappush(heap, (gap(li, i), li, i, ver[li], ver[i]))
        if r != -1:
            heapq.heappush(heap, (gap(i, r), i, r, ver[i], ver[r]))
    idx = [k for k in range(n) if alive[k]]
    return np.array([ge[k] for k in idx]), np.array([gv[k] for k in idx])


# ---------------------------------------------------------------------------------------------------------------------
# Escribir
# ---------------------------------------------------------------------------------------------------------------------

def format_spectrum(rows: list[tuple[float, float]], lines: bool, unit: str = "MeV", title: str = "") -> str:
    """El espectro (filas SPECTR o SLINES, energías en eV) en el formato de ARGUS, con la energía en ``unit``."""
    f = UNITS[unit]
    if not lines and rows:
        # Como penhmain: en orden de energía (las iguales, en su orden) y la última, la energía máxima (P = -1).
        rows = sorted(rows, key=lambda r: r[0])
        rows = rows[:-1] + [(rows[-1][0], -1.0)]
    out = ["# Source energy spectrum for penhmain (ARGUS)"]
    if title.strip():
        out.append(f"# {' '.join(title.split())}")
    out += [f"# unit: {unit}",
            f"# type: {'lines' if lines else 'continuous'}",
            "# energy: " + ("the energy of each line" if lines else
                            "lower end of each bin (the last row is the upper end of the spectrum)"),
            "# value: probability",
            f"# E ({unit})\tP"]
    for e, p in rows:
        out.append(f"{_num(e / f)}\t{_num(p)}")
    return "\n".join(out) + "\n"


def _num(v: float) -> str:
    return f"{v:.12g}"


def _fmt_e(e: float) -> str:
    from ..core.numfmt import fmt_energy

    return fmt_energy(e)


__all__ = ["Converted", "ImportOptions", "KIND_NAMES", "POSITION_NAMES", "SpectrumData", "UNITS", "VALUE_NAMES",
           "comma_separated", "convert", "decode_text", "default_options", "default_series", "edges_from_centers",
           "format_spectrum", "merge_lines", "parse_table_text", "read_spectrum_file", "regroup_bins"]
