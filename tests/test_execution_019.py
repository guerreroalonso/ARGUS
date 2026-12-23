"""0.19.0 (ADR-028): penhmain runs inside ARGUS, without a window. Its output is followed in the Terminal of the
results window with the time left; before running one chooses whether penhmain stops when ARGUS is closed or keeps
simulating in the background (ARGUS finds it again when it is opened); the runs prepared in parallel are run by ARGUS,
J at a time, and combined with penhmain-sum.

The penhmain used here are sh scripts that write what penhmain writes on the screen (and the real one, with
``ARGUS_PENHMAIN``)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import types
from pathlib import Path

import pytest

from argus.penhan import execution as ex
from argus.penhan.programs import Launch

posix = pytest.mark.skipif(os.name == "nt", reason="the penhmain used here are sh scripts")

REPORT = "   No. of simulated showers = {n:.7E}, time = {t:.3E} s"
SLOW = r"""#!/bin/sh
# penhmain de mentira que tarda: lee el .in y dice cuántas lleva cada {step} s ({reports} veces).
cat > /dev/null
echo "   Initialising PENGEOM ..."
echo "   Initialising PENELOPE ..."
echo "   The simulation is started ..."
n=0
while [ $n -lt {reports} ]; do
  sleep {step}
  n=$((n+1))
  printf '   No. of simulated showers = %d.0000000E+02, time = %d.000E+00 s\n' $((n*10)) $n
done
echo "   No. of simulated showers = {total:.7E}, time = 9.000E+00 s"
echo "   *** END ***"
"""


@pytest.fixture
def qt_settings():
    """The settings of the tests (a temporary .ini), without what this module notes (the runs, the choices)."""
    pytest.importorskip("PySide6")
    from argus.ui.settings import app_settings

    s = app_settings()
    groups = ("ejecutar", "runs", "lote")
    for k in groups:
        s.remove(k)
    yield s
    for k in groups:
        s.remove(k)


# The box case of the corpus of results (public), as test_run.py prepares it. (This module does not import the other
# test modules: some of them need files that are not in the public repository, and their importers are skipped there.)
CAJA = Path(__file__).parent / "corpus" / "resultados" / "caja"
MAT_HEADER = (" PENELOPE (v. 2018)  Material data file ...............\n Material: {name}  (278)\n"
              " Mass density = 1.00000000E+00 g/cm**3\n")


def _case(tmp_path: Path) -> Path:
    from argus.penhan.inputfile import parse_in_file

    d = tmp_path / "caso"
    d.mkdir()
    for n in ("caja.in", "caja.geo", "mcs-null.mcs"):
        shutil.copy(CAJA / n, d / n)
    for md in parse_in_file(d / "caja.in").model.materials:
        name = md.fname.strip()
        (d / name).write_text(MAT_HEADER.format(name=name.split(".")[0].upper()))
    return d / "caja.in"


def _fake(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


def _plan(folder: Path, *, reports: int = 3, step: float = 1.0, total: float = 4000.0, extra: str = "") -> object:
    """A folder with a .in and a penhmain that takes ``reports`` × ``step`` s (what ``execution.start`` needs of a
    ``run.RunPlan``)."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "case.in").write_text(f"TITLE  fake\nNSIMSH {total:g}\nTIME   600\nDUMPP  30\n{extra}")
    exe = _fake(folder / "penhmain.x", SLOW.format(reports=reports, step=step, total=total))
    choice = types.SimpleNamespace(runnable=True, target=exe, launch=Launch("native", ""), problem="")
    return types.SimpleNamespace(exe=choice, folder=folder, in_path=folder / "case.in")


def _wait(cond, timeout: float = 30.0) -> None:
    t0 = time.time()
    while not cond():
        if time.time() - t0 > timeout:
            raise AssertionError("timed out")
        time.sleep(0.05)


# ---------------------------------------------------------------------------------------------------------------------
# What penhmain writes, and the clock
# ---------------------------------------------------------------------------------------------------------------------

