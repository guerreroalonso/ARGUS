"""0.20.0 (ADR-029): several cases open at once in tabs (main window), several simulations in tabs (simulation
window), and the session: the files open when ARGUS was closed are opened again (asking; without asking when a
simulation launched from ARGUS kept running or ended meanwhile)."""

from __future__ import annotations

import os
import shutil
import time
import types
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QMessageBox  # noqa: E402

from argus.penhan import execution as ex  # noqa: E402
from argus.penhan.programs import Launch  # noqa: E402

pytestmark = pytest.mark.gui

CAJA = Path(__file__).parent / "corpus" / "resultados" / "caja"
RES = Path(__file__).parent / "corpus" / "resultados"
SB = QMessageBox.StandardButton


def _case(root: Path, name: str) -> Path:
    d = root / name
    d.mkdir(parents=True)
    for n in ("caja.in", "caja.geo", "mcs-null.mcs"):
        shutil.copy(CAJA / n, d / n)
    return d / "caja.in"


@pytest.fixture
def settings():
    from argus.ui.settings import app_settings

    s = app_settings()
    for k in ("session", "runs", "ejecutar"):
        s.remove(k)
    yield s
    for k in ("session", "runs", "ejecutar"):
        s.remove(k)


@pytest.fixture
def window(qtbot, monkeypatch, settings):
    from argus.ui.main_window import MainWindow

    asked = []
    answers = {"question": SB.Discard}

    def question(*a, **k):
        asked.append(a[2])
        return answers["question"]

    monkeypatch.setattr(QMessageBox, "question", question)
    for kind in ("warning", "information", "critical"):
        monkeypatch.setattr(QMessageBox, kind, lambda *a, **k: SB.Ok)
    w = MainWindow()
    w._asked = asked
    w._answers = answers
    qtbot.addWidget(w)
    w.resize(1300, 850)
    w.show()
    qtbot.waitExposed(w)
    yield w
    rw = getattr(w, "_results_window", None)
    if rw is not None:
        rw.shutdown()
        rw.close()


def _labels(bar) -> list[str]:
    return [bar.tabText(i) for i in range(bar.count())]


# ---------------------------------------------------------------------------------------------------------------------
# The cases, each in its tab
# ---------------------------------------------------------------------------------------------------------------------

def test_cases_open_in_tabs_and_keep_their_changes_and_undo(qtbot, window, tmp_path):
    from argus.pengeom import edit as ge

    w = window
    a, b = _case(tmp_path, "a"), _case(tmp_path, "b")
    assert _labels(w.case_bar) == ["No case"] and w.case_empty
    w.open_in_tab(a)
    assert w.case_bar.count() == 1 and w.input.path == a  # (the empty tab is used)
    sa, ia = w.session, w.input
    w.open_in_tab(b)
    assert w.case_bar.count() == 2 and w.case_index == 1 and w.input.path == b and w.session is not sa
    # Two cases with the same name: their folders say which is which.
    assert _labels(w.case_bar) == ["caja.in (a)", "caja.in (b)"]
    kb = next(x.index for x in w.session.geo.bodies if x.origin == "user" and not x.is_module)
    w.edit_geometry("Description", lambda doc, g: ge.set_description(ge.editable_body(g, kb), "in b"))
    assert w.geo_ctrl.dirty and w.case_bar.tabText(1) == "caja.in* (b)" and w._undo_text() == "Description"
    # The other tab: its own case, unchanged, without that undo.
    w.case_bar.setCurrentIndex(0)
    assert w.case_index == 0 and w.session is sa and w.input is ia and not w.geo_ctrl.dirty
    assert w._undo_text() is None and "caja.in" in w.windowTitle()
    # Back: the change and its undo are there.
    w.case_bar.setCurrentIndex(1)
    assert w.geo_ctrl.dirty and w._undo_text() == "Description"
    w.undo()
    assert not w.geo_ctrl.dirty and w.case_bar.tabText(1) == "caja.in (b)"
    # Opening a file that is already open shows its tab.
    w.open_in_tab(a)
    assert w.case_index == 0 and w.case_bar.count() == 2
    w.next_case_tab()
    assert w.case_index == 1
    w.next_case_tab(-1)
    assert w.case_index == 0


