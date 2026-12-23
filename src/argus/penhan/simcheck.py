"""Comprobaciones de penhmain sobre las secciones de simulación del .in.

Reproduce, con los mismos códigos IRETRN, lo que hace la subrutina PMRDR de
penhmain.f 2025 con los materiales, las listas de cuerpos, los campos, la
reducción de varianza, las distribuciones de partículas emergentes, los
detectores, la rejilla de dosis, el proceso externo y el trabajo; y avisa de
lo que penhmain acepta pero cambia sin decir nada (valores que recorta,
líneas que no usa, ficheros que crea vacíos...).

La fuente y los ficheros de material se comprueban en ``validate``; el
espectro, con ``sections.analyze_spectrum``.
"""

from __future__ import annotations

from pathlib import Path

from ..core.diagnostics import DiagnosticList
from ..core.numfmt import fmt_count, fmt_energy, fmt_num, plural
from . import sections as sc
from .dumpfile import read_dump, source_differences
from .inputfile import InDocument, resolve_body_ref
from .listdirected import ListReadError, read_list, read_pairs

LAYOUT_TITLE = "Title of the job, up to 65 characters."
NBEM, NBTHM, NBPHM = 1000, 900, 180
ICOL_OK = {1: (3, 4, 5), 2: (2, 3, 4), 3: (3, 4, 5, 6), 4: (2, 3, 5), 5: (2, 3, 5)}
ICOL_CODE = {1: 3060, 2: 3061, 3: 3062, 4: 3063, 5: 3063}
ICOL_NAMES = {
    1: {3: "hard inelastic collision", 4: "bremsstrahlung emission", 5: "inner-shell impact ionization"},
    2: {2: "Compton scattering", 3: "photoelectric absorption", 4: "electron-positron pair production"},
    3: {3: "hard inelastic collision", 4: "bremsstrahlung emission", 5: "inner-shell impact ionization",
        6: "annihilation"},
    4: {2: "hard elastic collision", 3: "hard inelastic collision", 5: "inner-shell impact ionization"},
    5: {2: "hard elastic collision", 3: "hard inelastic collision", 5: "inner-shell impact ionization"},
}
PARTICLE = {1: "electrons", 2: "photons", 3: "positrons", 4: "protons", 5: "alphas", 6: "neutrons"}


def _count(n: float) -> str:
    return fmt_count(n)


def _fe(v: float) -> str:
    return fmt_energy(v)


# ---------------------------------------------------------------------------
# Energía máxima de las partículas (EPMAX, EHMAX de PMRDR)
# ---------------------------------------------------------------------------

def _source_e0(src) -> float | None:
    """Energía de las partículas primarias (E0 de PMRDR): la mayor del espectro o SENERG (None: nucleido o PSF)."""
    if src.psf or src.radioactive:
        return None
    if src.spectrum:
        return max(e for e, _ in src.spectrum)
    if src.lines:
        return max(e for e, _ in src.lines)
    return src.energy


def max_particle_energy(doc: InDocument, folder: str | Path | None = None) -> float | None:
    """MAX(EPMAX, EHMAX) de PMRDR: el límite de las ventanas de energía de los detectores con EU < 50 eV.

    Espacio de fases: la línea EPMAX (1 GeV si falta o si alguno de sus valores no pasa de 1 eV). Nucleido: lo
    que calculan PENNUC0 y SOURCE0 con el .nuc de la carpeta (None si no se puede leer). Positrones:
    1,21·(E0 + 512 keV), por los fotones de aniquilación. Si no, la energía de la fuente.
    """
    src = doc.model.source
    if src.psf:
        ln = doc.first("EPMAX ")
        ep, eh = (float(ln.values[0]), float(ln.values[1])) if ln is not None and len(ln.values) >= 2 \
            else (1.0e9, 1.0e9)
        if not (ep > 1.0 and eh > 1.0):
            ep = eh = 1.0e9
        return max(ep, eh)
    if src.radioactive:
        if not src.nuclide or folder is None:
            return None
        return nuclide_max_energy(Path(folder) / src.nuclide)
    e0 = _source_e0(src)
    if src.kparp > 3:
        return e0  # EHMAX = E0 y EPMAX = EHMAX
    if src.kparp == 3:
        return max(1.21 * (e0 + 5.12e5), 0.0)  # EHMAX = 0
    return max(e0, 0.0)


# Límites de PENNUC_mod (NDM, NBM, NLM, NTM): con más, PENNUC0 falla (IRETRN 3120).
RAND_M1, RAND_M2 = 2147483563, 2147483399  # módulos de las dos sucesiones de RAND (rita.f)
PMAP_NDIM = 500  # puntos de la tabla de sección eficaz de EPROF (PMAP0)
MAXMAT = 10  # materiales de penhmain
_NUC_LIMITS = (3, 200, 100, 100)


def nuclide_max_energy(path: str | Path) -> float | None:
    """MAX(EPMAX, EHMAX) de una fuente radiactiva, como PENNUC0 y SOURCE0 con el fichero .nuc (None si no se lee
    o si PENNUC0 no lo aceptaría)."""
    return read_nuclide(path)[0]


def read_nuclide(path: str | Path) -> tuple[float | None, str | None]:
    """(MAX(EPMAX, EHMAX), por qué PENNUC0 no lo aceptaría) de una fuente radiactiva con el fichero .nuc
    (:func:`nuclide_energies`)."""
    epmax, ehmax, why = nuclide_energies(path)
    if why or epmax is None or ehmax is None:
        return None, why
    return max(epmax, ehmax), None


def nuclide_energies(path: str | Path) -> tuple[float | None, float | None, str | None]:
    """(EPMAX, EHMAX, por qué PENNUC0 no lo aceptaría) de una fuente radiactiva con el fichero .nuc, como quedan
    tras SOURCE0 (por 1,01). EHMAX es la energía de las alfas más energéticas: con más de 100 keV, penhmain inicializa
    los datos de hadrones (PHINIT) y lee los ficheros ENDF de los .mat.

    PENNUC0 empieza con 250 keV (rayos X y electrones Auger) y toma la energía de las ramas β- (EPMAX) y α
    (EHMAX), 1,21·(E + 512 keV) en las β+ y la de las transiciones de los niveles (un nivel sin transiciones
    cuenta con su energía); SOURCE0 multiplica las dos por 1,01. Registros como los lee READSKP: código de 3
    letras, un blanco y los datos en formato libre («;» vale como «,»; se saltan los «COM»); energías en keV.
    Con más hijas, ramas, niveles o transiciones de las que admite PENNUC_mod (NDM, NBM, NLM, NTM), PENNUC0
    falla (IRETRN 3120).
    """
    try:
        text = Path(path).read_bytes().decode("latin-1")
    except OSError as exc:
        return None, None, f"cannot be read ({exc.strerror or exc})"
    records = iter(text.split("\n"))

    def record(kinds: list[str]) -> tuple[str, list]:
        for raw in records:
            raw = raw.rstrip("\r")
            code = raw[:3].ljust(3)
            if code == "COM":
                continue
            vals, _ = read_list(raw[4:104].replace(";", ","), kinds, ["" if k == "str" else 0 for k in kinds])
            return code, vals
        raise ListReadError("the file ends too early")

    ndm, nbm, nlm, ntm = _NUC_LIMITS
    try:
        record(["str"])  # nucleido
        record(["int", "int"])  # A, Z
        ndaugh = record(["int"])[1][0]
        if ndaugh > ndm:
            return None, None, f"has {ndaugh} daughters and PENNUC allows at most {ndm} (NDM)"
        epmax, ehmax = 2.5e5, 0.0
        for _ in range(ndaugh):
            record(["str"])  # hija
            _, _, nlevel, nbranch = record(["real", "real", "int", "int"])[1]
            if nbranch > nbm:
                return None, None, f"has a daughter with {nbranch} branches and PENNUC allows at most {nbm} (NBM)"
            if nlevel > nlm:
                return None, None, f"has a daughter with {nlevel} levels and PENNUC allows at most {nlm} (NLM)"
            record(["real", "real"])  # Q
            for _ in range(nbranch):
                code, vals = record(["real", "real", "int", "real", "real", "int"])
                e = vals[3] * 1.0e3
                if code == "ALP":
                    ehmax = max(ehmax, e)
                elif code == "BEM":
                    epmax = max(epmax, e)
                elif code == "BEP":
                    epmax = max(epmax, 1.21 * (e + 5.12e5))
            for _ in range(nlevel):
                elevel, _, ntrans = record(["real", "real", "int", "real", "real"])[1][:3]
                if ntrans > ntm:
                    return None, None, f"has a level with {ntrans} transitions and PENNUC allows at most {ntm} (NTM)"
                if ntrans < 1:
                    epmax = max(epmax, elevel * 1.0e3)
                for _ in range(ntrans):
                    epmax = max(epmax, record(["real", "real", "real", "real", "int"])[1][2] * 1.0e3)
    except (ListReadError, ValueError, TypeError) as exc:
        return None, None, f"cannot be understood ({exc})"
    return 1.01 * epmax, 1.01 * ehmax, None


# ---------------------------------------------------------------------------
# Referencias a cuerpos con 0 o con una etiqueta en blanco
# ---------------------------------------------------------------------------

def is_blank_ref(label: str | None, kb: int | None) -> bool:
    """¿La referencia es el número 0 o una etiqueta en blanco? (PMRDR busca entonces un cuerpo sin etiqueta.)"""
    return not label.strip() if label is not None else not kb


def _unlabelled_kind(geo, kb: int) -> str:
    origin = geo.body(kb).origin
    if origin == "enclosure":
        return "the enclosure that PENGEOM adds"
    if origin == "clone":
        return "a copy of a clone"
    return "an unlabelled body"