def test_the_output_of_penhmain_is_understood():
    """The lines of penhmain.f (1273, 1310, 1327-1329 and 1338-1339), as the real one writes them."""
    info = ex.parse_output("   Initialising PENGEOM ...\n   Initialising PENELOPE ...\n")
    assert info.phase == "initializing" and info.step == "Initialising PENELOPE ..."
    info = ex.parse_output("   Initialising PENGEOM ...\n   The simulation is started ...\n")
    assert info.phase == "simulating" and info.started and info.started_last and not info.reports
    text = ("   The simulation is started ...\n" + REPORT.format(n=315312, t=30.0) + "\n"
            + REPORT.format(n=519192, t=47.76) + "\n")
    info = ex.parse_output(text)
    assert info.phase == "simulating" and info.reports == [(315312.0, 30.0), (519192.0, 47.76)]
    assert info.last_is_report and not info.started_last
    info = ex.parse_output(text + "   *** END ***\n")
    assert info.phase == "finished" and info.finished and not info.last_is_report
    info = ex.parse_output("   The simulation is started ...\nERROR: reading the file water.mat\nIRETRN = 3112\n")
    assert info.phase == "stopped" and info.reason == "ERROR: reading the file water.mat (IRETRN = 3112)"
    info = ex.parse_output("   **** The simulation was already completed.\n")
    assert info.phase == "finished" and info.already
    info = ex.parse_output("   The simulation is started ...\nAt line 1033 of file penelope.f\n"
                           "Fortran runtime error: End of file\n")
    assert info.phase == "error" and "End of file" in info.reason
    info = ex.parse_output("   The simulation is started ...\n" + ex.STOP_MARK + "\n")
    assert info.phase == "killed"
    # A line still being written (without its end) waits.
    p = ex.OutputParser()
    p.feed("   No. of simulated showers = 1.0000000E+02, ti")
    assert not p.reports
    p.feed("me = 1.000E+00 s\n")
    assert p.reports == [(100.0, 1.0)]


def _rec(**kw) -> ex.RunRecord:
    base = dict(input="case.in", penhmain="penhmain.x", how="native", host=ex.HOST, on_close=ex.ON_CLOSE_STOP,
                launched=1000.0, nsimsh=1.0e6, time=3600.0, dumpp=60.0)
    base.update(kw)
    return ex.RunRecord(**base)


def test_the_clock_before_and_after_the_first_report():
    rec = _rec(started=1003.0)
    # Initializing: TIME has not started counting.
    c = ex.clock(rec, ex.parse_output("   Initialising PENELOPE ...\n"), None, now=1002.0)
    assert c.elapsed == 2.0 and c.left is None and c.next_report == pytest.approx(58.0)
    # Simulating, before the first report: only what is left of TIME (counted from the start of the simulation).
    started = ex.parse_output("   The simulation is started ...\n")
    c = ex.clock(rec, started, 1003.0, now=1033.0)
    assert c.left == pytest.approx(3600.0 - 30.0) and c.bound and c.by == "time"
    assert c.next_report == pytest.approx(27.0) and c.progress == pytest.approx(30.0 / 3600.0)
    # One report: the speed since the start of the simulation (without the initialization).
    one = ex.parse_output("   The simulation is started ...\n" + REPORT.format(n=100000, t=63.0) + "\n")
    c = ex.clock(rec, one, 1063.0, now=1073.0)  # the report was written at 1063 (60 s after the start)
    assert c.rate == pytest.approx(100000 / 60.0) and not c.bound and c.by == "showers"
    assert c.left == pytest.approx((1e6 - 1e5) / (1e5 / 60.0) - 10.0)
    assert c.progress == pytest.approx(0.1) and c.next_report == pytest.approx(50.0)
    # Two reports: the speed between them; TIME ends it first if it runs out before NSIMSH.
    two = ex.parse_output("   The simulation is started ...\n" + REPORT.format(n=100000, t=63.0) + "\n"
                          + REPORT.format(n=150000, t=123.0) + "\n")
    c = ex.clock(rec, two, 1123.0, now=1123.0)
    assert c.rate == pytest.approx(50000 / 60.0) and c.by == "showers"
    assert c.left == pytest.approx(850000 / (50000 / 60.0))
    short = _rec(started=1003.0, time=200.0)
    c = ex.clock(short, two, 1123.0, now=1123.0)
    assert c.by == "time" and c.left == pytest.approx(1003.0 + 200.0 - 1123.0) and not c.bound


def test_the_clock_without_limits_and_at_the_end():
    # Without TIME and before any report (2e9 s): unknown, not «63 years».
    rec = _rec(time=None, started=1003.0)
    started = ex.parse_output("   The simulation is started ...\n")
    c = ex.clock(rec, started, 1003.0, now=1010.0)
    assert c.left is None and c.by is None
    # Without DUMPP penhmain reports once a day; with DUMPP ≥ 1e10, never until the end.
    assert _rec(dumpp=None).period == 86400.0 and _rec(dumpp=1e10).period is None
    assert ex.clock(_rec(dumpp=1e12, started=1003.0), started, 1003.0, now=1010.0).next_report is None
    # RESUME: with only one report the speed is not known (the count includes the previous runs).
    resumed = _rec(resume=True, started=1003.0)
    one = ex.parse_output("   The simulation is started ...\n" + REPORT.format(n=900000, t=5063.0) + "\n")
    c = ex.clock(resumed, one, 1063.0, now=1070.0)
    assert c.rate is None and c.bound and c.left == pytest.approx(1003.0 + 3600.0 - 1070.0)
    # Finished: the time it took, and no time left.
    end = ex.parse_output("   The simulation is started ...\n" + REPORT.format(n=1e6, t=600.0) + "\n   *** END ***\n")
    c = ex.clock(_rec(started=1003.0, ended=1600.0), end, 1600.0, now=5000.0, running=False)
    assert c.elapsed == 600.0 and c.left is None and c.progress == 1.0
    assert (ex.fmt_clock(42), ex.fmt_clock(725), ex.fmt_clock(3723), ex.fmt_clock(2 * 86400 + 3661)) == (
        "0:42", "12:05", "1:02:03", "2 d 01:01:01")
    assert ex.target_showers(None) == ex.target_showers(0.5) == 2.0e9 and ex.allotted_time(0.5) == 100.0


