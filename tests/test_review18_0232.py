"""0.23.2 (17th review, by Claude Opus 5.6; ADR-038): the whole program again, first what is newest: PENHAN 2026.5 of
ARGUS, run for real with its own examples and with Rafael's cases.

Each test fails on 0.23.1. Those marked ``real`` run the PENHAN 2026.5 programs of Linux (ARGUS_TEST_PENHAN_HOME).
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import time
from pathlib import Path

import pytest

from argus.penhan import bundle as bd
from argus.penhan import execution as ex
from argus.penhan import programs as pg
from argus.penhan import run as rn
from argus.penhan.inputfile import parse_in_file, parse_in_text
from argus.results.folder import ResultsFolder

sys.path.insert(0, str(Path(__file__).parent))
from test_penhan_bundle_0230 import (  # noqa: E402, F401
    POSIX,
    REAL,
    REAL_HOME,
    _real_case,
    _wait,
    bundle,
    no_own_penhmain,
    real,
)
from test_review12_dumps import case, dump  # noqa: E402
from test_run import CAJA, _case  # noqa: E402

# ---------------------------------------------------------------------------------------------------------------------
# The environment of the user does not decide how many processes there are
# ---------------------------------------------------------------------------------------------------------------------

def test_the_number_of_processes_is_always_said(bundle, monkeypatch):  # noqa: F811
    monkeypatch.setenv("PENHAN_JOBS", "auto-1")  # (the Windows installer of PENHAN can leave it)
    monkeypatch.setenv("PENHAN_RESERVE", "3")
    assert bundle.penhmain_args(bd.ENGINE_CPU, 1)[:2] == ["-j", "1"]
    env = {**os.environ, **bundle.env()}
    assert env["PENHAN_JOBS"] == "1" and env["PENHAN_RESERVE"] == str(bd.RESERVE)


def test_the_users_own_penhan_is_also_a_single_process():
    text = ex.script_text("caso.in", "penhmain")
    line = next(ln for ln in text.splitlines() if "caso.in' >" in ln)
    assert "PENHAN_JOBS=1 './penhmain'" in line
    assert pg.CHILD_ENV == {"PENHAN_JOBS": "1", "PENHAN_NOPAUSE": "1"}


def test_the_programs_of_windows_get_it_too(tmp_path, monkeypatch):
    seen = {}

    class P:
        pid = 1

    def popen(argv, **kw):
        seen.update(kw["env"])
        return P()

    monkeypatch.setenv("PENHAN_JOBS", "max")
    (tmp_path / "caso.in").write_text("TITLE  a\n")
    ex._spawn_native(tmp_path, "caso.in", "penhmain.exe", popen=popen)
    assert seen["PENHAN_JOBS"] == "1" and seen["PENHAN_NOPAUSE"] == "1"


@POSIX
def test_penhmat_does_not_wait_for_a_key(tmp_path):
    exe = tmp_path / "penhmat"
    exe.write_text('#!/bin/sh\necho "$PENHAN_NOPAUSE|$PENHAN_JOBS"\n')
    exe.chmod(0o755)
    r = pg.run_program(exe, tmp_path, "", pg.launch_for(pg.exe_info(exe)))
    assert r.output.strip() == "1|1"


def test_the_scripts_of_a_batch_say_it(tmp_path):
    from argus.penhan import batch as bt

    in_path, doc = _case(tmp_path)
    b = bt.make_parallel(doc, in_path, tmp_path / "par", 2, total_showers=100)
    assert "export PENHAN_JOBS=1" in bt.launch_sh(b, 2)
    for system in ("windows", "linux"):
        b.exe_system = system
        assert "PENHAN_JOBS" in bt.launch_ps1(b, 2)


# ---------------------------------------------------------------------------------------------------------------------
# The random numbers of a parallel run
# ---------------------------------------------------------------------------------------------------------------------

def _seeded(tmp_path: Path, seed: str | None):
    tmp_path.mkdir(exist_ok=True)
    in_path, _doc = _case(tmp_path)
    text = re.sub(r"(?m)^RSEED .*\n?", "", in_path.read_text(encoding="latin-1"))
    if seed is not None:
        text = re.sub(r"(?m)^(NSIMSH .*)$", rf"\1\nRSEED  {seed}", text)
    text = re.sub(r"(?m)^NSIMSH .*$", "NSIMSH 1e6", text)
    in_path.write_text(text, encoding="latin-1")
    return in_path, parse_in_file(in_path)


def test_the_seeds_of_the_in_are_not_those_of_a_parallel_run(tmp_path, bundle):  # noqa: F811
    in_path, doc = _seeded(tmp_path, "12345 54321")

    def plan(jobs, engine=bd.ENGINE_CPU):
        return rn.plan_run(in_path, doc, engine=engine, bundle=bundle, jobs=jobs)

    notes = [n for n in plan(3).notes if n.startswith("RSEED")]
    assert len(notes) == 1 and "“RSEED -4 0” (sequences 4 to 6)" in notes[0]
    assert not any("RSEED" in n for n in plan(1).notes + plan(1, bd.ENGINE_GPU).notes)
    in_path, doc = _seeded(tmp_path / "b", "-4 0")
    assert not any("RSEED" in n for n in plan(3).notes) and not plan(3).parallel_error
    in_path, doc = _seeded(tmp_path / "c", "-1000 0")
    bad = plan(3)  # (sequences 1000, 1001 and 1002: PENHAN stops)
    assert "RSEED -999 0" in bad.parallel_error and any("RSEED" in p for p in bad.problems)
    assert not plan(2).parallel_error
    in_path, doc = _seeded(tmp_path / "d", None)
    assert not any("RSEED" in n for n in plan(3).notes)


def test_a_phase_space_source_runs_with_one_process(tmp_path, bundle):  # noqa: F811
    in_path, doc = _seeded(tmp_path, "12345 54321")
    p = rn.plan_run(in_path, doc, engine=bd.ENGINE_CPU, bundle=bundle, jobs=3)
    assert rn.processes(p, doc) == 3
    doc.model.source.psf = ["psf.dat"]
    assert rn.processes(p, doc) == 1


# ---------------------------------------------------------------------------------------------------------------------
# RESUME with several processes
# ---------------------------------------------------------------------------------------------------------------------

def _serial_results(folder: Path) -> None:
    for n in ("penhmain-res.dat", "penhmain.dat", "depth-dose.dat"):
        shutil.copy(CAJA / n, folder / n)


def _worker(folder: Path, k: int, text: str) -> None:
    d = folder / bd.PARALLEL_DIR / f"w{k:03d}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "dump.dmp").write_text(text)


def _plan(in_path, doc, b, jobs):
    return rn.plan_run(in_path, doc, engine=bd.ENGINE_CPU, bundle=b, jobs=jobs)


def test_a_parallel_run_does_not_continue_the_dump_of_the_folder(tmp_path, bundle):  # noqa: F811
    """PENHAN with «-j 3» starts from scratch and writes over the results: ARGUS said «already finished» or
    «continues» and did not offer to keep them."""
    in_path, doc = case(tmp_path, dump_text=dump(showers=1.0e9))
    _serial_results(in_path.parent)
    one = _plan(in_path, doc, bundle, 1)
    assert one.resume == "dump.dmp" and one.resume_done and one.previous == []
    p = _plan(in_path, doc, bundle, 3)
    assert p.resume is None and not p.resume_done and p.resume_missing == "dump.dmp"
    assert "run with one process" in p.resume_note
    names = {x.name for x in p.previous}
    assert "penhmain-res.dat" in names and "dump.dmp" not in names  # (penhmain does not touch that dump file)


def test_a_dump_of_another_case_in_the_folder_does_not_stop_a_parallel_run(tmp_path, bundle):  # noqa: F811
    in_path, doc = case(tmp_path, dump_text=dump(showers=1.0e3).replace("ARGUS corpus: caja", "Another simulation"))
    assert _plan(in_path, doc, bundle, 1).resume_error
    p = _plan(in_path, doc, bundle, 2)
    assert not p.resume_error and not p.parallel_error


def test_what_each_process_does_with_its_dump(tmp_path, bundle):  # noqa: F811
    in_path, doc = case(tmp_path)
    from argus.penhan import resume as rs

    total = rs.nsimsh(doc)
    folder = in_path.parent
    _worker(folder, 1, dump(showers=total))
    _worker(folder, 2, dump(showers=total))
    p = _plan(in_path, doc, bundle, 2)
    assert p.resume == "penhmain-par/w001…w002/dump.dmp" and p.resume_done  # (each has its half already)
    _worker(folder, 2, dump(showers=10.0))
    p = _plan(in_path, doc, bundle, 2)
    assert p.resume and not p.resume_done and p.previous == []
    fewer = _plan(in_path, doc, bundle, 1)
    assert fewer.resume is None and any("only in a run with 2 processes" in n for n in fewer.notes)
    _worker(folder, 3, dump(showers=10.0))
    p = _plan(in_path, doc, bundle, 2)
    assert any("the showers of the other 1 are left out" in n for n in p.notes)
    _worker(folder, 1, dump(showers=10.0).replace("ARGUS corpus: caja", "Another simulation"))
    p = _plan(in_path, doc, bundle, 2)
    assert "w001/dump.dmp" in p.parallel_error and "process 1 would stop" in p.parallel_error
    assert any("penhmain-par" in x for x in p.problems)


def test_the_results_of_the_other_kind_of_run_can_be_kept(tmp_path, bundle):  # noqa: F811
    """The results in the folder are of a run with one process and those of the «-j 2» run go on (and the other way
    round): penhmain writes over them."""
    in_path, doc = case(tmp_path)
    folder = in_path.parent
    for k in (1, 2):
        _worker(folder, k, dump(showers=10.0))
    _serial_results(folder)
    p = _plan(in_path, doc, bundle, 2)
    names = {x.name for x in p.previous}
    assert p.resume and "penhmain-res.dat" in names and bd.PARALLEL_DIR not in names
    res = folder / "penhmain-res.dat"
    res.write_text(res.read_text(encoding="latin-1").replace("penhmain", "penhmain-sum", 1)
                   if "penhmain" in res.read_text(encoding="latin-1")[:600] else
                   "  (from penhmain-sum)\n" + res.read_text(encoding="latin-1"), encoding="latin-1")
    assert ResultsFolder(folder, runs=False).is_sum
    assert _plan(in_path, doc, bundle, 2).previous == []
    (folder / "dump.dmp").write_text(dump(showers=10.0))
    one = _plan(in_path, doc, bundle, 1)
    names = {x.name for x in one.previous}
    assert one.resume == "dump.dmp" and "penhmain-res.dat" in names and "dump.dmp" not in names


# ---------------------------------------------------------------------------------------------------------------------
# «MFNAME @191» and long names
# ---------------------------------------------------------------------------------------------------------------------

def test_materials_that_penhan_generates_by_itself(tmp_path, bundle):  # noqa: F811
    from argus.penhan.materials import materials_table, on_demand, unidentified
    from argus.penhan.matgen import plan_materials
    from argus.penhan.validate import validate_case

    assert on_demand("@191") == (191, None) and on_demand("@191,0.3") == (191, 0.3)
    assert on_demand("@191, 3e-1") == (191, 0.3)
    for bad in ("@0", "@301", "@agua.mat", "@191,-1", "@191,1.23456789012", "191", ""):
        assert on_demand(bad) is None, bad
    in_path, _doc = _case(tmp_path)
    text = in_path.read_text(encoding="latin-1")
    text = re.sub(r"(?m)^MFNAME \S+", "MFNAME @278", text, count=1)
    in_path.write_text(text, encoding="latin-1")
    doc = parse_in_file(in_path)
    row = materials_table(doc, None, in_path.parent)[0]
    assert row.on_demand == (278, None) and not row.missing and row.display_name.startswith("PENELOPE 278") or \
        row.description
    assert "@278" not in {j.fname for j in plan_materials(doc, None, in_path.parent).mats}
    assert row.number not in {r.number for r in unidentified([row], [])}
    msg = [d for d in validate_case(doc, None, in_path.parent) if "@278" in d.message]
    assert len(msg) == 1 and "generates No. 278" in msg[0].message and msg[0].severity == 0
    p = _plan(in_path, doc, bundle, 1)
    assert "@278" not in [it.name for it in p.missing] and not any("@278" in x for x in p.problems)
    own = rn.plan_run(in_path, doc)
    assert "@278" not in [it.name for it in own.missing_mats]
    assert any("@278" in x and "PENHAN" in x for x in own.problems)


def test_the_showers_in_3d_can_generate_a_material_of_the_list(tmp_path, bundle):  # noqa: F811
    """Their penhmain is a copy in the folder of each run: it looks for penhmat next to it."""
    from argus.penhan.cascade import reads_database
    from argus.penhan.simfolder import plan_folder

    assert reads_database(bundle.penhmain) and not reads_database(tmp_path / "penhmain")
    in_path, _doc = _case(tmp_path)

    def names():
        plan = plan_folder(in_path, parse_in_file(in_path), tmp_path / "run-01", database=bundle.database,
                           penhmain=bundle.penhmain, from_database=True)
        return {it.name for it in plan.to_copy if it.kind == "exe"}

    assert names() == {bundle.penhmain.name}
    in_path.write_text(re.sub(r"(?m)^MFNAME \S+", "MFNAME @278", in_path.read_text(encoding="latin-1"), count=1),
                       encoding="latin-1")
    assert names() == {bundle.penhmain.name, bundle.penhmat.name}


def test_long_file_names_are_said_before_running(tmp_path, bundle):  # noqa: F811
    from argus.penhan.inputfile import long_names

    doc = parse_in_text("TITLE  a\nGEOMFN abcdefghijklmnopqrst[comment]\nMFNAME abcdefghijklmnopqrstu.mat   [x]\n"
                        "MFNAME abcdefghijklmnopqrst [x]\nDUMPTO dump.dmp\n")
    assert [n for _ln, n in long_names(doc)] == ["abcdefghijklmnopqrst[comment]", "abcdefghijklmnopqrstu.mat"]
    in_path, _doc = _case(tmp_path)
    text = in_path.read_text(encoding="latin-1")
    in_path.write_text(re.sub(r"(?m)^DUMPTO .*$", "DUMPTO a_very_long_name_of_a_file.dmp", text), encoding="latin-1")
    doc = parse_in_file(in_path)
    assert any("20 characters" in p and "a_very_long_name" in p for p in _plan(in_path, doc, bundle, 1).problems)
    assert not any("20 characters" in p for p in rn.plan_run(in_path, doc).problems)


# ---------------------------------------------------------------------------------------------------------------------
# What PENHAN of ARGUS reads from its database is not missing in the main window
# ---------------------------------------------------------------------------------------------------------------------

def _proton_mat(folder: Path, isotopes: list[tuple[str, int]]) -> None:
    from test_simfolder import _mat

    for p in folder.glob("*.mat"):
        p.write_text(_mat("Water", isotopes))


def test_endf_files_of_the_database_are_not_errors(tmp_path, bundle, no_own_penhmain):  # noqa: F811
    """Each example of PENHAN with protons was red in the main window (IRETRN 40028), although it ran."""
    from argus.penhan.validate import validate_case
    from argus.ui import settings as st

    in_path, _doc = _case(tmp_path)
    text = in_path.read_text(encoding="latin-1")
    in_path.write_text(re.sub(r"(?m)^SKPAR .*$", "SKPAR  4", text), encoding="latin-1")
    doc = parse_in_file(in_path)
    assert doc.model.source.kparp == 4
    _proton_mat(in_path.parent, [("pO16_ICRU63.endf", 8016)])
    (bundle.database / "ENDF_data" / "pO16_ICRU63.endf").write_text("endf\n")

    def codes(**kw):
        return [d.code for d in validate_case(doc, None, in_path.parent, **kw) if d.severity == 2]

    assert 40028 in codes() and 40028 not in codes(penhan=bundle.database)
    # More than 30 isotopes: only the original penhmain stops.
    many = [(f"p{z}_X.endf", z * 1000 + 2 * z) for z in range(1, 41)]
    for f, _iza in many:
        (bundle.database / "ENDF_data" / f).write_text("endf\n")
    _proton_mat(in_path.parent, many)
    assert 40029 in codes() and not {40028, 40029} & set(codes(penhan=bundle.database))
    # The main window asks for the program that is going to run the case.
    assert st.run_database(no_own_penhmain) == bundle.database and st.isotope_limit(no_own_penhmain) == 400
    no_own_penhmain.setValue("run/engine", bd.ENGINE_OWN)
    assert st.run_database(no_own_penhmain) is None and st.isotope_limit(no_own_penhmain) == 30


# ---------------------------------------------------------------------------------------------------------------------
# Stopping
# ---------------------------------------------------------------------------------------------------------------------

SLOW_END = """#!/bin/sh
# As PENHAN 2026.5 with «-j N»: it finds penhmain.stop at once and then takes its time to write and add the results.
echo "   The simulation is started ..."
while [ ! -f penhmain.stop ]; do sleep 0.05; done
echo "   Adding up the results ..."
sleep {seconds}
rm -f penhmain.stop
echo "   *** END ***"
echo done > argus-test-ended.txt
"""


@POSIX
def test_a_run_that_is_writing_its_results_is_not_killed(tmp_path, bundle):  # noqa: F811
    in_path, doc = _case(tmp_path)
    bundle.penhmain.write_text(SLOW_END.format(seconds=3))
    p = _plan(in_path, doc, bundle, 1)
    e = ex.start(p, on_close=ex.ON_CLOSE_STOP)
    _wait(e, lambda: e.info().phase == "simulating", 10)
    assert e.stop(grace=1.0)  # (30 s in ARGUS: less than what this penhmain needs)
    assert not e.alive()
    assert (in_path.parent / "argus-test-ended.txt").is_file()


@POSIX
def test_a_run_that_does_not_answer_is_killed_and_leaves_no_stop_file(tmp_path, bundle):  # noqa: F811
    in_path, doc = _case(tmp_path)
    bundle.penhmain.write_text('#!/bin/sh\necho "   The simulation is started ..."\nexec sleep 60\n')
    e = ex.start(_plan(in_path, doc, bundle, 1), on_close=ex.ON_CLOSE_STOP)
    _wait(e, lambda: e.info().phase == "simulating", 10)
    assert e.stop(grace=1.0) and not e.alive()
    assert not (in_path.parent / "penhmain.stop").exists()  # (the next run would stop as soon as it started)


def test_a_letter_cut_by_the_reading_is_not_lost(tmp_path):
    f = tmp_path / "out.txt"
    tail = ex.OutputTail(f)
    whole = "   Título: cámara\n".encode()
    cut = whole.index("á".encode()) + 1  # (in the middle of «á»)
    f.write_bytes(whole[:cut])
    tail.read()
    f.write_bytes(whole)
    tail.read()
    assert tail.text == whole.decode()


# ---------------------------------------------------------------------------------------------------------------------
# The results window with a run of several processes
# ---------------------------------------------------------------------------------------------------------------------

def _results_case(tmp_path: Path, output: str) -> Path:
    in_path, _doc = _case(tmp_path)
    folder = in_path.parent
    _serial_results(folder)
    old = time.time() - 7200.0
    for f in folder.iterdir():
        if f.is_file():
            os.utime(f, (old, old))
    (folder / ex.OUTPUT).write_text(output)
    return folder


def test_a_parallel_run_that_goes_on_is_not_a_stopped_one(tmp_path):
    """With RESUME, the results of before stay in the folder until the end: «No changes for 2 h. Has penhmain
    stopped?» while it was simulating."""
    from test_penhan_bundle_0230 import PARALLEL

    folder = _results_case(tmp_path, PARALLEL)
    st = ResultsFolder(folder, runs=False).state()
    assert st.status == "simulando" and st.showers == 10483.0, st.text
    assert "Simulating with 2 processes" in st.text and "from before" in st.text
    # Before the processes say anything (it reads the .in and initializes).
    (folder / ex.OUTPUT).write_text(PARALLEL.split("23:59:43")[0])
    st = ResultsFolder(folder, runs=False).state()
    assert st.status == "empezando" and "initializing with 2 processes" in st.text
    (folder / ex.OUTPUT).write_text(PARALLEL)
    # An hour without a word: it is not going on.
    assert ResultsFolder(folder, runs=False).state(time.time() + 3600.0).status != "simulando"


def test_a_run_that_was_asked_to_end_early_says_it(tmp_path):
    folder = _results_case(tmp_path, "   The simulation is started ...\n   Stop file found: the job is being ended.\n"
                                     "   *** END ***\n")
    in_path = next(folder.glob("*.in"))
    in_path.write_text(re.sub(r"(?m)^NSIMSH .*$", "NSIMSH 1e9", in_path.read_text(encoding="latin-1")),
                       encoding="latin-1")
    st = ResultsFolder(folder, runs=False).state()
    assert st.status == "terminada" and "asked to end early" in st.text


def test_a_parallel_run_that_was_asked_to_end_early_says_it(tmp_path):
    """The processes say «Stop file found» in their logs, not on the screen: what ARGUS noted is used."""
    folder = _results_case(tmp_path, "   Parallel job with 2 processes (maximum 3; -j auto would take 3).\n"
                                     "   Adding up the results of   2 workers ...\n   *** END ***\n")
    in_path = next(folder.glob("*.in"))
    in_path.write_text(re.sub(r"(?m)^NSIMSH .*$", "NSIMSH 1e9", in_path.read_text(encoding="latin-1")),
                       encoding="latin-1")
    rec = ex.RunRecord(in_path.name, "penhmain", "native", "linux", ex.ON_CLOSE_STOP, time.time() - 7300.0,
                       stopped=time.time() - 7200.0, engine=bd.ENGINE_CPU, exe_path="/x/penhmain", jobs=2)
    ex.write_record(folder, rec)
    assert "asked to end early" in ResultsFolder(folder, runs=False).state().text


def test_the_results_belong_to_the_in_that_was_run(tmp_path):
    """Two .in files with the same TITLE: the first one in alphabetical order was taken («30 showers of 2e9»)."""
    folder = _results_case(tmp_path, "   *** END ***\n")
    in_path = next(folder.glob("*.in"))
    ran = folder / "zz.in"
    ran.write_text(re.sub(r"(?m)^NSIMSH .*$", "NSIMSH 4321", in_path.read_text(encoding="latin-1")),
                   encoding="latin-1")
    rec = ex.RunRecord("zz.in", "penhmain", "native", "linux", ex.ON_CLOSE_STOP, time.time() - 7300.0)
    ex.write_record(folder, rec)
    assert ResultsFolder(folder, runs=False).input.nsimsh == 4321.0
    # A run that started after the results were written did not write them.
    rec.launched = time.time() - 60.0
    ex.write_record(folder, rec)
    assert ResultsFolder(folder, runs=False).input.nsimsh != 4321.0


@POSIX
@pytest.mark.gui
def test_the_dialog_runs_a_case_with_a_material_of_the_list(qtbot, tmp_path, monkeypatch, bundle,  # noqa: F811
                                                            no_own_penhmain):  # noqa: F811
    """PENHAN's own example «pulmon» (MFNAME @191) could not be run from ARGUS."""
    from test_penhan_bundle_0230 import _dialog
    from test_run_ui import _headers

    monkeypatch.setattr(bd, "_GPU_CACHE", {"status": bd.GpuStatus(note="no NVIDIA graphics card")})
    in_path, _doc = _case(tmp_path)
    _headers(in_path)
    in_path.write_text(re.sub(r"(?m)^MFNAME \S+", "MFNAME @278", in_path.read_text(encoding="latin-1"), count=1),
                       encoding="latin-1")
    (in_path.parent / "dump.dmp").write_text(dump().replace("ARGUS corpus: caja", "Another simulation"))
    text = in_path.read_text(encoding="latin-1")
    in_path.write_text(re.sub(r"(?m)^(DUMPTO .*)$", r"RESUME dump.dmp\n\1", text), encoding="latin-1")
    dlg, _ctrl = _dialog(qtbot, in_path, no_own_penhmain)
    dlg.jobs.setValue(1)
    dlg.refresh()
    assert not dlg.go.isEnabled()  # (one process would read that dump file, which is of another simulation)
    if dlg.jobs.maximum() < 2:
        pytest.skip("only one processor")
    dlg.jobs.setValue(2)
    dlg.refresh()
    assert dlg.go.isEnabled(), dlg.status.text() + dlg.errors.text()
    dlg.rb_own.setChecked(True)
    dlg.refresh()
    assert not dlg.go.isEnabled()