def blank_ref_note(geo, head: str, kb: int) -> tuple[bool, str]:
    """(¿aviso?, mensaje) para una referencia con 0 o con una etiqueta en blanco que PMRDR aplica al cuerpo ``kb``.

    Es un aviso si hay varios cuerpos sin etiqueta: penhmain toma el último y es fácil que no sea el que se quería.
    """
    n = sum(1 for i in range(1, geo.nbodys + 1) if not geo.balias(i).strip())
    kind = _unlabelled_kind(geo, kb)
    if n <= 1:
        return False, f"{head}: penhmain applies it to body {kb} ({kind}), the only one without a label."
    return True, (f"{head}: with 0 or a blank label penhmain looks for an unlabelled body and takes the last one, body "
                  f"{kb} ({kind}); there are {n} unlabelled bodies (copies of clones, the enclosure, bodies of an "
                  "INCLUDE without “*”), so it may not be the intended one: write the body number.")


def blank_ref_why(label: str | None, kb: int | None, *, blank_search: bool = True) -> str | None:
    """Por qué una referencia con 0 o con una etiqueta en blanco no nombra ningún cuerpo (None si no es de esas)."""
    if not is_blank_ref(label, kb):
        return None
    if not blank_search:
        return ("with 0 or a blank label, impact detectors do not look for a body (not even an unlabelled one): write "
                "the body number")
    return "with 0 or a blank label penhmain looks for an unlabelled body and the geometry has none"


class _Ctx:
    def __init__(self, doc: InDocument, geo, folder: Path | None, d: DiagnosticList, cttrack_fixed: bool = False,
                 penhan: bool = False, penhan_version: str = ""):
        from .bundle import ct_fixed

        self.doc = doc
        self.penhan = penhan  # 0.23.2: PENHAN of ARGUS will run the case, not the original penhmain
        # 0.23.3 (ADR-039): PENHAN from 2026.6 on (CTTRACK, times of flight and what leaves a CT: corrected).
        self.corrected = penhan and ct_fixed(penhan_version)
        # El usuario ha corregido CTTRACK en su penhmain (ADR-011). 0.23.2: that option says nothing of PENHAN of ARGUS,
        # which had it as penhmain 2025 (up to 2026.5, «DEE=MIN(SSOFT*DSEF,EORIG)»); 0.23.3: its version says it.
        self.cttrack_fixed = self.corrected if penhan else cttrack_fixed
        self.geo = geo if geo is not None and getattr(geo, "ok", False) else None
        self.folder = folder
        self.d = d
        src = doc.model.source
        # Con ficheros de espacio de fases PMRDR no usa SKPAR: KPARP se queda en 1.
        self.kparp = 1 if src.psf else src.kparp
        self.emax = _source_e0(src)  # energía de las partículas primarias (None: radiactiva o espacio de fases)
        self.epmax = max_particle_energy(doc, folder)  # MAX(EPMAX, EHMAX) de PMRDR (None: no se sabe)

    def loc(self, line) -> dict:
        return {"file": self.doc.path, "line": self.doc.row(line)}

    def err(self, msg, line, code=None, reason=None):
        self.d.error(msg, code=code, fortran_reason=reason, **self.loc(line))

    def warn(self, msg, line, code=None):
        self.d.warning(msg, code=code, **self.loc(line))

    def info(self, msg, line):
        self.d.info(msg, **self.loc(line))

    # -- cuerpos ---------------------------------------------------------------------
    def resolve(self, head: str, label: str | None, kb: int | None, line, *, blank_search: bool = True) -> int:
        """Cuerpo al que PMRDR aplica la referencia (0 si ninguno; negativo: un material).

        Con 0 o una etiqueta en blanco, dice a qué cuerpo sin etiqueta la aplica penhmain (``head``: «DSMAX 0»...).
        ``blank_search=False`` en IDBODY, que no busca cuerpos sin etiqueta.
        """
        found = resolve_body_ref(self.geo, label, kb, blank_search=blank_search)
        if found > 0 and blank_search and is_blank_ref(label, kb):
            warn, msg = blank_ref_note(self.geo, head, found)
            (self.warn if warn else self.info)(msg, line)
        return found

    def material(self, kb: int) -> int:
        return self.geo.body(kb).material if 1 <= kb <= self.geo.nbodys else 0

    def name(self, label: str | None, kb: int | None, found: int = 0) -> str:
        """La referencia como está en el .in; con 0 o una etiqueta en blanco, también el cuerpo que es (``found``)."""
        text = (f"'{label.strip()}'" if label.strip() else f"'{label}'") if label is not None else str(kb)
        return text + (f" (→ body {found})" if found > 0 and is_blank_ref(label, kb) else "")


def check_sections(doc: InDocument, geo=None, folder: str | Path | None = None,
                   d: DiagnosticList | None = None, cttrack_fixed: bool = False,
                   penhan: bool = False, penhan_version: str = "") -> DiagnosticList:
    """Comprobaciones de PMRDR posteriores a la fuente (materiales, cuerpos, detectores, dosis, trabajo).

    ``cttrack_fixed``: el penhmain del usuario tiene corregido CTTRACK (no se avisa de la densidad de los .mat
    del TAC). ``penhan`` (0.23.2): PENHAN of ARGUS will run the case; ``penhan_version`` (0.23.3): which one («2026.6»).
    """
    d = d if d is not None else DiagnosticList()
    if not doc.model.ok:
        return d
    c = _Ctx(doc, geo, Path(folder) if folder is not None else None, d, cttrack_fixed, penhan, penhan_version)
    _title(c)
    _materials(c)
    fields = _local_lists(c)
    _ct(c, fields)
    forced = _variance_reduction(c, fields)
    _emerging(c)
    _impact(c)
    _angular(c)
    _energy(c, forced)
    grid_ok = _grid(c)
    _external(c, grid_ok)
    _job(c)
    _psf_input(c)
    return d


# ---------------------------------------------------------------------------

def _title(c: _Ctx) -> None:
    ln = c.doc.first("TITLE ")
    if ln is not None and ln.raw is not None:
        full = ln.raw.rstrip("\r\n")[7:].rstrip()
        if len(full) > 65:
            c.info(f"The title has {len(full)} characters and penhmain uses only the first 65 (the part that is "
                   "compared with the title of a dump file when resuming).", ln)


def _materials(c: _Ctx) -> None:
    from .materials import _material_groups, heavy_psf

    doc = c.doc
    groups = _material_groups(doc)
    hadrons = c.kparp == 0 or c.kparp > 3 or (c.penhan and bool(doc.model.source.psf) and heavy_psf(doc))
    absorbed = []
    all_eabs: list[float] = []  # 0.22.4: EABS(1:3,M) de todos los materiales, para el intervalo de PEINIT
    all_eabsh: list[float] = []  # 0.22.4: y EABSH(1:3,M), para el de PHINIT
    for n, group in enumerate(groups, start=1):
        par = sc.material_params(doc, n)
        lines = {doc.lines[i].kw.strip(): doc.lines[i] for i in group[1:]}
        a = par["MSIMPA"] if par["MSIMPA"] is not None else list(sc.default("MSIMPA"))
        la = lines.get("MSIMPA", doc.lines[group[0]])
        eabs = [max(float(v), 50.0) for v in a[:3]]
        all_eabs += eabs
        if par["MSIMPA"] is not None:
            low = [i for i in range(3) if float(a[i]) < 50.0]
            if low:
                c.warn(f"Material {n}: absorption energies below 50 eV "
                       f"({', '.join(('e−', 'γ', 'e+')[i] for i in low)}): penhmain uses 50 eV.", la)
            for i, key in ((3, "C1"), (4, "C2")):
                if not 0.0 <= float(a[i]) <= 0.2:
                    c.warn(f"Material {n}: {key} = {fmt_num(float(a[i]), 6)} is outside [0, 0.2]: penhmain uses "
                           f"{fmt_num(min(max(float(a[i]), 0.0), 0.2), 6)}.", la)
            if float(a[5]) < 0:
                c.warn(f"Material {n}: negative WCC: penhmain uses 0.", la)
            if 0.0 <= float(a[6]) < 10.0:
                c.warn(f"Material {n}: WCR = {fmt_num(float(a[6]), 6)} eV: penhmain uses 10 eV.", la)
        elif not lines.get("MSIMPA"):
            c.info(f"Material {n}: without an MSIMPA line, penhmain uses absorption energies of 50 eV and C1 = C2 = "
                   "0.05 (a very slow simulation with fast particles).", doc.lines[group[0]])
        if 1 <= c.kparp <= 3 and c.emax is not None and eabs[c.kparp - 1] >= c.emax:
            absorbed.append((n, eabs[c.kparp - 1], la))
        if hadrons:
            h = par["MSIMPH"] if par["MSIMPH"] is not None else list(sc.default("MSIMPH"))
            lh = lines.get("MSIMPH", la)
            eabsh = [max(float(v), 1.0e5) for v in h[:3]]
            all_eabsh += eabsh
            if par["MSIMPH"] is not None:
                low = [i for i in range(3) if float(h[i]) < 1.0e5]
                if low:
                    names = ", ".join(("protons", "alphas", "neutrons")[i] for i in low)
                    c.warn(f"Material {n}: absorption energies of {names} below 100 keV: penhmain uses 100 keV.", lh)
                for i, key in ((3, "C1H"), (4, "C2H")):
                    if not 0.0 <= float(h[i]) <= 0.2:
                        c.warn(f"Material {n}: {key} = {fmt_num(float(h[i]), 6)} is outside [0, 0.2]: penhmain uses "
                               f"{fmt_num(min(max(float(h[i]), 0.0), 0.2), 6)}.", lh)
                if float(h[5]) < 0:
                    c.warn(f"Material {n}: negative WCCH: penhmain uses 0.", lh)
            if c.kparp in (4, 5) and c.emax is not None and eabsh[c.kparp - 4] >= c.emax:
                absorbed.append((n, eabsh[c.kparp - 4], lh))
            nn = par["MSIMPN"] if par["MSIMPN"] is not None else list(sc.default("MSIMPN"))
            if float(nn[1]) == 0.0:
                c.err(f"Material {n}: FORCEN = 0 (penhmain divides by it).", lines.get("MSIMPN", la))
    if _energy_interval(c, all_eabs, all_eabsh):
        return  # penhmain no llega a simular: sobra decir que las primarias se absorben
    if absorbed:
        used = set(c.geo.materials()) if c.geo is not None and hasattr(c.geo, "materials") else None
        who = PARTICLE.get(c.kparp, "")
        for n, e, ln in absorbed:
            if used is not None and n not in used:
                continue
            c.warn(f"Material {n}: the absorption energy of {who} ({_fe(e)}) is not lower than the source energy "
                   f"({_fe(c.emax)}): primary particles are absorbed as soon as they enter it.", ln)