def test_the_record_and_the_script(tmp_path):
    rec = _rec(on_close=ex.ON_CLOSE_KEEP, decays=True)
    ex.write_record(tmp_path, rec)
    again = ex.read_record(tmp_path)
    assert again == rec and json.loads((tmp_path / ex.RECORD).read_text())["kind"] == "run"
    assert [p.name for p in tmp_path.iterdir()] == [ex.RECORD]  # (no temporary file left)
    (tmp_path / ex.RECORD).write_text('{"kind": "run", "input": 3}')
    assert ex.read_record(tmp_path) is None
    (tmp_path / ex.RECORD).write_text("not json")
    assert ex.read_record(tmp_path) is None
    text = ex.script_text("my case.in", "penhmain.x")
    assert ("GFORTRAN_UNBUFFERED_PRECONNECTED=y PENHAN_JOBS=1 './penhmain.x' < 'my case.in' > penhmain.out 2>&1 &"
            in text)
    assert 'echo "$argus_pid" > argus-pid' in text and ex.SCRIPT_MARK in text
    # Another file with its name, that ARGUS did not write, is not touched.
    (tmp_path / ex.SCRIPT).write_text("#!/bin/sh\necho mine\n")
    s = ex.write_script(tmp_path, "case.in", "penhmain.x")
    assert s.name == "argus-penhmain-2.sh" and (tmp_path / ex.SCRIPT).read_text() == "#!/bin/sh\necho mine\n"
    assert ex.write_script(tmp_path, "other.in", "penhmain.x") == s and "other.in" in s.read_text()


# ---------------------------------------------------------------------------------------------------------------------
# Running it
# ---------------------------------------------------------------------------------------------------------------------

@posix
def test_penhmain_runs_without_a_window_and_its_output_is_followed(tmp_path):
    plan = _plan(tmp_path / "case", reports=3, step=0.5)
    (plan.folder / ex.OUTPUT).write_text("the output of a previous run\n")
    e = ex.start(plan, on_close=ex.ON_CLOSE_KEEP)
    assert e.own and e.alive() and e.record.script == ex.SCRIPT
    rec = ex.read_record(plan.folder)
    assert (rec.input, rec.penhmain, rec.how, rec.on_close, rec.nsimsh, rec.time, rec.dumpp) == (
        "case.in", "penhmain.x", "native", ex.ON_CLOSE_KEEP, 4000.0, 600.0, 30.0)
    seen = set()

    def follow():
        e.observe()
        seen.add(e.info().phase)
        return not e.alive()

    _wait(follow)
    e.observe()
    info = e.info()
    assert info.phase == "finished" and e.rc() == "0" and "simulating" in seen
    assert info.reports[-1] == (4000.0, 9.0) and "previous run" not in e.tail.text
    rec = ex.read_record(plan.folder)
    assert rec.started is not None and rec.ended is not None and rec.launched <= rec.started <= rec.ended
    c = e.clock()
    assert c.progress == 1.0 and c.left is None and c.elapsed == pytest.approx(rec.ended - rec.launched)
    assert e.pid() is not None
    # The temporary output of sh was empty: it is removed (it is not in the folder of the case).
    _wait(lambda: not os.path.exists(rec.launcher_log), 5)
    assert sorted(p.name for p in plan.folder.iterdir()) == sorted(
        ["case.in", "penhmain.x", ex.OUTPUT, ex.RECORD, ex.SCRIPT, ex.PID_FILE, ex.RC_FILE])


