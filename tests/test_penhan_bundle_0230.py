"""0.23.0 (ADR-036): PENHAN of ARGUS, the improved penhan (PENHAN 2026.5, CPU and NVIDIA GPU) shipped with ARGUS.

Rafael (14-12-2026): ARGUS comes with his improved penhan already compiled and installed; each user can still choose
their own penhan; when simulating, they choose their own penhmain, PENHAN of ARGUS on the processors or PENHAN of ARGUS
on the graphics card.

These tests fail on 0.22.4 (there is no ``argus.penhan.bundle``, ``plan_run`` has no ``engine``, the Run dialog has no
choice of program). The ones marked ``real`` run the PENHAN 2026.5 programs of Linux: point ARGUS_TEST_PENHAN_HOME
(or ARGUS_PENHAN_HOME, which conftest moves there) to an extracted PENHAN 2026.5 package.
"""

from __future__ import annotations

import json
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

sys.path.insert(0, str(Path(__file__).parent))
from test_run import CAJA, _case  # noqa: E402

POSIX = pytest.mark.skipif(os.name == "nt", reason="the fake PENHAN programs are sh scripts")
REAL_HOME = os.environ.get("ARGUS_TEST_PENHAN_HOME", "")
REAL = bd.bundle_at(REAL_HOME) if REAL_HOME else None
real = pytest.mark.skipif(REAL is None or os.name == "nt" or not REAL.ok,
                          reason="no PENHAN 2026.5 of Linux (ARGUS_TEST_PENHAN_HOME)")

FAKE_PENHMAIN = """#!/bin/sh
# penhmain of a fake PENHAN 2026.5: says how it was run and leaves some results.
echo "$@" > argus-test-args.txt
echo "$PENHAN_DATA|$PENHAN_NOPAUSE" > argus-test-env.txt
pwd > argus-test-cwd.txt
echo "   Initialising PENELOPE ..."
echo "   The simulation is started ..."
cp "{res}" penhmain-res.dat
cp "{log}" penhmain.dat
cp "{dd}" depth-dose.dat
echo "   No. of simulated showers = 1.0000000E+02, time = 1.000E+00 s"
echo "   *** END ***"
"""


def fake_bundle(root: Path, *, gpu: bool = True, version: str = "2026.5") -> Path:
    """A PENHAN 2026.5 folder (bin, database, .penhan) with a fake penhmain."""
    (root / "bin").mkdir(parents=True)
    for part in pg.DATABASE_PARTS:
        (root / "database" / part).mkdir(parents=True)
    exe = root / "bin" / ("penhmain.exe" if os.name == "nt" else "penhmain")
    exe.write_text(FAKE_PENHMAIN.format(res=CAJA / "penhmain-res.dat", log=CAJA / "penhmain.dat",
                                        dd=CAJA / "depth-dose.dat"))
    exe.chmod(0o755)
    for stem in ("penhmat", "penhmain-sum") + (("penhan-gpu-rapido", "penhan-gpu-exacto") if gpu else ()):
        p = root / "bin" / (stem + (".exe" if os.name == "nt" else ""))
        p.write_text("#!/bin/sh\nexit 0\n")
        p.chmod(0o755)
    (root / ".penhan").write_text(f"PENHAN {version}\n")
    return root


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    root = fake_bundle(tmp_path / "PENHAN-2026.5")
    monkeypatch.setenv(bd.BUNDLE_ENV, str(root))
    b = bd.find_bundle(refresh=True)
    assert b is not None
    yield b
    monkeypatch.delenv(bd.BUNDLE_ENV)
    bd.find_bundle(refresh=True)


# ---------------------------------------------------------------------------------------------------------------------
# Where it is and what it runs
# ---------------------------------------------------------------------------------------------------------------------

def test_the_bundle_is_found_and_says_what_it_is(tmp_path, monkeypatch):
    monkeypatch.delenv(bd.BUNDLE_ENV, raising=False)
    assert bd.find_bundle(refresh=True) is None  # (not packaged, no ARGUS_PENHAN_HOME)
    root = fake_bundle(tmp_path / "p")
    monkeypatch.setenv(bd.BUNDLE_ENV, str(root))
    b = bd.find_bundle(refresh=True)
    assert b is not None and b.ok and b.version == "2026.5" and b.label == "PENHAN 2026.5 of ARGUS"
    assert b.penhmain == root / "bin" / ("penhmain.exe" if os.name == "nt" else "penhmain")
    assert b.database == root / "database" and b.gpu_problem() == "" and b.gpu_problem(bd.GPU_EXACT) == ""
    assert b.owns(b.penhmat) and b.owns(b.penhmain) and not b.owns(tmp_path / "penhmain") and not b.owns(None)
    env = b.env()
    assert env["PENHAN_DATA"] == str(root / "database") and env["PENHAN_NOPAUSE"] == "1"
    # What packaging/construir.py writes wins over .penhan.
    (root / bd.MANIFEST).write_text(json.dumps({"version": "2026.5", "sha256": "ab12"}))
    assert bd.bundle_at(root).package_sha256 == "ab12"
    # Incomplete: without the database, or without penhmain.
    shutil.rmtree(root / "database" / "pdhan")
    assert "pdhan" in bd.bundle_at(root).problems()[0] and not bd.bundle_at(root).ok
    (root / "bin" / b.penhmain.name).unlink()
    assert bd.bundle_at(root) is None


def test_penhmain_options_for_each_program(bundle):
    db = str(bundle.database)
    assert bundle.penhmain_args(bd.ENGINE_CPU, 1) == ["-j", "1", "--data", db]  # (0.23.2: not PENHAN_JOBS)
    assert bundle.penhmain_args(bd.ENGINE_CPU, 3) == ["-j", "3", "--data", db]
    assert bundle.penhmain_args(bd.ENGINE_GPU, 3) == ["--gpu", "--data", db]  # (one process feeds the card)
    assert bundle.penhmain_args(bd.ENGINE_GPU, 1, bd.GPU_EXACT) == ["--gpu-exact", "--data", db]


def test_processes_leave_one_processor_free():
    assert bd.max_jobs(4) == 3 and bd.max_jobs(1) == 1 and bd.max_jobs(2, reserve=0) == 2
    assert bd.processors() >= 1 and 1 <= bd.max_jobs() <= bd.processors()