# 0.22.4: PEINIT (penelope.f) tabula desde EMIN, la menor EABS de todos los materiales declarados (las que no
# quedan por debajo de EMAX bajan a 0,9999·EMAX; nunca menos de 50 eV), hasta EMAX, la energía con la que penhmain
# lo llama; con EMAX < EMIN + 10 eV para con «The energy interval is too narrow.» (IRETRN 1004). Pasa con una
# fuente de pocos keV y las EABS habituales (1e5/1e4/1e5): EMIN = 0,9999·EMAX. Con protones y alfas, HEGRID
# (penhan.f) hace lo mismo con EABSH (nunca menos de 100 keV) y para si EMIN > EMAX − 1 eV (IRETRN 40005): una
# fuente de exactamente 100 keV, que la comprobación de 3043 deja pasar. ARGUS no lo decía (en 0.22.3 solo avisaba
# de que las primarias se absorben); la prueba con el penhmain real (SENERG 1000 eV con MSIMPA 1e5 1e4 1e5) para
# con IRETRN 1004 antes de simular nada.
def _peinit_emax(c: _Ctx) -> float | None:
    """EMAX con el que penhmain llama a PEINIT (EPMAX de PMRDR; None si no se sabe)."""
    src = c.doc.model.source
    if src.psf:
        ln = c.doc.first("EPMAX ")
        ep, eh = (float(ln.values[0]), float(ln.values[1])) if ln is not None and len(ln.values) >= 2 \
            else (1.0e9, 1.0e9)
        return ep if ep > 1.0 and eh > 1.0 else 1.0e9
    if src.radioactive:
        return c.epmax  # MAX(EPMAX, EHMAX) tras SOURCE0
    if c.emax is None:
        return None
    if c.kparp == 3:
        return 1.21 * (c.emax + 5.12e5)
    return c.emax


def _energy_interval(c: _Ctx, eabs: list[float], eabsh: list[float]) -> bool:
    """IRETRN 1004 / 40005: el intervalo de energías de las tablas queda vacío. True si lo dice."""
    src = c.doc.model.source
    line = (c.doc.first("SENERG") or c.doc.first("SPECTR") or c.doc.first("SLINES") or c.doc.first("EPMAX ")
            or c.doc.first("MSIMPA") or c.doc.first("MFNAME"))
    if line is None:
        return False
    emax = _peinit_emax(c)
    if emax is not None and emax > 0 and eabs:
        emin = max(min(e if e < emax else 0.9999 * emax for e in eabs), 50.0)
        if emax < emin + 10.0:
            what = "EPMAX of the phase-space files" if src.psf else "source energy"
            c.err(f"The {what} ({_fe(emax)}) is not at least 10 eV above the lowest absorption energy of the "
                  f"materials ({_fe(emin)}; PENELOPE lowers to 0.9999 times that energy those that are not below "
                  "it): PENELOPE (PEINIT) has no interval of energies to build its tables and penhmain stops before "
                  "simulating. Lower the absorption energies (MSIMPA) of at least one material well below that "
                  "energy (penhmain accepts down to 50 eV).", line, 1004, "The energy interval is too narrow.")
            return True
    if c.kparp in (4, 5) and c.emax is not None and c.emax >= 1.0e5 and eabsh:
        ehmax = c.emax
        eminh = min(max(0.9999 * ehmax, 1.0e5) if e > ehmax else e for e in eabsh)
        if eminh > ehmax - 1.0:
            c.err(f"The energy of the {PARTICLE.get(c.kparp, '')} ({_fe(ehmax)}) is not more than 1 eV above the "
                  f"lowest absorption energy of protons, alphas and neutrons ({_fe(eminh)}; it is never less than "
                  "100 keV): PENHAN (PHINIT) has no interval of energies to build its tables and penhmain stops "
                  "before simulating. Give the source a somewhat higher energy (for example 101 keV).", line, 40005,
                  "The energy interval is too narrow.")
            return True
    return False


def _local_lists(c: _Ctx) -> dict[int, list]:
    """DSMAX, EABSB, EABSBH y campos. Devuelve {cuerpo: [líneas de campo]}."""
    doc = c.doc
    fields: dict[int, list] = {}
    if c.geo is None:
        return fields
    codes = {"DSMAX": 3055, "EABSB": 3056, "EABSBH": 3057}
    for key, code in codes.items():
        for e in sc.body_list(doc, key):
            kb = c.resolve(f"{key} {c.name(e.label, e.kb)}", e.label, e.kb, e.line)
            what = c.name(e.label, e.kb, kb)
            if kb < 1 or kb > c.geo.nbodys:
                why = blank_ref_why(e.label, e.kb) or "the body does not exist in the geometry"
                c.err(f"{key} {what}: {why}.", e.line, code, "Incorrect body number.")
                continue
            mat = c.material(kb)
            if key == "DSMAX" and mat >= 9999:
                c.info(f"DSMAX {what}: it is the CT box and penhmain does not apply it (only to bodies with material 1 "
                       "to 9998): inside the CT the step length is not limited.", e.line)
            elif mat == 0:
                c.info(f"{key} {what}: the body is void and penhmain ignores the line.", e.line)
            elif key == "DSMAX" and float(e.values[0]) < 1.0e-7:
                c.info(f"DSMAX {what}: a value below 1e-7 cm means “no limit” (penhmain sets 1e20).",
                       e.line)
            elif key == "EABSB":
                base = sc.material_params(doc, mat)["MSIMPA"] or list(sc.default("MSIMPA"))
                low = [i for i in range(3) if float(e.values[i]) < max(float(base[i]), 50.0)]
                if len(low) == 3:
                    c.info(f"EABSB {what}: no energy exceeds that of material {mat}; penhmain uses the larger of the "
                           "two, so the line changes nothing.", e.line)
            elif key == "EABSBH":
                base = sc.material_params(doc, mat)["MSIMPH"] or list(sc.default("MSIMPH"))
                low = [i for i in range(3) if float(e.values[i]) < max(float(base[i]), 1.0e5)]
                if len(low) == 3:
                    c.info(f"EABSBH {what}: no energy exceeds that of material {mat}; the line changes nothing.",
                           e.line)
    for key in ("EFIELD", "BFIELD"):
        for e in sc.body_list(doc, key):
            kb = c.resolve(f"{key} {c.name(e.label, e.kb)}", e.label, e.kb, e.line)
            what = c.name(e.label, e.kb, kb)
            if kb < 1:
                why = blank_ref_why(e.label, e.kb) or "there is no body with that label"
                c.err(f"{key} {what}: {why} (penhmain does not check it and would write the field outside its arrays).",
                      e.line)
                continue
            if kb > c.geo.nbodys:
                c.warn(f"{key} {what}: the body does not exist; penhmain ignores the field.", e.line)
                continue
            fields.setdefault(kb, []).append(e.line)
            if c.material(kb) == 0:
                c.err(f"{key} {what}: field in a void body. penhmain does not transport particles in a field "
                      "through a void body: fill it with a very low-density material.", e.line, 3058,
                      "EM field in empty volume.")
            elif not any(float(v) for v in e.values):
                c.info(f"{key} {what}: all the components are zero.", e.line)
            elif key == "EFIELD":
                _field_energy(c, e, what, c.material(kb))
    return fields


# 0.22.4: una partícula cargada en un campo eléctrico más fuerte que lo que pierde por unidad de recorrido gana energía.
# penhmain construye las tablas de PENELOPE solo hasta la energía más alta de la fuente (PEINIT: EU = 1.00001·EPMAX) y
# no deja margen por el campo: la partícula que pasa de ahí para la simulación con «START. E out of range» (IRETRN
# 1201) o hace que penhmain se caiga (SIGSEGV). Con penhmain real, en el aire del caso de electrones de 10 MeV: con
# 1e3 V/cm, bien; con 1e4 y 1e5 V/cm, IRETRN 1201; con 1e6, SIGSEGV. En agua, 1e5 V/cm, bien.
FIELD_LOSS = 1.0e6  # V/cm por g/cm³: ~ la menor pérdida (restringida) de electrones y positrones, 1 MeV cm²/g
FIELD_UNKNOWN = 1.0e3  # V/cm: sin la densidad del material, se avisa desde aquí (lo que pierde un electrón en aire)


def _material_density(c: _Ctx, mat: int) -> float | None:
    from .materials import read_mat_header

    mats = c.doc.model.materials
    if c.folder is None or not 1 <= mat <= len(mats) or not mats[mat - 1].fname.strip():
        return None
    h = read_mat_header(c.folder / mats[mat - 1].fname.strip())
    return h.density if h is not None and h.density else None


