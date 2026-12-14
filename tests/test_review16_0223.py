"""0.22.3 (ADR-034): use a .mat file the user already has, instead of generating it with penhmat.

Rafael (2026-12-13): «cuando seleccionas el material, que te diga si generarlo o abrirlo de uno ya existente, en el
recuadro de abajo a la izquierda y en el resto de sitios que sea necesario: mucha gente tiene su archivo de material de
hace años y simplemente quiere vincularlo con el de la simulación». Each test fails with 0.22.2 (there was no way to
use an existing .mat file from ARGUS, and a .mat of PENELOPE 2014 in the folder of the .in was not reported). (This
module does not import the other test modules: it runs in the public repository.)
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

import numpy as np
import pytest

from argus.penhan.inputfile import parse_in_text
from argus.penhan.mat_link import MAX_NAME, apply_link, free_name, material_name, plan_link
from argus.penhan.materials import materials_table, read_mat_header

MLIST = [(104, "Air, dry (near sea level)"), (224, "Polymethyl methacrilate (lucite, perspex, plexiglass)"),
         (278, "Water, liquid")]

IN = """TITLE  Prueba de ARGUS 0.22.3: un .mat que ya se tiene
SKPAR  1              [Primary particles: 1=e-, 2=ph, 3=e+, 4=h, 5=a]
SENERG 10E6             [Initial energy (monoenergetic sources only)]
SPOSIT 0 0 -20                            [Coordinates of the source]
SCONE  0 0 0                            [Conical beam; angles in deg]
MFNAME agua.mat                         [Agua líquida (PENELOPE 278)]
MSIMPA 1E5 1E4 1E5 0.05 0.05 1E5 1E4        [EABS(1:3),C1,C2,WCC,WCR]
MFNAME aire.mat                            [Aire seco (PENELOPE 104)]
MSIMPA 1E5 1E4 1E5 0.1 0.1 1E5 1E4          [EABS(1:3),C1,C2,WCC,WCR]
GEOMFN esferas.geo                    [Geometry file, up to 20 chars]
NSIMSH 1e5                      [Desired number of simulated showers]
"""

SEP = "0" * 64
GEO = "\n".join([
    "Dos esferas: agua dentro de aire (prueba de ARGUS 0.22.3)", SEP,
    "SURFACE (  S1)   Esfera de 5 cm", "INDICES=( 1, 1, 1, 0,-1)",
    "X-SCALE=(+5.000000000000000E+00,   0)", "Y-SCALE=(+5.000000000000000E+00,   0)",
    "Z-SCALE=(+5.000000000000000E+00,   0)", SEP,
    "SURFACE (  S2)   Esfera de 10 cm", "INDICES=( 1, 1, 1, 0,-1)",
    "X-SCALE=(+1.000000000000000E+01,   0)", "Y-SCALE=(+1.000000000000000E+01,   0)",
    "Z-SCALE=(+1.000000000000000E+01,   0)", SEP,
    "BODY    (   1)   Agua", "MATERIAL(   1)", "SURFACE (  S1), SIDE POINTER=(-1)", SEP,
    "BODY    (   2)   Aire", "MATERIAL(   2)", "SURFACE (  S2), SIDE POINTER=(-1)", "BODY    (   1)", SEP,
    "END      0000000000000000000000000000000000000000000000000000000", ""])


def _mat(path: Path, name: str, pid: int | None, density: float, *, year: int = 2018,
         isotopes: tuple[tuple[str, int, float], ...] = (), nuclear: bool = True) -> Path:
    """A material data file with what ARGUS reads of it: its first line, the material, the density and the list of
    ENDF files at the end (``nuclear=False``: without it, as one not generated with penhmat)."""
    lines = [f" PENELOPE (v. {year})  Material data file ...............",
             f" Material: {name}" + (f"  ({pid})" if pid else ""), f" Mass density = {density:.8E} g/cm**3",
             " Number of elements in the molecule =  2", " ..."]
    if nuclear:
        lines.append(f" *** ENDF filenames and abundances of isotopes,  NISOT = {len(isotopes):3d}")
        lines += [f" {f} {iza} {ab:.6E}" for f, iza, ab in isotopes]
        lines.append("   0 = NALPHA")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="latin-1")
    return path


def _air(path: Path, **kw) -> Path:
    return _mat(path, "AIR, DRY (NEAR SEA LEVEL)", 104, 1.20479e-3, **kw)


# ---------------------------------------------------------------------------------------------------------------------
# What is done with the file (argus.penhan.mat_link)
# ---------------------------------------------------------------------------------------------------------------------


def test_an_existing_mat_is_copied_with_its_name_and_named_after_its_header(tmp_path):
    src = _air(tmp_path / "mis_materiales" / "aire_lab_2019.mat")
    case = tmp_path / "caso"
    case.mkdir()
    link = plan_link(src, case, {"agua.mat"}, mlist=MLIST)
    assert link.ok and link.copy and link.fname == "aire_lab_2019.mat"
    assert link.description == "Air, dry (near sea level) (PENELOPE 104)"  # as ARGUS names it from the list
    assert "copied to the folder of the .in as aire_lab_2019.mat" in link.summary()
    assert apply_link(link) == ["aire_lab_2019.mat"]
    assert (case / "aire_lab_2019.mat").read_bytes() == src.read_bytes()
    again = plan_link(src, case, {"agua.mat"}, mlist=MLIST)  # the same file is already there: nothing to copy
    assert again.ok and not again.copy and again.fname == "aire_lab_2019.mat"
    assert any("identical copy" in n for n in again.notes)
    inside = plan_link(case / "aire_lab_2019.mat", case, {"agua.mat"})  # one already in the folder of the .in
    assert inside.ok and not inside.copy and inside.notes == []
    # Without the PENELOPE list, the name of its header; without a number, the plain name.
    assert material_name(read_mat_header(src), "x") == "AIR, DRY (NEAR SEA LEVEL) (PENELOPE 104)"
    assert material_name(None, "aire_lab_2019") == "aire_lab_2019"


def test_a_different_file_in_the_folder_is_never_replaced(tmp_path):
    src = _air(tmp_path / "viejos" / "aire.mat")
    case = tmp_path / "caso"
    other = _mat(case / "aire.mat", "SOMETHING ELSE", None, 2.0)
    before = other.read_bytes()
    link = plan_link(src, case, {"agua.mat"})
    assert link.ok and link.copy and link.fname == "aire2.mat"
    assert any("different aire.mat" in n for n in link.notes)
    apply_link(link)
    assert other.read_bytes() == before and (case / "aire2.mat").read_bytes() == src.read_bytes()
    # Another material of the .in already uses the name: another one too.
    taken = plan_link(_air(tmp_path / "viejos" / "agua.mat"), case, {"agua.mat"})
    assert taken.ok and taken.fname == "agua2.mat" and any("another material" in n for n in taken.notes)
    # A name asked for that is a different file there: refused, not replaced.
    asked = plan_link(src, case, set(), fname="aire.mat")
    assert not asked.ok and "does not replace files" in asked.error
    # And if a different file appears there before copying, the copy stops.
    late = plan_link(src, case, set(), fname="nuevo.mat")
    _mat(case / "nuevo.mat", "OTHER", None, 3.0)
    with pytest.raises(FileExistsError):
        apply_link(late)


def test_file_names_follow_what_penhmain_reads(tmp_path):
    """penhmain reads the name of the file of MFNAME in columns 8-27: at most 20 characters, no blanks; the name
    proposed keeps the extension and takes neither accents nor a name that differs only in case (the same file on
    Windows)."""
    case = tmp_path / "caso"
    case.mkdir()
    src = _air(tmp_path / "otros" / "aire seco del laboratorio de física 2019.mat")
    link = plan_link(src, case, set())
    assert link.ok and len(link.fname) <= MAX_NAME and " " not in link.fname and link.fname.endswith(".mat")
    assert link.fname.isascii() and any("not valid for penhmain" in n for n in link.notes)
    assert free_name("Agua", ".mat", {"AGUA.MAT"}, {}) == "Agua2.mat"
    assert free_name("x" * 40, ".mat", set(), {}) == "x" * 16 + ".mat"


def test_files_penhmain_cannot_read_are_refused(tmp_path):
    case = tmp_path / "caso"
    case.mkdir()
    old = _air(tmp_path / "viejos" / "aire_2014.mat", year=2014)
    link = plan_link(old, case, set())
    assert not link.ok and "PENELOPE 2018" in link.error and "Corrupt material data file" in link.error
    assert not (case / "aire_2014.mat").exists()
    text = tmp_path / "notas.txt"
    text.write_text("esto no es un material\n")
    assert "not a PENELOPE material data file" in plan_link(text, case, set()).error
    assert "not a file" in plan_link(tmp_path / "no_existe.mat", case, set()).error


def test_its_endf_files_come_with_it(tmp_path):
    """With heavy-particle data the .mat lists ENDF files that penhmain reads from the folder of the .in: those next
    to it are copied with it, the rest are reported (and taken from the ENDF folder by «Generate .mat and ENDF…»)."""
    old = tmp_path / "viejos"
    isotopes = (("pO16_ICRU63.endf", 8016, 0.99757), ("pO17_TENDL.endf", 8017, 0.00038))
    src = _mat(old / "agua_hadrones.mat", "WATER, LIQUID", 278, 1.0, isotopes=isotopes)
    (old / "pO16_ICRU63.endf").write_text("ENDF O-16\n")
    case = tmp_path / "caso"
    case.mkdir()
    link = plan_link(src, case, set(), hadrons=True)
    assert link.endf == ["pO16_ICRU63.endf"] and link.endf_missing == ["pO17_TENDL.endf"]
    assert any("ENDF file" in n and "not next to it" in n for n in link.notes)
    assert "with 1 ENDF file found next to it" in link.summary()
    assert sorted(apply_link(link)) == ["agua_hadrones.mat", "pO16_ICRU63.endf"]
    assert plan_link(src, case, set(), hadrons=False).endf == []  # without hadrons they do not matter
    bare = _mat(old / "agua_sin.mat", "WATER, LIQUID", 278, 1.0, nuclear=False)
    assert any("no heavy-particle data" in w for w in plan_link(bare, case, set(), hadrons=True).warnings)
    assert plan_link(bare, case, set(), hadrons=False).warnings == []


def test_an_old_mat_in_the_folder_of_the_in_is_reported(tmp_path):
    """A .mat of PENELOPE 2014 next to the .in: penhmain stops with “Corrupt material data file” (IRETRN 1009); up to
    0.22.2 ARGUS took it as good."""
    doc = parse_in_text(IN, str(tmp_path / "caso.in"))
    _mat(tmp_path / "agua.mat", "WATER, LIQUID", 278, 1.0)
    _air(tmp_path / "aire.mat", year=2014)
    rows = {r.number: r for r in materials_table(doc, None, tmp_path)}
    assert not rows[1].problems
    assert [(p.code, p.error) for p in rows[2].problems] == [(1009, True)]
    assert "PENELOPE 2018" in rows[2].problems[0].message
    assert not read_mat_header(tmp_path / "aire.mat").current and read_mat_header(tmp_path / "agua.mat").current


def test_files_are_paired_with_materials(tmp_path):
    pytest.importorskip("PySide6")
    from argus.ui.existing_mat import description_for, pair_files

    doc = parse_in_text(IN, str(tmp_path / "caso.in"))
    rows = materials_table(doc, None, tmp_path)
    old = tmp_path / "viejos"
    by_name = _mat(old / "agua.mat", "SOMETHING", None, 1.0)
    by_id = _air(old / "aire_lab_2019.mat")
    pairs, left = pair_files([by_id, by_name], rows, MLIST)
    assert pairs == {1: by_name, 2: by_id} and left == []
    lone = _mat(old / "x.mat", "X", None, 1.0)
    assert pair_files([lone], rows[1:], MLIST) == ({2: lone}, [])  # one of each: they go together
    assert pair_files([lone], rows, MLIST) == ({}, [lone])  # not known: the user is asked
    link = plan_link(by_id, tmp_path, set(), mlist=MLIST)
    assert description_for(rows[1], link) == "Aire seco (PENELOPE 104)"  # the same material: its name is kept
    assert description_for(rows[0], link) == "Air, dry (near sea level) (PENELOPE 104)"


# ---------------------------------------------------------------------------------------------------------------------
# The window: the Materials panel, the dialog of a material and «Assign materials…»
# ---------------------------------------------------------------------------------------------------------------------


@pytest.fixture
def errors(monkeypatch):
    seen = []
    monkeypatch.setattr(sys, "excepthook", lambda t, v, tb: seen.append("".join(traceback.format_exception(t, v, tb))))
    return seen


@pytest.fixture
def case_dir(tmp_path):
    case = tmp_path / "caso"
    case.mkdir()
    (case / "caso.in").write_text(IN, encoding="latin-1")
    (case / "esferas.geo").write_text(GEO, encoding="latin-1")
    _mat(case / "agua.mat", "WATER, LIQUID", 278, 1.0)  # aire.mat is missing
    return case


@pytest.fixture
def window(qtbot, monkeypatch, case_dir):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QMessageBox

    from argus.ui.main_window import MainWindow
    from argus.ui.settings import app_settings

    msgs = []
    sb = QMessageBox.StandardButton
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: msgs.append(("question", a[2])) or sb.No)
    for kind in ("warning", "information", "critical"):
        monkeypatch.setattr(QMessageBox, kind, lambda *a, k=kind, **kw: msgs.append((k, a[2])) or sb.Ok)
    app_settings().clear()
    w = MainWindow()
    w._msgs = msgs
    qtbot.addWidget(w)
    w.resize(1400, 900)
    w.show()
    qtbot.waitExposed(w)
    w.open_file(case_dir / "caso.in")
    w.materials._mlist = MLIST
    w.materials.refresh()
    yield w
    app_settings().clear()


def _pick(monkeypatch, path):
    """The file chooser answers ``path`` (and counts how many times it was opened)."""
    from PySide6.QtWidgets import QFileDialog

    calls = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: calls.append(a) or (str(path), ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a, **k: calls.append(a) or ([str(path)], ""))
    return calls


def _mfname(w):
    return [(ln.text.strip(), ln.comment.strip()) for ln in w.input.doc.find("MFNAME")]


@pytest.mark.gui
def test_the_panel_offers_to_generate_or_use_a_mat_you_have(qtbot, window, case_dir, monkeypatch, errors):
    from argus.ui.materials_panel import ROLE_NUMBER

    w = window
    m = w.materials
    assert "use your .mat file" in m.info.text() and "generate it with penhmat" in m.info.text()
    t = m.table
    row = next(r for r in range(t.rowCount()) if t.item(r, 0) is not None and t.item(r, 0).data(ROLE_NUMBER) == 2)
    t.selectRow(row)
    qtbot.wait(10)
    text = m.info.text()
    assert "<b>Material 2</b>" in text and "href='usar:2'" in text and "a .mat file you already have" in text
    src = _air(case_dir.parent / "mis_materiales" / "aire_lab_2019.mat")
    calls = _pick(monkeypatch, src)
    m._on_link("usar:2")  # «use a .mat file you already have» of the selected material
    assert len(calls) == 1
    assert _mfname(w)[1][0] == "aire_lab_2019.mat"
    assert "[Aire seco (PENELOPE 104)]" in _mfname(w)[1][1]  # the same material: its name is kept
    assert (case_dir / "aire_lab_2019.mat").read_bytes() == src.read_bytes()
    assert "All the .mat files are in the folder" in m.info.text()
    w.undo()  # one step of undo
    assert _mfname(w)[1][0] == "aire.mat"
    assert not errors and not [x for x in w._msgs if x[0] in ("warning", "critical")]


@pytest.mark.gui
def test_an_old_mat_is_refused_and_nothing_changes(qtbot, window, case_dir, monkeypatch, errors):
    w = window
    before = _mfname(w)
    _pick(monkeypatch, _air(case_dir.parent / "viejos" / "aire_2014.mat", year=2014))
    assert not w.use_existing_mat(2)
    assert _mfname(w) == before and not (case_dir / "aire_2014.mat").exists()
    assert any(k == "warning" and "PENELOPE 2018" in txt for k, txt in w._msgs)
    assert not errors


@pytest.mark.gui
def test_add_a_material_from_a_mat_you_have(qtbot, window, case_dir, monkeypatch, errors):
    w = window
    src = _mat(case_dir.parent / "mis_materiales" / "pmma_2016.mat", "POLYMETHYL METHACRILATE", 224, 1.19)
    calls = _pick(monkeypatch, src)

    def fill(dlg):
        assert dlg.uses_existing() and dlg.existing_box.isVisibleTo(dlg)
        ok = dlg.buttons.button(dlg.buttons.StandardButton.Ok)
        assert not ok.isEnabled()  # no file yet
        dlg.set_existing(str(src))
        assert ok.isEnabled() and dlg.fname() == "pmma_2016.mat"
        assert dlg.composition() is None
        return True

    monkeypatch.setattr(w, "_exec_dialog", fill)
    assert w.add_material_dialog(existing=True)
    qtbot.wait(20)
    assert calls == []  # the chooser is not opened behind a dialog that is not shown
    assert _mfname(w)[-1] == ("pmma_2016.mat",
                              "[Polymethyl methacrilate (lucite, perspex, plexiglass) (PENELOPE 224)]")
    assert (case_dir / "pmma_2016.mat").is_file()
    assert not errors


@pytest.mark.gui
def test_the_material_dialog_says_why_a_file_cannot_be_used(qtbot, window, case_dir, errors):
    from argus.ui.add_material_dialog import MaterialDialog

    w = window
    dlg = MaterialDialog(w, 3, MLIST, case_dir, {"agua.mat", "aire.mat"}, "", "#888888", hadrons=False)
    qtbot.addWidget(dlg)
    dlg.rb_existing.blockSignals(True)
    dlg.rb_existing.setChecked(True)
    dlg.rb_existing.blockSignals(False)
    dlg._on_source(user=False)
    dlg.set_existing(str(_air(case_dir.parent / "viejos" / "aire_2014.mat", year=2014)))
    assert "PENELOPE 2018" in dlg.existing_state.text()
    assert not dlg.buttons.button(dlg.buttons.StandardButton.Ok).isEnabled()
    dlg.set_existing(str(_air(case_dir.parent / "viejos" / "aire_2019.mat")))
    assert dlg.buttons.button(dlg.buttons.StandardButton.Ok).isEnabled()
    dlg.file.setText("agua.mat")  # the file of another material
    assert "another material" in dlg.existing_state.text()
    assert not dlg.buttons.button(dlg.buttons.StandardButton.Ok).isEnabled()
    dlg.file.setText("aire_2019.mat")
    assert dlg.buttons.button(dlg.buttons.StandardButton.Ok).isEnabled()
    dlg.rb_generate.setChecked(True)  # back to generating it: the name of a new file, not the one of the copy
    assert dlg.fname() not in ("", "agua.mat", "aire.mat", "aire_2019.mat") and dlg.choice().link is None
    assert not errors


@pytest.mark.gui
def test_assign_materials_takes_a_mat_you_have(qtbot, window, case_dir, monkeypatch, errors):
    from argus.ui.assign_materials_dialog import AssignMaterialsDialog

    w = window
    # A material ARGUS does not know (no name in the .in) and whose .mat is missing.
    text = IN.replace("MFNAME aire.mat                            [Aire seco (PENELOPE 104)]", "MFNAME aire.mat")
    (case_dir / "sin_nombre.in").write_text(text, encoding="latin-1")
    w.open_file(case_dir / "sin_nombre.in")
    w.materials._mlist = MLIST
    w.materials.refresh()
    assert [r.number for r in w.materials.unknown] == [2]
    src = _air(case_dir.parent / "mis_materiales" / "aire_lab_2019.mat")
    _pick(monkeypatch, src)

    def use_mine(dlg):
        assert isinstance(dlg, AssignMaterialsDialog)
        dlg._use_existing(next(r for r in dlg.rows if r.number == 2))
        assert "Your .mat file" in dlg.hints[2].text()
        return True

    monkeypatch.setattr(w, "_exec_dialog", use_mine)
    assert w.assign_materials()
    assert _mfname(w)[1] == ("aire_lab_2019.mat", "[Air, dry (near sea level) (PENELOPE 104)]")
    assert (case_dir / "aire_lab_2019.mat").is_file()
    assert not errors



# ---------------------------------------------------------------------------------------------------------------------
# Showers: the particles that are expected but not seen («there are no positrons»)
# ---------------------------------------------------------------------------------------------------------------------
# Rafael's professor expected positrons in the showers of 10 MeV electrons in water and there were none: penhmain makes
# about one every 800 showers (penhmain-res.dat), and the 300 showers of the cascade had none. ARGUS draws them (they
# appear with more showers); now the view also says so.

CAJA = Path(__file__).parent / "corpus" / "resultados" / "caja"
ABSORBED = "|   absorbed    | 1.406350E+00 | 1.880000E-02 | 0.000000E+00 |"


def _res_with_positrons(folder: Path) -> Path:
    text = (CAJA / "penhmain-res.dat").read_text(encoding="latin-1")
    assert text.count(ABSORBED) == 1
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "penhmain-res.dat"
    out.write_text(text.replace(ABSORBED, ABSORBED.replace("0.000000E+00 |", "1.250000E-03 |")), encoding="latin-1")
    return out


def test_expected_secondaries_come_from_penhmain_res(tmp_path):
    pytest.importorskip("PySide6")
    from argus.ui.results.shower_view import expected_secondaries

    _res_with_positrons(tmp_path)
    got, where = expected_secondaries(tmp_path, None, 2)  # the case of «caja» shoots photons
    assert got[1] == pytest.approx(2.9e-3 + 3e-4 + 1.40635) and got[3] == pytest.approx(1.25e-3)
    assert "the simulation of the case" in where and "20,000 showers" in where
    assert expected_secondaries(tmp_path, None, 1) == ({}, "")  # another primary particle: not this case
    assert expected_secondaries(tmp_path / "vacia", None, 2) == ({}, "")


@pytest.mark.gui
def test_the_shower_view_says_how_many_are_expected(qtbot):
    from argus.render.track_layer import layer_from_showers
    from argus.results.data import Tracks
    from argus.results.shower import reconstruct
    from argus.ui.results.shower_view import CascadeData, ShowerView
    from argus.ui.settings import app_settings

    def line(a, b, n, e0, e1):
        pts = np.zeros((n, 4))
        pts[:, :3] = np.linspace(a, b, n)
        pts[:, 3] = np.linspace(e0, e1, n)
        return pts

    el = line((-3, 0, 3), (3, 0, 3), 31, 1.0e7, 7.0e6)
    child = line(el[15, :3], (0, 3, 3), 11, 2.0e5, 2.0e5)
    s = reconstruct([Tracks(1, el, np.array([0, 31])), Tracks(2, child, np.array([0, 11]))])
    from argus.results.case import load_case_geometry

    data = CascadeData(CAJA, CAJA / "caja.in", showers=s, layer=layer_from_showers(s).prepare(), primary=1,
                       case=load_case_geometry(CAJA / "caja.in"), expected={1: 4.587, 2: 0.945, 3: 1.264e-3, 4: 0.0},
                       expected_from="the simulation of the case")
    v = ShowerView(settings=app_settings())
    qtbot.addWidget(v)
    v.resize(1000, 700)
    v.show()
    qtbot.waitExposed(v)
    try:
        v.set_data(data, "Showers (3D)")
        assert list(v._checks) == [1, 2, 3]  # positrons too, although there are none; no protons (0 expected)
        pos = v._checks[3]
        assert pos.text() == "positrons (0)" and not pos.isEnabled()
        assert "about one every 790 showers" in pos.toolTip() and "normal to see none" in pos.toolTip()
        assert "no positrons here: penhmain makes about one every 790 showers" in v.shower_info.text()
        assert "5.59 per shower" in v._checks[1].toolTip()  # with the primary electron of each shower
    finally:
        v.shutdown()


@pytest.mark.gui
def test_another_file_with_the_name_of_the_one_there_is_used_with_a_similar_name(qtbot, window, case_dir,
                                                                                  monkeypatch, errors):
    """The .mat of material 1 is there (agua.mat) and the user wants to use another agua.mat of theirs: it is copied
    as agua2.mat (the one there is not replaced), instead of refusing it."""
    w = window
    before = (case_dir / "agua.mat").read_bytes()
    mine = _mat(case_dir.parent / "mis_materiales" / "agua.mat", "WATER, LIQUID", 278, 0.998)
    _pick(monkeypatch, mine)
    monkeypatch.setattr("argus.ui.existing_mat.QMessageBox.exec", lambda self: self.setProperty("shown", True))

    def accept(box):  # the confirmation (the file is used with another name): «Use it»
        return box.buttons()[0]

    monkeypatch.setattr("argus.ui.existing_mat.QMessageBox.clickedButton", accept)
    assert w.use_existing_mat(1)
    assert _mfname(w)[0] == ("agua2.mat", "[Agua líquida (PENELOPE 278)]")
    assert (case_dir / "agua.mat").read_bytes() == before and (case_dir / "agua2.mat").read_bytes() == mine.read_bytes()
    assert not errors
