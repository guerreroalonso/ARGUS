"""Fourteenth review (0.22.1, ADR-032): everything again, and the Terminal of the simulation with the real penhmain.

Rafael (2026-12-02) asked for another round looking for errors and things that do not work, in everything, and to
check at the end that the terminals work as intended (0.19.0, ADR-028). What was done and found is in ADR-032; each
test here fails with 0.22.0. (This module does not import the other test modules: it runs in the public repository.)
"""

from __future__ import annotations

import os
import time
import types
from pathlib import Path

import pytest

from argus.penhan import execution as ex
from argus.penhan.programs import Launch

posix = pytest.mark.skipif(os.name == "nt", reason="the penhmain used here are sh scripts")

SLOW = r"""#!/bin/sh
cat > /dev/null
echo "   Initialising PENGEOM ..."
echo "   The simulation is started ..."
n=0
while [ $n -lt {reports} ]; do
  sleep {step}
  n=$((n+1))
  printf '   No. of simulated showers = %d.0000000E+02, time = %d.000E+00 s\n' $((n*10)) $n
done
echo "   *** END ***"
"""
FAILS = "#!/bin/sh\ncat > /dev/null\necho '   Initialising PENGEOM ...'\necho ' The material file is missing.'\n" \
        "echo 'IRETRN = 3055'\n"


def _plan(folder: Path, script: str) -> object:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "case.in").write_text("TITLE  fake\nNSIMSH 4000\nTIME   600\nDUMPP  30\n")
    exe = folder / "penhmain.x"
    exe.write_text(script)
    exe.chmod(0o755)
    choice = types.SimpleNamespace(runnable=True, target=exe, launch=Launch("native", ""), problem="")
    return types.SimpleNamespace(exe=choice, folder=folder, in_path=folder / "case.in")


def _wait(cond, timeout: float = 30.0) -> None:
    t0 = time.time()
    while not cond():
        if time.time() - t0 > timeout:
            raise AssertionError("timed out")
        time.sleep(0.05)


@pytest.fixture
def qt_settings():
    pytest.importorskip("PySide6")
    from argus.ui.settings import app_settings

    s = app_settings()
    for k in ("ejecutar", "runs", "lote", "session"):
        s.remove(k)
    yield s
    for k in ("ejecutar", "runs", "lote", "session"):
        s.remove(k)


def _rec(**kw) -> ex.RunRecord:
    base = dict(input="case.in", penhmain="penhmain.x", how="native", host=ex.HOST, on_close=ex.ON_CLOSE_STOP,
                launched=1000.0, nsimsh=1.0e8, time=600.0, dumpp=30.0)
    base.update(kw)
    return ex.RunRecord(**base)


def test_what_the_terminal_says_between_the_end_and_the_process_ending():
    """penhmain writes «*** END ***» a moment before its process ends: for that moment the Terminal said «Finished»
    with «Time left: unknown until the first report»."""
    pytest.importorskip("PySide6")
    from argus.ui.results.terminal_view import left_text

    rec = _rec()
    out = ("   The simulation is started ...\n   No. of simulated showers = 1.0000000E+05, time = 3.000E+01 s\n"
           "   No. of simulated showers = 2.0000000E+05, time = 6.000E+01 s\n   *** END ***\n")
    info = ex.parse_output(out)
    assert info.phase == "finished"
    c = ex.clock(rec, info, 1060.0, now=1061.0, running=True)
    assert c.left is None  # (nothing left to estimate)
    assert left_text(c, info, rec, True) == "finishing…"
    assert left_text(c, info, rec, False) == "–"
    # penhmain stopped by itself (IRETRN), still alive for a moment: no time left to tell either.
    stopped = ex.parse_output("   Initialising PENGEOM ...\n The file is missing.\nIRETRN = 3055\n")
    assert stopped.phase == "stopped"
    assert left_text(ex.clock(rec, stopped, 1001.0, now=1002.0, running=True), stopped, rec, True) == "–"
    # While it simulates, as before.
    going = ex.parse_output(out.rsplit("   ***", 1)[0])
    rec.started = 1000.0
    c = ex.clock(rec, going, 1060.0, now=1061.0, running=True)
    assert left_text(c, going, rec, True).startswith(("≈ ", "at most "))
    first = ex.parse_output("   The simulation is started ...\n")
    assert left_text(ex.clock(_rec(time=None), first, 1001.0, now=1002.0), first, _rec(time=None),
                     True) == "unknown until the first report"