def _field_energy(c: _Ctx, e, what: str, mat: int) -> None:
    """EFIELD: si las partículas cargadas pueden ganar energía en el campo y pasar del límite de las tablas."""
    try:
        comps = [float(v) for v in e.values[:3]]
    except (TypeError, ValueError):
        return
    field = sum(v * v for v in comps) ** 0.5
    if field <= 0 or mat < 1 or mat >= 9999:  # (la caja del TAC: muchas densidades)
        return
    rho = _material_density(c, mat)
    if rho is not None:
        loss = FIELD_LOSS * rho
        if field < loss:
            return
        why = (f"it is stronger than the smallest energy loss of electrons and positrons in material {mat} "
               f"({fmt_num(rho, 3)} g/cm³: about {fmt_count(float(f'{loss:.2g}'))} eV/cm)")
    elif field >= FIELD_UNKNOWN:
        why = "in a body of low density (a gas: in air, from about 1e3 V/cm) it is stronger than their energy loss"
    else:
        return
    top = c.epmax
    src = c.doc.model.source
    strength = fmt_count(float(f"{field:.3g}"))
    head = (f"EFIELD {what}: in a field of {strength} V/cm charged particles can gain energy ({why}). penhmain "
            "builds the tables of PENELOPE only up to the highest energy of the "
            + ("phase-space files, EPMAX" if src.psf else "source") + (f" ({_fe(top)})" if top else "")
            + ", and a particle that goes above it stops the simulation with “START. E out of range” (IRETRN 1201) "
            "or makes penhmain crash")
    if src.psf:
        tip = "raise EPMAX (“Input phase-space files”) to the highest energy the particles can reach."
    else:
        tip = ("to leave room, give the source energy as a spectrum (SPECTR) whose last energy is the highest one "
               "the particles can reach, with probability 0 in the bins above the real energies.")
    c.warn(f"{head}: {tip}", e.line, 1201)


def _ct(c: _Ctx, fields: dict[int, list]) -> None:
    """Lo que penhmain no admite con una caja CT (vóxeles) en la geometría."""
    geo = c.geo
    if geo is None or getattr(geo, "ct", None) is None or geo.ct_body is None:
        return
    kb = geo.ct_body
    ct = geo.ct
    if ct.has_void and kb in fields:
        c.err("There is an electromagnetic field in the CT box and the CT has void voxels (material 0): penhmain would "
              "stop when a particle enters one of them. Assign a material (air) to those voxels.",
              fields[kb][0], 3145, "CTTRACK: Unexpected void voxel with EM fields.")
    for i, det in enumerate(sc.impact_detectors(c.doc), start=1):
        for b in det.bodies:
            if resolve_body_ref(geo, b.label, b.kb, blank_search=False) == kb:
                c.info(f"Impact detector {i} with the CT box: it counts the particles that enter the box; inside the "
                       "CT penhmain does not calculate the fluence (IDCUT = 2).", b.line)
                break
        else:
            if det.bodies and not c.corrected:  # 0.23.3 (ADR-039), measured with penhmain 2025
                c.warn(f"Impact detector {i}: {OLD_PENHMAIN} do not count in it the particles that leave the CT box: "
                       "those that go out to vacuum are lost, even with this body farther on, and those that go from "
                       "the CT to a body in contact with it are not counted. PENHAN 2026.6 or later does.", det.line)
    psf = c.doc.first("IPSFN ")
    if psf is not None:
        c.info("With a CT, the particles of the phase-space file must start outside the CT box (otherwise penhmain "
               "stops with IRETRN 3118).", psf)
    eprof = c.doc.first("EPROF ")
    if eprof is not None:
        c.info("EPROF: penhmain does not map the external process inside the CT box (only outside it).", eprof)
    ct_line = c.doc.first("GEOMFN")
    if ct_line is not None:  # todas las fuentes acaban en partículas cargadas dentro del CT
        c.info("Inside the CT, the absorption energy is the lowest of all materials (MSIMPA/MSIMPH are not applied; it "
               "can be raised with EABSB/EABSBH for the CT box).", ct_line)
        if not c.cttrack_fixed:
            ok, text = cttrack_text(geo, c.penhan)
            (c.info if ok else c.warn)(text, ct_line)


# 0.23.3 (ADR-039): the programs with the faults that PENHAN 2026.6 corrected (CTTRACK, times of flight, what leaves
# a CT).
OLD_PENHMAIN = "penhmain (2025) and PENHAN before 2026.6"


def cttrack_text(geo, penhan: bool = False) -> tuple[bool, str]:
    """(¿está partido por densidad todo lo que hace falta?, texto) del problema de CTTRACK para el CT de la
    geometría. Con False, el texto es un aviso. ``penhan`` (0.23.2): it will be run with PENHAN of ARGUS (0.23.3: with
    one before 2026.6; the newer ones do not have the problem)."""
    head = (f"Inside the CT, {OLD_PENHMAIN} subtract the continuous energy loss of charged particles computed with "
            "the density in the .mat file of each material, not with the density of each voxel (CTTRACK; ARGUS "
            "ADR-010, ADR-011 and ADR-039).")
    fix = " To remove the problem, run it with PENHAN 2026.6 or later (the one that comes with ARGUS since 0.23.3)" + (
        "." if penhan else
        ", or fix your penhmain and check Options → “My penhmain has CTTRACK fixed (DEE = EORIG − E)”.")
    ok, text = cttrack_state_text(geo)
    return ok, head + text + fix


def cttrack_state_text(geo) -> tuple[bool, str]:
    """(¿está partido todo lo que hace falta?, frase con un espacio delante): cómo están los tejidos del CT de la
    geometría respecto a CTTRACK, según la ficha del TAC (lo usan los mensajes y materiales.txt)."""
    from ..ct.importer import read_sidecar, sidecar_subdivision, split_state, split_summary

    path = getattr(geo, "ct_path", None)
    card = read_sidecar(path) if path is not None else None
    sub = sidecar_subdivision(card)
    st = split_state(sub)
    if st.analysed:
        return st.ok, split_summary(sub)
    if card is None:
        why = ("This CT has no ARGUS CT info file (.ct.json), so it is not known whether its materials are split by "
               "density")
    elif st.error:
        why = f"The tissues of this CT are not split by density (it could not be done: {st.error})"
    elif st.mode == "none":
        why = "The tissues of this CT are not split by density (it was imported with “Do not split”)"
    elif st.mode == "penhmain_corregido":
        why = "The tissues of this CT are not split by density (it was imported with “My penhmain has CTTRACK fixed”)"
    else:
        why = "The tissues of this CT are not split by density (it was imported with an earlier version of ARGUS)"
    return False, (f" {why}. Where the density of a tissue varies widely, proton ranges can be off by several "
                   "millimeters (in a thorax, more than 1 cm after much lung). Import the CT again: ARGUS splits each "
                   "tissue by density when it imports a CT.")


