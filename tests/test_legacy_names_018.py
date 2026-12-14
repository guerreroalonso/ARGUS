"""0.18.0 (ADR-027): the interface and the files that ARGUS writes are in English. What ARGUS 0.17 wrote with
Spanish names or texts is still read: the user's custom materials, the composition comments of the .in, spectrum
files, shower simulations and their cuts, the run scripts and their logs, the results saved before running again,
parallel runs and campaigns, the descriptions of CT tissues and of PENELOPE materials, and the saved time unit."""

from __future__ import annotations

import json
import types

import pytest


def test_custom_materials_of_017_are_read_and_left_as_they_are(tmp_path):
    from argus.penhan import library as lib

    old = tmp_path / lib.LEGACY_FILE_NAME
    old.write_text(json.dumps({"kind": "argus-materiales-personalizados", "version": 1, "materials": [
        {"name": "PMMA casero", "elements": [[1, 8], [6, 5], [8, 2]], "by": "atomos", "density": 1.19,
         "i_mode": "argus", "i_value": None, "modified": "2026-10-01 10:00"}]}), encoding="utf-8")
    before = old.read_bytes()
    library = lib.Library(tmp_path / lib.FILE_NAME)
    assert library.names() == ["PMMA casero"] and not library.problems and library.unreadable is None
    m = library.find("PMMA casero")
    assert m.composition.by == lib.BY_ATOMS and m.composition.density == pytest.approx(1.19)
    library.save()
    new = json.loads((tmp_path / lib.FILE_NAME).read_text(encoding="utf-8"))
    assert new["kind"] == lib.KIND and [d["name"] for d in new["materials"]] == ["PMMA casero"]
    assert old.read_bytes() == before  # the file of 0.17 is not touched
    # A file exported by 0.17 is imported too.
    items, problems = lib.read_file(old)
    assert [i.name for i in items] == ["PMMA casero"] and not problems


def test_composition_comments_of_017_are_read():
    from argus.penhan.composition import BY_ATOMS, BY_MASS, I_ARGUS, I_PENELOPE, I_VALUE, Composition

    c = Composition.from_comment_bodies(["composicion por atomos; densidad 1.19 g/cm3; I segun ARGUS", "H 8 C 5 O 2"])
    assert (c.by, c.density, c.i_mode) == (BY_ATOMS, pytest.approx(1.19), I_ARGUS)
    c = Composition.from_comment_bodies(["composición por masa; densidad 2.7 g/cm3; I según PENELOPE", "Al 1"])
    assert (c.by, c.i_mode) == (BY_MASS, I_PENELOPE)
    c = Composition.from_comment_bodies(["composicion por atomos; densidad 1 g/cm3; I 75 eV", "H 2 O 1"])
    assert (c.i_mode, c.i_value) == (I_VALUE, pytest.approx(75.0))
    # What 0.18.0 writes, and reads back.
    assert c.header_text() == "composition by atoms; density 1 g/cm3; I 75 eV"
    again = Composition.from_comment_bodies([c.header_text(), "H 2 O 1"])
    assert (again.by, again.density, again.i_mode, again.i_value) == (c.by, c.density, c.i_mode, c.i_value)


@pytest.mark.parametrize("lines", [True, False])
def test_spectrum_files_of_017_read_as_those_of_018(lines):
    from argus.penhan import spectrum_file as sf

    rows = [(1e6, 0.5), (2e6, 0.5)] if lines else [(1e5, 0.3), (2e5, 0.7), (3e5, -1.0)]
    unit = "MeV" if lines else "keV"
    old = ("# Espectro de la fuente para penhmain (ARGUS)\n"
           f"# unidad: {unit}\n"
           f"# tipo: {'líneas' if lines else 'continuo'}\n"
           "# energía: " + ("la de cada línea" if lines else
                            "borde inferior de cada intervalo (la última fila es la energía máxima)") + "\n"
           "# valor: probabilidad\n"
           f"# E ({unit})\tP\n"
           + "".join(f"{e / (1e6 if lines else 1e3):g}\t{p:g}\n" for e, p in rows))
    new = sf.format_spectrum(rows, lines, unit=unit)
    assert new.startswith("# Source energy spectrum for penhmain (ARGUS)\n") and "# unit: " in new
    got = []
    for text in (old, new):
        d = sf.parse_table_text(text, "spectrum.txt")
        c = sf.convert(d, sf.default_options(d))
        got.append((d.unit, d.kind, d.value, c.lines, c.rows, c.error))
    assert got[0] == got[1]
    assert got[0][3] is lines and got[0][5] is None


def _manifest(case: str) -> dict:
    return {"argus": 1, "kind": "cascada", "version": 2, "case": case, "signature": "x", "showers": 10,
            "per_run": 10, "cap": None, "penhmain": "penhmain.x", "created": 1.0,
            "runs": [{"folder": "run-01", "showers": 10, "seeds": [1, 1], "groups": 10}]}


def test_shower_simulations_of_017_are_found(tmp_path):
    from argus.penhan import cascade as cs

    old = tmp_path / "cascada"
    old.mkdir()
    (old / "argus-cascada.json").write_text(json.dumps(_manifest("caso.in")), encoding="utf-8")
    new = tmp_path / "showers-2"
    new.mkdir()
    (new / cs.MANIFEST).write_text(json.dumps({**_manifest("caso.in"), "created": 2.0}), encoding="utf-8")
    found = cs.find_cascades(tmp_path, "caso.in")
    assert [i.path.name for i in found] == ["showers-2", "cascada"]
    assert cs.read_manifest(old).runs[0].folder == "run-01"
    # The new ones go to «showers», whatever is there from 0.17.
    assert cs.new_cascade_folder(tmp_path).name == "showers"