@real
@pytest.mark.oracle
def test_real_penhan_with_penhan_jobs_in_the_environment(tmp_path, monkeypatch):
    """Rafael's own PENHAN 2026.5, copied next to the .in as ARGUS does, with PENHAN_JOBS (its installer offers it):
    each run stopped at once, «penhmain-sum was not found next to penhmain»."""
    monkeypatch.setenv("PENHAN_JOBS", "3")
    monkeypatch.setenv("PENHAN_DATA", str(REAL.database))
    own = tmp_path / "own"
    own.mkdir()
    shutil.copy2(REAL.penhmain, own / "penhmain")
    p = _real_case(tmp_path, "200")
    for f in (REAL.database / "ENDF_data").glob("*O16*"):
        shutil.copy2(f, p.parent / f.name)
    plan = rn.plan_run(p, parse_in_file(p), penhmain=own / "penhmain", database=REAL.database)
    rn.copy_needed(plan)
    rn.install_exe(plan.exe)
    e = ex.start(plan, on_close=ex.ON_CLOSE_STOP)
    _wait(e, lambda: not e.alive(), 120)
    e.observe()
    assert e.info().phase == "finished", e.tail.text[-2000:]
    assert not (p.parent / bd.PARALLEL_DIR).exists()


@real
@pytest.mark.oracle
def test_real_parallel_run_with_a_dump_of_a_single_process(tmp_path):
    """What ARGUS says about RESUME is what PENHAN does: with two processes it starts from scratch."""
    p = _real_case(tmp_path, "300")

    def run(jobs):
        plan = rn.plan_run(p, parse_in_file(p), engine=bd.ENGINE_CPU, bundle=REAL, jobs=jobs)
        e = ex.start(plan, on_close=ex.ON_CLOSE_STOP)
        _wait(e, lambda: not e.alive(), 120)
        e.observe()
        assert e.info().phase == "finished", e.tail.text[-2000:]
        text = (p.parent / "penhmain-res.dat").read_text(encoding="latin-1")
        return plan, float(re.search(r"Simulated primary (?:showers|particles)[ .]*\s([0-9.E+-]+)", text).group(1))

    assert run(1)[1] == 300
    p.write_text(p.read_text(encoding="latin-1").replace("NSIMSH 300", "NSIMSH 500"), encoding="latin-1")
    plan, showers = run(2)
    assert plan.resume is None and "penhmain-res.dat" in {x.name for x in plan.previous}
    assert showers == 500  # (not 300 + 200, and not «already finished»)