def _variance_reduction(c: _Ctx, fields: dict[int, list]) -> bool:
    """IFORCE, IBRSPL, IXRSPL. Devuelve si hay forzado o splitting (incompatible con ENDETC)."""
    doc = c.doc
    geo = c.geo
    forced_bodies: dict[int, set[int]] = {}  # cuerpo -> partículas forzadas
    sure_bodies: dict[int, set[int]] = {}  # las que se fuerzan con un FORCER positivo (con uno negativo, penhmain
    # calcula el factor con la física y puede quedar en 1: sin forzado)
    active = False
    nmatg = geo.nmat if geo is not None else 0
    for e in sc.body_list(doc, "IFORCE"):
        vals = list(e.values) + [1, 3, 1.0, 0.5, 1.5][len(e.values):]
        kp, icol, forcer = int(vals[0]), int(vals[1]), float(vals[2])
        what = c.name(e.label, e.kb)
        if not 1 <= kp <= 5:
            c.err(f"IFORCE {what}: particle KP = {kp}; only interactions of particles 1 to 5 can be forced (not those "
                  "of neutrons).", e.line, 3059, "Incorrect value of KPAR.")
            continue
        if icol not in ICOL_OK[kp]:
            names = ", ".join(f"{k} ({v})" for k, v in ICOL_NAMES[kp].items())
            c.err(f"IFORCE {what}: ICOL = {icol} cannot be forced for {PARTICLE[kp]}; valid values: {names}.",
                  e.line, ICOL_CODE[kp], "Incorrect value of ICOL.")
            if kp in (2, 4, 5):
                continue  # penhmain se detiene aquí; con KP = 1 o 3 sigue leyendo la línea (no hay RETURN)
        if geo is None:
            continue
        kb = c.resolve(f"IFORCE {what}", e.label, e.kb, e.line)
        if kb == 0 or kb > geo.nbodys or kb < -nmatg:
            why = blank_ref_why(e.label, e.kb) or "there is no such body" + (f" or material {-kb}" if kb < 0 else "")
            c.err(f"IFORCE {what}: {why}.", e.line, 3064, "Incorrect body number.")
            continue
        what = c.name(e.label, e.kb, kb)
        if 0 < forcer <= 1.01:
            c.warn(f"IFORCE {what}: FORCER = {fmt_num(forcer, 6)} has no effect (it must be greater than 1).", e.line)
            continue
        if forcer <= 0 and forcer >= -1e-6:
            c.warn(f"IFORCE {what}: FORCER = {fmt_num(forcer, 6)} has no effect.", e.line)
            continue
        ct_kb = getattr(geo, "ct_body", None)
        if kb > 0 and kb == ct_kb and forcer < -1e-6:
            c.err(f"IFORCE {what}: with a negative FORCER penhmain calculates the forcing factor from the material of "
                  "the body, and the CT box has none (its MATERIAL is the marker 9999): the result would make no "
                  "sense. Give a positive FORCER.", e.line)
            continue
        if kb > 0 and forcer < -1e-6 and c.material(kb) == 0:
            # PMRDR solo recalcula un FORCER negativo si el material es > 0: queda negativo y no fuerza nada.
            c.warn(f"IFORCE {what}: with a negative FORCER penhmain calculates the forcing factor from the material of "
                   "the body, and the body is void: penhmain does not calculate it and interaction forcing is not "
                   "activated (the line has no effect).", e.line)
            continue
        # FORCER > 1,01, o negativo (penhmain lo calcula con la física: casi siempre queda > 1).
        bodies = [kb] if kb > 0 else [b.index for b in geo.bodies if b.material == -kb]
        if kb < 0 and not bodies and getattr(geo, "ct", None) is not None and -kb in geo.ct.materials():
            c.warn(f"IFORCE {what}: material {-kb} is only in CT voxels and forcing by material is not applied inside "
                   "the CT: the line has no effect (use the label of the CT box).", e.line)
            continue
        for ib in bodies:
            forced_bodies.setdefault(ib, set()).add(kp)
            if forcer > 0:
                sure_bodies.setdefault(ib, set()).add(kp)
            active = True
            if ib in fields:
                c.err(f"IFORCE {what}: body {ib} has an electromagnetic field; interaction forcing is incompatible "
                      "with fields.", e.line, 3065 if kb > 0 else 3066,
                      "Variance-red. is incompatible with an EM field.")
                break
    for e in sc.body_list(doc, "IBRSPL"):
        if geo is None:
            break
        kb = c.resolve(f"IBRSPL {c.name(e.label, e.kb)}", e.label, e.kb, e.line)
        what = c.name(e.label, e.kb, kb)
        ibr = int(e.values[0]) if e.values else 1
        if kb == 0 or kb > geo.nbodys or kb < -nmatg:
            why = blank_ref_why(e.label, e.kb) or "there is no such body or material"
            c.err(f"IBRSPL {what}: {why}.", e.line, 3067, "Incorrect body number.")
            continue
        if kb > 0:
            if not forced_bodies.get(kb, set()) & {1, 3, 4, 5}:
                c.err(f"IBRSPL {what}: in penhmain, bremsstrahlung splitting only acts where there is interaction "
                      "forcing of charged particles (IFORCE with KP = 1, 3, 4 or 5) in that body.", e.line,
                      3068, "Interaction forcing inactive in this body.")
            elif not sure_bodies.get(kb, set()) & {1, 3, 4, 5}:
                c.warn(f"IBRSPL {what}: the interaction forcing of that body has a negative FORCER and penhmain "
                       "calculates the factor from the physics: if it comes out as 1, there is no forcing and penhmain "
                       "would stop with error 3068 (splitting needs forcing). With a positive FORCER this is known in "
                       "advance.", e.line)
            elif ibr < 1:
                c.err(f"IBRSPL {what}: the splitting factor must be at least 1.", e.line, 3069,
                      "Incorrect value of IBRSPL.")
        else:
            mats = [b.index for b in geo.bodies if b.material == -kb]
            if not any(forced_bodies.get(ib, set()) & {1, 3} for ib in mats):
                c.info(f"IBRSPL {what}: no body of material {-kb} has interaction forcing of electrons or positrons; "
                       "penhmain ignores the line.", e.line)
    nxrs = 0
    for e in sc.body_list(doc, "IXRSPL"):
        nxrs += 1
        if geo is None:
            break
        kb = c.resolve(f"IXRSPL {c.name(e.label, e.kb)}", e.label, e.kb, e.line)
        what = c.name(e.label, e.kb, kb)
        ixr = int(e.values[0]) if e.values else 1
        if kb == 0 or kb > geo.nbodys or kb < -nmatg:
            why = blank_ref_why(e.label, e.kb) or "there is no such body or material"
            c.err(f"IXRSPL {what}: {why}.", e.line, 3070, "Incorrect body number.")
            continue
        if kb > 0:
            if ixr < 1:
                c.err(f"IXRSPL {what}: the splitting factor must be at least 1.", e.line, 3071,
                      "Incorrect value of IBRSPL.")
            elif kb in fields:
                c.err(f"IXRSPL {what}: the body has an electromagnetic field (incompatible with x-ray splitting).",
                      e.line, 3072, "Variance-red. is incompatible with an EM field.")
        elif ixr > 1:
            for ib in (b.index for b in geo.bodies if b.material == -kb):
                if ib in fields:
                    c.err(f"IXRSPL {what}: body {ib} (material {-kb}) has an electromagnetic field.", e.line,
                          3073, "Variance-red. is incompatible with an EM field.")
                    break
    return active or nxrs > 0


def _emerging(c: _Ctx) -> None:
    doc = c.doc
    ln = doc.first("NBE   ")
    el, eu, nbe = (list(ln.values) if ln is not None else list(sc.default("NBE")))[:3]
    nbe = int(nbe)
    if ln is not None:
        if abs(nbe) > NBEM:
            c.err(f"NBE: {abs(nbe):,} energy bins; penhmain allows at most {NBEM:,}.", ln, 3121,
                  "HENANG: NBE is too large.")
        elif nbe == 0:  # (PMRDR para al leerlo, IRETRN 3025: lo dice el lector; aquí no se llega)
            c.err("NBE: the number of energy bins cannot be 0.", ln)
        else:
            # 0.22.4: penhmain no comprueba la ventana (HNANG0) y la simulación llega al final; lo que sale mal es el
            # espectro de las partículas que emergen. Con el penhmain real, NBE 12E6 2E6 10: energy-up.dat lista los
            # intervalos al revés y todas sus probabilidades valen 1e-35 (con incertidumbres negativas). El mensaje
            # de 0.22.3 daba a entender que penhmain se pararía (en la prueba con .in al azar, terminó las tres veces).
            low = max(float(el), 1.0 if nbe < 0 else 0.0)
            top = _window_top(c, float(eu))
            if top is not None and top[0] <= low:
                c.err(f"NBE: the energy window ({_fe(low)} to {top[1]}) is empty: the upper limit is not greater than "
                      "the lower one. penhmain does not check it: it runs, but the energy distributions of emerging "
                      "particles come out wrong (the bins in reverse order, all with probability 1e-35).", ln)
    ln = doc.first("NBANGL")
    if ln is not None:
        nbth, nbph = int(ln.values[0]), int(ln.values[1])
        if nbth == 0:
            c.err("NBANGL: the number of θ bins cannot be 0.", ln, 3074, "NBTH equal to 0.")
        elif abs(nbth) > NBTHM:
            c.err(f"NBANGL: {abs(nbth):,} θ bins; penhmain allows at most {NBTHM}.", ln, 3122,
                  "HENANG: NBTH is too large.")
        if nbph < 1:
            c.err("NBANGL: the number of φ bins must be at least 1.", ln, 3075, "Wrong number of PHI bins.")
        elif nbph > NBPHM:
            c.err(f"NBANGL: {nbph:,} φ bins; penhmain allows at most {NBPHM}.", ln, 3123, "HENANG: NBPH is too large.")


def _window_top(c: _Ctx, eu: float) -> tuple[float, str] | None:
    """Límite superior de una ventana de energía como PMRDR: EU o, si EU < 50 eV, MAX(EPMAX, EHMAX).

    Devuelve (límite, texto para el mensaje), o None si no se sabe (nucleido sin su .nuc): entonces no se marca.
    """
    if eu >= 50.0:
        return eu, _fe(eu)
    if c.epmax is None:
        return None
    return c.epmax, f"{_fe(c.epmax)}, the maximum particle energy according to penhmain"


def _output_problem(c: _Ctx, name: str) -> str | None:
    """Por qué penhmain no podría crear el fichero de salida ``name`` en la carpeta (o None)."""
    if c.folder is None or not name:
        return None
    path = c.folder / name
    if path.is_dir():
        return f"'{name}' is a folder"
    if not path.parent.is_dir():
        return f"'{name}' is in a folder that does not exist"
    return None


def _late_output(c: _Ctx, name: str, line, what: str) -> None:
    """Un fichero que penhmain abre sin comprobarlo al escribir los resultados: si no puede, se detiene con un
    error de ejecución al final de la simulación (y se pierde lo simulado)."""
    why = _output_problem(c, name)
    if why:
        c.warn(f"{what}: {why}; penhmain could not write it and would stop with an error at the end of the "
               "simulation.", line)


