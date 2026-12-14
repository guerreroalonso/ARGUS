"""Fichero de entrada nuevo para una geometría (plantilla de penhmain-layout.in)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .inputfile import InDocument, InLine, format_line, parse_in_text
from .keywords import SPEC

# Parámetros de simulación de partida (los del caso de protones del usuario,
# 100Mev15-174/maniqui.in); se pueden cambiar en el .in.
MSIMPA_DEFAULT = [10e3, 2e3, 10e3, 0.10, 0.10, 2e3, 2e3]
MSIMPH_DEFAULT = [1e5, 1e5, 1e5, 0.05, 0.05, 2e3]
MSIMPN_DEFAULT = [1.0, 500.0]


def msimpa_for(kparp: int, energy: float | None) -> list[float]:
    """Los MSIMPA de partida para una fuente de partículas ``kparp`` de energía ``energy`` (eV): los de siempre
    (``MSIMPA_DEFAULT``), salvo si la energía de absorción de la partícula primaria pasa de la vigésima parte de la
    de la fuente (0.22.0: un .in nuevo para electrones de 10 keV los absorbía nada más salir, con EABS = 10 keV, y
    penhmain no simulaba nada). Entonces las tres energías de absorción y los cortes WCC y WCR son un 1 % de la
    energía de la fuente (una cifra, como poco 50 eV: el mínimo de PENELOPE), sin subir ninguna."""
    out = list(MSIMPA_DEFAULT)
    if energy is None or int(kparp) not in (1, 2, 3) or not energy > 0:
        return out  # (protones, alfas y fuentes radiactivas: los de siempre)
    if out[int(kparp) - 1] <= float(energy) / 20.0:
        return out
    low = max(50.0, float(f"{float(energy) / 100.0:.1g}"))
    for i in (0, 1, 2, 5, 6):
        out[i] = min(out[i], low)
    return out


def _line(kw: str, values: Sequence | None = None, text: str = "") -> str:
    spec = SPEC[kw.ljust(6)]
    ln = InLine(kw=spec.kw, values=list(values or []), text=text, comment=spec.comment)
    return format_line(ln)


def source_lines(kparp: int, energy: float, position: Sequence[float], nuclide: str | None = None) -> list[str]:
    """Las líneas de la fuente de un .in nuevo. Una fuente radiactiva (``kparp`` 0) lleva ``SKPAR 0`` y, justo detrás,
    su ``SRNUCL`` (sin ella penhmain se para con IRETRN 3003 y la fuente no se puede leer: hasta 0.21.0 el creador
    escribía ``SKPAR 0`` con ``SENERG``); no lleva energía ni dirección (penhmain no las usa: cada desintegración
    emite en todas direcciones). Las demás, su energía y un haz lápiz hacia +z."""
    from .source_edit import DEFAULT_NUCLIDE

    if int(kparp) == 0:
        return [
            _line("SKPAR", [0]),
            _line("SRNUCL", text=(nuclide or DEFAULT_NUCLIDE).strip() or DEFAULT_NUCLIDE),
            _line("SPOSIT", list(position)),
        ]
    return [
        _line("SKPAR", [kparp]),
        _line("SENERG", [energy]),
        _line("SPOSIT", list(position)),
        _line("SCONE", [0.0, 0.0, 0.0]),
    ]


def new_input_text(geomfn: str, materials: Sequence[str], *, title: str | None = None, kparp: int = 4,
                   energy: float = 100e6, position: Sequence[float] = (0.0, 0.0, 0.0),
                   parinp: Mapping[int, float] | None = None, newline: str = "\r\n",
                   nuclide: str | None = None) -> str:
    """Texto de un .in mínimo y válido para ``geomfn``.

    ``materials``: nombres de los ficheros .mat, en el orden de los números de
    material de la geometría (MFNAME N corresponde al material N).
    ``parinp``: valores PARINP que necesita la geometría ({índice: valor}).
    ``nuclide``: el fichero .nuc de una fuente radiactiva (``kparp`` 0).
    """
    title = (title or f"ARGUS case for {geomfn}")[:65]
    out = [
        f"TITLE  {title}",
        "       .",
        "       >>>>>>>> Source definition.",
        *source_lines(kparp, energy, position, nuclide),
        "       .",
        "       >>>>>>>> Material data and simulation parameters.",
    ]
    msimpa = msimpa_for(kparp, energy)
    for name in materials or ["material1.mat"]:
        out += [
            _line("MFNAME", text=name),
            _line("MSIMPA", msimpa),
            _line("MSIMPH", MSIMPH_DEFAULT),
            _line("MSIMPN", MSIMPN_DEFAULT),
        ]
    out += [
        "       .",
        "       >>>>>>>> Geometry and local simulation parameters.",
        _line("GEOMFN", text=geomfn),
        *(_line("PARINP", [int(i), float(v)]) for i, v in sorted((parinp or {}).items())),
        "       .",
        "       >>>>>>>> Job properties.",
        _line("NSIMSH", [1.0e6]),
        _line("TIME", [1.0e9]),
    ]
    return newline.join(out) + newline


def new_input_document(geomfn: str, materials: Sequence[str], path: str | None = None, **kw) -> InDocument:
    return parse_in_text(new_input_text(geomfn, materials, **kw), path)


# ---------------------------------------------------------------------------------------------------------------------
# A .in from scratch, and the rest when its geometry is chosen (0.21.0, ADR-030)
# ---------------------------------------------------------------------------------------------------------------------

SECTION_HEADERS = {  # the comment lines of penhmain-layout.in that open each section (and ARGUS writes)
    "MFNAME": ">>>>>>>> Material data and simulation parameters.",
    "GEOMFN": ">>>>>>>> Geometry and local simulation parameters.",
}


def scratch_input_text(*, title: str = "New simulation", kparp: int = 1, energy: float = 1.0e6,
                       newline: str = "\r\n", nuclide: str | None = None) -> str:
    """A .in without geometry or materials yet (they are added when the geometry is chosen: ``complete_for_geometry``):
    the title, a source at the origin (along +z; a radioactive source, with its SRNUCL line: ``source_lines``) and
    the job. penhmain does not read it yet (it needs MFNAME and GEOMFN)."""
    out = [
        f"TITLE  {title[:65]}",
        "       .",
        "       >>>>>>>> Source definition.",
        *source_lines(kparp, energy, [0.0, 0.0, 0.0], nuclide),
        "       .",
        "       >>>>>>>> Job properties.",
        _line("NSIMSH", [1.0e6]),
        _line("TIME", [1.0e9]),
    ]
    return newline.join(out) + newline


def scratch_input_document(path: str | None = None, **kw) -> InDocument:
    return parse_in_text(scratch_input_text(**kw), path)


def _block_with_header(doc: InDocument, keyword: str, lines: list[InLine]) -> None:
    """Inserts ``lines`` where penhmain reads ``keyword``, after the header comment of its section."""
    head = [InLine(kw=" " * 6, text=".", modified=True),
            InLine(kw=" " * 6, text=SECTION_HEADERS[keyword], modified=True)]
    doc.insert_lines(doc._insert_index(keyword), head + lines)


def complete_for_geometry(doc: InDocument, geomfn: str, nmat: int, parinp: Mapping[int, float] | None = None,
                          names: Mapping[int, tuple[str, str]] | None = None) -> list[str]:
    """What the .in needs for the geometry ``geomfn`` (the name penhmain opens, in the folder of the .in): its GEOMFN
    line, a material (MFNAME with its MSIMPA, MSIMPH and MSIMPN) for each material number of the geometry that has
    none (``names``: {number: (.mat file, description)}, for the tissues of a CT) and the PARINP values it uses that
    are missing. Nothing that is already there is changed. Returns what was added, in words."""
    from . import sections as sc
    from .materials import MFNAME_COMMENT, description_comment, set_material

    notes: list[str] = []
    names = dict(names or {})
    # Los parámetros de los materiales nuevos, según la fuente que ya tiene el .in (``msimpa_for``).
    src = doc.model.source
    pts = src.spectrum or src.lines
    energy = max((e for e, _p in pts), default=src.energy) if not (src.radioactive or src.from_psf) else None
    msimpa = msimpa_for(src.kparp, energy)
    line = doc.first("GEOMFN")
    old = line.text.strip() if line is not None else ""
    if line is None:
        _block_with_header(doc, "GEOMFN", [InLine(kw="GEOMFN", text=geomfn, comment=SPEC["GEOMFN"].comment,
                                                  modified=True)])
    elif old != geomfn:
        doc.set("GEOMFN", text=geomfn)
    if old != geomfn:
        notes.append(f"GEOMFN {geomfn}")
    start = len(doc.find("MFNAME"))
    if start == 0 and nmat >= 1:
        fname, desc = names.get(1, ("material1.mat", ""))
        block = [InLine(kw="MFNAME", text=fname, comment=description_comment(desc) if desc else MFNAME_COMMENT,
                        modified=True)]
        for kw, vals in (("MSIMPA", msimpa), ("MSIMPH", MSIMPH_DEFAULT), ("MSIMPN", MSIMPN_DEFAULT)):
            block.append(InLine(kw=kw.ljust(6), values=list(vals), comment=SPEC[kw.ljust(6)].comment, modified=True))
        _block_with_header(doc, "MFNAME", block)
    for n in range(len(doc.find("MFNAME")) + 1, nmat + 1):
        fname, desc = names.get(n, (f"material{n}.mat", ""))
        set_material(doc, n, fname=fname, description=desc or None)  # (with the parameters of the one before)
    added = len(doc.find("MFNAME")) - start
    if added > 0:
        notes.append(f"{added} material{'s' if added != 1 else ''} (MFNAME)")
    if parinp:
        values = sc.parinp(doc)
        missing = {int(i): float(v) for i, v in parinp.items() if int(i) not in values}
        if missing:
            values.update(missing)
            sc.set_parinp(doc, values)
            notes.append("PARINP " + ", ".join(str(i) for i in sorted(missing)))
    return notes