@posix
def test_penhmain_is_stopped_from_argus_and_from_another_session(tmp_path):
    plan = _plan(tmp_path / "a", reports=60, step=0.5)
    e = ex.start(plan, on_close=ex.ON_CLOSE_STOP)
    _wait(lambda: e.observe() is not None and e.info().phase == "simulating")
    assert e.stop() and not e.alive()
    e.observe()
    assert e.info().phase == "killed" and e.rc() == ex.STOPPED
    text = (plan.folder / ex.OUTPUT).read_text()
    assert text.count(ex.STOP_MARK) == 1 and "*** END ***" not in text
    assert ex.read_record(plan.folder).stopped is not None
    # A run launched by another session of ARGUS (or by this one before it was closed): found by its record.
    plan2 = _plan(tmp_path / "b", reports=60, step=0.5)
    first = ex.start(plan2, on_close=ex.ON_CLOSE_KEEP)
    _wait(lambda: first.pid() is not None)
    other = ex.attach(plan2.folder)
    assert other is not None and not other.own and other.alive() and other.record.on_close == ex.ON_CLOSE_KEEP
    assert "launched from ARGUS" in ex.running_text(plan2.folder)
    assert other.stop() and not other.alive()
    _wait(lambda: not first.alive(), 10)
    other.observe()
    assert other.info().phase == "killed"
    assert (plan2.folder / ex.OUTPUT).read_text().count(ex.STOP_MARK) == 1
    assert ex.running_text(plan2.folder) is None


@posix
def test_why_penhmain_could_not_run_is_said(tmp_path):
    plan = _plan(tmp_path / "c")
    _fake(plan.exe.target, "#!/no/such/interpreter\n")
    e = ex.start(plan, on_close=ex.ON_CLOSE_STOP)
    _wait(lambda: not e.alive())
    e.observe()
    info = e.info()
    assert info.phase == "error" and "exit code" in info.reason
    assert "ARGUS: penhmain ended with exit code" in (plan.folder / ex.OUTPUT).read_text()


def test_how_it_is_launched_on_windows(tmp_path, monkeypatch):
    """On Windows: a Linux penhmain with WSL (wsl.exe, hidden, alive while it runs) and a Windows one directly, with
    its input and output in files; both outside the job of ARGUS if they can be (some launchers kill their processes
    when they close)."""
    calls = []

    class FakeProcess:
        pid = 4321

        def __init__(self, argv, **kw):
            if kw.get("creationflags", 0) & ex.CREATE_BREAKAWAY_FROM_JOB and refuse:
                err = OSError("access denied")
                err.winerror = 5
                raise err
            calls.append((argv, kw))

        def wait(self):
            return 0

    monkeypatch.setattr(ex, "wsl_executable", lambda: Path("C:/Windows/System32/wsl.exe"))
    refuse = False
    plan = _plan(tmp_path / "w")
    plan.exe.launch = Launch("wsl", "")
    e = ex.start(plan, on_close=ex.ON_CLOSE_KEEP, host="windows", popen=FakeProcess)
    argv, kw = calls[-1]
    assert argv[1:] == ["--cd", os.path.abspath(plan.folder), "-e", "sh", ex.SCRIPT]
    assert Path(argv[0]).name == "wsl.exe" and kw["stdin"] == subprocess.DEVNULL
    assert kw["creationflags"] & ex.CREATE_BREAKAWAY_FROM_JOB and kw["creationflags"] & ex.NO_WINDOW == ex.NO_WINDOW
    assert e.record.how == "wsl" and e.record.host == "windows" and (plan.folder / ex.SCRIPT).is_file()
    # A Windows penhmain: started directly; ARGUS notes its PID (there is no script).
    refuse = True
    plan = _plan(tmp_path / "n")
    plan.exe.target = plan.exe.target.rename(plan.folder / "penhmain.exe")
    e = ex.start(plan, on_close=ex.ON_CLOSE_STOP, host="windows", popen=FakeProcess)
    argv, kw = calls[-1]
    assert argv == [str(plan.folder / "penhmain.exe")] and kw["env"]["GFORTRAN_UNBUFFERED_PRECONNECTED"] == "y"
    assert not kw["creationflags"] & ex.CREATE_BREAKAWAY_FROM_JOB  # refused by the job: without it
    assert e.record.script == "" and not (plan.folder / ex.SCRIPT).exists()
    assert (plan.folder / ex.PID_FILE).read_text() == "4321"
    _wait(lambda: e.rc() == "0", 5)


def test_runs_launched_from_argus_are_found_again(tmp_path):
    from PySide6.QtCore import QSettings

    s = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    folders = []
    for name, ended in (("running", None), ("ended", 2000.0), ("seen", 2000.0), ("replaced", None)):
        d = tmp_path / name
        d.mkdir()
        rec = _rec(launched=1000.0, ended=ended)
        ex.write_record(d, rec)
        (d / ex.RC_FILE).write_text("" if ended is None else "0")
        (d / ex.PID_FILE).write_text(str(os.getpid()))  # (a process that is running in that folder? not this one)
        folders.append(d)
        e = ex.Execution(d, rec)
        ex.remember(s, e)
    ex.mark_seen(s, ex.Execution(folders[2], ex.read_record(folders[2])))
    ex.write_record(folders[3], _rec(launched=1500.0))  # another run has started there since
    found = ex.known_runs(s)
    names = {e.folder.name: seen for e, seen in found}
    assert names == {"running": False, "ended": False}
    assert [Path(d["folder"]).name for d in ex.registry(s)] == ["running", "ended"]
    ex.forget(s, folders[0])
    assert [Path(d["folder"]).name for d in ex.registry(s)] == ["ended"]