def _impact(c: _Ctx) -> None:
    dets = sc.impact_detectors(c.doc)
    owner: dict[int, int] = {}
    npsf = 0
    for i, det in enumerate(dets, start=1):
        ln = det.line
        if det.nbe == 0:
            c.err(f"Impact detector {i}: the number of energy bins cannot be 0.", ln, 3076,
                  "Incorrect number of energy bins.")
            continue
        edil = max(det.el, 1.0 if det.nbe < 0 else 0.0)
        top = _window_top(c, det.eu)
        if top is not None and top[0] < edil + 1.0:
            c.err(f"Impact detector {i}: the energy window ({_fe(edil)} to {top[1]}) is empty.", ln, 3077,
                  "Incorrect energy limits.")
        if det.ipsf not in (0, 1):
            c.err(f"Impact detector {i}: IPSF = {det.ipsf} (0: no phase-space file, 1: phase-space file).", ln, 3078,
                  "Wrong IPSF value.")
        if det.idcut not in (0, 1, 2):
            c.err(f"Impact detector {i}: IDCUT = {det.idcut} (0, 1 or 2).", ln, 3079, "Wrong IDCUT value.")
        if det.ipsf == 1:
            npsf += 1
            if npsf > 1:
                c.err("Only one impact detector can generate a phase-space file in each simulation.",
                      ln, 3080, "Only one PSF can be generated in a each run.")
            why = _output_problem(c, det.psf or "psf-impdet.dat")
            if why:
                c.err(f"Impact detector {i}: the phase-space file {why}; penhmain cannot open it.",
                      det.lines.get("IDPSF", ln), 3114, "File could not be opened.")
        _late_output(c, det.spc, det.lines.get("IDSPC", ln), f"Impact detector {i} (IDSPC)")
        _late_output(c, det.agef, det.lines.get("IDAGEF", ln), f"Impact detector {i} (IDAGEF)")
        if abs(det.nbe) > NBEM:
            c.err(f"Impact detector {i}: {abs(det.nbe):,} bins; penhmain allows at most {NBEM:,}.", ln, 3126,
                  "SIMDET: NBE is too large.")
        if det.age is not None and det.age[2] != 0:
            agel = max(det.age[0], 1e-20 if det.age[2] < 0 else 0.0)
            if det.age[1] < agel + 1.0e-19:
                c.err(f"Impact detector {i}: the age interval is empty.", det.lines.get("IDAGEL", ln),
                      3081, "Incorrect age limits.")
            if abs(int(det.age[2])) > NBEM:
                # IMDET0 no lo comprueba (penhmain.f 7736-7765): escribe fuera de su tabla de NBEM intervalos y los
                # resultados del detector salen mal o no salen.
                c.err(f"Impact detector {i}: {abs(int(det.age[2])):,} age bins; penhmain allows at most {NBEM:,} and, "
                      "with more, writes outside its array (the results of the detector would be useless).",
                      det.lines.get("IDAGEL", ln))
        if det.age is not None and det.age[2] != 0 and not c.corrected:  # 0.23.3 (ADR-039): SHOWER calls DPAGE twice
            c.warn(f"Impact detector {i}: {OLD_PENHMAIN} add the time of each step twice: the times of the age "
                   "distribution (IDAGEL) will be twice the real ones. PENHAN 2026.6 or later gives the real ones.",
                   det.lines.get("IDAGEL", ln))
        if det.flnc:
            c.warn(f"Impact detector {i}: penhmain 2025 reads IDFLNC but does not use it: the fluence file (IDCUT = 2) "
                   f"gets the name given in IDPSF or, without IDPSF, fln-impdet-{i:02d}.dat.",
                   det.lines.get("IDFLNC", ln))
        if det.idcut == 2 and det.ipsf == 1 and det.psf:
            c.err(f"Impact detector {i}: with IDCUT = 2 penhmain also uses the IDPSF name ({det.psf}) for the fluence "
                  "file: the phase-space file and the fluence would be written to the same file.",
                  det.lines.get("IDPSF", ln))
        if c.geo is None:
            continue
        if not det.bodies:
            c.err(f"Impact detector {i}: it has no active bodies (IDBODY).", ln, 3085,
                  "This detector has no active bodies.")
            continue
        for b in det.bodies:
            kb = c.resolve("", b.label, b.kb, b.line, blank_search=False)
            what = c.name(b.label, b.kb)
            if kb < 1 or kb > c.geo.nbodys:
                why = blank_ref_why(b.label, b.kb, blank_search=False)
                c.err(f"Impact detector {i}: "
                      + (f"IDBODY {what}: {why}." if why else f"body {what} does not exist."), b.line, 3082,
                      "Incorrect body label.")
                break
            if kb in owner:
                c.err(f"Body {what} is in impact detectors {owner[kb]} and {i}: a body can be part of only one.",
                      b.line, 3083, "A body cannot be part of two detectors.")
                break
            if c.material(kb) == 0:
                c.err(f"Impact detector {i}: body {what} is void. Detectors need a material (it can be one of very low "
                      "density).", b.line, 3084,
                      "A void body cannot be part of a detector.")
                break
            owner[kb] = i


def _angular(c: _Ctx) -> None:
    for i, det in enumerate(sc.angular_detectors(c.doc), start=1):
        ln = det.line
        th1, th2, ph1, ph2 = det.theta1, det.theta2, det.phi1, det.phi2
        name = f"Angular detector {i}"
        if th1 > th2:
            c.err(f"{name}: θ1 must be less than θ2.", ln, 3086, "THETA1 must be less than THETA2.")
        elif not 0.0 <= th1 <= 180.0:
            c.err(f"{name}: θ1 must be between 0 and 180°.", ln, 3087, "THETA1 must be in the interval (0,180).")
        elif not 0.0 <= th2 <= 180.0:
            c.err(f"{name}: θ2 must be between 0 and 180°.", ln, 3088, "THETA2 must be in the interval (0,180).")
        elif ph1 > ph2:
            c.err(f"{name}: φ1 must be less than φ2.", ln, 3089, "PHI1 must be less than PHI2.")
        elif ph1 < 0.0 and ph1 < -180.0001:
            c.err(f"{name}: φ1 must be greater than −180°.", ln, 3090, "PHI1 must be larger than -180.")
        elif ph1 < 0.0 and ph2 > 180.0001:
            c.err(f"{name}: with a negative φ1, φ2 cannot exceed 180° (both in [−180, 180] or both in [0, 360]).", ln,
                  3091, "PHI2 must be must than 180.")
        elif ph1 >= 0.0 and ph1 > 360.0001:
            c.err(f"{name}: φ1 must be less than 360°.", ln, 3092, "PHI1 must be less than 360.")
        elif ph1 >= 0.0 and ph2 > 360.0001:
            c.err(f"{name}: φ2 must be less than 360°.", ln, 3093, "PHI2 must be less than 360.")
        _late_output(c, det.spc, det.lines.get("ADSPC", ln), f"{name} (ADSPC)")
        en = det.energy if det.energy is not None else sc.default("ADENER")
        if int(en[2]) == 0:
            c.err(f"{name}: the number of energy bins cannot be 0.", det.lines.get("ADENER", ln), 3094,
                  "Incorrect number of energy bins.")
        elif abs(int(en[2])) > NBEM:
            c.err(f"{name}: {abs(int(en[2])):,} bins; penhmain allows at most "
                  f"{NBEM:,}.", det.lines.get("ADENER", ln), 3129,
                  "SANDET: NB is too large.")
        else:
            # penhmain no comprueba la ventana de los detectores angulares (penhmain.f 3854-3873): con EU por debajo
            # de EL, el espectro sale vacío sin ningún aviso.
            edal = max(float(en[0]), 50.0 if int(en[2]) < 0 else 0.0)
            top = _window_top(c, float(en[1]))
            if top is not None and top[0] < edal + 1.0:
                c.warn(f"{name}: the energy window ({_fe(edal)} to {top[1]}) is empty: penhmain does not check it and "
                       "the spectrum would be empty.", det.lines.get("ADENER", ln))


def _energy(c: _Ctx, forced: bool) -> None:
    dets = sc.energy_detectors(c.doc)
    if dets and forced:
        c.err("Energy-deposition detectors cannot be used with interaction forcing or splitting (the spectrum would be "
              "biased).", dets[0].line, 3095,
              "Variance-red. is incompatible with energy-deposition detectors.")
        return
    owner: dict[int, int] = {}
    for i, det in enumerate(dets, start=1):
        ln = det.line
        name = f"Energy-deposition detector {i}"
        if det.nbe == 0:
            c.err(f"{name}: the number of bins cannot be 0.", ln, 3096, "Incorrect number of energy bins.")
            continue
        top = _window_top(c, det.eu)
        edel = max(det.el, 50.0) if det.nbe < 0 else max(det.el, 0.0)
        if top is not None and top[0] < edel + 1.0:
            c.err(f"{name}: the energy window ({_fe(edel)} to {top[1]}) is empty.", ln, 3097,
                  "Incorrect energy limits.")
        if abs(det.nbe) > NBEM:
            c.err(f"{name}: {abs(det.nbe):,} bins; penhmain allows at most {NBEM:,}.", ln, 3132,
                  "SENDET: NB1 is too large.")
        _late_output(c, det.spc, det.lines.get("EDSPC", ln), f"{name} (EDSPC)")
        if c.geo is None:
            continue
        if not det.bodies:
            c.err(f"{name}: it has no active bodies (EDBODY).", ln, 3101, "This detector has no active bodies.")
            continue
        for b in det.bodies:
            kb = c.resolve(f"{name}: EDBODY {c.name(b.label, b.kb)}", b.label, b.kb, b.line)
            what = c.name(b.label, b.kb, kb)
            if kb < 1 or kb > c.geo.nbodys:
                why = blank_ref_why(b.label, b.kb)
                c.err(f"{name}: " + (f"EDBODY {what}: {why}." if why else f"body {what} does not exist."), b.line,
                      3098, "Incorrect body label.")
                break
            if kb in owner:
                c.err(f"Body {what} is in energy-deposition detectors {owner[kb]} and {i}.", b.line, 3099,
                      "A body cannot be part of two detectors.")
                break
            if c.material(kb) == 0:
                c.err(f"{name}: body {what} is void.", b.line, 3100, "A void body cannot be part of a detector.")
                break
            owner[kb] = i