# ---------------------------------------------------------------------------------------------------------------------
# The NVIDIA card
# ---------------------------------------------------------------------------------------------------------------------

def test_the_cards_nvidia_smi_reports():
    cards = bd.parse_smi("NVIDIA GeForce GTX 1060 3GB, 566.36, 6.1\n", "windows")  # Rafael's card
    assert cards == [bd.GpuCard("NVIDIA GeForce GTX 1060 3GB", "566.36", "6.1", "")]
    assert "GTX 1060" in bd.GpuStatus(cards).text() and "6.1" in bd.GpuStatus(cards).text()
    old = bd.parse_smi("GeForce GTX 760, 474.11, 3.0", "windows")[0]
    assert "compute capability 3.0" in old.problem
    drv = bd.parse_smi("NVIDIA GeForce RTX 3060, 520.61.05, 8.6", "linux")[0]
    assert "525" in drv.problem
    no_cc = bd.parse_smi("name, driver_version\nGeForce GTX 1050, 512.15", "windows")
    assert len(no_cc) == 1 and no_cc[0].compute == "" and "528" in no_cc[0].problem
    st = bd.GpuStatus([old, drv])
    assert not st.ok and st.usable is None and "GTX 760" in st.text()


def test_the_card_is_asked_once_and_old_drivers_are_understood(monkeypatch):
    calls = []

    class R:
        def __init__(self, rc, out):
            self.returncode, self.stdout, self.stderr = rc, out.encode(), b""

    def runner(argv, **_kw):
        calls.append(argv[1])
        if "compute_cap" in argv[1]:
            return R(6, 'Field "compute_cap" is not a valid field to query.')
        return R(0, "NVIDIA GeForce GTX 1060 3GB, 566.36\n")

    monkeypatch.setattr(bd, "_GPU_CACHE", {})
    monkeypatch.setattr(bd, "nvidia_smi", lambda host=pg.HOST: "/usr/bin/nvidia-smi")
    st = bd.gpu_status(host="windows", runner=runner)
    assert st.ok and st.usable.name == "NVIDIA GeForce GTX 1060 3GB" and len(calls) == 2
    assert bd.gpu_status(host="windows", runner=runner) is st and len(calls) == 2  # (cached)
    assert bd.gpu_cached() is st
    monkeypatch.setattr(bd, "_GPU_CACHE", {})
    monkeypatch.setattr(bd, "nvidia_smi", lambda host=pg.HOST: None)
    st = bd.gpu_status(runner=runner)
    assert not st.ok and "no NVIDIA" in st.text()


def test_what_the_card_cannot_simulate_yet(tmp_path):
    doc = parse_in_file(CAJA / "caja.in")  # photons, with IMPDET, ANGDET and EPROF
    why = bd.gpu_blockers(doc)
    assert "impact detectors (IMPDET)" in why and "angular detectors (ANGDET)" in why
    assert "map of an external process (EPROF)" in why
    text = (CAJA / "caja.in").read_text(encoding="latin-1")
    clean = "\n".join(ln for ln in text.splitlines()
                      if not ln.startswith(("IMPDET", "IDCUTF", "IDSPC", "IDPSF", "IDFLNC", "IDAGEL", "IDAGEF",
                                            "ANGDET", "ADEANG", "ADENER", "EPROF")))
    assert bd.gpu_blockers(parse_in_text(clean)) == []
    psf = parse_in_text(clean.replace("SKPAR  2", "SKPAR  0", 1))  # a radioactive source
    assert bd.gpu_blockers(psf) and "radioactive" in bd.gpu_blockers(psf)[0]

    class Geo:
        ct = None
        ct_file = ""
        nbodys = 120
        nsurf = 200

    assert bd.gpu_blockers(parse_in_text(clean), Geo()) == ["120 bodies (at most 99 on the graphics card)",
                                                           "200 surfaces (at most 128 on the graphics card)"]


# ---------------------------------------------------------------------------------------------------------------------
# What penhmain says (parallel, graphics card, penhmain.stop)
# ---------------------------------------------------------------------------------------------------------------------

PARALLEL = """
   Parallel job with 2 processes (maximum 3; -j auto would take 3).
   Workers started (logs in penhmain-par/wNNN/worker.log).
   To end the job in an orderly way, create a file named penhmain.stop
   in the working directory.

   23:59:43   initialising (   2 workers running)
   23:59:53   1.82600E+03 showers (   0.0 %),   2 workers running
   00:00:03   1.04830E+04 showers (   0.0 %),   2 workers running
"""


def test_the_output_of_a_parallel_run():
    p = ex.OutputParser()
    p.feed(PARALLEL)
    info = p.info()
    assert info.phase == "simulating" and info.workers == 2 and info.last_is_report
    # The lines say the time of day (here across midnight); the first comes 10 s after the processes start.
    assert p.reports == [(1826.0, 20.0), (10483.0, 30.0)]
    p.feed("\n   Adding up the results of   2 workers ...\n")
    assert "Adding up" in p.info().step
    p.feed("   Parallel job completed in 5.018E+01 s. Results in the working directory.\n   *** END ***\n")
    assert p.info().phase == "finished"


def test_the_output_on_the_graphics_card_and_when_it_cannot():
    p = ex.OutputParser()
    p.feed("   Initialising PENELOPE ...\n   GPU: writing the tables for the graphics card ...\n")
    assert p.info().phase == "initializing" and "graphics card" in p.info().step
    p.feed("   GPU: simulating on the graphics card ...\n")
    info = p.info()
    assert info.phase == "simulating" and info.gpu and info.started
    p.feed("   No. of simulated showers = 1.0000000E+05, time = 1.200E+01 s\n   *** END ***\n")
    assert p.info().phase == "finished" and not p.info().gpu
    # The card could not do it: penhmain simulates on the CPU (and says why).
    q = ex.OutputParser()
    q.feed("   GPU: writing the tables for the graphics card ...\n   GPU: simulating on the graphics card ...\n"
           "   GPU: PENHAN-GPU ended with code 3 (see penhmain-gpu/gpu.log); the simulation runs on the CPU.\n"
           "   The simulation is started ...\n")
    info = q.info()
    assert info.phase == "simulating" and not info.gpu and "ended with code 3" in info.gpu_note
    r = ex.OutputParser()
    r.feed("   GPU: this simulation cannot run on the graphics card yet (EPROF).\n")
    assert "cannot run" in r.info().gpu_note
    s = ex.OutputParser()
    s.feed("   The simulation is started ...\n   Stop file found: the job is being ended.\n")
    assert s.info().stop_file