# ---------------------------------------------------------------------------------------------------------------------
# Runs in parallel, launched together
# ---------------------------------------------------------------------------------------------------------------------

def _batch(root: Path, durations: list[int]) -> list[str]:
    runs = []
    for k, n in enumerate(durations, 1):
        d = root / f"run-{k:02d}"
        _plan(d, reports=n, step=0.5, total=1000.0 * n)
        (d / "dump.dmp").write_text("a dump\n   *** END ***\n")
        runs.append(d.name)
    return runs


@posix
def test_parallel_runs_are_run_j_at_a_time(tmp_path):
    root = tmp_path / "par"
    runs = _batch(root, [2, 3, 2, 2])
    b = ex.start_batch(root, runs, "case.in", "penhmain.x", "native", jobs=2, on_close=ex.ON_CLOSE_STOP)
    assert b.alive() and ex.read_record(root).kind == "batch" and ex.read_record(root).runs == runs
    assert all(ex.read_record(root / r).batch == ".." for r in runs)
    most = 0
    waited = set()

    def follow():
        nonlocal most
        b.observe()
        running = len(b.running())
        most = max(most, running)
        waited.update(e.folder.name for e in b.runs if e.queued and e.alive())
        return not b.alive()

    _wait(follow, 60)
    b.observe()
    assert most == 2 and {"run-03", "run-04"} <= waited
    assert b.rc() == ex.BATCH_DONE and b.phase() == "finished"
    assert [e.info().phase for e in b.runs] == ["finished"] * 4 and [e.rc() for e in b.runs] == ["0"] * 4
    # Those that waited started when another ended: their clock counts from then.
    assert ex.read_record(root / "run-03").launched > b.record.launched + 0.5
    c = b.clock()
    assert c.progress == pytest.approx(1.0) and c.showers == pytest.approx(9000.0)


@posix
def test_parallel_runs_are_stopped_and_those_waiting_are_not_started(tmp_path):
    root = tmp_path / "par"
    runs = _batch(root, [40, 40, 40])
    b = ex.start_batch(root, runs, "case.in", "penhmain.x", "native", jobs=1, on_close=ex.ON_CLOSE_KEEP)
    _wait(lambda: b.observe() is not None and b.runs[0].info().phase == "simulating")
    # One that waits, stopped: it is not started (the others go on).
    third = b.runs[2]
    assert third.queued and third.info().phase == "queued" and third.stop()
    third.observe()
    assert third.info().phase == "killed" and not third.alive() and b.alive()
    assert b.stop() and not b.alive()
    b.observe()
    assert [e.info().phase for e in b.runs] == ["killed", "skipped", "killed"]
    assert b.rc() == ex.STOPPED and b.phase() == "killed"
    assert (root / "run-01" / ex.OUTPUT).read_text().count(ex.STOP_MARK) == 1
    assert not (root / "run-02" / ex.OUTPUT).exists()


@posix
def test_parallel_runs_are_combined_with_penhmain_sum(tmp_path):
    """When all end well, the script runs combine.sh with the penhmain-sum given (here one that only notes what it
    reads and writes a summary); stopped, it does not."""
    import argus.penhan.batch as bt

    root = tmp_path / "par"
    runs = _batch(root, [1, 1])
    plan = types.SimpleNamespace(variants=[types.SimpleNamespace(folder="", runs=[types.SimpleNamespace(folder=r)
                                                                                  for r in runs])],
                                 with_wsl=False)
    (root / "combine.sh").write_text(bt.combine_scripts(plan)["combine.sh"])
    fake_sum = _fake(tmp_path / "bin" / "penhmain-sum", "#!/bin/sh\ncat > read.txt\necho ' penhmain-sum' > "
                     "penhmain-res.dat\necho '   ***  END  ***'\n")
    b = ex.start_batch(root, runs, "case.in", "penhmain.x", "native", jobs=2, on_close=ex.ON_CLOSE_STOP,
                       combine_with=str(fake_sum))
    _wait(lambda: not b.alive(), 60)
    assert b.rc() == ex.BATCH_DONE
    assert (root / "sum" / "penhmain-res.dat").is_file(), (root / ex.BATCH_COMBINE_OUT).read_text()
    assert (root / "sum" / "read.txt").read_text().split() == ["../run-01/dump.dmp", "../run-02/dump.dmp"]


