"""Coherencia entre el .in y el .geo: comprobaciones de la subrutina PMRDR.

Tras leer el fichero (PMRDR0), penhmain inicializa PENGEOM y comprueba la
fuente, los materiales y las referencias a cuerpos (PMRDR, penhmain.f 2025).
Aquí se reproducen las comprobaciones que no necesitan los datos físicos de
los materiales, con los mismos códigos IRETRN.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..core.diagnostics import DiagnosticList
from ..core.numfmt import plural
from ..pengeom.compiler import CompiledGeometry
from .inputfile import InDocument

NB = 5000  # PENGEOM_mod
PARTICLES = {0: "radioactive source", 1: "electrons", 2: "photons", 3: "positrons", 4: "protons", 5: "alphas"}


def _loc(doc: InDocument, line) -> dict:
    return {"file": doc.path, "line": doc.row(line)}


def source_energy_max(doc: InDocument) -> float | None:
    """Energía máxima de la fuente (eV), como la calcula PMRDR."""
    src = doc.model.source
    if src.spectrum:
        return max(e for e, _ in src.spectrum)
    if src.lines:
        return max(e for e, _ in src.lines)
    return src.energy


def solved_by_copy(text: str, code: int | None, copied: set[str], nucs: set[str]) -> bool:
    """0.23.2 (it was in the Run dialog): is this error solved when ARGUS copies ``copied`` to the folder where the case
    is run (file names in lower case; ``nucs``: the .nuc ones)? A .mat that lists ENDF files that are not in the folder
    of the case, or a radioactive source whose .nuc is not."""
    low = text.lower()
    if code == 3120 and "is not in the folder" in low and any(f"'{n}'" in low for n in nucs):
        return True
    endf = set(re.findall(r"[\w.+\-]+\.endf", low))
    return bool(endf) and endf <= copied


def validate_case(doc: InDocument, geo: CompiledGeometry | None = None,
                  folder: str | Path | None = None, cttrack_fixed: bool = False,
                  database: str | Path | None = None, penhan: str | Path | None = None) -> DiagnosticList:
    """Comprueba el .in frente a la geometría y a la carpeta de trabajo.

    ``cttrack_fixed``: el penhmain del usuario tiene corregido CTTRACK (ADR-011). ``database``: la base de datos de
    penhan del usuario (0.22.0): lo que falta en la carpeta y ARGUS copia de ella al ejecutar (el .nuc de una fuente
    radiactiva y sus ficheros de relajación) no es un error, se dice que se copiará. ``penhan`` (0.23.2): the database
    of PENHAN of ARGUS when it is the program that will run the case (``materials_table``); 0.23.3: its version says
    whether it has CTTRACK corrected (``cttrack_fixed`` is only about the user's penhmain).
    """
    d = DiagnosticList()
    if not doc.model.ok:
        return d
    m = doc.model
    src = m.source
    folder = Path(folder) if folder is not None else (Path(doc.path).parent if doc.path else None)
    geomfn_line = doc.first("GEOMFN")
    _geometry_file(doc, folder, d)
    _file_names(doc, d)
    for n, mat in enumerate(m.materials, start=1):
        if not mat.fname.strip():  # PEINIT: OPEN(IRD,FILE=PMFILE(M),IOSTAT=KODE) falla con un nombre en blanco
            d.error(f"Material {n}: the MFNAME line has a blank file name: PENELOPE (PEINIT) cannot open the material "
                    "data file.", code=1006,
                    fortran_reason="The material data file could not be opened", **_loc(doc, mat.line))
    if geo is not None and geo.ok:
        if geo.nmat < 1:
            d.error("The geometry has no body with a material (NMATG = 0).", code=3037,
                    fortran_reason="NMATG must be greater than 0.", **_loc(doc, geomfn_line))
        if geo.nmat > len(m.materials):
            d.error(f"The geometry uses materials up to {geo.nmat}, but the .in declares only {len(m.materials)} "
                    "(MFNAME lines).", code=3054,
                    fortran_reason="Too many different materials.", **_loc(doc, geomfn_line))
    # Fuente. Con ficheros de espacio de fases (IPSFN) penhmain no lee el resto de la fuente.
    if src.psf:
        ln = doc.first("WGTWIN")
        if ln is not None and ln.values and len(ln.values) >= 2:
            wmin, wmax = abs(float(ln.values[0] or 0.0)), min(abs(float(ln.values[1] or 0.0)), 1.0e10)
            if wmin > wmax:
                d.error(f"WGTWIN: the weight window is reversed ({wmin:g} > {wmax:g}).", code=3039,
                        fortran_reason="Inconsistent window end points.", **_loc(doc, ln))
    if not src.psf:
        if not src.radioactive:
            _check_energy_and_angles(doc, d)
        elif not src.nuclide.strip() and doc.first("SRNUCL") is not None:
            # «SRNUCL ,» o «SRNUCL ''»: PENNUC0 no tiene qué abrir (penhmain.f, SOURCE0).
            d.error("SRNUCL has no nucleide data file name: penhmain cannot initialize the radioactive source.",
                    code=3120, fortran_reason="SOURCE0: PENNUC initialisation failed.",
                    **_loc(doc, doc.first("SRNUCL")))
        elif src.nuclide and folder is not None:
            _check_nuclide(doc, folder, d, Path(database) if database else None)
        # Posición, caja y cuerpos activos (también para fuentes radiactivas).
        if src.bodies:
            if not src.extended:
                d.error("SBODY requires a source box (SBOX) with nonzero sides.", code=3049,
                        fortran_reason="A extended source box has not been defined.",
                        **_loc(doc, src.bodies[0].line))
            elif geo is not None and geo.ok:
                if _source_bodies(doc, geo, d):
                    _source_box_hits(doc, geo, d)
    # Ficheros de material en la carpeta (ARGUS no los genera: van a materiales.txt).
    if folder is not None:
        from .materials import MNIS, MNIS_PENHAN, distinct_isotopes, hadron_data_needed, materials_table

        rows = materials_table(doc, None, folder, penhan=penhan)
        for r in rows:
            if not r.declared or not r.fname:  # en blanco: ya se ha dicho (1006)
                continue
            p = folder / r.fname
            if p.is_dir() or not p.parent.is_dir():
                d.error(f"Material {r.number}: '{r.fname}' " + ("is a folder" if p.is_dir() else
                                                                 "is in a folder that does not exist")
                        + ": PENELOPE (PEINIT) cannot open the material data file.", code=1006,
                        fortran_reason="The material data file could not be opened", **_loc(doc, r.line))
            elif r.on_demand is not None:
                # 0.23.2: it said that the file “@191” was missing and that it had to be generated with penhmat.
                n, rho = r.on_demand
                d.info(f"Material {r.number}: “{r.fname}” is not a file: PENHAN 2026 (the one of ARGUS, in “Run "
                       f"penhmain…”) generates No. {n} of the PENELOPE list" + (f" with {rho:g} g/cm³" if rho else "")
                       + " by itself the first time. The original penhmain would look for a file with that name.",
                       **_loc(doc, r.line))
            elif not r.exists:
                # 0.22.3: o el .mat que el usuario ya tiene (el panel Materiales lo copia a la carpeta).
                d.info(f"Material {r.number}: the file '{r.fname}' is missing from the folder (it has to be generated "
                       "with penhmat: if ARGUS knows its composition, the “Generate .mat and ENDF…” button of "
                       "the Materials panel does it; if you already have it, “Use a .mat file you already have” in "
                       "that panel copies it here; when the .in is saved, it is noted in materials.txt).",
                       **_loc(doc, r.line))
            for prob in r.problems:
                add = d.error if prob.error else d.warning
                add(f"Material {r.number} ({r.fname}): {prob.message}", code=prob.code, **_loc(doc, r.line))
        hadrons = hadron_data_needed(doc, penhan=penhan)
        iso = distinct_isotopes(rows)
        limit = MNIS if penhan is None else MNIS_PENHAN[1]
        if hadrons is not False and len(iso) > limit:
            add = d.error if hadrons else d.warning
            add(f"All the materials together have {len(iso)} different isotopes with ENDF data and penhan allows at "
                f"most {limit} (MNIS).", code=40029, fortran_reason="Too many isotopes.",
                **_loc(doc, doc.first("MFNAME")))
    # Resto de secciones: parámetros, cuerpos, campos, reducción de varianza, detectores, dosis y trabajo.
    from .bundle import version_of_database
    from .simcheck import check_sections

    check_sections(doc, geo, folder, d, cttrack_fixed=cttrack_fixed, penhan=penhan is not None,
                   penhan_version=version_of_database(penhan))
    return d


def _source_bodies(doc: InDocument, geo: CompiledGeometry, d: DiagnosticList) -> bool:
    """Cuerpos activos (SBODY) como los resuelve PMRDR: 0 o una etiqueta en blanco, el último cuerpo sin etiqueta.
    Devuelve si todos existen."""
    from .simcheck import blank_ref_note, blank_ref_why, is_blank_ref

    bodies = doc.model.source.bodies
    kmax = 0
    for ref in bodies:
        kb = ref.resolve(geo)
        what = f"'{ref.label}'" if ref.label is not None else str(ref.kb)
        if kb is None or kb < 1 or kb > NB:
            why = blank_ref_why(ref.label, ref.kb) or "there is no body with that label in the geometry"
            d.error(f"SBODY {what}: {why}.", code=3050, fortran_reason="SBODY: Incorrect body label.",
                    **_loc(doc, ref.line))
            return False
        if is_blank_ref(ref.label, ref.kb) and kb <= geo.nbodys:
            warn, msg = blank_ref_note(geo, f"SBODY {what}", kb)
            (d.warning if warn else d.info)(msg, **_loc(doc, ref.line))
        kmax = max(kmax, kb)
    if kmax > geo.nbodys:
        d.error(f"SBODY: body {kmax} does not exist (the geometry has {plural(geo.nbodys, 'body')}).", code=3051,
                fortran_reason="Some source bodies are undefined.", **_loc(doc, bodies[0].line))
        return False
    return True


SOURCE_SAMPLES = 20000  # puntos de la caja de la fuente para ver qué parte cae en los cuerpos activos
SOURCE_LOG_LINES = 10000  # avisos de penhmain («the sampling of initial positions may be very inefficient»)


def source_box_fraction(doc: InDocument, geo: CompiledGeometry, n: int = SOURCE_SAMPLES) -> float | None:
    """Fracción de la caja de la fuente (SPOSIT ± SBOX/2) que está en los cuerpos activos (SBODY), con puntos al azar
    y LOCATE, como sortea penhmain la posición inicial (SOURC0/SOURCE). None si no se puede saber."""
    import numpy as np

    from ..pengeom.extent import locator_for

    src = doc.model.source
    active = {ref.resolve(geo) for ref in src.bodies}
    active.discard(None)
    if not active:
        return None
    rng = np.random.default_rng(20261005)
    c = np.asarray(src.position, dtype=np.float64)
    size = np.abs(np.asarray(src.box, dtype=np.float64))
    pts = c + (rng.random((n, 3)) - 0.5) * size
    try:
        kb, _mat = locator_for(geo).locate(pts)
    except Exception:  # noqa: BLE001 - sin LOCATE no se comprueba
        return None
    return float(np.isin(np.asarray(kb, dtype=np.int64), sorted(active)).mean())


def _source_box_hits(doc: InDocument, geo: CompiledGeometry, d: DiagnosticList) -> None:
    """penhmain sortea la posición en la caja hasta que cae en un cuerpo activo, sin límite: si la caja no toca esos
    cuerpos no termina nunca; si toca muy poco, a partir del intento 200 (100 con SRNUCL) escribe un aviso por
    intento (en penhmain.dat y en pantalla) y el registro crece sin medida."""
    import math

    from . import sections as sc

    f = source_box_fraction(doc, geo)
    if f is None:
        return
    where = _loc(doc, doc.first("SBOX") or doc.first("SBODY"))
    if f == 0.0:
        d.error("No point of the source box (SPOSIT and SBOX) falls in the active bodies (SBODY): penhmain would "
                "sample the initial position over and over without end (and write a warning at each attempt). Move the "
                "box over those bodies or choose other bodies.", **where)
        return
    v = sc.value(doc, "NSIMSH")
    showers = float(v[0]) if v and float(v[0]) >= 1.0 else 2.0e9
    # SOURC0 (partículas) avisa a partir del intento 200; SOURCE (desintegraciones de SRNUCL), del 100.
    radio = doc.model.source.radioactive
    limit = 100 if radio else 200
    per_shower = (1.0 - f) ** limit / f  # intentos de más (cada uno, una línea de aviso) por lluvia
    if per_shower * showers > SOURCE_LOG_LINES:
        lines = per_shower * showers
        d.warning(f"Only {100 * f:.2g}% of the source box (SPOSIT and SBOX) is in the active bodies (SBODY): from "
                  f"attempt {limit} of each {'decay' if radio else 'primary particle'} on, penhmain writes the warning "
                  f"“the sampling of initial positions may be very inefficient”, about {lines:.2g} lines"
                  + (" (penhmain.dat would grow without limit)" if not math.isfinite(lines) or lines > 1e7 else "")
                  + ". Fit the box to those bodies (Source panel: “Fit the box to the active bodies”). If it already "
                  "fits tightly around them, it is because of their shape (a thin layer, like the skin, fills little "
                  "of its box): the simulation is correct, but penhmain will write those warnings.", **where)


def _geometry_file(doc: InDocument, folder: Path | None, d: DiagnosticList) -> None:
    """GEOMFN como lo abre PMRDR: ``OPEN(15,FILE=PFILE,IOSTAT=KODE)``, sin STATUS.

    Un nombre en blanco (o la falta de la línea, si el fichero se acaba tras los materiales), una carpeta o una
    subcarpeta que no existe hacen fallar el OPEN (IRETRN 3036). Si solo falta el fichero, OPEN lo crea vacío y
    GEOMIN se detiene al leerlo (error de ejecución, sin IRETRN).
    """
    name = doc.model.geomfn
    line = doc.first("GEOMFN")
    reason = "Geometry file could not be opened."
    if name.strip() and name[:1].isspace():
        return  # empieza por un blanco: lo dice ``_file_names`` (penhmain no lo encontraría)
    if not name.strip():
        what = ("The GEOMFN line has a blank geometry file name" if line is not None else
                "The GEOMFN line (the geometry file) is missing after the materials")
        d.error(f"{what}: penhmain cannot open the geometry file.", code=3036, fortran_reason=reason,
                **_loc(doc, line if line is not None else (doc.lines[-1] if doc.lines else None)))
        return
    if folder is None:
        return
    path = folder / name
    if path.is_dir():
        d.error(f"GEOMFN '{name}' is a folder, not the geometry file: penhmain cannot open it.", code=3036,
                fortran_reason=reason, **_loc(doc, line))
    elif not path.parent.is_dir():
        d.error(f"The folder of the geometry file '{name}' does not exist: penhmain cannot open it.", code=3036,
                fortran_reason=reason, **_loc(doc, line))
    elif not path.is_file():
        d.error(f"The geometry file '{name}' does not exist in the folder of the .in: penhmain would create an empty "
                "file with that name and stop with a read error (End of file).", **_loc(doc, line))


def _file_names(doc: InDocument, d: DiagnosticList) -> None:
    """Nombres de fichero del .in que penhmain no encontraría aunque el fichero esté (0.16.3):

    * GEOMFN, MFNAME, IPSFN, EPROF y RESUME se leen con (A20) desde la columna 8 y se abren tal cual: un blanco
      delante es parte del nombre (penhmain crea un fichero vacío con ese nombre y se para; con RESUME no encuentra
      el volcado, empieza desde cero y sobrescribe los resultados anteriores);
    * con tildes o eñes: el .in va en Latin-1 y un penhmain de Linux o de macOS (también con WSL) busca esos bytes,
      pero en el disco el nombre va en UTF-8 (uno de Windows sí lo encuentra: es un aviso).
    """
    from .simfolder import lead_problem

    m = doc.model
    names: list[tuple[str, str, object]] = []  # (palabra clave, nombre tal como lo lee penhmain, línea)
    if m.geomfn.strip():
        names.append(("GEOMFN", m.geomfn, doc.first("GEOMFN")))
    names += [("MFNAME", mat.fname, mat.line) for mat in m.materials if mat.fname.strip()]
    if m.source.psf:
        names += [("IPSFN", ln.text, ln) for ln in doc.find("IPSFN ") if ln.text.strip()]
    names += [("EPROF", ln.text, ln) for ln in doc.find("EPROF ") if ln.text.strip()]
    res = doc.first("RESUME")
    if res is not None and res.text.strip():
        names.append(("RESUME", res.text, res))
    for kw, raw, line in names:
        prob = lead_problem(kw, raw)
        if not prob:
            continue
        text = prob[:1].upper() + prob[1:] + "."
        if kw == "RESUME":  # penhmain no se para: empieza desde cero y sobrescribe los resultados anteriores
            d.warning(text[:-1] + " (penhmain would not continue the saved simulation: it would start from scratch and "
                      "overwrite the previous results).", **_loc(doc, line))
        else:
            d.error(text, **_loc(doc, line))
    nuc = doc.first("SRNUCL")
    if m.source.radioactive and nuc is not None and m.source.nuclide.strip():
        names.append(("SRNUCL", m.source.nuclide, nuc))
    for kw, raw, line in names:
        name = raw.strip()
        if not name.isascii():
            d.warning(f"“{name}” ({kw}) has non-ASCII characters (accents, ñ…): the .in is saved in Latin-1 and a "
                      "penhmain on Linux or macOS (also with WSL, on Windows) would look for another name and not find "
                      "the file, whose name is stored in UTF-8 on the disk (a penhmain on Windows does find it). Use a "
                      "name with ASCII characters only.", **_loc(doc, line))


def _check_energy_and_angles(doc: InDocument, d: DiagnosticList) -> None:
    src = doc.model.source
    if src.spectrum and len(src.spectrum) < 2:
        d.error("The spectrum needs at least two SPECTR lines (the last one with P<0).", code=3040,
                fortran_reason="The source energy spectrum is not defined.", **_loc(doc, doc.first("SPECTR")))
    if src.lines and len(src.lines) < 2:
        d.error("A spectrum of discrete lines needs at least two SLINES lines.", code=3041,
                fortran_reason="The source energy spectrum is not defined.", **_loc(doc, doc.first("SLINES")))
    if len(src.spectrum) >= 2 or len(src.lines) >= 2:
        from .sections import analyze_spectrum

        kw = "SPECTR" if src.spectrum else "SLINES"
        info = analyze_spectrum(src.spectrum or src.lines, lines=not src.spectrum)
        lines = doc.find(kw)
        for prob in info.problems:
            target = lines[0]
            if "same energy" in prob or "misma energía" in prob:  # the second line with that energy
                seen: set[float] = set()
                for ln in lines:
                    e = float(ln.values[0]) if ln.values else None
                    if e in seen:
                        target = ln
                        break
                    seen.add(e)
            d.warning(prob, **_loc(doc, target))
    se = doc.first("SENERG")
    if se is not None and se.values and not src.spectrum and not src.lines:
        v = float(se.values[0])
        if v < 50.0:  # penhmain.f: IF(SE0.LT.50.0D0) SE0=1.0D9, sin decir nada
            d.warning(f"SENERG = {v:g} eV: below 50 eV penhmain simulates particles of 1 GeV. Energies in the .in are "
                      "in eV (15 MeV is written 15e6; in the Source panel, “15 MeV”).", **_loc(doc, se))
    emax = source_energy_max(doc)
    if emax is not None:
        eline = doc.first("SENERG") or doc.first("SPECTR") or doc.first("SLINES")
        if 0 < src.kparp < 4 and emax < 50.0:
            d.error("The source energy is less than 50 eV.", code=3042,
                    fortran_reason="The energy EPMAX is too small.", **_loc(doc, eline))
        if src.kparp > 3 and emax < 1.0e5:
            d.error("For protons and alphas the energy must be at least 100 keV.", code=3043,
                    fortran_reason="The energy EHMAX is too small.", **_loc(doc, eline))
    kind, ang = src.angular()
    if kind == "cone" and src.cone is not None:
        th, ph, al = src.cone
        ln = doc.first("SCONE")
        if th < -1e-9 or th - 180.0 > 1e-9:
            d.error("SCONE: θ must be between 0 and 180°.", code=3044,
                    fortran_reason="THETA must be between 0 and 180 deg", **_loc(doc, ln))
        elif ph < -1e-9 or ph - 360.0 > 1e-9:
            d.error("SCONE: φ must be between 0 and 360°.", code=3045,
                    fortran_reason="PHI must be between 0 and 360 deg", **_loc(doc, ln))
        elif al < -1e-9 or al - 180.0 > 1e-9:
            d.error("SCONE: α must be between 0 and 180°.", code=3046,
                    fortran_reason="ALPHA must be between 0 and 180 deg", **_loc(doc, ln))
    elif kind == "rect":
        thl, thu, phl, phu = ang
        ln = doc.first("SRECTA")
        if min(thl, thu) < -1e-9 or max(thl, thu) - 180.0 > 1e-9:
            d.error("SRECTA: θ must be between 0 and 180°.", code=3047,
                    fortran_reason="THETA must be between 0 and 180 deg", **_loc(doc, ln))
        elif min(phl, phu) < -1e-9 or max(phl, phu) - 360.0 > 1e-9:
            d.error("SRECTA: φ must be between 0 and 360°.", code=3048,
                    fortran_reason="PHI must be between 0 and 360 deg", **_loc(doc, ln))
    if src.cone is not None and src.rect is not None:
        d.warning("There are SCONE and SRECTA lines: penhmain uses SCONE and ignores SRECTA.",
                  **_loc(doc, doc.first("SRECTA")))


def _check_nuclide(doc: InDocument, folder: Path, d: DiagnosticList, database: Path | None = None) -> None:
    """Fuente radiactiva: PENNUC0 lee el .nuc (con sus límites) y los ficheros de relajación atómica de la carpeta
    en la que se ejecuta penhmain; si algo falla, SOURCE0 se detiene (IRETRN 3120).

    Con ``database`` (la base de datos de penhan), el .nuc que no está en la carpeta pero sí en su ``nucleide-files``
    no es un error (0.22.0): «Run penhmain…» y «Prepare simulation folder…» lo copian, como los ENDF (hasta 0.21.0
    era un error que no dejaba ejecutar sin marcar «aunque ARGUS vea errores»). Se comprueba el de la base de datos.
    """
    from .simcheck import read_nuclide

    src = doc.model.source
    where = _loc(doc, doc.first("SRNUCL"))
    reason = "SOURCE0: PENNUC initialisation failed."
    path = folder / src.nuclide
    copies = "“Run penhmain…” and File → “Prepare simulation folder…” copy"
    if not path.is_file():
        stock = _database_file(database, "nucleide-files", src.nuclide)
        if stock is None:
            hint = (" Choose one of the nuclide files of the penhan database in the Source section, or copy the file "
                    "to the folder." if database is not None else
                    " Copy it there, or set the penhan folder (Options → “penhan programs…”): ARGUS then copies it "
                    "from its database.")
            d.error(f"The nucleide data file '{src.nuclide}' is not in the folder: penhmain cannot initialize the "
                    "radioactive source." + hint, code=3120, fortran_reason=reason, **where)
            return
        d.info(f"The nucleide data file '{src.nuclide}' is not in the folder yet: it is in the penhan database, and "
               f"{copies} it.", **where)
        path = stock
    _emax, why = read_nuclide(path)
    if why:
        d.error(f"The nucleide data file '{src.nuclide}' {why}: penhmain cannot initialize the radioactive source.",
                code=3120, fortran_reason=reason, **where)
    missing = [f for f in ("pdatconf.p14", "pdrelax.p11") if not (folder / f).is_file()]
    if missing:
        text = ("The radioactive source needs " + " and ".join(missing) + " in the folder where penhmain runs "
                "(without them it stops at the start, IRETRN 3120). They are in penhan/database/pdfiles; "
                f"{copies} them.")
        if all(_database_file(database, "pdfiles", f) is not None for f in missing):
            d.info(text, **where)  # (ARGUS has them at hand: they are copied when it runs)
        else:
            d.warning(text, **where)


def _database_file(database: Path | None, sub: str, name: str) -> Path | None:
    """``name`` en la subcarpeta ``sub`` de la base de datos de penhan (sin distinguir mayúsculas, como lo encuentra
    quien lo copia en Windows), o None."""
    if database is None or not name or not name.strip():
        return None
    folder = Path(database) / sub
    p = folder / name.strip()
    try:
        if p.is_file():
            return p
        low = name.strip().casefold()
        for q in folder.iterdir():
            if q.name.casefold() == low and q.is_file():
                return q
    except OSError:
        return None
    return None