# ---------------------------------------------------------------------------------------------------------------------
# The run plan: in its place, nothing copied
# ---------------------------------------------------------------------------------------------------------------------

@POSIX
def test_penhan_of_argus_is_not_copied_and_reads_its_database(tmp_path, bundle):
    in_path, doc = _case(tmp_path)
    for name in ("pO16_ICRU63.endf",):
        (bundle.database / "ENDF_data" / name).write_text("ENDF\n")
    plan = rn.plan_run(in_path, doc, engine=bd.ENGINE_CPU, bundle=bundle, jobs=3)
    assert plan.exe.status == "bundled" and plan.exe.runnable and plan.exe.target == bundle.penhmain
    assert plan.exe.chosen == bundle.penhmain and "its own database" in plan.exe.launch.note
    assert plan.args == ["-j", "3", "--data", str(bundle.database)] and plan.jobs == 3
    assert plan.env["PENHAN_DATA"] == str(bundle.database)
    assert not [it for it in plan.to_copy if it.kind == "exe"]
    assert plan.problems_with(plan.exe) == []
    # The graphics card: one process, and why this case would go to the CPU.
    gplan = rn.plan_run(in_path, doc, engine=bd.ENGINE_GPU, bundle=bundle, jobs=3, gpu=bd.GPU_EXACT)
    assert gplan.args[0] == "--gpu-exact" and gplan.jobs == 1 and "map of an external process (EPROF)" in \
        gplan.gpu_blockers
    # Not installed, or without the GPU programs: it says so and cannot run.
    none = rn.plan_run(in_path, doc, engine=bd.ENGINE_CPU, bundle=None)
    assert none.exe.status == "nobundle" and "not installed" in none.exe.problem
    assert none.problems_with(none.exe)
    for stem in ("penhan-gpu-rapido", "penhan-gpu-exacto"):
        bundle.program(stem).unlink()
    nogpu = rn.plan_run(in_path, doc, engine=bd.ENGINE_GPU, bundle=bundle)
    assert nogpu.exe.status == "nobundle" and "no GPU programs" in nogpu.exe.problem


def test_endf_and_nuc_files_of_its_database_are_not_copied(tmp_path):
    from argus.penhan.simfolder import plan_folder

    db = tmp_path / "database"
    for part in pg.DATABASE_PARTS + ("nucleide-files",):
        (db / part).mkdir(parents=True)
    (db / "ENDF_data" / "pO16_ICRU63.endf").write_text("ENDF\n")
    case = tmp_path / "caso"
    case.mkdir()
    (case / "agua.mat").write_text(" PENELOPE (v. 2018)  Material data file ...............\n"
                                   " Material: WATER (278)\n Mass density = 1.0 g/cm**3\n"
                                   " *** ENDF filenames and abundances of isotopes,  NISOT =   1\n"
                                   " pO16_ICRU63.endf            8016 1.00000E+00\n   0 = NALPHA\n")
    text = ("TITLE  x\nSKPAR  4\nSENERG 1.0e8\nSPOSIT 0 0 -10\nSCONE  0 0 0\nMFNAME agua.mat\n"
            "MSIMPA 1.0e3 1.0e3 1.0e3 0.1 0.1 1e3 1e3\nNSIMSH 1.0e3\n")
    (case / "x.in").write_text(text)
    doc = parse_in_text(text)
    with_db = plan_folder(case / "x.in", doc, case, database=db, from_database=True)
    endf = [it for it in with_db.items if it.kind == "endf"]
    assert endf and all(it.status == "database" for it in endf)
    copied = plan_folder(case / "x.in", doc, case, database=db)  # the user's own penhmain: copied, as before
    assert [it.status for it in copied.items if it.kind == "endf"] != ["database"]


@POSIX
def test_resume_of_a_parallel_run_continues_with_the_same_processes(tmp_path, bundle):
    from test_review12_dumps import case, dump

    in_path, doc = case(tmp_path)
    for w in ("w001", "w002"):  # (0.23.2: dump files that penhmain can read)
        d = in_path.parent / bd.PARALLEL_DIR / w
        d.mkdir(parents=True)
        (d / "dump.dmp").write_text(dump(showers=100.0))
    assert bd.parallel_dumps(in_path.parent, "dump.dmp") == 2
    plan = rn.plan_run(in_path, doc, engine=bd.ENGINE_CPU, bundle=bundle, jobs=2)
    assert plan.parallel_resume == 2 and plan.resume == "penhmain-par/w001…w002/dump.dmp"
    assert plan.previous == [] and plan.resume_missing is None
    other = rn.plan_run(in_path, doc, engine=bd.ENGINE_CPU, bundle=bundle, jobs=3)
    # 0.23.2: the two that have a dump file continue (checked with PENHAN 2026.5; ARGUS said that none did).
    assert other.resume == "penhmain-par/w001…w002/dump.dmp"
    assert any("only 2 processes have a simulation to continue" in n for n in other.notes)
    own = rn.plan_run(in_path, doc, penhmain=None)
    assert own.parallel_resume == 0


# ---------------------------------------------------------------------------------------------------------------------
# Running it
# ---------------------------------------------------------------------------------------------------------------------

def test_the_script_runs_it_in_its_place_with_its_options():
    text = ex.script_text("caja.in", "penhmain", exe_path="/opt/A B/penhan/bin/penhmain",
                          args=["-j", "2", "--data", "/opt/A B/penhan/database"],
                          env={"PENHAN_DATA": "/opt/A B/penhan/database", "PENHAN_NOPAUSE": "1"})
    line = next(ln for ln in text.splitlines() if "penhmain.out" in ln and "&" in ln)
    assert line == ("PENHAN_DATA='/opt/A B/penhan/database' PENHAN_NOPAUSE='1' '/opt/A B/penhan/bin/penhmain' '-j' "
                    "'2' '--data' '/opt/A B/penhan/database' 'caja.in' < /dev/null > penhmain.out 2>&1 &")
    assert "chmod" not in text