def test_the_speed_in_the_terminal_reads_as_a_count():
    """«4844.16 per second», next to «128,967 primary particles of 100,000,000»."""
    pytest.importorskip("PySide6")
    from argus.ui.results.terminal_view import details_text, rate_text

    assert rate_text(4844.16) == "4,844" and rate_text(1234567.8) == "1,234,568" and rate_text(100.0) == "100"
    assert rate_text(99.96) == "100.0" and rate_text(12.345) == "12.3" and rate_text(10.0) == "10.0"
    assert rate_text(2.5) == "2.5" and rate_text(0.2512) == "0.251" and rate_text(0.004567) == "0.00457"
    rec = _rec(started=1003.0)
    info = ex.parse_output("   The simulation is started ...\n"
                           "   No. of simulated showers = 1.2896700E+05, time = 3.000E+01 s\n")
    c = ex.clock(rec, info, 1030.0, now=1033.0, running=True)
    text = details_text(c, rec, info, True)
    assert "128,967 primary particles of 100,000,000 (0.1%)" in text
    assert f"{rate_text(c.rate)} per second" in text and "." not in text.split(" per second")[0].rsplit(" ", 1)[-1]


@posix
def test_a_run_stopped_from_argus_is_not_news_the_next_time(tmp_path, qt_settings):
    """A run stopped by the user (here from another object, as another session would) was shown, the next time ARGUS
    was opened, as «penhmain finished while ARGUS was closed», in its Terminal and reopening the session without
    asking. What penhmain ended by itself while ARGUS was closed is still shown, once."""
    from argus.ui.runs import RunManager, item_phase, stopped_by_user

    old = RunManager(qt_settings)  # the session before
    stopped = old.add(ex.start(_plan(tmp_path / "stopped", SLOW.format(reports=60, step=0.5)),
                               on_close=ex.ON_CLOSE_STOP))
    ended = old.add(ex.start(_plan(tmp_path / "ended", SLOW.format(reports=1, step=0.1)), on_close=ex.ON_CLOSE_KEEP))
    failed = old.add(ex.start(_plan(tmp_path / "failed", FAILS), on_close=ex.ON_CLOSE_KEEP))
    _wait(lambda: ex.parse_output((stopped.folder / ex.OUTPUT).read_text()).started)
    assert stopped.stop() and not stopped.alive()
    _wait(lambda: not ended.alive() and not failed.alive())
    assert stopped_by_user(stopped) and not stopped_by_user(ended) and not stopped_by_user(failed)
    # (ARGUS was closed without its timer seeing them end: none is marked as seen.)
    assert [d["seen"] for d in ex.registry(qt_settings)] == [False, False, False]
    new = RunManager(qt_settings)
    found = ex.known_runs(qt_settings)
    assert {e.folder.name for e, _seen in found} == {"stopped", "ended", "failed"}
    shown = new.adopt(found)
    assert {e.folder.name for e in shown} == {"ended", "failed"}
    assert {item_phase(e) for e in shown} == {"finished", "stopped"}
    # The time after, nothing: all have been seen.
    assert ex.known_runs(qt_settings) == []


@pytest.mark.gui
@posix
def test_closing_argus_with_stop_and_opening_it_again(qtbot, tmp_path, monkeypatch, qt_settings):
    """«Stop penhmain and close»: the next time, ARGUS opens as always (it asks whether to reopen the session); it
    opened the Terminal saying that penhmain had finished while it was closed."""
    from argus.ui.main_window import MainWindow

    w = MainWindow()
    qtbot.addWidget(w)
    run = w.runs.add(ex.start(_plan(tmp_path / "a", SLOW.format(reports=60, step=0.5)), on_close=ex.ON_CLOSE_STOP))
    _wait(lambda: ex.parse_output((run.folder / ex.OUTPUT).read_text()).started)
    monkeypatch.setattr(MainWindow, "_ask_runs_on_close", lambda self, text, one: ex.ON_CLOSE_STOP)
    assert w._confirm_runs_on_close() and not run.alive()
    assert [d["seen"] for d in ex.registry(qt_settings)] == [True]
    assert (run.folder / ex.OUTPUT).read_text().rstrip().endswith(ex.STOP_MARK)
    # The session after.
    w2 = MainWindow()
    qtbot.addWidget(w2)
    asked = []
    monkeypatch.setattr(MainWindow, "_ask_restore", lambda self, sess: asked.append(sess) or False)
    w2._pending_session = {"cases": [{"in": str(run.folder / "case.in"), "geo": None}], "active": 0,
                           "results": {"tabs": [], "active": 0, "visible": False}}
    with qtbot.waitSignal(w2.runs.restored, timeout=30000) as sig:
        w2.runs.restore()
    assert sig.args[0] == []  # (seen and ended: forgotten)
    assert len(asked) == 1 and getattr(w2, "_results_window", None) is None
    assert "while ARGUS was closed" not in w2.statusBar().currentMessage()