# ---------------------------------------------------------------------------------------------------------------------
# Phase-space files with protons
# ---------------------------------------------------------------------------------------------------------------------

def test_protons_of_a_phase_space_file(tmp_path, bundle):  # noqa: F811
    """The original penhmain does not initialize PENHAN with IPSFN; PENHAN 2026.5 does if the files have protons
    (checked: 40 protons of 100 MeV leave 97.9 MeV each in the water of its example)."""
    from argus.penhan.materials import hadron_data_needed, no_endf_reason
    from argus.penhan.validate import validate_case

    in_path, _doc = _case(tmp_path)
    text = in_path.read_text(encoding="latin-1")
    text = re.sub(r"(?ms)^SKPAR .*?(?=^MFNAME )", "IPSFN  psf.dat\nIPSPLI 1\nEPMAX  1.0e8 1.2e8\n", text)
    in_path.write_text(text, encoding="latin-1")
    psf = in_path.parent / "psf.dat"
    psf.write_text(" 4 1.0E+08 0.0 0.0 -1.0 0.0 0.0 1.0 1.0 1 0 0 0 1\n" * 3)
    doc = parse_in_file(in_path)
    assert doc.model.source.psf == ["psf.dat"]

    def said(**kw):
        return any("does not initialize PENHAN" in d.message for d in validate_case(doc, None, in_path.parent, **kw))

    assert said() and not said(penhan=bundle.database)
    assert hadron_data_needed(doc) is False and hadron_data_needed(doc, penhan=True) is True
    psf.write_text(" 2 1.0E+06 0.0 0.0 -1.0 0.0 0.0 1.0 1.0 1 0 0 0 1\n" * 3)
    assert hadron_data_needed(doc, penhan=True) is False
    assert "have no protons" in no_endf_reason(doc, True) and "IPSFN" in no_endf_reason(doc)