@posix
def test_windows_penhmain_runs_are_started_by_argus_and_go_on_when_it_is_opened(tmp_path, monkeypatch):
    """With a Windows penhmain there is no sh: ARGUS starts them J at a time (here the «Windows» process is the sh
    script, started without the Windows flags). Those waiting when ARGUS is closed start when it is opened again."""

    def popen_windows(argv, popen, **kw):
        return subprocess.Popen(["sh", argv[0]], **kw)  # (the flags of Windows do not exist here)

    monkeypatch.setattr(ex, "_popen_windows", popen_windows)
    root = tmp_path / "par"
    runs = _batch(root, [1, 1, 1])
    b = ex.start_batch(root, runs, "case.in", "penhmain.x", "native", jobs=2, on_close=ex.ON_CLOSE_KEEP,
                       host="windows")
    assert b.native and ex.read_record(root).script == "" and not (root / ex.BATCH_SCRIPT).exists()
    most = 0

    def follow():
        nonlocal most
        b.observe()
        most = max(most, len(b.running()))
        return not b.alive()

    _wait(follow, 60)
    b.observe()
    assert most == 2 and b.rc() == ex.BATCH_DONE and [e.info().phase for e in b.runs] == ["finished"] * 3
    assert all((root / r / ex.PID_FILE).read_text().strip().isdigit() for r in runs)
    # ARGUS was closed with two runs waiting: when it is opened, it goes on starting them.
    root2 = tmp_path / "par2"
    runs = _batch(root2, [1, 1])
    for r in runs:
        rec = ex.RunRecord("case.in", "penhmain.x", "native", ex.HOST, ex.ON_CLOSE_KEEP, 1000.0, batch="..",
                           queued=True)
        ex.write_record(root2 / r, rec)
        (root2 / r / ex.RC_FILE).write_text("")
        (root2 / r / ex.PID_FILE).write_text("")
    ex.write_record(root2, ex.RunRecord("case.in", "penhmain.x", "native", ex.HOST, ex.ON_CLOSE_KEEP, 1000.0,
                                        kind="batch", runs=runs, jobs=1))
    (root2 / ex.RC_FILE).write_text("")
    found, keep = ex.check_registry([{"folder": str(root2), "input": "case.in", "launched": 1000.0, "seen": False,
                                      "kind": "batch"}])
    assert len(found) == 1 and keep
    again = found[0][0]
    assert isinstance(again, ex.BatchExecution) and [e.info().phase for e in again.runs] == ["queued"] * 2
    again.start_queue()
    _wait(lambda: again.observe() is not None and not again.alive(), 60)
    assert [e.info().phase for e in again.runs] == ["finished"] * 2 and again.rc() == ex.BATCH_DONE


# ---------------------------------------------------------------------------------------------------------------------
# With the real penhmain
# ---------------------------------------------------------------------------------------------------------------------

REAL = os.environ.get("ARGUS_PENHMAIN")
MATS = os.environ.get("ARGUS_PENHMAIN_MATS")


@posix
@pytest.mark.skipif(not REAL or not MATS, reason="ARGUS_PENHMAIN and ARGUS_PENHMAIN_MATS: a real penhmain")
def test_the_countdown_with_the_real_penhmain(tmp_path):
    """TIME 32 s and DUMPP 30 s: penhmain reports at 30 s from its start (initialization included) and ends 32 s
    after the end of the initialization; the countdown says so."""
    from argus.penhan import run as rn
    from argus.penhan import sections as sc
    from argus.penhan.inputfile import parse_in_file, write_in_text

    folder = tmp_path / "real"
    folder.mkdir()
    for n in ("caja.in", "caja.geo", "mcs-null.mcs"):
        shutil.copy(CAJA / n, folder / n)
    in_path = folder / "caja.in"
    doc = parse_in_file(in_path)
    for md in doc.model.materials:
        shutil.copy(Path(MATS) / md.fname.strip(), folder / md.fname.strip())
    sc.set_value(doc, "NSIMSH", [1e9])
    sc.set_value(doc, "LTRACK", None)
    sc.set_value(doc, "TIME", [32.0])
    sc.set_value(doc, "DUMPP", [30.0])
    in_path.write_bytes(write_in_text(doc).encode("latin-1"))
    plan = rn.plan_run(in_path, parse_in_file(in_path), penhmain=REAL, launch_fn=lambda _i: Launch("native", ""))
    rn.install_exe(plan.exe)
    e = ex.start(plan, on_close=ex.ON_CLOSE_STOP)
    predicted = []

    def follow():
        e.observe()
        c = e.clock()
        if c.left is not None and e.info().reports:
            predicted.append(time.time() + c.left)
        return not e.alive()

    _wait(follow, 300)
    e.observe()
    info = e.info()
    assert info.phase == "finished", e.tail.text
    assert len(info.reports) == 2 and info.reports[0][1] == pytest.approx(30.0, abs=0.5)
    rec = e.record
    assert rec.started - rec.launched < 20.0
    # After the report, the end was predicted to within a second or two (by TIME).
    assert predicted and abs(predicted[0] - rec.ended) < 3.0
    assert rec.ended - rec.started == pytest.approx(32.0, abs=2.0)