def test_each_tab_keeps_its_slice_and_its_3d_camera(qtbot, window, tmp_path):
    w = window
    w.open_in_tab(_case(tmp_path, "a"))
    w.set_plane("XY")
    w.view.zoom(2.0)
    plane, scale = w.view.plane.name, w.view.scale
    w.view3d.camera.yaw = 33.0
    w.open_in_tab(_case(tmp_path, "b"))
    w.set_plane("YZ")
    w.view3d.camera.yaw = -100.0
    assert w.view.plane.name == "YZ"
    w.case_bar.setCurrentIndex(0)
    assert w.view.plane.name == plane == "XY" and w.view.scale == pytest.approx(scale)
    assert w.view3d.camera.yaw == pytest.approx(33.0)
    w.case_bar.setCurrentIndex(1)
    assert w.view.plane.name == "YZ" and w.view3d.camera.yaw == pytest.approx(-100.0)


def test_closing_a_tab_asks_about_its_changes(qtbot, window, tmp_path):
    from argus.penhan import sections as sc

    w = window
    w.open_in_tab(_case(tmp_path, "a"))
    w.open_in_tab(_case(tmp_path, "b"))
    w.input.edit("NSIMSH", lambda d: sc.set_value(d, "NSIMSH", [5e5]))
    w._answers["question"] = SB.Cancel
    w._asked.clear()
    assert not w.close_case_tab() and w.case_bar.count() == 2 and w._asked
    w._answers["question"] = SB.Discard
    assert w.close_case_tab() and w.case_bar.count() == 1 and w.input.path.parent.name == "a"
    # The last one stays, empty.
    assert w.close_case_tab() and w.case_bar.count() == 1 and w.case_empty
    assert _labels(w.case_bar) == ["No case"]
    # A new tab, empty, where the next file goes.
    w.open_in_tab(_case(tmp_path, "c"))
    w.new_case_tab()
    assert w.case_bar.count() == 2 and w.case_empty
    w.open_in_tab(_case(tmp_path, "d"))
    assert w.case_bar.count() == 2 and w.input.path.parent.name == "d"


def test_closing_argus_asks_about_the_changes_of_every_tab(qtbot, window, tmp_path):
    from argus.penhan import sections as sc

    w = window
    w.open_in_tab(_case(tmp_path, "a"))
    w.input.edit("NSIMSH", lambda d: sc.set_value(d, "NSIMSH", [5e5]))
    w.open_in_tab(_case(tmp_path, "b"))
    w._answers["question"] = SB.Cancel
    w._asked.clear()
    assert not w.maybe_save_all()
    assert w._asked and w.case_index == 0  # it shows the tab it asks about
    w._answers["question"] = SB.Discard
    assert w.maybe_save_all()


def test_a_tab_says_when_its_case_is_simulating(qtbot, window, tmp_path):
    w = window
    in_path = _case(tmp_path, "a")
    w.open_in_tab(in_path)
    rec = ex.RunRecord("caja.in", "penhmain.x", "native", ex.HOST, ex.ON_CLOSE_STOP, time.time())
    fake = types.SimpleNamespace(folder=in_path.parent, record=rec, alive=lambda: True, key=lambda: str(in_path.parent))
    w.runs.find = lambda folder: fake if Path(folder) == in_path.parent else None
    w._update_case_tab()
    assert w.case_bar.tabText(0).startswith("● ") and "penhmain is running" in w.case_bar.tabToolTip(0)


# ---------------------------------------------------------------------------------------------------------------------
# The simulations, each in its tab
# ---------------------------------------------------------------------------------------------------------------------