# ---------------------------------------------------------------------------------------------------------------------
# Runs in parallel and campaigns with the penhmain that comes with ARGUS
# ---------------------------------------------------------------------------------------------------------------------

def _batch_dialog(qtbot, in_path: Path, settings, dest: Path, total: float):
    from argus.ui.batch_dialog import BatchDialog

    dlg = BatchDialog(None, in_path, parse_in_file(in_path), settings, "paralelo")
    qtbot.addWidget(dlg)
    dlg.nruns.setValue(2)
    dlg.showers.setValue(total)
    dlg.dest.setText(str(dest))
    dlg.rb_stop.setChecked(True)
    return dlg


@POSIX
@pytest.mark.gui
def test_runs_in_parallel_without_a_penhmain_of_their_own(qtbot, tmp_path, bundle, no_own_penhmain):  # noqa: F811
    """They could be prepared, but not run («No penhmain: it will have to be copied into each folder…»), although
    ARGUS comes with one."""
    from test_run_ui import _headers

    in_path, _doc = _case(tmp_path)
    _headers(in_path)
    s = no_own_penhmain
    dlg = _batch_dialog(qtbot, in_path, s, tmp_path / "par", 200)
    assert dlg.exe.text() == str(bundle.penhmain) and dlg.database.text() == str(bundle.database)
    assert dlg.run_now.isChecked() and dlg.go.isEnabled(), dlg.status.text()
    dlg.prepare()
    assert dlg.busy(), dlg.status.text()
    qtbot.waitUntil(lambda: dlg.written is not None, timeout=30000)
    assert dlg.batch is not None, dlg.status.text()
    _wait(dlg.batch, lambda: not dlg.batch.alive(), 30)
    assert dlg.batch.phase() == "finished" and (tmp_path / "par" / "run-02" / "penhmain").is_file()
    # It is not the penhmain of the user: in «Programs of penhan» nothing changes.
    assert not str(s.value("sim/penhmain", "") or "") and not str(s.value("sim/database", "") or "")