# ---------------------------------------------------------------------------------------------------------------------
# The interface
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.gui
@posix
def test_the_terminal_of_the_results_window(qtbot, tmp_path, qt_settings):
    from argus.ui.results.window import ResultsWindow
    from argus.ui.runs import RunManager

    plan = _plan(tmp_path / "case", reports=40, step=0.5)
    runs = RunManager(qt_settings)
    e = runs.add(ex.start(plan, on_close=ex.ON_CLOSE_STOP))
    w = ResultsWindow(None, settings=qt_settings, runs=runs)
    qtbot.addWidget(w)
    w.show()
    w.show_terminal(plan.folder, plan.in_path)
    tv = w.terminal_view
    assert w.views.currentWidget() is tv and w.tree.currentItem().text(0) == "Terminal"
    qtbot.waitUntil(lambda: "primary particles of 4,000" in tv.details.text(), timeout=30000)
    assert "Simulating" in tv.state.text() and tv.stop_btn.isEnabled() and tv.close_row.isVisible()
    assert tv.left.text().startswith("≈ ") and "penhmain is running" in w.state_label.text()
    assert "The simulation is started" in tv.text.toPlainText() and tv.rb_stop.isChecked()
    # What happens when ARGUS is closed can be changed while it runs.
    tv.rb_keep.setChecked(True)
    assert ex.read_record(plan.folder).on_close == ex.ON_CLOSE_KEEP
    tv.stop_current(confirm=False)
    qtbot.waitUntil(lambda: "Stopped from ARGUS" in tv.state.text(), timeout=30000)
    assert not tv.stop_btn.isEnabled() and not tv.close_row.isVisible() and tv.elapsed_title.text() == "Ran for"
    assert ex.STOP_MARK in tv.text.toPlainText() and not e.alive()
    w.close()


@pytest.mark.gui
@posix
def test_closing_argus_stops_or_keeps_the_runs(qtbot, tmp_path, monkeypatch, qt_settings):
    from argus.ui.main_window import MainWindow

    w = MainWindow()
    qtbot.addWidget(w)
    stop_run = w.runs.add(ex.start(_plan(tmp_path / "a", reports=60, step=0.5), on_close=ex.ON_CLOSE_STOP))
    keep_run = w.runs.add(ex.start(_plan(tmp_path / "b", reports=60, step=0.5), on_close=ex.ON_CLOSE_KEEP))
    asked = []
    monkeypatch.setattr(MainWindow, "_ask_runs_on_close", lambda self, text, one: asked.append(text) or "")
    w._update_runs_indicator()
    assert not w.runs_button.isHidden() and "2 simulations" in w.runs_button.text()
    # «Cancel»: ARGUS is not closed.
    assert not w._confirm_runs_on_close() and len(asked) == 1 and "case.in (a)" in asked[0]
    assert "case.in (b)" not in asked[0]  # (it keeps running: nothing to ask)
    # «Keep simulating in the background»: it is noted.
    monkeypatch.setattr(MainWindow, "_ask_runs_on_close", lambda self, text, one: ex.ON_CLOSE_KEEP)
    assert w._confirm_runs_on_close() and stop_run.record.on_close == ex.ON_CLOSE_KEEP
    assert stop_run.alive() and keep_run.alive()
    # «Stop penhmain and close».
    stop_run.set_on_close(ex.ON_CLOSE_STOP)
    monkeypatch.setattr(MainWindow, "_ask_runs_on_close", lambda self, text, one: ex.ON_CLOSE_STOP)
    assert w._confirm_runs_on_close()
    assert not stop_run.alive() and keep_run.alive()
    keep_run.stop()
    w.runs.poll()
    assert w.runs_button.isHidden()