def test_cuts_and_launcher_output_of_017_are_read(tmp_path):
    from argus.penhan import cascade as cs
    from argus.results.shower import CUTS_FILE, LEGACY_CUTS_FILES, cuts_path

    assert cuts_path(tmp_path).name == CUTS_FILE  # nothing yet: the new name
    (tmp_path / LEGACY_CUTS_FILES[0]).write_text("{}", encoding="utf-8")
    assert cuts_path(tmp_path).name == "argus-cortes.json"
    (tmp_path / CUTS_FILE).write_text("{}", encoding="utf-8")
    assert cuts_path(tmp_path).name == CUTS_FILE
    run = tmp_path / "run-01"
    run.mkdir()
    (run / "argus-lanzador.out").write_text("sh: 1: ./penhmain.x: Permission denied\n", encoding="utf-8")
    assert "Permission denied" in cs._launch_log(run)
    (run / cs.LAUNCH_LOG).write_text("new\n", encoding="utf-8", newline="")  # (as sh writes it, also on Windows)
    assert cs._launch_log(run) == "new\n"
    assert cs.LAUNCH_LOG == "argus-launcher.out" and cs.CUT_PREFIX == "argus-cut-"


def test_run_scripts_logs_and_previous_results_of_017(tmp_path):
    from argus.penhan import run as rn
    from argus.results.folder import log_error

    old = tmp_path / "argus-ejecutar.sh"
    old.write_text("#!/bin/sh\n# Generado por ARGUS: ejecuta penhmain\n", encoding="utf-8")
    new = tmp_path / "argus-run.sh"
    new.write_text(rn.launcher_text("sh", "caso.in", "penhmain.x"), encoding="utf-8")
    other = tmp_path / "argus-run-mine.sh"
    other.write_text("#!/bin/sh\necho mine\n", encoding="utf-8")
    assert rn.is_launcher(old) and rn.is_launcher(new) and not rn.is_launcher(other)
    assert rn.LAUNCHER_MARK in new.read_text(encoding="utf-8")
    # The exit-code mark of the scripts of 0.17 in penhmain.out.
    old_mark = "ARGUS: penhmain ha terminado con el codigo de salida"
    assert log_error(f"...\n{old_mark} 2\n") == "penhmain ended with exit code 2"
    assert log_error(f"...\n{rn.ERROR_MARK} 3\n") == "penhmain ended with exit code 3"
    # Results saved by 0.17 before running again («anterior-…» with «argus-anterior.txt»), and by 0.18.0.
    prev = tmp_path / "anterior-2026-10-01_10-00-00"
    prev.mkdir()
    (prev / "argus-anterior.txt").write_text("Resultados de una simulación anterior\r\n", encoding="utf-8")
    assert rn.is_stash(prev)
    (tmp_path / "penhmain-res.dat").write_text("x", encoding="utf-8")
    dest = rn.stash_outputs(tmp_path, [tmp_path / "penhmain-res.dat"])
    assert dest.name.startswith(rn.STASH_PREFIX) and (dest / rn.STASH_NOTE).is_file() and rn.is_stash(dest)
    assert rn.STASH_NOTE == "argus-previous.txt"


@pytest.mark.parametrize("old_name,kind", [("argus-paralelo.json", "paralelo"), ("argus-campana.json", "campana")])
def test_parallel_runs_and_campaigns_of_017_are_recognized(tmp_path, old_name, kind):
    from argus.results.folder import ResultsFolder

    (tmp_path / old_name).write_text(json.dumps({"argus": 1, "kind": kind, "input": "caso.in", "runs": []}),
                                     encoding="utf-8")
    f = ResultsFolder(tmp_path)
    assert f.manifest is not None and f.manifest["kind"] == kind
    assert f.is_campaign == (kind == "campana")


def test_ct_tissue_descriptions_of_017_are_recognized():
    from argus.penhan.materials import _is_ct_tissue, listed_number

    tissue = types.SimpleNamespace(name="Soft tissue", mat_file="ct_soft.mat")
    for description in ("Soft tissue (CT)", "Soft tissue (TAC)"):
        row = types.SimpleNamespace(description=description, fname="ct_soft.mat")
        assert _is_ct_tissue(row, tissue, True)
    assert not _is_ct_tissue(types.SimpleNamespace(description="Water", fname="ct_soft.mat"), tissue, True)
    # The name of a PENELOPE material as written by 0.16-0.17 (Spanish) and by 0.18.0.
    assert listed_number("Agua líquida (PENELOPE 278)") == 278 == listed_number("Water, liquid (PENELOPE 278)")


def test_spanish_material_names_are_still_search_words():
    from argus.penhan.material_names import penelope_entries, penelope_label, search

    mlist = [(278, "WATER, LIQUID"), (104, "AIR, DRY (NEAR SEA LEVEL)"), (82, "LEAD")]
    entries = penelope_entries(mlist)
    assert penelope_label((278, "WATER, LIQUID")).endswith("(PENELOPE 278)")
    for query, number in (("agua", 278), ("aire", 104), ("plomo", 82), ("water", 278)):
        found = search(entries, query)
        assert found and found[0].number == number, query


@pytest.mark.gui
def test_time_unit_saved_by_017_is_understood(qtbot, tmp_path):
    from PySide6.QtCore import QSettings

    from argus.ui.sim_widgets import TIME_UNIT_KEY, DurationEdit

    s = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    for old, new in (("semanas", "weeks"), ("días", "days"), ("h", "h")):
        s.setValue(TIME_UNIT_KEY, old)
        w = DurationEdit(settings=s)
        qtbot.addWidget(w)
        assert w.unit.currentText() == new