def test_simulations_open_in_tabs(qtbot, settings):
    from argus.ui.results.window import Ref, ResultsWindow

    w = ResultsWindow(None, settings=settings)
    qtbot.addWidget(w)
    w.show()
    w.open_folder(RES / "caja")
    qtbot.waitUntil(lambda: w.loaded_token >= w._token, timeout=20000)
    dd = next(o.key for o in w.primary().folder.visible() if o.key == "depth-dose")
    w.select(Ref(w.primary().key, dd))
    qtbot.waitUntil(lambda: w.loaded_token >= w._token, timeout=20000)
    w.open_folder(RES / "cilindro")
    qtbot.waitUntil(lambda: w.loaded_token >= w._token, timeout=20000)
    assert _labels(w.sim_bar) == ["caja", "cilindro"] and w.tab_index == 1 and w.primary().label == "cilindro"
    # Each tab keeps what was chosen in it.
    w.show_sim_tab(0)
    qtbot.waitUntil(lambda: w.loaded_token >= w._token, timeout=20000)
    assert w.primary().label == "caja" and w.current.output == "depth-dose" and w.tree.currentItem() is not None
    # The same folder again: its tab.
    w.open_folder(RES / "cilindro")
    assert w.tab_index == 1 and w.sim_bar.count() == 2
    # «Show the results of this case» (``show_folder``): its tab as it was left.
    w.show_folder(RES / "caja")
    qtbot.waitUntil(lambda: w.loaded_token >= w._token, timeout=20000)
    assert w.tab_index == 0 and w.current.output == "depth-dose" and w.sim_bar.count() == 2
    w.next_sim_tab()
    assert w.tab_index == 1
    w.next_sim_tab(-1)
    assert w.tab_index == 0
    w.show_sim_tab(1)
    state = w.session_state()
    assert [Path(f).name for f in state["tabs"]] == ["caja", "cilindro"] and state["active"] == 1
    w.close_sim_tab(0)
    assert _labels(w.sim_bar) == ["cilindro"] and w.primary().label == "cilindro"
    w.close_sim_tab()
    assert _labels(w.sim_bar) == ["No simulation"] and w.primary() is None
    w.restore_session(state)
    assert _labels(w.sim_bar) == ["caja", "cilindro"] and w.tab_index == 1
    w.close()


@pytest.mark.skipif(os.name == "nt", reason="the penhmain used here is a sh script")
def test_the_terminal_of_each_simulation_is_in_its_tab(qtbot, tmp_path, settings):
    from argus.ui.results.window import ResultsWindow
    from argus.ui.runs import RunManager

    folder = tmp_path / "run"
    folder.mkdir()
    (folder / "case.in").write_text("TITLE  fake\nNSIMSH 1000\nDUMPP  30\n")
    exe = folder / "penhmain.x"
    exe.write_text("#!/bin/sh\ncat > /dev/null\necho '   The simulation is started ...'\nsleep 30\n")
    exe.chmod(0o755)
    plan = types.SimpleNamespace(exe=types.SimpleNamespace(runnable=True, target=exe, launch=Launch("native", ""),
                                                           problem=""), folder=folder, in_path=folder / "case.in")
    runs = RunManager(settings)
    e = runs.add(ex.start(plan, on_close=ex.ON_CLOSE_STOP))
    try:
        w = ResultsWindow(None, settings=settings, runs=runs)
        qtbot.addWidget(w)
        w.show()
        w.open_folder(RES / "caja")
        w.show_terminal(folder, plan.in_path)
        assert w.sim_bar.count() == 2 and w.tab_index == 1 and w.views.currentWidget() is w.terminal_view
        assert w.sim_bar.tabText(1) == "● run" and w.sim_bar.tabText(0) == "caja"
        w.show_sim_tab(0)
        assert w.views.currentWidget() is not w.terminal_view
        w.show_terminal(folder)
        assert w.tab_index == 1 and w.views.currentWidget() is w.terminal_view
        w.close()
    finally:
        e.stop()


# ---------------------------------------------------------------------------------------------------------------------
# The session
# ---------------------------------------------------------------------------------------------------------------------