def test_what_a_batch_copies_is_not_missing(tmp_path, bundle):  # noqa: F811
    """With protons and the ENDF files only in the database (the usual thing), ARGUS refused to prepare the runs
    because they were «missing from the folder», although it was going to copy them."""
    from argus.penhan import batch as bt

    in_path, _doc = _case(tmp_path)
    text = in_path.read_text(encoding="latin-1")
    in_path.write_text(re.sub(r"(?m)^SKPAR .*$", "SKPAR  4", text), encoding="latin-1")
    _proton_mat(in_path.parent, [("pO16_ICRU63.endf", 8016)])
    b = bt.make_parallel(parse_in_file(in_path), in_path, tmp_path / "par", 2, total_showers=100)
    assert any("pO16_ICRU63.endf" in e for e in bt.check_variants(b))
    (bundle.database / "ENDF_data" / "pO16_ICRU63.endf").write_text("endf\n")
    bt.plan_files(b, database=bundle.database)
    assert not any("endf" in e.lower() for e in bt.check_variants(b))


@pytest.mark.parametrize("ours", (False, True))
def test_cttrack_fixed_is_about_the_users_penhmain(ours, bundle, tmp_path):  # noqa: F811
    """PENHAN 2026.5 computes the energy loss in a CT as penhmain 2025: «my penhmain has CTTRACK fixed» hid the
    warning also when the case was going to be run with PENHAN of ARGUS."""
    from argus.pengeom.compiler import compile_geometry
    from argus.pengeom.parser import load_geometry
    from argus.penhan.simcheck import check_sections

    folder = tmp_path / "tac"
    shutil.copytree(CAJA.parent / "tac", folder)
    in_path = next(folder.glob("*.in"))
    doc = parse_in_file(in_path)
    geo = compile_geometry(load_geometry(folder / doc.model.geomfn.strip()), base_dir=folder)
    if geo.ct is None:
        pytest.skip("no CT in this case")
    said = [d.message for d in check_sections(doc, geo, folder, cttrack_fixed=True, penhan=ours)
            if "CTTRACK" in d.message]
    assert bool(said) == ours and all("PENHAN before 2026.6" in m for m in said)  # (0.23.3)


