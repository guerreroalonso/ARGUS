"""This computer, for PENHAN of ARGUS: what it has and how PENHAN runs best on it (0.23.1, ADR-037).

Rafael (14-12-2026): when ARGUS is installed it should see what computer the user has and leave PENHAN ready for it:
someone with a good processor and no NVIDIA card simulates on the processors; someone with a GTX 1060 or an RTX 5060,
on the card. PENHAN is not compiled on each computer (ADR-037: built here with PENHAN's own options, or with
``-march=native``, it gives the same files byte for byte and the same speed; the GPU programs already carry code made
for each generation of cards). What is done for each computer:

* the processor: its name, how many processors it has (a parallel run uses all but one) and its instruction set;
* the NVIDIA cards (``nvidia-smi``): whether PENHAN has code made for each one (read from its GPU programs, see
  ``bundle.gpu_code``) and whether the driver is new enough;
* a short test of PENHAN: a few photons in water on the processors and, if there is a card it can use, on the card
  (which also leaves the driver's translation ready for a card without code of its own);
* the result, saved in ``penhan-equipo.json`` in the user's data folder of ARGUS: the Run window shows it and, the first
  time, chooses the card when the test ran on it, and the processors otherwise.

The installer of Windows runs it at the end (``ARGUS --equipo``); ARGUS runs it again by itself, in the background,
when PENHAN, the processors, the cards or their driver change (and the first time on Linux, which has no installer).
Nothing here can stop ARGUS or its installer: every failure is written down and PENHAN keeps working on the processors.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import bundle as bd
from .programs import HOST, NO_WINDOW, decode_output

PROFILE_NAME = "penhan-equipo.json"
PROFILE_VERSION = 1
CPU_TEST_TIMEOUT = 90.0  # s
GPU_TEST_TIMEOUT = 240.0  # s (a card without code of its own waits for the driver to translate it)
CPU_TEST_SHOWERS = 2000
GPU_TEST_SHOWERS = 200000
# The example of PENHAN 2026.5 whose geometry and water the test uses.
TEST_CASE = ("examples", "basicos", "agua-disco")
TEST_IN = """TITLE  ARGUS: test of PENHAN on this computer
SKPAR  2              [Primary particles: 1=e-, 2=ph, 3=e+, 4=h, 5=a]
SENERG 1.0e6            [Initial energy (monoenergetic sources only)]
SPOSIT 0 0 0                              [Coordinates of the source]
SCONE  0 0 0                            [Conical beam; angles in deg]
MFNAME H2O.mat                        [Material file, up to 20 chars]
MSIMPA 5e4 1e4 5e4 0.05 0.05 5e4 1e4        [EABS(1:3),C1,C2,WCC,WCR]
GEOMFN disc.geo                       [Geometry file, up to 20 chars]
PARINP 1  40.0                     thickness  [Replacement parameter]
PARINP 2  40.0                        radius  [Replacement parameter]
NSIMSH {showers}                    [Desired number of simulated showers]
TIME   60                          [Allotted simulation time, in sec]
"""
GPU_DONE_MARK = "showers simulated by penhan-gpu"  # penhmain-res.dat (penhgpu.f) when the card simulated them


# ---------------------------------------------------------------------------------------------------------------------
# The processor
# ---------------------------------------------------------------------------------------------------------------------

@dataclass
class CpuInfo:
    name: str = ""
    processors: int = 1
    features: list[str] = field(default_factory=list)  # «avx2», «avx512f»...

    def text(self) -> str:
        ext = "AVX-512" if "avx512f" in self.features else "AVX2" if "avx2" in self.features else ""
        n = f"{self.processors} processor" + ("s" if self.processors != 1 else "")
        return (self.name or "processor") + f" ({n}" + (f", {ext}" if ext else "") + ")"


def _linux_cpu(path: str = "/proc/cpuinfo") -> tuple[str, list[str]]:
    name, flags = "", []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                key, _, value = line.partition(":")
                key = key.strip().lower()
                if key == "model name" and not name:
                    name = value.strip()
                elif key == "flags" and not flags:
                    flags = value.split()
                if name and flags:
                    break
    except OSError:
        pass
    return name, flags


# IsProcessorFeaturePresent (winnt.h): SSE3 13, SSSE3 36, SSE4.1 37, SSE4.2 38, AVX 39, AVX2 40, AVX-512F 41.
_WIN_FEATURES = {13: "sse3", 36: "ssse3", 37: "sse4_1", 38: "sse4_2", 39: "avx", 40: "avx2", 41: "avx512f"}


def _windows_cpu() -> tuple[str, list[str]]:  # pragma: no cover - only Windows
    name, flags = "", []
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            name = str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
    except OSError:
        name = platform.processor()
    try:
        import ctypes

        present = ctypes.windll.kernel32.IsProcessorFeaturePresent
        flags = [f for code, f in _WIN_FEATURES.items() if present(code)]
        if "avx2" in flags:
            flags.append("fma")  # every processor with AVX2 has FMA (Haswell, Zen)
    except (AttributeError, OSError):
        pass
    return name, flags


def cpu_info(host: str = HOST) -> CpuInfo:
    name, flags = _windows_cpu() if host == "windows" else _linux_cpu()
    keep = ("sse3", "ssse3", "sse4_1", "sse4_2", "avx", "avx2", "fma", "bmi2", "avx512f", "avx512bw", "avx512dq",
            "avx512vl")
    return CpuInfo(re.sub(r"\s+", " ", name or platform.processor() or "").strip(), bd.processors(),
                   [f for f in keep if f in flags])


# ---------------------------------------------------------------------------------------------------------------------
# The test of PENHAN
# ---------------------------------------------------------------------------------------------------------------------

@dataclass
class TestResult:
    engine: str  # bd.ENGINE_CPU or bd.ENGINE_GPU
    ok: bool = False  # penhmain ended well
    on_gpu: bool = False  # (GPU) the card simulated the showers
    seconds: float = 0.0
    speed: float = 0.0  # showers per second (penhmain-res.dat)
    note: str = ""  # what went wrong, or why the card was not used

    def text(self) -> str:
        where = "the NVIDIA card" if self.engine == bd.ENGINE_GPU else "the processors"
        if self.engine == bd.ENGINE_GPU and self.ok and self.on_gpu:
            return f"tested on {where}: it works ({self.seconds:.0f} s)"
        if self.engine == bd.ENGINE_GPU and self.ok:
            return f"tested on {where}: penhmain used the processors instead ({self.note or 'no reason given'})"
        if self.ok:
            return f"tested on {where}: it works ({self.seconds:.0f} s)"
        return f"tested on {where}: it failed ({self.note or 'no reason given'})"


def _case_files(bundle: bd.PenhanBundle) -> Path | None:
    d = bundle.root.joinpath(*TEST_CASE)
    return d if (d / "H2O.mat").is_file() and (d / "disc.geo").is_file() else None


def _gpu_reason(folder: Path, output: str) -> str:
    """Why penhmain did not simulate on the card: its «GPU: ...» line and the last line of penhmain-gpu/gpu.log."""
    note = ""
    for line in output.splitlines():
        s = line.strip()
        if s.lower().startswith("gpu:") and any(k in s.lower() for k in ("on the cpu", "could not", "not found")):
            note = s[4:].strip()
    try:
        log = (folder / bd.GPU_DIR / "gpu.log").read_text(encoding="utf-8", errors="replace").strip().splitlines()
    except OSError:
        log = []
    last = next((ln.strip() for ln in reversed(log) if ln.strip()), "")
    if last and last not in note:
        note = (note + " — " if note else "") + last
    return note[:300]


def run_test(bundle: bd.PenhanBundle, engine: str = bd.ENGINE_CPU, gpu: str = bd.GPU_FAST,
             timeout: float | None = None, runner=subprocess.run) -> TestResult:
    """A few photons of 1 MeV in water (the geometry of the example agua-disco), with PENHAN on the processors (one
    process) or on the card; in a temporary folder, removed afterwards."""
    res = TestResult(engine)
    case = _case_files(bundle)
    if case is None:
        res.note = "the example " + "/".join(TEST_CASE) + " of PENHAN is missing"
        return res
    work = Path(tempfile.mkdtemp(prefix="argus-penhan-prueba-"))
    t0 = time.monotonic()
    try:
        for name in ("H2O.mat", "disc.geo"):
            shutil.copyfile(case / name, work / name)
        showers = GPU_TEST_SHOWERS if engine == bd.ENGINE_GPU else CPU_TEST_SHOWERS
        (work / "prueba.in").write_text(TEST_IN.format(showers=f"{showers:.1e}"), encoding="ascii")
        argv = [str(bundle.penhmain), *bundle.penhmain_args(engine, 1, gpu), "prueba.in"]
        env = dict(os.environ)
        env.update(bundle.env())
        limit = timeout if timeout is not None else (GPU_TEST_TIMEOUT if engine == bd.ENGINE_GPU else
                                                     CPU_TEST_TIMEOUT)
        try:
            r = runner(argv, cwd=str(work), env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=limit,
                       creationflags=NO_WINDOW)
        except subprocess.TimeoutExpired:
            res.note = f"it did not end in {limit:.0f} s"
            return res
        except OSError as exc:
            res.note = f"penhmain could not be started ({exc.strerror or exc})"
            return res
        out = decode_output(r.stdout or b"") + decode_output(r.stderr or b"")
        try:
            report = (work / "penhmain-res.dat").read_text(encoding="utf-8", errors="replace")
        except OSError:
            report = ""
        res.ok = r.returncode == 0 and "*** END ***" in out.upper()
        m = re.search(r"Simulation speed\s*\.*\s*([0-9.Ee+-]+)", report)
        if m:
            try:
                res.speed = float(m.group(1))
            except ValueError:
                pass
        if engine == bd.ENGINE_GPU:
            res.on_gpu = res.ok and GPU_DONE_MARK in report.lower()
            if not res.on_gpu:
                res.note = _gpu_reason(work, out)
        if not res.ok:
            tail = [ln.strip() for ln in out.splitlines() if ln.strip()][-3:]
            res.note = (res.note + " — " if res.note else "") + (" / ".join(tail) or f"code {r.returncode}")
            res.note = res.note[:400]
        return res
    finally:
        res.seconds = round(time.monotonic() - t0, 1)
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------------------------------------------------------------
# The profile of this computer
# ---------------------------------------------------------------------------------------------------------------------

@dataclass
class MachineProfile:
    key: str = ""
    when: str = ""
    penhan: str = ""  # «PENHAN 2026.5 of ARGUS»
    cpu: CpuInfo = field(default_factory=CpuInfo)
    jobs: int = 1  # processes of a parallel run (all the processors but one)
    cards: list[dict] = field(default_factory=list)  # name, compute, driver, coverage, problem, generation
    gpu_note: str = ""  # why there is no card it can use
    gpu_code: str = ""  # what its GPU programs have code for
    cpu_test: TestResult | None = None
    gpu_test: TestResult | None = None

    @property
    def gpu_ok(self) -> bool:
        """The card simulated the test."""
        return bool(self.gpu_test and self.gpu_test.ok and self.gpu_test.on_gpu)

    def recommended_engine(self) -> str:
        """The card when the test ran on it; the processors otherwise."""
        return bd.ENGINE_GPU if self.gpu_ok else bd.ENGINE_CPU

    def card_text(self) -> str:
        usable = [c for c in self.cards if not c.get("problem")]
        if usable:
            c = usable[0]
            out = c.get("name", "NVIDIA card")
            gen = c.get("generation", "")
            if c.get("coverage") == bd.COVER_NATIVE:
                out += " — PENHAN has code made for it" + (f" ({gen})" if gen else "")
            elif c.get("coverage") == bd.COVER_JIT:
                out += " — the driver translates the code of PENHAN for it"
            return out
        if self.cards:
            return "; ".join(f"{c.get('name', 'card')}: {c.get('problem', '')}" for c in self.cards)
        return self.gpu_note or "no NVIDIA graphics card"

    def lines(self) -> list[str]:
        """The profile, for people (the Run window, ``--equipo``, the check of the installation)."""
        out = [f"Processor: {self.cpu.text()}; a parallel run uses {self.jobs} process" +
               ("es" if self.jobs != 1 else "") + (f" — {self.cpu_test.text()}" if self.cpu_test else "")]
        card = "Graphics card: " + self.card_text()
        if self.gpu_test:
            card += f" — {self.gpu_test.text()}"
        out.append(card)
        out.append("PENHAN of ARGUS will simulate on " +
                   ("the NVIDIA card (when the case can run on it; if not, on the processors)." if self.gpu_ok
                    else "the processors."))
        return out

    def to_dict(self) -> dict:
        d = asdict(self)
        d["version"] = PROFILE_VERSION
        return d

    @classmethod
    def from_dict(cls, d: dict) -> MachineProfile | None:
        if not isinstance(d, dict) or d.get("version") != PROFILE_VERSION:
            return None
        try:
            cpu = d.get("cpu") or {}
            p = cls(str(d.get("key", "")), str(d.get("when", "")), str(d.get("penhan", "")),
                    CpuInfo(str(cpu.get("name", "")), max(int(cpu.get("processors", 1)), 1),
                            [str(f) for f in cpu.get("features", []) if isinstance(f, str)]),
                    max(int(d.get("jobs", 1)), 1),
                    [dict(c) for c in d.get("cards", []) if isinstance(c, dict)],
                    str(d.get("gpu_note", "")), str(d.get("gpu_code", "")))
            for name in ("cpu_test", "gpu_test"):
                t = d.get(name)
                if isinstance(t, dict):
                    setattr(p, name, TestResult(str(t.get("engine", "")), bool(t.get("ok")), bool(t.get("on_gpu")),
                                                float(t.get("seconds", 0) or 0), float(t.get("speed", 0) or 0),
                                                str(t.get("note", ""))))
            return p
        except (TypeError, ValueError):
            return None


def profile_path() -> Path:
    from ..core.userdata import user_data_dir

    return user_data_dir() / PROFILE_NAME


def profile_key(bundle: bd.PenhanBundle | None, status: bd.GpuStatus | None, cpu: CpuInfo | None = None) -> str:
    """What the profile depends on: PENHAN, the processor and the cards with their driver (any change: detect again)."""
    cpu = cpu or cpu_info()
    parts = [bundle.label if bundle else "", bundle.package_sha256 if bundle else "", cpu.name, str(cpu.processors)]
    if status is not None:
        parts += [f"{c.name}/{c.compute}/{c.driver}" for c in status.cards]
    return "|".join(parts)


def load_profile(path: Path | None = None) -> MachineProfile | None:
    try:
        return MachineProfile.from_dict(json.loads((path or profile_path()).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def save_profile(profile: MachineProfile, path: Path | None = None) -> Path | None:
    p = path or profile_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(profile.to_dict(), indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
        return p
    except OSError:
        return None


def detect(bundle: bd.PenhanBundle | None = None, tests: bool = True, status: bd.GpuStatus | None = None,
           runner=subprocess.run) -> MachineProfile:
    """The profile of this computer (``tests``: with the test of PENHAN on the processors and, if a card can be used,
    on the card)."""
    bundle = bundle if bundle is not None else bd.find_bundle()
    code = bd.bundle_gpu_code(bundle)
    if status is None:
        status = bd.gpu_status(refresh=True, code=code)
    cpu = cpu_info()
    prof = MachineProfile(profile_key(bundle, status, cpu), time.strftime("%Y-%m-%d %H:%M"),
                          bundle.label if bundle else "", cpu, bd.max_jobs(cpu.processors),
                          [{"name": c.name, "compute": c.compute, "driver": c.driver, "coverage": c.coverage,
                            "problem": c.problem, "generation": c.generation} for c in status.cards],
                          status.note, code.text() if code else "")
    if tests and bundle is not None and bundle.ok:
        prof.cpu_test = run_test(bundle, bd.ENGINE_CPU, runner=runner)
        if status.ok and not bundle.gpu_problem(bd.GPU_FAST):
            prof.gpu_test = run_test(bundle, bd.ENGINE_GPU, runner=runner)
    return prof


_REFRESH_LOCK = threading.Lock()


def ensure_profile(bundle: bd.PenhanBundle | None = None, path: Path | None = None) -> MachineProfile | None:
    """The saved profile if nothing has changed; otherwise it is made again, with its tests, and saved (ARGUS calls
    it in the background when it starts). None without PENHAN of ARGUS."""
    bundle = bundle if bundle is not None else bd.find_bundle()
    if bundle is None or not bundle.ok:
        return None
    if not _REFRESH_LOCK.acquire(blocking=False):
        return load_profile(path)
    try:
        status = bd.gpu_status(refresh=True)
        old = load_profile(path)
        if old is not None and old.key == profile_key(bundle, status):
            return old
        prof = detect(bundle, True, status)
        save_profile(prof, path)
        return prof
    finally:
        _REFRESH_LOCK.release()


def ensure_profile_in_background() -> threading.Thread | None:
    """``ensure_profile`` in another thread (ARGUS does not wait for it; nothing it does can stop ARGUS)."""
    if bd.find_bundle() is None:
        return None

    def work() -> None:
        try:
            ensure_profile()
        except Exception:  # noqa: BLE001 - only a profile that is not refreshed
            pass

    t = threading.Thread(target=work, name="argus-penhan-equipo", daemon=True)
    t.start()
    return t


def main(report: str | None = None) -> int:
    """``ARGUS --equipo [REPORT]``: the installer runs it at the end. It always ends with 0 (it must not stop the
    installation); what it found goes to the profile, to the screen and, with REPORT, to that file."""
    try:
        bundle = bd.find_bundle()
        if bundle is None or not bundle.ok:
            lines = ["PENHAN of ARGUS is not installed: nothing to prepare."]
        else:
            prof = detect(bundle, True)
            where = save_profile(prof)
            lines = [f"{prof.penhan} on this computer ({prof.when}):", *prof.lines(),
                     f"Saved in {where}." if where else "It could not be saved in the user's data folder."]
    except Exception as exc:  # noqa: BLE001 - the installer must go on whatever happens
        lines = [f"This computer could not be examined: {type(exc).__name__}: {exc}"]
    text = "\n".join(lines) + "\n"
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except (AttributeError, OSError, ValueError):  # a program without a console (ARGUS.exe on Windows)
        pass
    if report:
        try:
            Path(report).write_text(text, encoding="utf-8")
        except OSError:
            pass
    return 0


__all__ = ["CpuInfo", "MachineProfile", "PROFILE_NAME", "TestResult", "cpu_info", "detect", "ensure_profile",
           "ensure_profile_in_background", "load_profile", "main", "profile_key", "profile_path", "run_test",
           "save_profile"]