def test_the_session_is_saved_and_opened_again_asking(qtbot, window, tmp_path, settings, monkeypatch):
    from argus.ui.case_tabs import read_session
    from argus.ui.main_window import MainWindow

    w = window
    a, b = _case(tmp_path, "a"), _case(tmp_path, "b")
    w.open_in_tab(a)
    w.open_in_tab(b)
    w.case_bar.setCurrentIndex(0)
    w.save_session()
    sess = read_session(settings)
    assert [Path(c["in"]).parent.name for c in sess["cases"]] == ["a", "b"] and sess["active"] == 0
    # ARGUS opened again: it asks; «No» opens nothing.
    w2 = MainWindow()
    qtbot.addWidget(w2)
    asked = []
    monkeypatch.setattr(MainWindow, "_ask_restore", lambda self, s: asked.append(s) or False)
    with qtbot.waitSignal(w2.runs.restored, timeout=10000):
        w2.start_session()
    assert asked and w2.case_empty and w2.case_bar.count() == 1
    # «Reopen them»: each one in its tab, with the one that was shown.
    w3 = MainWindow()
    qtbot.addWidget(w3)
    monkeypatch.setattr(MainWindow, "_ask_restore", lambda self, s: True)
    with qtbot.waitSignal(w3.runs.restored, timeout=10000):
        w3.start_session()
    assert w3.case_bar.count() == 2 and w3.case_index == 0 and w3.input.path == a
    assert w3.cases[1].input.path == b
    # With a file given to open, the session is not reopened.
    w4 = MainWindow()
    qtbot.addWidget(w4)
    monkeypatch.setattr(MainWindow, "_ask_restore", lambda self, s: pytest.fail("asked"))
    with qtbot.waitSignal(w4.runs.restored, timeout=10000):
        w4.start_session(opened=True)
    assert w4.case_empty


@pytest.mark.skipif(os.name == "nt", reason="the penhmain used here is a sh script")
def test_with_a_simulation_running_the_session_opens_without_asking(qtbot, tmp_path, settings, monkeypatch):
    """The cases and their simulations, which kept running while ARGUS was closed: everything opens, without asking,
    each simulation in its tab (in its Terminal), with the most recent one shown."""
    from argus.ui.case_tabs import save_session
    from argus.ui.main_window import MainWindow
    from argus.ui.runs import RunManager

    in_a, in_b, other = _case(tmp_path, "a"), _case(tmp_path, "b"), _case(tmp_path, "c")
    before = RunManager(settings)  # the session before ARGUS was closed
    started = []
    for in_path in (in_a, in_b):
        exe = in_path.parent / "penhmain.x"
        exe.write_text("#!/bin/sh\ncat > /dev/null\necho '   The simulation is started ...'\nsleep 30\n")
        exe.chmod(0o755)
        plan = types.SimpleNamespace(exe=types.SimpleNamespace(runnable=True, target=exe,
                                                               launch=Launch("native", ""), problem=""),
                                     folder=in_path.parent, in_path=in_path)
        started.append(before.add(ex.start(plan, on_close=ex.ON_CLOSE_KEEP)))
        time.sleep(0.05)  # (b, launched after a)
    save_session(settings, [(other, other.with_suffix(".geo")), (in_a, in_a.with_suffix(".geo")),
                            (in_b, None)], 1, {"tabs": [str(RES / "caja")], "active": 0, "visible": False})
    monkeypatch.setattr(MainWindow, "_ask_restore", lambda self, s: pytest.fail("it must not ask"))
    try:
        w = MainWindow()
        qtbot.addWidget(w)
        w.show()
        with qtbot.waitSignal(w.runs.restored, timeout=20000):
            w.start_session()
        assert w.case_bar.count() == 3 and w.input.path == in_a  # (the tab that was shown)
        rw = w._results_window
        assert rw is not None and rw.isVisible()
        assert [rw.sim_bar.tabText(i).lstrip("● ") for i in range(rw.sim_bar.count())] == ["caja", "a", "b"]
        assert rw.primary().folder.path == in_b.parent and rw.views.currentWidget() is rw.terminal_view
        rw.show_sim_tab(1)
        assert rw.primary().folder.path == in_a.parent and rw.views.currentWidget() is rw.terminal_view
        assert [w.case_bar.tabText(i).startswith("● ") for i in range(3)] == [False, True, True]
        rw.shutdown()
        rw.close()
    finally:
        for e in started:
            e.stop()