def _grid(c: _Ctx) -> bool:
    """Rejilla de dosis; devuelve si penhmain la define (LDOSEM)."""
    doc = c.doc
    vals = {k: doc.first(k) for k in ("GRIDX ", "GRIDY ", "GRIDZ ", "GRIDR ")}
    n = {k: (int(ln.values[2]) if k != "GRIDR " else int(ln.values[1])) if ln is not None else 0
         for k, ln in vals.items()}
    nbx, nby, nbz, nbr = n["GRIDX "], n["GRIDY "], n["GRIDZ "], n["GRIDR "]
    ldosem = False
    for k, code, lim in (("GRIDX ", 3102, 101), ("GRIDY ", 3104, 101), ("GRIDZ ", 3106, 401)):
        ln = vals[k]
        if ln is None or n[k] <= 0:
            continue
        lo, hi = float(ln.values[0]), float(ln.values[1])
        if lo > hi:
            c.info(f"{k.strip()}: the lower limit is greater than the upper one; penhmain swaps them.", ln)
            lo, hi = hi, lo
        if hi < lo + 1.0e-6:
            c.err(f"{k.strip()}: the two limits are equal.", ln, code, f"{k.strip()[-1]}U must be greater than "
                  f"{k.strip()[-1]}L+1.0E-6.")
        if n[k] > lim:
            c.err(f"{k.strip()}: {n[k]:,} bins; penhmain allows at most {lim}.", ln,
                  {"GRIDX ": 3134, "GRIDY ": 3135, "GRIDZ ": 3136}[k], "SDOSE: too many bins.")
    if nbx > 0:
        ldosem = True
        if nby <= 0:
            c.err("GRIDX without GRIDY: the dose box needs GRIDX, GRIDY and GRIDZ.", vals["GRIDX "], 3105,
                  "Incorrect dose box definition.")
        if nbz <= 0:
            c.err("GRIDX without GRIDZ: the dose box needs GRIDX, GRIDY and GRIDZ.", vals["GRIDX "], 3107,
                  "Incorrect dose box definition.")
    elif nby > 0:
        c.err("GRIDY without GRIDX: the dose box needs GRIDX, GRIDY and GRIDZ.", vals["GRIDY "], 3103,
              "Incorrect dose box definition.")
    if nbz > 0 and nbx <= 0:
        ldosem = True
        if nbr <= 0:
            # Cilindro sin GRIDR: penhmain pasa a DOSE0 los intervalos de GRIDX y GRIDY tal como están.
            if nbx < 0:
                c.err(f"GRIDX: {nbx} bins (with GRIDZ and without GRIDR, penhmain uses them and stops).",
                      vals["GRIDX "], 3134, "SDOSE: NBX must be .GT.0. and .LE.NDXM")
            elif nby < 0:
                c.err(f"GRIDY: {nby} bins (with GRIDZ and without GRIDR, penhmain uses them and stops).",
                      vals["GRIDY "], 3135, "SDOSE: NBY must be .GT.0. and .LE.NDYM")
            else:
                c.err("GRIDZ without GRIDR or GRIDX/GRIDY: a cylinder needs GRIDR (radius); a box, GRIDX and GRIDY. "
                      "penhmain does not check it and would use an undefined radius.", vals["GRIDZ "])
    if nbr > 0:
        ln = vals["GRIDR "]
        if float(ln.values[0]) < 1.0e-6:
            c.err("GRIDR: the radius must be greater than 1e-6 cm.", ln, 3108, "RU must be greater than 1.0E-6.")
        if nbx > 0 or nby > 0:
            c.err("GRIDR cannot be combined with GRIDX or GRIDY (cylinder: GRIDZ + GRIDR; sphere: only GRIDR).",
                  ln, 3109, "Incorrect dose box definition.")
        if nbr > 101:
            c.err(f"GRIDR: {nbr:,} bins; penhmain allows at most 101.", ln, 3134, "SDOSE: too many bins.")
        ldosem = True
    return ldosem


def _external(c: _Ctx, grid: bool) -> None:
    ep = sc.external_process(c.doc)
    if ep is None:
        return
    fname, kp, mat = ep
    ln = c.doc.first("EPROF ")
    if not grid:
        c.err("EPROF needs a dose grid (GRIDX/GRIDY/GRIDZ or GRIDR): the process is mapped on it.",
              ln, 3110, "EPRO requires having defined a dose grid.")
    if not 1 <= kp <= 6:
        c.err(f"EPROPM: particle {kp} (1 to 6).", c.doc.first("EPROPM") or ln, 3111, "Incorrect EPRO particle.")
    if not 1 <= mat <= MAXMAT:
        c.err(f"EPROPM: material {mat}. penhmain does not check it and, outside 1 to {MAXMAT}, would write outside its "
              "arrays.", c.doc.first("EPROPM") or ln)
    elif mat > len(c.doc.model.materials):
        c.warn(f"EPROPM: material {mat} is not in the .in (it has {len(c.doc.model.materials)}): the process would not "
               "be mapped anywhere.", c.doc.first("EPROPM") or ln)
    if not grid or not 1 <= kp <= 6:
        return  # penhmain se detiene antes de leer la tabla (PMAP0)
    reason = "PMAP definition file could not be opened."
    if not fname:
        c.err("EPROF: the name of the cross-section file is missing; penhmain cannot open it.", ln, 3137, reason)
        return
    if c.folder is None:
        return
    path = c.folder / fname
    if path.is_dir() or not path.parent.is_dir():
        c.err(f"EPROF: '{fname}' " + ("is a folder" if path.is_dir() else "is in a folder that does not exist")
              + "; penhmain cannot open it.", ln, 3137, reason)
    elif not path.is_file():
        c.warn(f"The cross-section file '{fname}' does not exist: penhmain would create it empty and, without a cross "
               "section, would map the particle fluence instead of the process.", ln)
    else:
        try:
            npts, csmax = read_pairs(path.read_bytes().decode("latin-1"))
        except OSError:
            return
        if npts > PMAP_NDIM:
            c.err(f"EPROF: the table in '{fname}' has {npts:,} points and penhmain allows at most "
                  f"{PMAP_NDIM}.", ln, 3138,
                  "PMAP: too many data points.")
        elif csmax >= 1.0e-75 and npts < 2:
            c.err(f"EPROF: the table in '{fname}' has {plural(npts, 'point')}: at least 2 are needed to "
                  "interpolate.", ln, 3139, "PMAP: too few data points.")


def _job(c: _Ctx) -> None:
    doc = c.doc
    ln = doc.first("DUMPP ")
    if ln is not None and float(ln.values[0]) < 1.0e10:
        v = float(ln.values[0])
        if v < 30.0:
            c.info("DUMPP: the minimum dumping period is 30 s (penhmain uses 30 s).", ln)
        elif v > 86400.0:
            c.info("DUMPP: the maximum dumping period is one day (penhmain uses 86,400 s).", ln)
        if doc.first("DUMPTO") is None:
            c.info("DUMPP without DUMPTO: penhmain writes the dump file to dump.dmp.", ln)
    ln = doc.first("TIME  ")
    if ln is not None and float(ln.values[0]) < 1.0:
        c.warn(f"TIME = {fmt_num(float(ln.values[0]), 6)}: penhmain takes it as 100 s (not to limit the allotted "
               "simulation time, write a large number, e.g. 1e9).", ln)
    ln = doc.first("NSIMSH")
    if ln is not None and float(ln.values[0]) < 1.0:
        c.warn(f"NSIMSH = {fmt_num(float(ln.values[0]), 6)}: penhmain takes it as 2e9 showers.", ln)
    seeds = doc.find("RSEED ")
    if len(seeds) > 1:
        c.info(f"There are {len(seeds)} RSEED lines: penhmain uses the last one.", seeds[0])
    if seeds:
        ln = seeds[-1]
        s1, s2 = int(ln.values[0]), int(ln.values[1])
        if s1 < 0 and -s1 > 1001:
            c.warn(f"RSEED {s1}: penhmain has only 1,001 pre-calculated seed pairs; with that number it uses 1, 1.",
                   ln)
        elif s1 >= 0 and s1 % RAND_M1 == 0 and s2 % RAND_M2 == 0:
            # 0.22.4: con las dos semillas a 0 (o en el módulo de RAND, rita.f) las dos sucesiones de RAND se quedan en
            # 0 y RAND devuelve siempre el mismo número, 1 − 4.7e-10: el penhmain real (RSEED 0 0) no termina (dos de
            # los .in al azar pasaron del tiempo con el aviso de 0.22.3, que lo trataba como un caso más de semillas
            # no positivas). Con una sola a 0, RAND sigue con la otra sucesión y penhmain simula: basta el aviso.
            what = "both seeds 0" if s1 == 0 and s2 == 0 else "these seeds (for RAND they are the same as 0)"
            c.err(f"RSEED {s1} {s2}: with {what} the random-number generator of PENELOPE (RAND) gives always the "
                  "same number (0.9999999995): penhmain would hang in its sampling loops (or simulate nonsense). Use "
                  "positive seeds, e.g. RSEED 1 1.", ln)
        elif s1 == 0 or (s1 > 0 and s2 <= 0):  # con −N, la segunda no cuenta (RAND0 pone las dos: penhmain.f 4267)
            c.warn("RSEED: the seeds must be positive integers (a negative first seed, −N, selects the pre-calculated "
                   "seed pair N).", ln)
    _resume(c)
    _dumpto(c)


def _resume(c: _Ctx) -> None:
    """RESUME: lo que hará penhmain con el volcado (``resume.resume_outcome``, lo mismo que dicen «Ejecutar» y
    «Trabajo»)."""
    from . import resume as rs

    doc = c.doc
    ln = doc.first("RESUME")
    out = rs.resume_outcome(doc, c.folder, c.geo)
    if ln is None or out is None:
        return
    name = out.shown
    if out.blank and out.action == rs.FRESH:
        return  # el aviso del nombre con un blanco delante (``validate``) ya dice que empieza desde cero
    shown = f"“{out.name}” (with the leading blank)" if out.blank else name
    if out.action == rs.FRESH:
        if getattr(out.info, "state", None) == "missing":
            c.info(f"RESUME: {shown} does not exist; {out.detail}.", ln)
        else:
            c.info(f"RESUME: {shown} {out.detail}.", ln)
        return
    if out.action == rs.DESTROY:
        c.err(f"RESUME: {shown} {out.why}: {out.detail}. Write the name of the dump file in RESUME.", ln)
        return
    if out.action == rs.STOP:
        if out.code == 3112:
            c.err(f"RESUME: the dump file {shown} is from another simulation ({out.detail}); penhmain would stop.", ln,
                  out.code, out.reason)
        elif out.code is not None:  # (el código va aparte: «[IRETRN 3113]»)
            c.err(f"RESUME: {shown} {out.why}. {out.detail}.", ln, out.code, out.reason)
        elif out.info is not None and getattr(out.info, "problem", None) is not None:
            c.err(f"RESUME: {shown} {out.why}. {out.detail}.", ln)
        else:
            c.err(f"RESUME: {shown} {out.why}: {out.detail}.", ln)
        return
    if out.action == rs.DONE:
        more = " or, to simulate more, increase NSIMSH" if "NSIMSH" in out.why else ""
        c.warn(f"RESUME: the simulation saved in {shown} is already finished ({out.why}): penhmain will not simulate "
               "any more showers; it will write the results and the dump file again with the simulation time at 0 "
               "(when it simulates nothing, it does not add the previous time: to keep it, do not run "
               f"penhmain{more}).", ln)
    else:
        msg = f"RESUME: penhmain will continue the simulation saved in {shown} ({rs.showers_note(out)})"
        if out.diffs:
            msg += ". But the dump file was not made with this .in: " + rs.diffs_text(out)
        c.warn(msg + ".", ln)
    if out.tallies:
        # HENANR, IMDETR, ANDETR, ENDETR y DOSER leen del volcado cómo se cuentan los resultados (penhmain.f
        # 4337-4351): las rejillas, los intervalos, los detectores y los nombres de sus ficheros.
        c.warn("RESUME: when resuming, penhmain takes the grids, bins and detectors of the results (and the names of "
               f"their files) from the dump file, not from the .in, and those of {name} are different ("
               + "; ".join(out.tallies) + "). The results will go on with those of the dump file; to use those of the "
               ".in, start without RESUME.", ln)
    if out.ltrack:
        c.warn("RESUME: when resuming, penhmain does not write particle tracks (LTRACK only counts in a simulation "
               "that starts from scratch): there will be no .trk files.", doc.first("LTRACK"))
    _resume_ct(c, ln, name)
    title = doc.model.title[:65].rstrip()
    if title == LAYOUT_TITLE:
        c.info("The title is the one of the template: penhmain compares only the title to know whether a dump file "
               "belongs to this simulation, so each case should have its own title.", doc.first("TITLE "))


