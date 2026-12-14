"""0.21.0 (ADR-030): the “.in” tab — the penhmain input file as text and as forms, in the order of penhmain, with the
help of each keyword, a checklist of what it needs, and the creator of a new .in (for a geometry or from scratch).

Rafael (2026-10-30, 2026-11-11): an editor of the .in like the “Complex geometries” tab, with PenGUIn's philosophy (the
whole input in one place, able to change all of it) but much more intuitive, also to change only a part of it, and
always with the nomenclature, the structure and the way of working of PENELOPE/penhan."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from argus.penhan import keyword_help as kh
from argus.penhan.inputfile import parse_in_text, write_in_text
from argus.penhan.keywords import SPECS
from argus.penhan.template import complete_for_geometry, scratch_input_document

CAJA = Path(__file__).parent / "corpus" / "resultados" / "caja"
REAL = os.environ.get("ARGUS_PENHMAIN")
MATS = os.environ.get("ARGUS_PENHMAIN_MATS")


# ---------------------------------------------------------------------------------------------------------------------
# The help of the keywords and the sections (no window)
# ---------------------------------------------------------------------------------------------------------------------

def test_every_keyword_has_its_help_and_its_section_in_the_order_of_penhmain():
    order = [s.keyword.strip() for s in SPECS]
    assert [kw for sec in kh.SECTIONS for kw in sec.keywords] == order  # (penhmain-layout.in, PMRDR0)
    assert set(kh.HELP) == set(order)
    for kw in order:
        h = kh.HELP[kw]
        assert h.what and h.default, kw
        assert kh.section_of(kw) is not None and kh.section_of(kw.ljust(6)) is kh.section_of(kw)
        text = kh.help_html(kw, f"{kw.ljust(6)} 1 2 3")
        assert kw in text and "Without the line" in text
        spec = next(s for s in SPECS if s.keyword.strip() == kw)
        names = " ".join(n for n, _ in h.values)
        for name in spec.names:  # the values with the names of the manual («EABS1» is in «EABS(1:3)»)
            assert re.sub(r"\d+$", "", name) in names, (kw, name)
    assert {s.area for s in kh.SECTIONS} == set(kh.AREAS)
    # What penhmain 2025 does, where the manual says something else.
    assert "1 GeV" in kh.HELP["NBE"].default and "once a day" in kh.HELP["DUMPP"].default
    assert "50 eV" in kh.HELP["MSIMPA"].default and "0.5" in kh.HELP["WGTWIN"].default
    assert "not a penhmain keyword" in kh.help_html("XXXXXX") and "Comment line" in kh.help_html("      ")


def test_finding_a_keyword_or_a_setting():
    first = {q: [m.keyword or m.section.key for m in kh.search(q)] for q in
             ("SENERG", "dose", "seeds", "pencil", "phase space", "GRIDZ", "senerg")}
    assert first["SENERG"][0] == "SENERG" and first["senerg"][0] == "SENERG" and first["GRIDZ"][0] == "GRIDZ"
    assert {"GRIDX", "GRIDY", "GRIDZ", "GRIDR"} <= set(first["dose"]) and "RSEED" in first["seeds"]
    assert "SCONE" in first["pencil"] and "IPSFN" in first["phase space"]
    assert kh.search("") == [] and kh.search("zzzz") == []


# ---------------------------------------------------------------------------------------------------------------------
# The creator: a .in from scratch, and what it needs when its geometry is chosen
# ---------------------------------------------------------------------------------------------------------------------

def test_a_new_in_from_scratch_follows_penhmain_layout_and_gets_what_its_geometry_needs():
    doc = scratch_input_document(title="Photons on a box", kparp=2, energy=1.25e6)
    assert [d.code for d in doc.diagnostics] == [3013]  # (penhmain needs the materials and the geometry)
    assert doc.model.source.kparp == 2 and doc.model.source.energy == pytest.approx(1.25e6)
    notes = complete_for_geometry(doc, "phantom.geo", 3, {2: 7.5}, {2: ("bone.mat", "Bone (CT)")})
    assert notes == ["GEOMFN phantom.geo", "3 materials (MFNAME)", "PARINP 2"]
    assert doc.model.ok and doc.model.geomfn == "phantom.geo" and doc.model.parinp == {2: 7.5}
    assert [m.fname.strip() for m in doc.model.materials] == ["material1.mat", "bone.mat", "material3.mat"]
    assert all(m.msimpa is not None and m.msimph is not None and m.msimpn is not None for m in doc.model.materials)
    text = write_in_text(doc)
    lines = [ln.rstrip() for ln in text.splitlines()]
    # The sections in their order, each with the header of penhmain-layout.in.
    heads = [ln.strip() for ln in lines if ln.strip().startswith(">>>>>>>>")]
    assert heads == [">>>>>>>> Source definition.", ">>>>>>>> Material data and simulation parameters.",
                     ">>>>>>>> Geometry and local simulation parameters.", ">>>>>>>> Job properties."]
    assert lines.index(heads[1].rjust(len(heads[1]) + 7)) < next(i for i, ln in enumerate(lines)
                                                                 if ln.startswith("MFNAME"))
    # Read again as a file, the same; and nothing is added a second time.
    again = parse_in_text(text)
    assert again.model.ok and write_in_text(again) == text
    assert complete_for_geometry(doc, "phantom.geo", 3, {2: 7.5}) == [] and write_in_text(doc) == text
    # A geometry with one more material: only that one is added; another value of PARINP is not changed.
    assert complete_for_geometry(doc, "phantom.geo", 4, {2: 9.0, 3: 1.0}) == ["1 material (MFNAME)", "PARINP 3"]
    assert doc.model.parinp == {2: 7.5, 3: 1.0} and len(doc.model.materials) == 4


@pytest.mark.skipif(not REAL or not MATS, reason="ARGUS_PENHMAIN and ARGUS_PENHMAIN_MATS: a real penhmain")
def test_a_new_in_made_by_argus_is_read_and_run_by_the_real_penhmain(tmp_path):
    from argus.penhan import sections as sc
    from argus.penhan.materials import set_material

    doc = scratch_input_document(title="New in from ARGUS", kparp=2, energy=1.25e6)
    complete_for_geometry(doc, "caja.geo", 2)
    set_material(doc, 1, fname="water.mat")
    set_material(doc, 2, fname="hueso.mat")
    sc.set_value(doc, "NSIMSH", [300.0])
    sc.set_value(doc, "TIME", [20.0])
    assert doc.model.ok, [d.message for d in doc.diagnostics]
    shutil.copy(CAJA / "caja.geo", tmp_path / "caja.geo")
    for name in ("water.mat", "hueso.mat"):
        shutil.copy(Path(MATS) / name, tmp_path / name)
    (tmp_path / "new.in").write_bytes(write_in_text(doc).encode("latin-1"))
    with open(tmp_path / "new.in", "rb") as fin:
        r = subprocess.run([REAL], stdin=fin, cwd=tmp_path, capture_output=True, timeout=300)
    out = r.stdout.decode("latin-1", "replace")
    assert "*** END ***" in out, out[-2000:]
    assert (tmp_path / "penhmain-res.dat").is_file()


# ---------------------------------------------------------------------------------------------------------------------
# The checklist (no window)
# ---------------------------------------------------------------------------------------------------------------------

class _Ctrl:
    def __init__(self, doc, path=None, dirty=False):
        self.doc = doc
        self.path = Path(path) if path else None
        self.dirty = dirty
        self.is_new = path is None

    @property
    def folder(self):
        return self.path.parent if self.path is not None else None

    @property
    def name(self):
        return self.path.name if self.path is not None else "untitled.in"


def test_the_checklist_says_what_a_new_in_needs(tmp_path):
    from argus.penhan.materials import materials_table, unidentified
    from argus.penhan.validate import validate_case
    from argus.session import open_geometry
    from argus.ui.input_tab.guide import DONE, ERROR, OPTIONAL, TODO, WARNING, checklist

    def steps(ctrl, session, unknown=()):
        geo = session.geo if session is not None and session.ok else None
        rows = materials_table(ctrl.doc, geo, ctrl.folder)
        diags = list(ctrl.doc.diagnostics) + list(validate_case(ctrl.doc, geo, ctrl.folder)) if ctrl.folder else \
            list(ctrl.doc.diagnostics)
        return {s.key: s for s in checklist(ctrl, session, rows, diags, source_text="x",
                                             unknown=unknown or unidentified(rows, []))}

    doc = scratch_input_document()
    st = steps(_Ctrl(doc), None)
    assert [k for k in st] == ["geometry", "materials", "source", "outputs", "job", "save", "run"]
    assert st["geometry"].state == ERROR and ("Choose a geometry file…", "choose_geometry") in st["geometry"].actions
    assert st["materials"].state == ERROR and st["outputs"].state == OPTIONAL
    assert st["job"].state == WARNING and st["job"].actions == [("Report every 60 s", "dumpp60")]
    assert st["save"].state == TODO and st["run"].state == ERROR
    # Its geometry chosen: the materials are placeholders (assign them), the job reports every 60 s…
    shutil.copy(CAJA / "caja.geo", tmp_path / "caja.geo")
    session = open_geometry(tmp_path / "caja.geo", search_input=False)
    complete_for_geometry(doc, "caja.geo", 2)
    from argus.penhan import sections as sc

    sc.set_value(doc, "DUMPP", [60.0])
    st = steps(_Ctrl(doc), session)
    assert st["geometry"].state == DONE and st["materials"].state == TODO
    assert st["materials"].actions == [("Assign materials…", "assign_materials"),
                                       ("Use my .mat files…", "existing_mats")]  # (0.22.3)
    assert st["job"].state == DONE and st["run"].state == DONE
    # Saved in another folder: the geometry is not there (copy it), the .mat files are to be generated.
    sim = tmp_path / "sim"
    sim.mkdir()
    from argus.penhan.materials import set_material

    set_material(doc, 1, fname="water.mat", description="Water, liquid (PENELOPE 278)")
    set_material(doc, 2, fname="bone.mat", description="Bone, cortical (ICRP) (PENELOPE 119)")
    doc.path = str(sim / "new.in")
    doc.analyze()
    st = steps(_Ctrl(doc, sim / "new.in"), session)
    assert st["geometry"].state == ERROR and st["geometry"].actions == [("Copy it there", "copy_geometry")]
    assert st["materials"].state == TODO and st["materials"].actions == [  # (0.22.3: or the user's own .mat files)
        ("Generate .mat and ENDF files…", "generate_mats"), ("Use my .mat files…", "existing_mats")]
    assert st["save"].state == DONE and st["run"].state == ERROR
    st = steps(_Ctrl(doc, sim / "new.in", dirty=True), session)
    assert st["save"].actions == [("Save", "save")]


# ---------------------------------------------------------------------------------------------------------------------
# The tab in the window
# ---------------------------------------------------------------------------------------------------------------------

pytest.importorskip("PySide6")


@pytest.fixture
def window(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from argus.ui.main_window import MainWindow
    from argus.ui.settings import app_settings

    s = app_settings()
    for k in ("intab", "new_in", "session"):
        s.remove(k)
    sb = QMessageBox.StandardButton
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: sb.Yes)
    for kind in ("warning", "information", "critical"):
        monkeypatch.setattr(QMessageBox, kind, lambda *a, **k: sb.Ok)
    w = MainWindow()
    qtbot.addWidget(w)
    w.resize(1500, 900)
    w.show()
    qtbot.waitExposed(w)
    yield w
    for k in ("intab", "new_in"):
        s.remove(k)


def _case(tmp_path, name="caja"):
    d = tmp_path / name
    d.mkdir()
    for n in ("caja.in", "caja.geo", "mcs-null.mcs"):
        shutil.copy(CAJA / n, d / n)
    return d / "caja.in"


def _line_of(doc, kw):
    return next(i for i, ln in enumerate(doc.lines) if ln.kw.strip() == kw)


@pytest.mark.gui
def test_the_tab_shows_the_in_and_opens_the_section_of_each_line(qtbot, window, tmp_path):
    w = window
    w.open_in_tab(_case(tmp_path))
    t = w.in_tab
    assert not t.active and w.central.tabText(2) == ".in (penhmain input)"
    w.central.setCurrentIndex(2)
    assert t.active and w.act_in_tab.isChecked() and not w.dock_srcpanel.isVisible()
    assert w.splitter.parentWidget() is t.view_holder  # (the geometry, in the tab)
    doc = w.input.doc
    assert t.text.shown_lines() == doc.display_lines()
    # A click on a line: its section opens, its lines are marked and its help is shown.
    gz = _line_of(doc, "GRIDZ")
    t._on_line_clicked(gz)
    assert t.forms.by_key["dose"].frame.is_expanded()
    assert t.text._section == {_line_of(doc, k) for k in ("GRIDX", "GRIDY", "GRIDZ")}
    assert "GRIDZ" in t.help.toPlainText() and "at most 401" in t.help.toPlainText()
    # A comment line belongs to the section below it.
    head = next(i for i, ln in enumerate(doc.lines) if "Job properties" in ln.text)
    assert t._section_key_for_line(head) == "job"
    # Finding a setting.
    t.find("RSEED", "job")
    assert t.forms.by_key["job"].frame.is_expanded() and "RSEED" in t.help.toPlainText()
    assert [m.keyword for m in kh.search("seeds")][:2] == [None, "RSEED"]
    # Every section shows what it says, folded.
    summaries = {e.key: e.frame.summary.text() for e in t.forms.entries}
    assert summaries["title"] == "ARGUS corpus: caja" and "661.7 keV" in summaries["source"]
    assert "11" in summaries["dose"] and summaries["external"]
    # Back to the Geometry tab: the panels and the views as they were.
    w.central.setCurrentIndex(0)
    assert not t.active and w.dock_srcpanel.isVisible() and w.splitter.parentWidget() is w.view_tab
    # Through «Complex geometries»: the views go from one tab to the other.
    w.central.setCurrentIndex(1)
    w.central.setCurrentIndex(2)
    assert w.splitter.parentWidget() is t.view_holder and not w.complex.active and t.active
    t.geo_toggle.setChecked(False)
    assert w.splitter.parentWidget() is w.view_tab and not t.view_holder.isVisible()
    t.geo_toggle.setChecked(True)
    assert w.splitter.parentWidget() is t.view_holder
    w.central.setCurrentIndex(0)
    assert w.dock_srcpanel.isVisible() and not w.act_in_tab.isChecked()
    # A double click on a line of the «.in text» panel: that line, in the .in tab.
    w.input_text.lineActivated.emit(_line_of(doc, "NSIMSH"))
    assert w.central.currentIndex() == 2 and t.forms.by_key["job"].frame.is_expanded()
    assert t.text._current == _line_of(doc, "NSIMSH") and "NSIMSH" in t.help.toPlainText()


@pytest.mark.gui
def test_the_forms_of_the_tab_change_the_in_with_undo(qtbot, window, tmp_path):
    from argus.penhan import sections as sc

    w = window
    w.open_in_tab(_case(tmp_path))
    w.central.setCurrentIndex(2)
    t = w.in_tab
    title = t.forms.title.edit_title
    title.setText("A new title")
    title.setModified(True)
    title.editingFinished.emit()
    t.forms.flush_pending()  # (the forms apply their changes on the next turn of the event loop)
    assert w.input.doc.model.title.strip() == "A new title" and w._undo_text() == "Title"
    assert t.text.shown_lines()[0].startswith("TITLE  A new title") and 0 in t.text._modified
    w.undo()
    assert w.input.doc.model.title.strip() == "ARGUS corpus: caja" and title.text() == "ARGUS corpus: caja"
    # A section of the tab (the job): through the undo of the window, and the panels of the Geometry tab follow.
    job = t.forms.job
    job.edit("Primary particles", lambda d: sc.set_value(d, "NSIMSH", [5e5]))
    t.forms.flush_pending()
    assert sc.value(w.input.doc, "NSIMSH") == [5e5]
    w.central.setCurrentIndex(0)
    assert w.sim_panel.section(type(job)).doc is w.input.doc
    assert "500,000" in w.sim_panel.frame(type(job)).summary.text()
    w.undo()
    assert sc.value(w.input.doc, "NSIMSH") == [2e4]


@pytest.mark.gui
def test_writing_in_the_text_is_checked_and_is_one_undo_step(qtbot, window, tmp_path):
    w = window
    w.open_in_tab(_case(tmp_path))
    w.central.setCurrentIndex(2)
    t = w.in_tab
    before = list(w.input.doc.display_lines())
    t.begin_edit()
    assert t.editing and not t.text.isReadOnly() and not t.forms.isEnabled() and t.btn_apply.isVisible()
    cur = t.text.textCursor()
    cur.movePosition(cur.MoveOperation.End)
    t.text.setTextCursor(cur)
    t.text.insertPlainText("\nRSEDD  5 7")  # (a typo: penhmain stops)
    t._check_typed()
    assert any(d.code == 3035 for d in t._typed_diags) and t.text._errors == {len(before)}
    assert "RSEDD" in t.help.toPlainText() and "not a penhmain keyword" in t.help.toPlainText()
    t.end_edit(apply=False)  # «Cancel»: nothing changes
    assert w.input.doc.display_lines() == before and not w.input.dirty and t.text.isReadOnly()
    t.begin_edit()
    t.text.setPlainText("\n".join(before[:-1] + ["RSEED  -5 1"]))
    assert t.end_edit(apply=True)
    assert w.input.doc.display_lines()[-1] == "RSEED  -5 1" and w._undo_text() == "Edit the text of the .in"
    assert w.input.doc.model.ok and w.input.dirty
    w.undo()
    assert w.input.doc.display_lines() == before
    # What is being written is applied before saving (and before leaving the tab).
    t.begin_edit()
    t.text.setPlainText("\n".join(before[:-1] + ["RSEED  3 4"]))
    assert w.save_all()
    assert (tmp_path / "caja" / "caja.in").read_text(encoding="latin-1").splitlines()[-1] == "RSEED  3 4"
    assert not t.editing
    t.begin_edit()
    t.text.setPlainText("\n".join(before[:-1] + ["RSEED  8 9"]))
    w.central.setCurrentIndex(0)
    assert w.input.doc.display_lines()[-1] == "RSEED  8 9"


@pytest.mark.gui
def test_new_in_from_scratch_then_its_geometry(qtbot, window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog

    from argus.ui.input_tab.new_input_dialog import NewInputDialog
    from argus.ui.main_window import MainWindow

    w = window
    geos = tmp_path / "geos"
    geos.mkdir()
    shutil.copy(CAJA / "caja.geo", geos / "caja.geo")
    answer = {"choice": "later", "path": ""}

    def fake_exec(self, dlg):
        assert isinstance(dlg, NewInputDialog)
        {"later": dlg.rb_later, "file": dlg.rb_file, "new": dlg.rb_new, "this": dlg.rb_this}[answer["choice"]]\
            .setChecked(True)
        dlg.path.setText(answer["path"])
        dlg.particle.setCurrentIndex(dlg.particle.findData(2))
        dlg.energy_edit.setText("1.25 MeV")
        dlg.title_edit.setText("Photons on a box")
        dlg._accept()
        return dlg.result() == QDialog.DialogCode.Accepted

    monkeypatch.setattr(MainWindow, "_exec_dialog", fake_exec)
    w.new_input_dialog()
    t = w.in_tab
    assert w.central.currentIndex() == 2 and t.active and w.session is None and w.input.is_new
    m = w.input.doc.model
    assert m.source.kparp == 2 and m.source.energy == pytest.approx(1.25e6) and m.title == "Photons on a box"
    steps = {s.key: s.state for s in t.checklist.steps}
    assert steps["geometry"] == "error" and not t.checklist.buttons["choose_geometry"].isHidden()
    # Its geometry (the .in is not saved yet: it stays where it is).
    assert w.choose_input_geometry(geos / "caja.geo")
    assert w.session is not None and w.session.ok and w.session.path == geos / "caja.geo"
    d = w.input.doc
    assert d.model.ok and d.model.geomfn == "caja.geo" and len(d.model.materials) == 2
    assert d.model.source.position[2] < 0  # (in front of the geometry)
    assert w._undo_text() == "Geometry of the .in: caja.geo"
    steps = {s.key: s.state for s in t.checklist.steps}
    assert steps["geometry"] == "done" and steps["run"] == "done" and steps["save"] == "todo"
    # Saved in a folder without the geometry: it is copied there (asked) when chosen again.
    sim = tmp_path / "sim"
    sim.mkdir()
    assert w._save_input_to(sim / "photons.in")
    assert {s.key: s.state for s in t.checklist.steps}["geometry"] == "error"
    assert w.choose_input_geometry(geos / "caja.geo")
    assert (sim / "caja.geo").is_file() and w.session.path == sim / "caja.geo"
    assert {s.key: s.state for s in t.checklist.steps}["geometry"] == "done"
    # «New .in…» with a geometry file: in its own tab.
    answer.update(choice="file", path=str(geos / "caja.geo"))
    w.new_input_dialog()
    assert w.case_bar.count() == 2 and w.input.is_new and w.session.path == geos / "caja.geo"
    assert w.input.doc.model.ok and w.input.doc.model.source.kparp == 2 and w.central.currentIndex() == 2


@pytest.mark.gui
def test_new_in_for_the_geometry_of_the_tab(qtbot, window, tmp_path, monkeypatch):
    from argus.ui.input_tab.new_input_dialog import NewInputDialog
    from argus.ui.main_window import MainWindow

    w = window
    shutil.copy(CAJA / "caja.geo", tmp_path / "caja.geo")
    w.open_in_tab(tmp_path / "caja.geo", with_input=False)
    seen = {}

    def fake_exec(self, dlg):
        seen["this"] = dlg.rb_this.isChecked() and "caja.geo" in dlg.rb_this.text()
        dlg.particle.setCurrentIndex(dlg.particle.findData(0))  # a radioactive source: no energy
        assert not dlg.energy_edit.isEnabled()
        dlg._accept()
        return True

    monkeypatch.setattr(MainWindow, "_exec_dialog", fake_exec)
    assert isinstance(NewInputDialog, type)
    w.new_input_dialog()
    assert seen["this"] and w.case_bar.count() == 1 and w.input is not None and w.input.is_new
    assert w.input.doc.model.source.kparp == 0 and w.central.currentIndex() == 2


@pytest.mark.gui
def test_the_tab_follows_the_tab_of_each_case(qtbot, window, tmp_path):
    w = window
    a, b = _case(tmp_path, "a"), _case(tmp_path, "b")
    w.open_in_tab(a)
    w.open_in_tab(b)
    w.central.setCurrentIndex(2)
    t = w.in_tab
    assert t.ctrl is w.input and w.input.path == b
    before = list(w.input.doc.display_lines())
    t.begin_edit()
    t.text.setPlainText("\n".join(before[:-1] + ["RSEED  5 5"]))
    w.case_bar.setCurrentIndex(0)  # (what was written in b is applied first)
    assert w.input.path == a and t.ctrl is w.input and not t.editing
    assert t.text.shown_lines() == w.input.doc.display_lines()
    assert w.cases[1].input.doc.display_lines()[-1] == "RSEED  5 5"
    w.case_bar.setCurrentIndex(1)
    assert t.text.shown_lines()[-1] == "RSEED  5 5" and w._undo_text() == "Edit the text of the .in"


@pytest.mark.gui
def test_new_in_with_a_new_geometry_and_a_new_geometry_for_the_in(qtbot, window, tmp_path, monkeypatch):
    from argus.ui.input_tab.new_input_dialog import NewInputDialog
    from argus.ui.main_window import MainWindow
    from argus.ui.new_geometry_dialog import NewGeometryDialog

    w = window
    targets = iter([tmp_path / "first.geo", tmp_path / "other.geo"])
    seen = []

    def fake_exec(self, dlg):
        seen.append(type(dlg).__name__)
        if isinstance(dlg, NewInputDialog):
            dlg.rb_new.setChecked(True)
            dlg._accept()
            return True
        assert isinstance(dlg, NewGeometryDialog)
        assert not dlg.make_in.isVisibleTo(dlg) and not dlg.make_in.isChecked()  # (the .in is made by «New .in…»)
        dlg.path_edit.setText(str(next(targets)))
        dlg.title_edit.setText("New")
        dlg.shape.sx.setText("20")
        return dlg._check()

    monkeypatch.setattr(MainWindow, "_exec_dialog", fake_exec)
    w.new_input_dialog()
    assert seen == ["NewInputDialog", "NewGeometryDialog"]
    assert w.session.path == tmp_path / "first.geo" and w.input is not None and w.input.is_new
    assert w.input.doc.model.ok and w.input.doc.model.geomfn == "first.geo" and w.central.currentIndex() == 2
    # From the .in tab, «New geometry…»: a new geometry that this .in uses (in the same tab).
    w.in_tab.forms.geometry_file.newRequested.emit()
    assert w.session.path == tmp_path / "other.geo" and w.input.doc.model.geomfn == "other.geo"
    assert w.case_bar.count() == 1 and w.input.doc.model.ok