def test_the_record_says_which_program_ran(tmp_path):
    rec = ex.RunRecord("caja.in", "penhmain", "native", ex.HOST, ex.ON_CLOSE_STOP, time.time())
    assert not rec.bundled and rec.program_text == "penhmain"
    rec.engine, rec.exe_path, rec.args, rec.jobs = "cpu", "/p/bin/penhmain", ["-j", "3"], 3
    assert rec.bundled and rec.program_text == "PENHAN of ARGUS (CPU, 3 processes)"
    ex.write_record(tmp_path, rec)
    back = ex.read_record(tmp_path)
    assert back.bundled and back.args == ["-j", "3"] and back.exe_path == "/p/bin/penhmain"
    back.engine, back.args = "gpu", ["--gpu-exact"]
    assert back.program_text == "PENHAN of ARGUS (NVIDIA GPU, exact)"
    data = json.loads((tmp_path / ex.RECORD).read_text())
    data["args"] = "rm -rf /"  # (a record written by hand: no list, no options)
    (tmp_path / ex.RECORD).write_text(json.dumps(data))
    assert ex.read_record(tmp_path).args == []


@POSIX
def test_a_run_of_penhan_of_argus_starts_in_the_folder_with_its_options(tmp_path, bundle):
    in_path, doc = _case(tmp_path)
    plan = rn.plan_run(in_path, doc, engine=bd.ENGINE_CPU, bundle=bundle, jobs=2)
    e = ex.start(plan, on_close=ex.ON_CLOSE_STOP)
    t = time.time()
    while e.alive() and time.time() - t < 30:
        time.sleep(0.1)
    e.observe()
    folder = in_path.parent
    assert e.info().phase == "finished" and e.rc() == "0"
    assert (folder / "argus-test-args.txt").read_text().split() == ["-j", "2", "--data", str(bundle.database),
                                                                    "caja.in"]
    assert (folder / "argus-test-env.txt").read_text().strip() == f"{bundle.database}|1"
    assert Path((folder / "argus-test-cwd.txt").read_text().strip()).resolve() == folder.resolve()
    assert not (folder / "penhmain").exists()  # not copied
    rec = ex.read_record(folder)
    assert rec.bundled and rec.jobs == 2 and rec.program_text == "PENHAN of ARGUS (CPU, 2 processes)"


@POSIX
def test_penhmat_of_argus_runs_in_a_folder_of_its_own(tmp_path, monkeypatch):
    """Its database may be read-only (ARGUS installed for all users): penhmat runs in a temporary folder."""
    from argus.penhan import matgen as mg
    from test_penhmat import FAKE, IN

    root = fake_bundle(tmp_path / "PENHAN")
    exe = root / "bin" / "penhmat"
    exe.write_text(FAKE.format(python=sys.executable))
    exe.chmod(0o755)
    for f in ("pO16_ICRU63.endf", "pO17_TENDL.endf"):
        (root / "database" / "ENDF_data" / f).write_text(f"datos ENDF {f}\n")
    (root / "database").chmod(0o555)
    monkeypatch.setenv(bd.BUNDLE_ENV, str(root))
    b = bd.find_bundle(refresh=True)
    seen = []
    real_mkdtemp = mg.tempfile.mkdtemp
    monkeypatch.setattr(mg.tempfile, "mkdtemp", lambda **kw: seen.append(real_mkdtemp(**kw)) or seen[-1])
    try:
        case = tmp_path / "caso"
        case.mkdir()
        (case / "caso.in").write_text(IN, encoding="latin-1")
        doc = parse_in_text(IN)
        plan = mg.plan_materials(doc, None, case, b.database)
        mg.generate(plan, b.penhmat, pg.launch_for(pg.exe_info(b.penhmat)), b.database, doc=doc)
    finally:
        (root / "database").chmod(0o755)
    job = plan.mats[0]
    assert job.status == "done", job.message
    assert (case / "agua.mat").is_file() and (case / "pO16_ICRU63.endf").is_file()
    assert seen and Path(seen[0]).name.startswith(mg.WORKDIR_PREFIX) and not Path(seen[0]).exists()
    assert not list((root / "database").glob(mg.TEMP_PREFIX + "*"))
    bd.find_bundle(refresh=True)


def test_settings_use_penhan_of_argus_for_what_the_user_has_not_chosen(tmp_path, monkeypatch, bundle):
    from argus.ui.settings import (
        PENHMAIN_KEY,
        app_settings,
        effective_penhan_setup,
        run_engine,
        run_gpu,
        run_jobs,
        save_run_choice,
    )

    s = app_settings()
    for k in ("run", PENHMAIN_KEY, "penhan"):
        s.remove(k)
    try:
        eff = effective_penhan_setup(s)
        assert eff.bundled_penhmat and eff.penhmat == bundle.penhmat and eff.database == bundle.database
        assert run_engine(s, bundle) == bd.ENGINE_CPU  # nothing chosen: PENHAN of ARGUS on the processors
        with monkeypatch.context() as m:
            m.delenv(bd.BUNDLE_ENV)
            assert run_engine(s) == bd.ENGINE_OWN  # (not installed)
        s.setValue(PENHMAIN_KEY, str(tmp_path / "penhmain.x"))
        assert run_engine(s, bundle) == bd.ENGINE_OWN  # they chose theirs
        assert run_jobs(s, default=5) == 5 and run_gpu(s) == bd.GPU_FAST
        save_run_choice(bd.ENGINE_GPU, 2, bd.GPU_EXACT, s)
        assert run_engine(s, bundle) == bd.ENGINE_GPU and run_jobs(s, default=5) == 2 and run_gpu(s) == "exact"
    finally:
        for k in ("run", PENHMAIN_KEY):
            s.remove(k)