def _resume_ct(c: _Ctx, ln, name: str) -> None:
    """Con un CT, penhmain toma del volcado la caja (XM..NXYZ) y las densidades de los vóxeles (DC)."""
    geo = c.geo
    if geo is None or geo.ct is None:
        return
    ct_path = geo.ct_path if geo.ct_path is not None else c.folder / (geo.ct_file or "")
    try:
        newer = Path(ct_path).stat().st_mtime > (c.folder / name).stat().st_mtime + 1.0
    except OSError:
        newer = False
    if newer:
        c.warn("RESUME with a CT: penhmain takes the dimensions of the CT box and the voxel densities from the dump "
               f"file, not from {geo.ct_file}, and {geo.ct_file} is newer than {name}. If the CT has changed since "
               "then (another import, another grid or another calibration), the simulation would mix the two or fail: "
               "start without RESUME.", ln)
    else:
        c.info(f"RESUME with a CT: penhmain uses the voxel densities saved in {name}, not those of {geo.ct_file}.", ln)


def _dumpto(c: _Ctx) -> None:
    """DUMPTO (o el «dump.dmp» de penhmain sin DUMPTO): dónde escribirá el volcado y si se puede."""
    from . import resume as rs

    doc = c.doc
    ln = doc.first("DUMPTO")
    target = rs.dump_target(doc, c.folder)
    if target is None or c.folder is None:
        return
    name = target.shown
    line = ln if target.explicit else (doc.first("DUMPP ") or doc.first("NSIMSH") or doc.first("TITLE "))
    what = (f"DUMPTO: '{name}'" if target.explicit else
            f"Without DUMPTO, penhmain writes the dump file to {name}, and {name}")
    if target.problem:
        if target.stops:
            c.err(f"{what} {target.problem}; penhmain would simulate and stop when writing the first dump, without "
                  "writing any results.", line)
        else:
            c.err(f"{what} {target.problem}. Choose another name for the dump file"
                  + ("." if target.explicit else " (DUMPTO)."), line)
        return
    res = rs.open_name(doc, "RESUME")
    if not target.explicit or (res is not None and rs.rel_key(res) == rs.rel_key(target.name)):
        return  # el «dump.dmp» de siempre, o el volcado que se sigue (lo dice RESUME)
    info = read_dump(c.folder / target.name)
    if not info.usable:
        return
    n = rs.count_text(info.showers, info.kparp == 0)
    title = doc.model.title[:65].rstrip()
    if info.title != title:
        c.info(f"The dump file {name} ({n}) is not from this .in (another title): penhmain will replace it when "
               "simulating.", line)
        return
    diffs = source_differences(info, doc, c.geo)
    if diffs:
        c.info(f"The dump file {name} ({n}) was not made with this .in (" + "; ".join(diffs) + "): penhmain will "
               "replace it when simulating.", line)
    else:
        c.info(f"{name} contains a simulation of this .in ({n}); without RESUME, penhmain starts from scratch and will "
               f"replace it at the first dump (to continue it, write RESUME {name}).", line)


def _psf_input(c: _Ctx) -> None:
    """Ficheros de espacio de fases (IPSFN).

    PMRDR solo abre el primero (con IOSTAT: 3116 si no puede; 3117 si está vacío, y OPEN lo crea vacío si no
    existe). Los demás los abre la simulación al acabar el anterior, sin IOSTAT: uno que no existe se crea vacío
    y se salta; uno en blanco o una carpeta la detienen con un error de ejecución.
    """
    for n, ln in enumerate(c.doc.find("IPSFN "), start=1):
        name = ln.text.strip()
        first = n == 1
        # El primero: IRETRN 3116. Los demás: error de ejecución cuando la simulación llega a ellos.
        cannot = (3116, "File could not be opened.") if first else (None, None)
        later = "" if first else (" (it is opened when the previous file is finished: penhmain would then stop with a "
                                  "runtime error)")
        if not name:
            c.err("IPSFN with a blank file name: penhmain cannot open the phase-space file" + later + ".",
                  ln, *cannot)
            continue
        if c.folder is None:
            continue
        path = c.folder / name
        if path.is_dir() or not path.parent.is_dir():
            why = "it is a folder" if path.is_dir() else "its folder does not exist"
            c.err(f"penhmain cannot open the phase-space file '{name}': {why}{later}.", ln, *cannot)
        elif not first and (not path.is_file() or _psf_empty(path)):
            c.err(f"The phase-space file '{name}' " + ("does not exist" if not path.is_file() else "is empty")
                  + ": when the previous file is finished, penhmain will open it (creating it empty) and skip it "
                  "without warning; its particles will not be simulated.", ln)
        elif not path.is_file():
            c.err(f"The phase-space file '{name}' does not exist: penhmain would create it empty and stop.",
                  ln, 3117, "The file is empty or corrupted.")
        elif _psf_empty(path):
            c.err(f"The phase-space file '{name}' is empty (perhaps a previous simulation that did not find it left it "
                  "so): penhmain would stop.", ln, 3117, "The file is empty or corrupted.")
        else:
            _psf_records(c, ln, name, path, first)
            if not c.penhan and _psf_kinds(path) & {4, 5}:  # (0.23.2: PENHAN 2026.5 does initialize it)
                c.warn(f"The phase-space file '{name}' contains protons or alphas, but with IPSFN penhmain does not "
                       "initialize PENHAN (KPARP stays at 1 and PHINIT is not called): it does not load their cross "
                       "sections or the ENDF files, and those particles would not be simulated correctly.", ln)


def _psf_records(c: _Ctx, ln, name: str, path: Path, first: bool) -> None:
    """Las líneas que lee RDPSF (undécima revisión): los primeros 136 caracteres de cada una (``CHARACTER*136``) y,
    de ellos, KPAR, E, X, Y, Z, U, V, W, WGHT, ILB(1:4) y NSHI; la que no se puede leer, la salta sin avisar. Si no
    queda ninguna, el fichero es como uno vacío (3117 en el primero)."""
    from .cascade import PSF_RECORD

    readable, long_lines = _psf_scan(path)
    width = f" (longer than {PSF_RECORD} characters: penhmain reads only the first {PSF_RECORD})" if long_lines else ""
    if readable is False:
        text = f"No line of the phase-space file '{name}' is a particle that penhmain can read{width}"
        if first:
            c.err(text + ": penhmain would stop.", ln, 3117, "The file is empty or corrupted.")
        else:
            c.err(text + ": when the previous file is finished, penhmain will skip it without warning; its particles "
                  "will not be simulated.", ln)
    elif long_lines:
        many = plural(long_lines, "line")
        c.warn(f"{many} of the phase-space file '{name}' {'is' if long_lines == 1 else 'are'} longer than "
               f"{PSF_RECORD} characters, and penhmain reads only the first {PSF_RECORD} characters of a line (if a "
               "line cannot be read that way, penhmain skips it without warning).", ln)


def _psf_scan(path, head: int = 1 << 16, cap: int = 1 << 28) -> tuple[bool | None, int]:
    """(¿Lee RDPSF alguna partícula del fichero?, líneas de partículas de los primeros ``head`` bytes que pasan de
    136 caracteres). Lo primero, None si no se sabe: en ``cap`` bytes no hay ninguna y el fichero sigue."""
    from .cascade import PSF_RECORD, psf_record

    readable: bool | None = False
    long_lines = 0
    seen = 0
    try:
        with open(path, "rb") as f:
            for raw in f:
                line = raw.decode("latin-1")
                body = line.rstrip("\r\n")
                if seen < head and len(body) > PSF_RECORD and not body.lstrip().startswith("#"):
                    long_lines += 1
                seen += len(raw)
                if readable is False and psf_record(line) is not None:
                    readable = True
                if readable and seen >= head:
                    break
                if seen >= cap:
                    readable = readable or None
                    break
    except OSError:
        return None, 0
    return readable, long_lines


def _psf_kinds(path, limit: int = 1 << 16) -> set[int]:
    """Tipos de partícula (KPAR, primera columna) de las primeras líneas de un espacio de fases."""
    try:
        with open(path, "rb") as f:
            head = f.read(limit)
    except OSError:
        return set()
    kinds = set()
    for raw in head.split(b"\n")[:-1] if len(head) == limit else head.split(b"\n"):
        t = raw.split(b"#", 1)[0].split()
        if t:
            try:
                kinds.add(int(t[0]))
            except ValueError:
                continue
    return kinds


def _psf_empty(path) -> bool:
    """¿El fichero de espacio de fases no tiene ninguna partícula (vacío o solo comentarios)?"""
    try:
        with open(path, "rb") as f:
            head = f.read(1 << 16)
    except OSError:
        return False
    for raw in head.split(b"\n"):
        t = raw.strip()
        if t and not t.startswith(b"#"):
            return False
    return len(head) < (1 << 16)