@pytest.mark.gui
@posix
def test_how_a_run_ended_while_argus_was_closed_is_said(qtbot, tmp_path, qt_settings):
    """It always said «penhmain finished while ARGUS was closed», also for one that penhmain stopped with an error."""
    from argus.ui.main_window import MainWindow
    from argus.ui.runs import RunManager

    old = RunManager(qt_settings)
    failed = old.add(ex.start(_plan(tmp_path / "failed", FAILS), on_close=ex.ON_CLOSE_KEEP))
    _wait(lambda: not failed.alive())
    w = MainWindow()
    qtbot.addWidget(w)
    try:
        w._runs_restored(ex.known_runs(qt_settings))
        msg = w.statusBar().currentMessage()
        assert msg == "penhmain stopped (see its Terminal) while ARGUS was closed: case.in (failed)."
        rw = w._results_window
        assert rw.isVisible() and rw.views.currentWidget() is rw.terminal_view
        assert "IRETRN = 3055" in rw.terminal_view.state.text()
    finally:
        rw = getattr(w, "_results_window", None)
        if rw is not None:
            rw.close()


@pytest.mark.gui
def test_the_toolbar_of_the_3d_view_has_a_name(qtbot):
    """Qt warned («'objectName' not set for QToolBar '3D view'») each time the window saved its state."""
    from PySide6.QtWidgets import QToolBar

    from argus.ui.main_window import MainWindow

    w = MainWindow()
    qtbot.addWidget(w)
    bars = w.findChildren(QToolBar)
    assert bars and all(b.objectName() for b in bars), [b.windowTitle() for b in bars if not b.objectName()]


def test_the_numbers_of_the_summary_keep_one_notation():
    """In the same column of «Simulation summary»: «5.74e+04», «2.78e5», «3.58e+04»."""
    pytest.importorskip("PySide6")
    from argus.ui.results.summary_view import _num

    assert [_num(v, 3) for v in (57400.0, 278000.0, 35800.0, 4942.0)] == ["57400", "2.78e5", "35800", "4940"]
    assert _num(99999.6) == "100000" and _num(57412.0) == "57410" and _num(-57400.0, 3) == "-57400"
    # What had no exponent, as it was.
    assert [_num(v) for v in (0.5, 12.345, 0.0012345, 1234.0, 1.0e-4, 0.0)] == ["0.5", "12.35", "0.001234", "1234",
                                                                              "1.000e-4", "0"]


def test_the_numbers_of_a_ct_are_read_in_pieces(monkeypatch):
    """On Windows a .ct of 34 MB (2.4 million voxels) took 8.8 s to read, and 0.4 s on Linux: np.fromstring grows its
    result 4096 numbers at a time, and Windows copies it whole each time. Read in pieces cut at a line end it takes
    1.3 s there, with the same numbers."""
    import numpy as np

    from argus.pengeom import ct as C

    line = 14  # « 3 1.0000E+00\n»
    body = b"".join(b" %d %.4E\n" % (i % 7, i / 3.0) for i in range(5000)) + b"\n\n"
    assert len(body) == 5000 * line + 2
    whole = np.fromstring(body, dtype=np.float64, sep=" ")  # noqa: NPY201
    sizes = []
    real = np.fromstring
    monkeypatch.setattr(C, "NUMBERS_CHUNK", 1000)
    monkeypatch.setattr(np, "fromstring", lambda data, **kw: (sizes.append(len(data)), real(data, **kw))[1])
    assert np.array_equal(C._numbers(body), whole)
    assert len(sizes) > 50 and max(sizes) <= 1000  # (0.22.0: one call with everything)
    # A piece without numbers is skipped (of blanks only, NumPy returns a -1).
    blanks = body[:200 * line] + b"\n" * 2500 + body[200 * line:]
    assert np.array_equal(C._numbers(blanks), whole)
    # Something that is not a number, wherever it is: None (the slow reading then says in which voxel).
    assert C._numbers(body[:1400 * line] + b" 1 x\n" + body[1400 * line:]) is None
    # A line longer than a piece is read whole.
    wide = body[:10 * line] + b" 1" + b" " * 3000 + b"2.5\n" + body[10 * line:]
    assert np.array_equal(C._numbers(wide), np.concatenate([whole[:20], [1.0, 2.5], whole[20:]]))
    # And the reader of the .ct gives the same CT.
    mat = (np.arange(4 * 30 * 30) % 5).astype(np.int32).reshape(4, 30, 30)
    den = np.linspace(0.5, 2.0, mat.size).reshape(mat.shape)
    ct = C.read_ct_bytes(C.format_ct("t", (3.0, 3.0, 0.4), mat, den))
    assert np.array_equal(ct.material, mat) and np.allclose(ct.density, den, rtol=1e-3)