# ---------------------------------------------------------------------------------------------------------------------
# The Run dialog: which program
# ---------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def no_own_penhmain():
    from argus.ui.run_dialog import ON_CLOSE_KEY
    from argus.ui.settings import PENHMAIN_KEY, app_settings

    s = app_settings()
    s.remove(PENHMAIN_KEY)
    s.remove("run")
    s.setValue("cascada/al_ejecutar", "false")
    s.setValue(ON_CLOSE_KEY, ex.ON_CLOSE_STOP)
    yield s
    for k in (PENHMAIN_KEY, "run", "cascada", ON_CLOSE_KEY):
        s.remove(k)


def _dialog(qtbot, in_path, settings):
    pytest.importorskip("PySide6")
    from test_run_ui import _dialog as make

    return make(qtbot, in_path, settings)


@POSIX
@pytest.mark.gui
def test_without_penhan_of_argus_only_your_penhmain_can_be_chosen(qtbot, tmp_path, monkeypatch, no_own_penhmain):
    from test_run_ui import _headers

    monkeypatch.delenv(bd.BUNDLE_ENV, raising=False)
    bd.find_bundle(refresh=True)
    in_path, _doc = _case(tmp_path)
    _headers(in_path)
    dlg, _ctrl = _dialog(qtbot, in_path, no_own_penhmain)
    assert dlg.rb_own.isChecked() and not dlg.rb_cpu.isEnabled() and not dlg.rb_gpu.isEnabled()
    assert "not installed" in dlg.rb_cpu.toolTip()
    assert not dlg.cpu_box.isVisibleTo(dlg) and not dlg.gpu_box.isVisibleTo(dlg)


@POSIX
@pytest.mark.gui
def test_the_dialog_runs_penhan_of_argus_on_the_processors(qtbot, tmp_path, monkeypatch, bundle, no_own_penhmain):
    from test_run_ui import _headers

    monkeypatch.setattr(bd, "_GPU_CACHE", {"status": bd.GpuStatus(note="no NVIDIA graphics card")})
    in_path, _doc = _case(tmp_path)
    _headers(in_path)
    dlg, _ctrl = _dialog(qtbot, in_path, no_own_penhmain)
    # Nothing chosen before and no penhmain of their own: PENHAN of ARGUS on the processors, with all but one.
    assert dlg.rb_cpu.isChecked() and dlg.rb_cpu.text().startswith("PENHAN 2026.5 of ARGUS")
    assert dlg.jobs.value() == dlg.jobs.maximum() == bd.max_jobs()
    assert dlg.cpu_box.isEnabled() and not dlg.own_box.isEnabled()
    assert "of PENHAN 2026.5 of ARGUS" in dlg.exe_state.text() and "not copied" in dlg.exe_state.text()
    dlg.jobs.setValue(1)
    dlg.refresh()
    assert dlg.plan.args == ["-j", "1", "--data", str(bundle.database)] and "one process" in dlg.exe_state.text()
    assert dlg.go.isEnabled(), dlg.status.text()
    dlg.go.click()
    assert dlg.handle is not None
    qtbot.waitUntil(lambda: not dlg.handle.alive(), timeout=30000)
    dlg.handle.observe()
    folder = in_path.parent
    assert dlg.handle.info().phase == "finished"
    assert (folder / "argus-test-args.txt").read_text().split() == ["-j", "1", "--data",
                                                                             str(bundle.database), "caja.in"]
    assert not (folder / "penhmain").exists() and dlg.cascade_exe == bundle.penhmain
    assert str(no_own_penhmain.value("run/engine")) == "cpu" and int(no_own_penhmain.value("run/jobs")) == 1


@POSIX
@pytest.mark.gui
def test_the_dialog_says_which_card_and_what_it_cannot_do(qtbot, tmp_path, monkeypatch, bundle, no_own_penhmain):
    from test_run_ui import _headers

    card = bd.GpuCard("NVIDIA GeForce GTX 1060 3GB", "566.36", "6.1")
    monkeypatch.setattr(bd, "_GPU_CACHE", {"status": bd.GpuStatus([card])})
    in_path, _doc = _case(tmp_path)
    _headers(in_path)
    dlg, _ctrl = _dialog(qtbot, in_path, no_own_penhmain)
    dlg.rb_gpu.setChecked(True)
    assert dlg.gpu_box.isEnabled() and not dlg.cpu_box.isEnabled()
    assert "GTX 1060" in dlg.gpu_state.text()
    assert "cannot run on the graphics card yet" in dlg.gpu_state.text() and "EPROF" in dlg.gpu_state.text()
    assert dlg.plan.args[0] == "--gpu" and dlg.plan.jobs == 1
    dlg.gpu_kind.setCurrentIndex(dlg.gpu_kind.findData("exact"))
    dlg.refresh()
    assert dlg.plan.args[0] == "--gpu-exact" and "exact version" in dlg.exe_state.text()
    # Their own penhmain: the field to choose it, and the copy as before.
    dlg.rb_own.setChecked(True)
    assert dlg.own_box.isEnabled() and dlg.plan.engine == "own" and "No penhmain chosen" in dlg.exe_state.text()


# ---------------------------------------------------------------------------------------------------------------------
# With the real PENHAN 2026.5 of Linux
# ---------------------------------------------------------------------------------------------------------------------

def _real_case(tmp_path: Path, nsimsh: str) -> Path:
    src = REAL.root / "examples" / "basicos" / "agua-disco"
    d = tmp_path / "agua-disco"
    shutil.copytree(src, d)
    p = d / "disc.in"
    text = p.read_text(encoding="latin-1")
    text = re.sub(r"(?m)^NSIMSH .*$", f"NSIMSH {nsimsh}", text)
    p.write_text(text, encoding="latin-1")
    return p


def _wait(e: ex.Execution, until, timeout: float) -> None:
    t = time.time()
    while not until() and time.time() - t < timeout:
        time.sleep(0.5)
        e.observe()