@real
@pytest.mark.oracle
@pytest.mark.gui
def test_real_runs_in_parallel_with_the_penhmain_of_argus(qtbot, tmp_path, monkeypatch, no_own_penhmain):  # noqa: F811
    monkeypatch.setenv(bd.BUNDLE_ENV, REAL_HOME)
    monkeypatch.setenv("PENHAN_JOBS", "3")
    bd.find_bundle(refresh=True)
    try:
        in_path = _real_case(tmp_path, "200")
        dlg = _batch_dialog(qtbot, in_path, no_own_penhmain, tmp_path / "par", 200)
        dlg.prepare()
        qtbot.waitUntil(lambda: dlg.written is not None, timeout=30000)
        b = dlg.batch
        assert b is not None, dlg.status.text()
        _wait(b, lambda: not b.alive(), 200)
        assert b.phase() == "finished", [e.tail.text[-800:] for e in b.runs]
    finally:
        monkeypatch.delenv(bd.BUNDLE_ENV)
        bd.find_bundle(refresh=True)
    res = tmp_path / "par" / "sum" / "penhmain-res.dat"  # (added up by the penhmain-sum of PENHAN of ARGUS)
    assert "2.000000E+02" in res.read_text(encoding="latin-1")


# -- tables of the user ---------------------------------------------------------------------------------------------
def test_the_unit_of_a_table_of_coefficients_is_the_one_of_its_title(qtbot, tmp_path):
    from argus.results.spectro import energy_unit
    from argus.ui.results.spectro_panel import SpectroPanel
    from argus.ui.settings import app_settings

    assert [energy_unit(t) for t in ("E (keV)", "energy_MeV", "E [eV]", "Energy", "level")] == [
        "keV", "MeV", "eV", None, None]
    p = SpectroPanel(settings=app_settings())
    qtbot.addWidget(p)
    assert p.coef_unit.currentData() == "MeV"
    table = tmp_path / "coef.csv"
    table.write_text("E (keV);h\n10;1\n1000;2\n", encoding="utf-8")
    p.load_coefficients(table)
    assert p.coef_unit.currentData() == "keV"
    table.write_text("10;1\n1000;2\n", encoding="utf-8")  # without a title: the one that was chosen
    p.load_coefficients(table)
    assert p.coef_unit.currentData() == "keV"


def test_only_the_last_curve_of_a_ct_is_named(qtbot):
    from argus.ui.ct_import_dialog import CtImportDialog

    dlg = CtImportDialog(None, None, None, "")
    qtbot.addWidget(dlg)
    name = dlg.calibration.name
    for f in ("a.csv", "b.csv"):
        dlg.set_curve([(-1000.0, 0.001), (0.0, 1.0), (1000.0, 1.6)], f)
    assert dlg.calibration.name == f"{name} · curve from b.csv"