@pytest.mark.gui
@posix
def test_argus_finds_again_the_runs_that_kept_running(qtbot, tmp_path, qt_settings):
    """A run launched «before ARGUS was closed» (with the same settings) is shown in its Terminal when it is opened;
    one that ended meanwhile, too (once)."""
    from argus.ui.main_window import MainWindow
    from argus.ui.runs import RunManager

    old = RunManager(qt_settings)  # the session before
    running = old.add(ex.start(_plan(tmp_path / "running", reports=60, step=0.5), on_close=ex.ON_CLOSE_KEEP))
    ended = old.add(ex.start(_plan(tmp_path / "ended", reports=1, step=0.1), on_close=ex.ON_CLOSE_KEEP))
    _wait(lambda: not ended.alive())
    w = MainWindow()
    qtbot.addWidget(w)
    w.runs = RunManager(qt_settings, w)
    w.runs.restored.connect(w._runs_restored)
    try:
        with qtbot.waitSignal(w.runs.restored, timeout=30000) as sig:
            w.runs.restore()
        assert {e.folder.name for e, _seen in sig.args[0]} == {"running", "ended"}
        rw = w._results_window
        assert rw is not None and rw.isVisible() and rw.views.currentWidget() is rw.terminal_view
        assert rw.primary().folder.path == running.folder
        assert "kept simulating while ARGUS was closed" in w.statusBar().currentMessage()
        assert w.runs.find(running.folder) is not None and not w.runs.find(running.folder).own
        # The next time, the one that ended (now seen) is no longer shown.
        assert {Path(d["folder"]).name for d in ex.registry(qt_settings)} == {"running", "ended"}
        found = ex.known_runs(qt_settings)
        assert {e.folder.name for e, _s in found} == {"running"}
    finally:
        running.stop()
        rw = getattr(w, "_results_window", None)
        if rw is not None:
            rw.close()
        qt_settings.remove(ex.REGISTRY_KEY)


@pytest.mark.gui
@posix
def test_the_run_dialog_proposes_to_report_more_often(qtbot, tmp_path, qt_settings):
    from argus.penhan import sections as sc
    from argus.session import open_case
    from argus.ui.input_controller import InputController
    from argus.ui.run_dialog import RunDialog

    in_path = _case(tmp_path)
    in_path.write_text(in_path.read_text().replace("DUMPP  30", "DUMPP  3600"))
    cf = open_case(in_path)
    ctrl = InputController(cf.input_doc, in_path)
    dlg = RunDialog(None, ctrl, cf.session, qt_settings)
    qtbot.addWidget(dlg)
    assert dlg.follow_row.isVisibleTo(dlg) and "every 1 h (DUMPP)" in dlg.follow_text.text()
    dlg.follow_btn.click()
    assert sc.value(ctrl.doc, "DUMPP") == [60.0] and not dlg.follow_row.isVisibleTo(dlg)
    assert "Terminal" in dlg.term_state.text() and not hasattr(dlg, "rb_linux")


@pytest.mark.gui
@posix
def test_the_parallel_simulations_are_run_from_argus(qtbot, tmp_path, qt_settings):
    from argus.penhan.inputfile import parse_in_file
    from argus.ui.batch_dialog import BatchDialog
    from argus.ui.results.window import ResultsWindow
    from argus.ui.runs import RunManager

    case = _case(tmp_path)  # (.mat files with the header of PENELOPE: if not, penhmain would not accept the runs)
    exe = _fake(tmp_path / "programs" / "penhmain.x", SLOW.format(reports=2, step=0.3, total=2000.0))
    qt_settings.setValue("sim/penhmain", str(exe))
    try:
        dlg = BatchDialog(None, case, parse_in_file(case), qt_settings, "paralelo")
        qtbot.addWidget(dlg)
        dlg.nruns.setValue(3)
        dlg.jobs.setValue(2)
        dlg.dest.setText(str(tmp_path / "par"))
        assert dlg.run_now.isChecked() and dlg.go.text() == "Prepare and run"
        dlg.rb_stop.setChecked(False)
        dlg.rb_keep.setChecked(False)
        dlg._preview()
        dlg.rb_keep.setChecked(True)
        assert dlg.go.isEnabled(), dlg.status.text()
        with qtbot.waitSignal(dlg.runBatch, timeout=60000) as sig:
            dlg.prepare()
        b = sig.args[0]
        assert isinstance(b, ex.BatchExecution) and b.record.jobs == 2 and b.record.on_close == ex.ON_CLOSE_KEEP
        assert "running in ARGUS, 2 at a time" in dlg.status.text()
        runs = RunManager(qt_settings)
        runs.add_batch(b)
        w = ResultsWindow(None, settings=qt_settings, runs=runs)
        qtbot.addWidget(w)
        w.show()
        w.show_terminal(b.folder)
        tv = w.terminal_view
        assert tv.which.isVisible() and tv.which.count() == 3 and tv.stop_all_btn.isVisible()
        qtbot.waitUntil(lambda: not b.alive(), timeout=60000)
        tv.refresh()
        assert "finished" in tv.which.itemText(2) and b.phase() == "finished"
        assert {Path(d["folder"]).name for d in ex.registry(qt_settings)} == {"par"}
        w.close()
    finally:
        qt_settings.remove("sim/penhmain")
        qt_settings.remove(ex.REGISTRY_KEY)