@real
@pytest.mark.oracle
def test_real_penhan_parallel_run_ends_in_order_when_stopped(tmp_path, monkeypatch):
    monkeypatch.setenv(bd.BUNDLE_ENV, str(REAL.root))
    b = bd.find_bundle(refresh=True)
    in_path = _real_case(tmp_path, "1.0e9")
    doc = parse_in_file(in_path)
    plan = rn.plan_run(in_path, doc, engine=bd.ENGINE_CPU, bundle=b, jobs=2)
    assert not plan.to_copy and not plan.missing, (plan.to_copy, plan.missing)
    e = ex.start(plan, on_close=ex.ON_CLOSE_STOP)
    try:
        _wait(e, lambda: len(e.info().reports) >= 2 or not e.alive(), 180)
        info = e.info()
        assert info.phase == "simulating" and info.workers == 2 and info.reports, e.tail.read()
        assert e.stop()
    finally:
        if e.alive():
            e.stop(grace=0)
    e.observe()
    folder = in_path.parent
    out = (folder / ex.OUTPUT).read_text(errors="replace")
    assert e.info().phase == "finished" and e.record.stopped is not None and "Adding up the results" in out
    assert (folder / "penhmain-res.dat").is_file() and not (folder / bd.STOP_FILE).exists()
    assert not (folder / "penhmain").exists() and not list(folder.glob("*.endf"))
    from argus.ui.runs import stopped_by_user

    assert stopped_by_user(e)
    bd.find_bundle(refresh=True)


@real
@pytest.mark.oracle
def test_real_penhan_on_the_graphics_card_falls_back_to_the_processors(tmp_path, monkeypatch):
    monkeypatch.setenv(bd.BUNDLE_ENV, str(REAL.root))
    b = bd.find_bundle(refresh=True)
    in_path = _real_case(tmp_path, "200")
    doc = parse_in_file(in_path)
    plan = rn.plan_run(in_path, doc, engine=bd.ENGINE_GPU, bundle=b)
    assert "map of an external process (EPROF)" in plan.gpu_blockers
    e = ex.start(plan, on_close=ex.ON_CLOSE_STOP)
    _wait(e, lambda: not e.alive(), 240)
    e.observe()
    info = e.info()
    assert info.phase == "finished" and info.gpu_note, (e.folder / ex.OUTPUT).read_text(errors="replace")
    assert e.record.program_text == "PENHAN of ARGUS (NVIDIA GPU)"
    bd.find_bundle(refresh=True)


@real
@pytest.mark.oracle
def test_real_penhan_resumes_a_parallel_run_with_its_processes(tmp_path, monkeypatch):
    monkeypatch.setenv(bd.BUNDLE_ENV, str(REAL.root))
    b = bd.find_bundle(refresh=True)
    in_path = _real_case(tmp_path, "400")
    plan = rn.plan_run(in_path, parse_in_file(in_path), engine=bd.ENGINE_CPU, bundle=b, jobs=2)
    e = ex.start(plan, on_close=ex.ON_CLOSE_STOP)
    _wait(e, lambda: not e.alive(), 240)
    e.observe()
    assert e.info().phase == "finished"
    assert bd.parallel_dumps(in_path.parent, "dump.dmp") == 2
    text = in_path.read_text(encoding="latin-1")
    in_path.write_text(re.sub(r"(?m)^NSIMSH .*$", "NSIMSH 800", text), encoding="latin-1")
    plan = rn.plan_run(in_path, parse_in_file(in_path), engine=bd.ENGINE_CPU, bundle=b, jobs=2)
    assert plan.resume == "penhmain-par/w001…w002/dump.dmp", (plan.resume, plan.notes)
    e = ex.start(plan, on_close=ex.ON_CLOSE_STOP)
    _wait(e, lambda: not e.alive(), 240)
    e.observe()
    assert e.info().phase == "finished"
    res = (in_path.parent / "penhmain-res.dat").read_text(errors="replace")
    m = re.search(r"Simulated primary particles\s*\.+\s*([0-9.E+-]+)", res)
    assert m and float(m.group(1)) == 800, res[:2000]
    bd.find_bundle(refresh=True)


@real
@pytest.mark.oracle
def test_real_penhmat_of_argus_generates_water(tmp_path, monkeypatch):
    from argus.penhan import matgen as mg
    from argus.penhan.materials import read_mat_header

    monkeypatch.setenv(bd.BUNDLE_ENV, str(REAL.root))
    b = bd.find_bundle(refresh=True)
    tmp, problem, out = mg.run_penhmat(b.penhmat, pg.launch_for(pg.exe_info(b.penhmat)), b.database,
                                       mg.list_answers(278), timeout=600)
    try:
        assert tmp is not None, (problem, out[-2000:])
        assert read_mat_header(tmp).penelope_id == 278
        assert tmp.parent.name.startswith(mg.WORKDIR_PREFIX)
    finally:
        if tmp is not None:
            mg._remove(tmp)
    assert tmp is None or not tmp.parent.exists()
    bd.find_bundle(refresh=True)


# ---------------------------------------------------------------------------------------------------------------------
# The packages: PENHAN inside them (packaging/construir.py, argus.iss, penhan.lock, revisar_repo.py, --check)
# ---------------------------------------------------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging"


