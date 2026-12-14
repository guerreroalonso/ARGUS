"""Textos de la revisión 0.13.1: números como en el resto de la interfaz (coma decimal, millares, «2e9»), plurales
de verdad en vez de «fichero(s)», siglas que no se pasan a minúsculas y lo que falta de simular con TIME.

0.18.0 (ADR-027): the interface is in English, with a decimal point and thousands separated by commas ("2,259")."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from argus.core.numfmt import fmt_count, fmt_energy, fmt_int, lower_first, plural, plural_word
from argus.penhan import sections as sc
from argus.penhan.inputfile import parse_in_text
from argus.results.folder import ResultsFolder
from argus.results.summary import read_summary

RES = Path(__file__).parent / "corpus" / "resultados"


def test_counts_and_energies():
    assert fmt_count(20000) == "20,000" and fmt_count(1500) == "1,500" and fmt_count(2e9) == "2e9"
    assert fmt_count(1.5e10) == "1.5e10" and fmt_count(0) == "0" and fmt_count(2.5) == "2.5"
    assert fmt_int(2259) == "2,259" and fmt_int(259) == "259" and fmt_int(-12500) == "-12,500"
    assert fmt_energy(661657.0) == "661.657 keV" and fmt_energy(50.0) == "50 eV" and fmt_energy(1.4e8) == "140 MeV"
    assert lower_first("Dump file (RESUME)") == "dump file (RESUME)" and lower_first("CT (voxels)") == "CT (voxels)"
    assert lower_first("Material") == "material" and lower_first("ENDF data") == "ENDF data"
    assert plural(1, "body") == "1 body" and plural(2259, "body") == "2,259 bodies"
    assert plural(0, "file") == "0 files" and plural_word(2, "batch") == "batches"


def test_check_messages_use_the_decimal_point():
    """«C1 = 0.25 está fuera de [0, 0,2]: penhmain usa 0.2» mezclaba punto y coma en la misma frase (0.18.0: todo con
    punto decimal)."""
    from argus.penhan.validate import validate_case

    text = (RES / "caja" / "caja.in").read_text("latin-1").replace(
        "MSIMPA 1e4 1e3 1e4 0.05 0.05 1e4 1e3", "MSIMPA 1e4 1e3 1e4 0.25 0.05 1e4 1e3", 1)
    doc = parse_in_text(text, str(RES / "caja" / "caja.in"))
    msgs = [d.message for d in validate_case(doc, None, RES / "caja")]
    assert any("C1 = 0.25 is outside [0, 0.2]: penhmain uses 0.2." in m for m in msgs), msgs


def test_real_plurals():
    from argus.penhan import simfolder
    from argus.penhan.spectrum_file import convert, default_options, parse_table_text

    plan = simfolder.SimPlan(dest=Path("/tmp/x"))
    assert "0 files copied, 0 already there." in simfolder.summary(plan)
    item = simfolder.Item("ct", "tac.ct", None, required=True, status="copied")
    plan.items.append(item)
    plan.items.append(simfolder.Item("geo", "a.geo", None, required=True, status="same"))
    assert "1 file copied, 1 already there." in simfolder.summary(plan)
    data = parse_table_text("1e6 1\n2e6 -1\n3e6 1\n")
    conv = convert(data, default_options(data))
    assert not any("(s)" in n or "(es)" in n for n in conv.notes), conv.notes


def test_what_is_left_counts_the_time_limit(tmp_path):
    """Con TIME, lo que falta es lo que queda de ese tiempo si acaba antes que NSIMSH (antes, «faltan unos 3 días»
    con TIME de una hora)."""
    d = tmp_path / "caso"
    shutil.copytree(RES / "caja", d)
    (d / "penhmain.dat").unlink()
    (d / "run.log").unlink()
    s = read_summary(d / "penhmain-res.dat")
    text = (d / "caja.in").read_text("latin-1")
    lines = [ln for ln in text.splitlines() if not ln.startswith(("NSIMSH", "TIME", "DUMPP"))]
    lines.append("NSIMSH 1e9")
    lines.append(f"TIME   {s.time_total + 120:.6g}")
    (d / "caja.in").write_text("\n".join(lines) + "\n", encoding="latin-1")
    now = time.time()
    for f in d.iterdir():
        if f.is_file():
            f.touch()  # recién escrito: sigue simulando
    st = ResultsFolder(d).state(now)
    assert st.status == "simulando" and st.eta == pytest.approx(120, abs=1.0), st.text
    assert "about 2 min left" in st.text and "of 1e9" in st.text and "e+" not in st.text


def test_dose_status_texts():
    from argus.penhan import goals as gl

    doc = parse_in_text("TITLE  t\nGRIDZ  0 10.5 100\nGRIDR  2.5 25\n", "t.in")
    assert gl.status(doc, "dosis-cilindro") == "r up to 2.5 cm, z from 0 to 10.5 cm"
    assert sc.dose_grid(doc).kind == "cylinder"
