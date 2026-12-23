"""0.23.1 (ADR-037): PENHAN of ARGUS prepared for each computer (GTX 1060 … RTX 5060, or only a good processor).

Rafael (14-12-2026): «puede haber personas que en lugar de una 1060 tengan una 5060»; «al instalar el programa sea
capaz de ver qué equipo tiene el usuario»; «alguien tenga muy buena CPU pero no tenga gpu de Nvidia entonces usará el
programa en su CPU». These tests fail with 0.23.0, which did not know which cards its GPU programs have code for, had
no profile of the computer, no ``--equipo`` and no step for it in the installer.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from argus.penhan import bundle as bd
from argus.penhan import machine as mc

sys.path.insert(0, str(Path(__file__).parent))
import test_penhan_bundle_0230 as t0230  # noqa: E402
from test_penhan_bundle_0230 import (  # noqa: E402,I001
    FULL_GPU,
    POSIX,
    REAL,
    _dialog,
    _windows_zip,
    fake_bundle,
    fake_fatbin,
    real,
)
from test_run import _case  # noqa: E402

# The fixtures of the tests of 0.23.0.
bundle = t0230.bundle
construir = t0230.construir
no_own_penhmain = t0230.no_own_penhmain

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------------------------------------------------
# Which cards the GPU programs have code for
# ---------------------------------------------------------------------------------------------------------------------

def test_the_fat_binary_says_which_generations_have_code_of_their_own():
    code = bd.parse_fatbins(fake_fatbin(FULL_GPU))
    assert code.sass == ((6, 1), (7, 0), (7, 5), (8, 0), (8, 6), (8, 9), (12, 0)) and code.ptx == ((9, 0),)
    assert code.ptx_isa == (8, 8) and code.missing() == []
    assert code.text() == "own code for 6.1, 7.0, 7.5, 8.0, 8.6, 8.9, 12.0; PTX 9.0 for newer cards"
    # GTX 1060 and RTX 5060: code made for them; H100, B200 and later: the driver translates the PTX.
    for cc, cover in (("6.1", "native"), ("7.5", "native"), ("8.6", "native"), ("8.9", "native"),
                      ("12.0", "native"), ("12.1", "native"), ("7.2", "native"), ("9.0", "jit"), ("10.0", "jit"),
                      ("13.0", "jit"), ("6.0", "none"), ("5.2", "none"), ("3.5", "none"), ("", "")):
        assert code.coverage(cc) == cover, cc


def test_a_gpu_program_compiled_only_for_the_card_of_its_computer():
    # «compilar-gpu.sh» without «todas» (-arch=native on a GTX 1060): only SASS 6.1, no PTX.
    code = bd.parse_fatbins(fake_fatbin(((61,), ())))
    assert code.coverage("6.1") == "native" and code.coverage("12.0") == "none" and code.coverage("9.0") == "none"
    assert code.missing() == [(7, 0), (7, 5), (8, 0), (8, 6), (8, 9), (12, 0)]
    p = bd.card_problem("576.02", "12.0", "windows", code)
    assert "12.0" in p and "Blackwell (RTX 50xx)" in p and "not for this card" in p


def test_a_module_without_kernels_does_not_decide_and_garbage_is_ignored():
    # The Windows programs carry a tiny module (no kernels, no PTX) before the real one.
    data = fake_fatbin(((61, 70, 75, 80, 86, 89, 120), ()), image=900) + fake_fatbin(FULL_GPU, prefix=b"")
    code = bd.parse_fatbins(data)
    assert len(code.modules) == 2 and len(code.code_modules) == 1 and code.coverage("9.0") == "jit"
    # A magic number in other data, a truncated fat binary, nothing at all.
    junk = b"\x50\xed\x55\xba" + os.urandom(64) + b"\x50\xed\x55\xba\x01\x00\x10\x00" + b"\xff" * 8
    assert bd.parse_fatbins(junk).modules == ()
    assert bd.parse_fatbins(fake_fatbin(FULL_GPU)[:-9000]).modules == ()
    assert bd.parse_fatbins(b"").modules == ()


def test_the_code_of_a_program_is_read_once_per_file_and_date(tmp_path):
    p = tmp_path / "penhan-gpu-rapido"
    p.write_bytes(fake_fatbin(((61,), ())))
    assert bd.gpu_code(p).sass == ((6, 1),)
    p.write_bytes(fake_fatbin(FULL_GPU))
    os.utime(p, ns=(1, 10**18))
    assert bd.gpu_code(p).sass[-1] == (12, 0)
    (tmp_path / "script").write_text("#!/bin/sh\nexit 0\n")
    assert bd.gpu_code(tmp_path / "script") is None and bd.gpu_code(tmp_path / "missing") is None


def test_the_cards_with_what_penhan_has_for_them():
    code = bd.parse_fatbins(fake_fatbin(FULL_GPU))
    smi = ("NVIDIA GeForce RTX 5060, 576.02, 12.0\nNVIDIA GeForce GTX 1060 3GB, 566.36, 6.1\n"
           "Tesla P100-PCIE-16GB, 576.02, 6.0\nNVIDIA H100 PCIe, 560.35, 9.0\n")
    rtx, gtx, p100, h100 = bd.parse_smi(smi, "linux", code)
    assert rtx.ok and rtx.coverage == "native" and rtx.generation == "Blackwell (RTX 50xx)"
    assert gtx.ok and gtx.coverage == "native" and gtx.generation == "Pascal (GTX 10xx)"
    assert not p100.ok and "not for this card" in p100.problem
    # A card without code of its own needs a driver that translates the PTX of CUDA 12.9.
    assert not h100.ok and "575 or later" in h100.problem
    assert bd.parse_smi("NVIDIA H100 PCIe, 580.10, 9.0", "linux", code)[0].ok
    st = bd.GpuStatus([rtx])
    assert "PENHAN has code made for it (Blackwell (RTX 50xx))" in st.text()
    assert "translates it the first time" in bd.GpuStatus([bd.parse_smi("H, 580.1, 9.0", "linux", code)[0]]).text()
    # Without knowing the code (a PENHAN whose programs ARGUS cannot read): as in 0.23.0.
    assert bd.parse_smi("NVIDIA GeForce GTX 980, 566.36, 5.2", "linux")[0].problem.startswith("compute capability")
    assert bd.parse_smi("NVIDIA GeForce GTX 1060, 520.1, 6.1", "linux", code)[0].problem.startswith("driver")


@real
def test_real_penhan_has_code_for_every_card_from_the_gtx_1060_to_the_rtx_5060():
    code = bd.bundle_gpu_code(REAL)
    assert code is not None and code.missing() == [] and code.ptx == ((9, 0),)
    assert code.coverage("6.1") == code.coverage("12.0") == "native" and code.coverage("9.0") == "jit"


# ---------------------------------------------------------------------------------------------------------------------
# The processor and the test of PENHAN
# ---------------------------------------------------------------------------------------------------------------------

def test_the_processor_is_read_from_linux(tmp_path):
    info = tmp_path / "cpuinfo"
    info.write_text("processor\t: 0\nmodel name\t: Intel(R) Core(TM) i5-7400 CPU @ 3.00GHz\n"
                    "flags\t\t: fpu sse sse2 ssse3 sse4_1 sse4_2 avx avx2 fma bmi2\n\nprocessor\t: 1\n")
    name, flags = mc._linux_cpu(str(info))
    assert name.startswith("Intel(R) Core(TM) i5-7400") and "avx2" in flags
    cpu = mc.CpuInfo(name, 4, ["avx2", "fma"])
    assert cpu.text() == "Intel(R) Core(TM) i5-7400 CPU @ 3.00GHz (4 processors, AVX2)"
    assert mc.CpuInfo("", 1, []).text() == "processor (1 processor)"
    assert mc.cpu_info().processors == bd.processors()


def _with_example(root: Path) -> Path:
    d = root.joinpath(*mc.TEST_CASE)
    d.mkdir(parents=True)
    (d / "H2O.mat").write_text("water")
    (d / "disc.geo").write_text("geometry")
    return root


class FakeRun:
    """Instead of penhmain: writes what PENHAN 2026.5 would and remembers how it was run."""

    def __init__(self, on_gpu=True, rc=0, log="", raises=None):
        self.on_gpu, self.rc, self.log, self.raises, self.calls = on_gpu, rc, log, raises, []

    def __call__(self, argv, cwd, env, **kw):
        self.calls.append((argv, Path(cwd), env, kw))
        if self.raises is not None:
            raise self.raises
        folder = Path(cwd)
        assert (folder / "prueba.in").is_file() and (folder / "H2O.mat").is_file()
        gpu = "--gpu" in argv or "--gpu-exact" in argv
        res = "   Simulation speed ........................  1.234500E+04 showers/sec\n"
        out = ""
        if gpu and self.on_gpu:
            res += "   Showers simulated by PENHAN-GPU (penhan-gpu-rapido).\n"
            out += "   GPU: simulating on the graphics card ...\n"
        elif gpu:
            (folder / bd.GPU_DIR).mkdir()
            (folder / bd.GPU_DIR / "gpu.log").write_text(self.log)
            out += ("   GPU: PENHAN-GPU ended with code 3 (see penhmain-gpu/gpu.log); the simulation runs on the "
                    "CPU.\n")
        (folder / "penhmain-res.dat").write_text(res)
        out += "   *** END ***\n" if self.rc == 0 else "   IRETRN = 1\n"
        return subprocess.CompletedProcess(argv, self.rc, out.encode(), b"")


def test_the_test_of_penhan_on_the_processors_and_on_the_card(tmp_path):
    b = bd.bundle_at(_with_example(fake_bundle(tmp_path / "P")))
    run = FakeRun()
    r = mc.run_test(b, bd.ENGINE_CPU, runner=run)
    assert r.ok and not r.on_gpu and r.speed == 12345.0 and r.text().startswith("tested on the processors: it works")
    argv, folder, env, kw = run.calls[0]
    assert argv == [str(b.penhmain), "-j", "1", "--data", str(b.database), "prueba.in"] and env["PENHAN_NOPAUSE"] == "1"
    assert kw["timeout"] == mc.CPU_TEST_TIMEOUT and kw["stdin"] == subprocess.DEVNULL
    assert not folder.exists()  # (a temporary folder, removed)
    r = mc.run_test(b, bd.ENGINE_GPU, runner=run)
    assert r.ok and r.on_gpu and run.calls[1][0][1] == "--gpu" and run.calls[1][3]["timeout"] == mc.GPU_TEST_TIMEOUT
    assert "NSIMSH 2.0e+05" in mc.TEST_IN.format(showers=f"{mc.GPU_TEST_SHOWERS:.1e}")
    # The card failed: penhmain ended on the processors, and why.
    r = mc.run_test(b, bd.ENGINE_GPU, runner=FakeRun(on_gpu=False, log="Error de CUDA: no kernel image is "
                                                                       "available for execution on the device\n"))
    assert r.ok and not r.on_gpu and "ended with code 3" in r.note and "no kernel image" in r.note
    assert "penhmain used the processors instead" in r.text()


def test_the_test_never_stops_anything(tmp_path):
    b = bd.bundle_at(_with_example(fake_bundle(tmp_path / "P")))
    r = mc.run_test(b, runner=FakeRun(raises=subprocess.TimeoutExpired("penhmain", 90)))
    assert not r.ok and "did not end in 90 s" in r.note
    r = mc.run_test(b, runner=FakeRun(raises=OSError(8, "Exec format error")))
    assert not r.ok and "could not be started (Exec format error)" in r.note and "it failed" in r.text()
    r = mc.run_test(b, runner=FakeRun(rc=1))
    assert not r.ok and "IRETRN" in r.note
    no_example = bd.bundle_at(fake_bundle(tmp_path / "Q"))
    r = mc.run_test(no_example, runner=FakeRun())
    assert not r.ok and "agua-disco" in r.note


@real
def test_real_penhan_is_tested_on_the_processors_and_the_card_falls_back(tmp_path):
    r = mc.run_test(REAL, bd.ENGINE_CPU)
    assert r.ok and r.speed > 0, r
    r = mc.run_test(REAL, bd.ENGINE_GPU)  # (the computers of the tests have no NVIDIA card)
    assert r.ok and not r.on_gpu and "on the CPU" in r.note, r


# ---------------------------------------------------------------------------------------------------------------------
# The profile of this computer
# ---------------------------------------------------------------------------------------------------------------------

def _status(*cards) -> bd.GpuStatus:
    return bd.GpuStatus(list(cards)) if cards else bd.GpuStatus(note="no NVIDIA graphics card (or its driver) "
                                                                     "was found")


RTX_5060 = bd.GpuCard("NVIDIA GeForce RTX 5060", "576.02", "12.0", "", "native")


def test_a_good_processor_without_nvidia_simulates_on_the_processors(tmp_path):
    b = bd.bundle_at(_with_example(fake_bundle(tmp_path / "P")))
    run = FakeRun()
    prof = mc.detect(b, True, _status(), runner=run)
    assert len(run.calls) == 1 and prof.cpu_test.ok and prof.gpu_test is None
    assert prof.recommended_engine() == bd.ENGINE_CPU and prof.jobs == bd.max_jobs()
    lines = prof.lines()
    assert lines[0].startswith("Processor: ") and "tested on the processors: it works" in lines[0]
    assert lines[1] == "Graphics card: no NVIDIA graphics card (or its driver) was found"
    assert lines[2] == "PENHAN of ARGUS will simulate on the processors."


def test_an_rtx_5060_simulates_on_the_card_and_the_profile_is_kept(tmp_path):
    b = bd.bundle_at(_with_example(fake_bundle(tmp_path / "P")))
    prof = mc.detect(b, True, _status(RTX_5060), runner=FakeRun())
    assert prof.gpu_ok and prof.recommended_engine() == bd.ENGINE_GPU
    assert "RTX 5060 — PENHAN has code made for it (Blackwell (RTX 50xx))" in prof.lines()[1]
    assert "tested on the NVIDIA card: it works" in prof.lines()[1] and "NVIDIA card" in prof.lines()[2]
    path = tmp_path / "datos" / mc.PROFILE_NAME
    assert mc.save_profile(prof, path) == path
    back = mc.load_profile(path)
    assert back is not None and back.to_dict() == prof.to_dict() and back.gpu_ok
    # A card whose test fell back to the processors: the processors.
    prof = mc.detect(b, True, _status(RTX_5060), runner=FakeRun(on_gpu=False, log="Error de CUDA"))
    assert not prof.gpu_ok and prof.recommended_engine() == bd.ENGINE_CPU
    # Files of another version or broken: none.
    path.write_text(json.dumps({"version": 99}))
    assert mc.load_profile(path) is None
    path.write_text("{")
    assert mc.load_profile(path) is None and mc.load_profile(tmp_path / "missing.json") is None


def test_it_is_examined_again_only_when_something_changes(tmp_path, monkeypatch):
    b = bd.bundle_at(_with_example(fake_bundle(tmp_path / "P")))
    path = tmp_path / mc.PROFILE_NAME
    status = {"st": _status(RTX_5060)}
    monkeypatch.setattr(bd, "gpu_status", lambda refresh=False, **kw: status["st"])
    runs = []
    monkeypatch.setattr(mc, "run_test", lambda b_, engine=bd.ENGINE_CPU, **kw: runs.append(engine) or
                        mc.TestResult(engine, True, engine == bd.ENGINE_GPU, 1.0))
    first = mc.ensure_profile(b, path)
    assert first.gpu_ok and runs == ["cpu", "gpu"] and path.is_file()
    assert mc.ensure_profile(b, path).when == first.when and runs == ["cpu", "gpu"]  # (nothing changed)
    status["st"] = _status(bd.GpuCard("NVIDIA GeForce RTX 5060", "580.10", "12.0", "", "native"))  # a new driver
    assert mc.ensure_profile(b, path) is not None and runs == ["cpu", "gpu", "cpu", "gpu"]
    status["st"] = _status()  # the card taken out
    assert mc.ensure_profile(b, path).recommended_engine() == bd.ENGINE_CPU and runs[-1] == "cpu"


def test_equipo_writes_what_it_found_and_never_fails(tmp_path, monkeypatch):
    report = tmp_path / "equipo.txt"
    monkeypatch.delenv(bd.BUNDLE_ENV, raising=False)
    bd.find_bundle(refresh=True)
    assert mc.main(str(report)) == 0 and "not installed" in report.read_text()
    root = _with_example(fake_bundle(tmp_path / "P"))
    monkeypatch.setenv(bd.BUNDLE_ENV, str(root))
    bd.find_bundle(refresh=True)
    monkeypatch.setattr(bd, "gpu_status", lambda refresh=False, **kw: _status())
    monkeypatch.setattr(mc, "run_test", lambda b_, engine=bd.ENGINE_CPU, **kw: mc.TestResult(engine, True))
    monkeypatch.setenv("ARGUS_DATA_DIR", str(tmp_path / "datos"))
    assert mc.main(str(report)) == 0
    text = report.read_text()
    assert text.startswith("PENHAN 2026.5 of ARGUS on this computer") and "will simulate on the processors" in text
    assert (tmp_path / "datos" / mc.PROFILE_NAME).is_file()

    def boom(*a, **k):
        raise RuntimeError("nvidia-smi crashed")

    monkeypatch.setattr(mc, "detect", boom)
    assert mc.main(str(report)) == 0 and "could not be examined: RuntimeError" in report.read_text()
    monkeypatch.delenv(bd.BUNDLE_ENV)
    bd.find_bundle(refresh=True)


def test_argus_has_the_option_for_the_installer(tmp_path, monkeypatch):
    from argus import app

    assert app.build_parser().parse_args(["--equipo"]).machine == ""
    assert app.build_parser().parse_args(["--machine", "x.txt"]).machine == "x.txt"
    monkeypatch.delenv(bd.BUNDLE_ENV, raising=False)
    bd.find_bundle(refresh=True)
    report = tmp_path / "r.txt"
    assert app.main(["--equipo", str(report)]) == 0 and report.is_file()
    assert mc.ensure_profile_in_background() is None  # (without PENHAN of ARGUS: nothing to do)


# ---------------------------------------------------------------------------------------------------------------------
# The Run window
# ---------------------------------------------------------------------------------------------------------------------

def test_the_first_time_the_program_suits_the_computer(monkeypatch, bundle, no_own_penhmain):
    from argus.ui.settings import run_engine, run_engine_chosen, save_run_choice

    path = mc.profile_path()
    path.unlink(missing_ok=True)
    try:
        assert run_engine(no_own_penhmain, bundle) == bd.ENGINE_CPU and not run_engine_chosen(no_own_penhmain)
        prof = mc.MachineProfile(cpu=mc.CpuInfo("CPU", 8), jobs=7, gpu_test=mc.TestResult("gpu", True, True))
        mc.save_profile(prof)
        assert run_engine(no_own_penhmain, bundle) == bd.ENGINE_GPU
        save_run_choice(bd.ENGINE_CPU, 7, "fast", no_own_penhmain)
        assert run_engine(no_own_penhmain, bundle) == bd.ENGINE_CPU and run_engine_chosen(no_own_penhmain)
    finally:
        path.unlink(missing_ok=True)


@POSIX
@pytest.mark.gui
@pytest.mark.parametrize("blocked", [False, True])
def test_the_dialog_chooses_the_card_for_this_computer(qtbot, tmp_path, monkeypatch, bundle, no_own_penhmain,
                                                       blocked):
    from test_run_ui import _headers

    monkeypatch.setattr(bd, "_GPU_CACHE", {"status": _status(RTX_5060)})
    blockers = bd.gpu_blockers
    prof = mc.MachineProfile(when="2026-12-14 12:00", penhan=bundle.label, cpu=mc.CpuInfo("AMD Ryzen 9 9950X", 32),
                             jobs=31, cards=[{"name": RTX_5060.name, "coverage": "native",
                                              "generation": "Blackwell (RTX 50xx)"}],
                             cpu_test=mc.TestResult("cpu", True, False, 1.0),
                             gpu_test=mc.TestResult("gpu", True, True, 3.0))
    mc.save_profile(prof)
    try:
        in_path, _doc = _case(tmp_path)
        _headers(in_path)
        if not blocked:  # (the case has IMPDET, ANGDET and EPROF: as if it had none)
            monkeypatch.setattr(bd, "gpu_blockers", lambda doc, geo=None: [])
        dlg, _ctrl = _dialog(qtbot, in_path, no_own_penhmain)
        dlg.refresh()
        text = dlg.machine_state.text()
        assert text.startswith("This computer — Processor: AMD Ryzen 9 9950X (32 processors)")
        assert "RTX 5060 — PENHAN has code made for it (Blackwell (RTX 50xx))" in text
        if blocked:  # IMPDET, ANGDET, EPROF cannot run on the card: the processors, with all their processes
            assert dlg.rb_cpu.isChecked() and dlg.plan.engine == bd.ENGINE_CPU
            assert dlg.plan.jobs == dlg.jobs.value() == bd.max_jobs()
        else:
            assert dlg.rb_gpu.isChecked() and dlg.plan.engine == bd.ENGINE_GPU and dlg.plan.args[0] == "--gpu"
        # What the user chose is kept: the card, even for a case it cannot do (it says so).
        monkeypatch.setattr(bd, "gpu_blockers", blockers)
        no_own_penhmain.setValue("run/engine", "gpu")
        in2, _ = _case(tmp_path, "otro")
        _headers(in2)
        dlg2, _ = _dialog(qtbot, in2, no_own_penhmain)
        dlg2.refresh()
        assert dlg2.rb_gpu.isChecked() and "cannot run on the graphics card yet" in dlg2.gpu_state.text()
    finally:
        mc.profile_path().unlink(missing_ok=True)


@POSIX
@pytest.mark.gui
def test_without_gpu_programs_a_saved_card_becomes_the_processors(qtbot, tmp_path, monkeypatch, no_own_penhmain):
    from test_run_ui import _headers

    root = fake_bundle(tmp_path / "P", gpu=False)
    monkeypatch.setenv(bd.BUNDLE_ENV, str(root))
    bd.find_bundle(refresh=True)
    try:
        no_own_penhmain.setValue("run/engine", "gpu")
        in_path, _doc = _case(tmp_path)
        _headers(in_path)
        dlg, _ctrl = _dialog(qtbot, in_path, no_own_penhmain)
        assert dlg.rb_cpu.isChecked() and not dlg.rb_gpu.isEnabled()  # (0.23.0: their own penhmain)
    finally:
        monkeypatch.delenv(bd.BUNDLE_ENV)
        bd.find_bundle(refresh=True)


# ---------------------------------------------------------------------------------------------------------------------
# The packages and the installer
# ---------------------------------------------------------------------------------------------------------------------

def test_a_package_with_gpu_programs_for_one_card_only_is_refused(tmp_path, construir):
    from test_penhan_bundle_0230 import _lock

    one = {f"PENHAN-2026.5/bin/{n}.exe": fake_fatbin(((61,), ())) for n in ("penhan-gpu-rapido",
                                                                             "penhan-gpu-exacto")}
    z = _windows_zip(tmp_path, one)
    with pytest.raises(SystemExit, match="no trae código propio para 7.0.*12.0 \\(Blackwell \\(RTX 50xx\\)\\).*todas"):
        construir.add_penhan(z, dest=tmp_path / "d", system="windows", lock_path=_lock(tmp_path, construir, z,
                                                                                         "windows"), run_check=False)
    (tmp_path / "ok").mkdir()
    good = _windows_zip(tmp_path / "ok")
    m = construir.add_penhan(good, dest=tmp_path / "d", system="windows",
                             lock_path=_lock(tmp_path / "ok", construir, good, "windows"), run_check=False)
    assert m["gpu"]["penhan-gpu-rapido.exe"] == {"sass": ["6.1", "7.0", "7.5", "8.0", "8.6", "8.9", "12.0"],
                                                 "ptx": ["9.0"]}


def test_the_installer_prepares_penhan_for_the_computer():
    iss = (ROOT / "packaging" / "windows" / "argus.iss").read_text(encoding="utf-8-sig")
    run = iss[iss.index("[Run]"):]
    line = next(ln for ln in run.splitlines() if "--equipo" in ln)
    assert run.index("#ifdef Penhan") < run.index("--equipo") < run.index("#endif") < run.index("Open ARGUS")
    for part in ('Filename: "{app}\\ARGUS.exe"', "Components: penhan", "runhidden", "waituntilterminated",
                 "runasoriginaluser", "StatusMsg:"):
        assert part in line, part
    assert "postinstall" not in line and "skipifsilent" not in line  # (also in a silent installation)
    readme = (ROOT / "packaging" / "LEEME.txt").read_text(encoding="utf-8")
    assert "prepares PENHAN for your computer" in readme and "--equipo" in readme and "RTX 50xx" in readme


def test_the_check_of_the_installation_says_which_cards_penhan_has_code_for(tmp_path, monkeypatch):
    from argus import comprobar

    root = fake_bundle(tmp_path / "P", gpu=False)
    (root / "bin" / "penhan-gpu-rapido").write_bytes(fake_fatbin(FULL_GPU))
    (root / "bin" / "penhan-gpu-exacto").write_bytes(fake_fatbin(FULL_GPU))
    monkeypatch.setenv(bd.BUNDLE_ENV, str(root))
    bd.find_bundle(refresh=True)
    monkeypatch.setattr(bd, "gpu_status", lambda refresh=False, **kw: _status())
    try:
        level, text = comprobar.check_nvidia()
        assert level == comprobar.INFO and "own code for 6.1, 7.0, 7.5, 8.0, 8.6, 8.9, 12.0" in text
    finally:
        monkeypatch.delenv(bd.BUNDLE_ENV)
        bd.find_bundle(refresh=True)


def test_the_workflow_reads_penhan_from_a_draft_release():
    """0.23.1 (ADR-037 §4): sin REPO_PENHAN ni TOKEN_PENHAN, el flujo coge los paquetes de PENHAN de la publicación en
    borrador «penhan-v2026.6» del propio repositorio, con su propio permiso, y se para si ya no es un borrador."""
    root = Path(__file__).resolve().parents[1]
    text = (root / "packaging" / "github" / "ejecutables.yml").read_text(encoding="utf-8")
    assert text == (root / ".github" / "workflows" / "ejecutables.yml").read_text(encoding="utf-8")
    assert "secrets.TOKEN_PENHAN || github.token" in text
    step = text.split("- name: PENHAN 2026.6 (paquete privado)")[1].split("- name: Construir")[0]
    assert "penhan-v$version" in step and "$GITHUB_REPOSITORY/releases" in step
    assert ".draft" in step and 'if [ "$borrador" != "true" ]' in step  # publicada: se para
    assert "application/octet-stream" in step and "curl -fsSL" in step  # (gh api no saca binarios)
    assert "| tr -d '\\r')" in step  # el python de Windows acaba la línea en \r\n
    assert 'gh release download "${ETIQUETA:-v$version}" --repo "$REPO"' in step  # REPO_PENHAN sigue valiendo
    assert "ARGUS_SIN_PENHAN" in step
    lock = json.loads((root / "packaging" / "penhan.lock").read_text(encoding="utf-8"))
    assert lock["version"] == "2026.6"