@pytest.fixture(scope="module")
def construir():
    import importlib.util

    spec = importlib.util.spec_from_file_location("argus_construir_0230", PACKAGING / "construir.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_lock_names_the_package_of_each_system(construir):
    lock = construir.penhan_lock()
    assert lock["version"] == "2026.6"  # (0.23.3)
    assert lock["packages"]["windows"]["file"] == "penhan-2026.6-windows-x64-portable.zip"
    assert lock["packages"]["linux"]["file"] == "penhan-2026.6-linux-x86_64.run"
    for p in lock["packages"].values():
        assert re.fullmatch(r"[0-9a-f]{64}", p["sha256"])


def fake_fatbin(*modules, prefix: bytes = b"MZ\x90\x00", image: int = 8192) -> bytes:
    """0.23.1: a program with CUDA fat binaries: each module, (SASS archs, PTX archs) as 61, 120..., with images of
    ``image`` bytes (version 1; image headers of 64 bytes: kind, header size, padded size, version, arch)."""
    import struct

    out = bytearray(prefix)
    for sass, ptx in modules:
        body = bytearray()
        for kind, archs in ((2, sass), (1, ptx)):
            for a in archs:
                head = bytearray(64)
                struct.pack_into("<HHIQ", head, 0, kind, 0x0101, 64, image)
                struct.pack_into("<II", head, 24, 0x80008 if kind == 1 else 0x10007, a)
                body += head + bytes(image)
        out += struct.pack("<IHHQ", 0xBA55ED50, 1, 16, len(body)) + body
    return bytes(out + b"\x00" * 64)


FULL_GPU = ((61, 70, 75, 80, 86, 89, 120), (90,))  # the generations of PENHAN 2026.5 («compilar-gpu ... todas»)


def _windows_zip(tmp_path: Path, extra: dict | None = None) -> Path:
    import zipfile

    z = tmp_path / "penhan-2026.5-windows-x64-portable.zip"
    files = {f"PENHAN-2026.5/bin/{n}.exe": b"MZ" for n in ("penhmain", "penhmat", "penhmain-sum", "penhan-gpu-rapido",
                                                          "penhan-gpu-exacto", "sampler", "stabil", "penhan-path")}
    # 0.23.1: its GPU programs must carry code for every generation (construir.check_gpu_programs)
    for n in ("penhan-gpu-rapido", "penhan-gpu-exacto"):
        files[f"PENHAN-2026.5/bin/{n}.exe"] = fake_fatbin(FULL_GPU)
    files.update({f"PENHAN-2026.5/database/{p}/x.txt": b"data" for p in pg.DATABASE_PARTS})
    files.update({"PENHAN-2026.5/doc/LICENCIA.txt": b"(c) Universitat de Barcelona",
                  "PENHAN-2026.5/src/penhmain.f": b"C", "PENHAN-2026.5/examples/disc/disc.in": b"TITLE",
                  "PENHAN-2026.5/gscripts/x.gnu": b"plot", "PENHAN-2026.5/penhan-console.bat": b"@echo off"})
    files.update(extra or {})
    with zipfile.ZipFile(z, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return z


def _lock(tmp_path: Path, construir, package: Path, system: str) -> Path:
    lock = tmp_path / "penhan.lock"
    lock.write_text(json.dumps({"version": "2026.5", "packages": {system: {"file": package.name,
                                                                          "sha256": construir.sha256(package)}}}))
    return lock


def test_penhan_goes_into_the_built_argus_from_the_windows_zip(tmp_path, construir):
    z = _windows_zip(tmp_path)
    lock = _lock(tmp_path, construir, z, "windows")
    dest = tmp_path / "dist" / "ARGUS" / "penhan"
    m = construir.add_penhan(z, dest=dest, system="windows", lock_path=lock, run_check=False)
    assert sorted(p.name for p in (dest / "bin").iterdir()) == [
        "penhan-gpu-exacto.exe", "penhan-gpu-rapido.exe", "penhmain-sum.exe", "penhmain.exe", "penhmat.exe"]
    assert sorted(p.name for p in dest.iterdir()) == ["argus-penhan.json", "bin", "database", "doc", "examples",
                                                      "src"]
    assert (dest / "doc" / "LICENCIA.txt").is_file()  # (the copyright notice of PENELOPE goes with it)
    assert m["version"] == "2026.5" and m["sha256"] == construir.sha256(z) and len(m["programs"]) == 5
    b = bd.bundle_at(dest, host="windows")
    assert b is not None and b.ok and b.version == "2026.5" and b.package_sha256 == m["sha256"]
    assert b.penhmain.name == "penhmain.exe" and b.gpu_problem() == ""
    # Another package than the one of penhan.lock: not without --penhan-otro.
    (tmp_path / "otro").mkdir()
    other = _windows_zip(tmp_path / "otro", {"PENHAN-2026.5/doc/extra.txt": b"x"})
    with pytest.raises(SystemExit, match="penhan-otro"):
        construir.add_penhan(other, dest=dest, system="windows", lock_path=lock, run_check=False)
    assert construir.add_penhan(other, dest=dest, system="windows", lock_path=lock, run_check=False, other=True)


def test_a_bad_penhan_package_is_refused(tmp_path, construir):
    (tmp_path / "a").mkdir()
    evil = _windows_zip(tmp_path / "a", {"../../fuera.txt": b"x"})
    with pytest.raises(SystemExit, match="sale de su carpeta"):
        construir.add_penhan(evil, dest=tmp_path / "d", system="windows", lock_path=_lock(tmp_path, construir, evil,
                                                                                         "windows"), run_check=False)
    empty = tmp_path / "vacia"
    empty.mkdir()
    with pytest.raises(SystemExit, match="no tiene PENHAN"):
        construir.add_penhan(empty, dest=tmp_path / "d", system="linux", run_check=False)


def test_a_package_without_penhan_must_be_asked_for(tmp_path, monkeypatch, construir):
    import argparse

    monkeypatch.delenv(construir.PENHAN_ENV, raising=False)

    def ns(**kw):
        return argparse.Namespace(**{"penhan": None, "sin_penhan": False, **kw})

    with pytest.raises(SystemExit, match="falta el paquete de PENHAN"):
        construir.penhan_package(ns())
    assert construir.penhan_package(ns(sin_penhan=True)) is None
    with pytest.raises(SystemExit, match="a la vez"):
        construir.penhan_package(ns(sin_penhan=True, penhan=str(tmp_path)))
    monkeypatch.setenv(construir.PENHAN_ENV, str(tmp_path))
    assert construir.penhan_package(ns()) == tmp_path


def test_the_programs_of_penhan_are_executable_in_the_linux_package(construir):
    import tarfile

    info = tarfile.TarInfo("ARGUS-0.23.0-Linux-x86_64/ARGUS/penhan/bin/penhmain")
    info.mode = 0o644
    assert construir._tar_entry(info).mode == 0o755
    data = tarfile.TarInfo("ARGUS-0.23.0-Linux-x86_64/ARGUS/penhan/database/pdfiles/pdgph01.p08")
    data.mode = 0o644
    assert construir._tar_entry(data).mode == 0o644


def test_the_windows_installer_has_penhan_as_a_checked_component():
    raw = (PACKAGING / "windows" / "argus.iss").read_bytes()
    text = raw.decode("utf-8-sig")
    assert raw.count(b"\r\n") == raw.count(b"\n")  # (0.23.3: the script of Inno Setup keeps its Windows line ends)
    assert '#if DirExists(SourceDir + "\\penhan")' in text
    # (0.23.3: the version that the installer names is the one of the packages it carries)
    version = re.escape(json.loads((PACKAGING / "penhan.lock").read_text(encoding="utf-8"))["version"])
    assert re.search(rf'Name: "penhan"; Description: "PENHAN {version}: [^"]*"; Types: full custom', text)
    assert re.search(rf'Name: "full"; Description: "ARGUS with PENHAN {version} \(recommended\)"', text)
    assert 'Excludes: "\\penhan"; Components: main' in text
    assert 'Source: "{#SourceDir}\\penhan\\*"; DestDir: "{app}\\penhan"; Components: penhan' in text
    assert 'Type: filesandordirs; Name: "{app}\\penhan\\cache"' in text  # (uninstalling: what PENHAN wrote)


def test_the_repository_never_gets_penhan(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("argus_revisar_0230", PACKAGING / "revisar_repo.py")
    revisar = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(revisar)
    (tmp_path / "penhan-2026.5-linux-x86_64.run").write_bytes(b"#!/bin/sh\n")
    (tmp_path / "copia" / "penhan" / "bin").mkdir(parents=True)
    (tmp_path / "copia" / "penhan" / "bin" / "penhmain").write_bytes(b"\x7fELF")
    found = "\n".join(revisar.problems(tmp_path))
    assert "penhan-2026.5-linux-x86_64.run: paquete" in found
    assert "copia/penhan/bin/penhmain: PENHAN" in found
    assert (PACKAGING / "penhan.lock").is_file()


@POSIX
def test_the_check_of_the_package_runs_penhmain(tmp_path, monkeypatch):
    from argus import comprobar

    monkeypatch.delenv(bd.BUNDLE_ENV, raising=False)
    assert comprobar.check_penhan()[0] == comprobar.INFO  # (a package without PENHAN)
    root = fake_bundle(tmp_path / "PENHAN")
    root.joinpath("bin", "penhmain").write_text('#!/bin/sh\necho "PENHMAIN 2025 + mejoras 2026.5"\n')
    monkeypatch.setenv(bd.BUNDLE_ENV, str(root))
    status, detail = comprobar.check_penhan()
    assert status == comprobar.OK and "PENHMAIN 2025 + mejoras 2026.5" in detail and "GPU programs: yes" in detail
    monkeypatch.setattr(bd, "_GPU_CACHE", {})
    monkeypatch.setattr(bd, "nvidia_smi", lambda host=pg.HOST: None)
    assert "cannot use a graphics card" in comprobar.check_nvidia()[1]
    shutil.rmtree(root / "database" / "pdhan")
    assert comprobar.check_penhan()[0] == comprobar.FAIL
    bd.find_bundle(refresh=True)


@pytest.mark.oracle
@pytest.mark.skipif(not os.environ.get("ARGUS_TEST_PENHAN_RUN") or os.name == "nt",
                    reason="the PENHAN 2026.5 package of Linux (ARGUS_TEST_PENHAN_RUN)")
def test_real_package_of_linux_goes_into_argus(tmp_path, construir):
    run_file = Path(os.environ["ARGUS_TEST_PENHAN_RUN"])
    dest = tmp_path / "ARGUS" / "penhan"
    m = construir.add_penhan(run_file, dest=dest, system="linux")
    assert "2026.6" in m["penhmain_version"] and m["sha256"] == construir.penhan_lock()["packages"]["linux"]["sha256"]
    b = bd.bundle_at(dest)
    assert b.ok and not b.gpu_problem() and os.access(b.penhmain, os.X_OK)


@real
@pytest.mark.oracle
def test_real_penhan_simulates_the_showers_to_view_in_3d(tmp_path, monkeypatch):
    """The cascade (the first showers, with their tracks) with the penhmain of PENHAN of ARGUS: its copy in each
    run folder finds the database through the environment."""
    from argus.penhan import cascade as cs

    monkeypatch.setenv(bd.BUNDLE_ENV, str(REAL.root))
    b = bd.find_bundle(refresh=True)
    in_path = _real_case(tmp_path, "200")
    doc = parse_in_file(in_path)
    launch = pg.launch_for(pg.exe_info(b.penhmain))
    job = cs.start_job(cs.CascadeJob(in_path, doc, b.penhmain, launch, showers=20, database=b.database,
                                     endf_dir=None))
    assert job.wait(300) and job.status.stage == "terminada", job.status.text
    info = cs.find_cascades(in_path.parent)[0]
    assert sum(r.showers for r in info.runs) == 20
    bd.find_bundle(refresh=True)


@POSIX
@pytest.mark.gui
def test_more_than_30_isotopes_do_not_stop_penhan_of_argus(qtbot, tmp_path, monkeypatch, bundle, no_own_penhmain):
    """PENHAN 2026.5 has no limit of 30 isotopes with ENDF data (MNIS): ICRP lung or soft tissue with protons, which
    the original penhmain rejects, run with it. The error of ARGUS (IRETRN 40029) still stops the user's penhmain."""
    from argus.core.diagnostics import DiagnosticList
    from argus.penhan import validate
    from test_run_ui import _headers

    def validate_case(*_a, penhan=None, **_k):  # (0.23.2: it knows the limits of PENHAN of ARGUS)
        d = DiagnosticList()
        if penhan is None:
            d.error("All the materials together have 36 different isotopes with ENDF data and penhan allows at most 30 "
                    "(MNIS).", code=40029)
        return d

    monkeypatch.setattr(validate, "validate_case", validate_case)
    monkeypatch.setattr(bd, "_GPU_CACHE", {"status": bd.GpuStatus(note="none")})
    in_path, _doc = _case(tmp_path)
    _headers(in_path)
    dlg, _ctrl = _dialog(qtbot, in_path, no_own_penhmain)
    assert dlg.rb_cpu.isChecked() and not dlg.errors.isVisibleTo(dlg)
    dlg.exe.setText(str(bundle.penhmain))  # (any program as «your penhmain»)
    dlg.rb_own.setChecked(True)
    assert dlg.errors.isVisibleTo(dlg) and "40029" in dlg.errors.text()
