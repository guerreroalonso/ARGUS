"""PENHAN of ARGUS: the improved penhan (PENHAN 2026, CPU and NVIDIA GPU) shipped with ARGUS (0.23.0, ADR-036).

Rafael asked (14-12-2026) for his improved penhan to come with ARGUS, already compiled and installed, while each user
can still point to their own penhan; when simulating, the user chooses their own penhmain, PENHAN of ARGUS on the
processors (CPU) or PENHAN of ARGUS on an NVIDIA graphics card (GPU).

The packages of ARGUS (Windows and Linux) carry the programs of PENHAN (2026.6 since 0.23.3) as they were validated
(static executables for any x86-64 processor; the GPU programs for every NVIDIA card from the GTX 10xx on) and its
database, in a folder ``penhan`` next to the executable of ARGUS::

    penhan/bin/       penhmain, penhmat, penhmain-sum, penhan-gpu-rapido, penhan-gpu-exacto (.exe on Windows)
    penhan/database/  the PENELOPE/PENHAN database (pdfiles, pdhan, ENDF_data, nucleide-files...)
    penhan/doc/       its guide and LICENCIA.txt (the copyright notice of the University of Barcelona)
    penhan/argus-penhan.json   what ARGUS packaged: version and SHA-256 of the PENHAN package

Unlike the user's own penhmain, this one is **not copied** to the folder of the case: it finds its database next to
itself (and ARGUS also gives it with ``--data``), so it runs in its place, in the folder of the .in. It reads the ENDF,
``pdatconf.p14``, ``pdrelax.p11`` and ``.nuc`` files from that database: they are not copied either.

``ARGUS_PENHAN_HOME`` points to another folder with the same layout (to develop ARGUS and for the tests: an extracted
PENHAN 2026.5 package works as it is).
"""

from __future__ import annotations

import json
import mmap
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .programs import CHILD_ENV, DATABASE_PARTS, HOST, NO_WINDOW, decode_output

BUNDLE_ENV = "ARGUS_PENHAN_HOME"
BUNDLE_DIR = "penhan"
MANIFEST = "argus-penhan.json"
VERSION_FILE = ".penhan"  # «PENHAN 2026.5» (written by the Linux installer of PENHAN)
ENGINE_OWN, ENGINE_CPU, ENGINE_GPU = "own", "cpu", "gpu"
ENGINES = (ENGINE_OWN, ENGINE_CPU, ENGINE_GPU)
GPU_FAST, GPU_EXACT = "fast", "exact"
GPU_VARIANTS = (GPU_FAST, GPU_EXACT)
# 0.23.3 (ADR-039): the first PENHAN that takes, inside a CT, the energy lost by a charged particle with the density of
# each voxel (CTTRACK), counts the times of flight once (IDAGEF gave twice the real ones) and follows the particles that
# leave the CT (its impact detectors did not see them). penhmain 2025 and PENHAN up to 2026.5 have the three faults.
CT_FIXED_VERSION = (2026, 6)
STOP_FILE = "penhmain.stop"  # PENHAN 2026.5 ends in an orderly way (writing its results) when it finds it
PARALLEL_DIR = "penhmain-par"  # the processes of «-j N»: penhmain-par/w001...
GPU_DIR = "penhmain-gpu"  # the working files of «--gpu»
RESERVE = 1  # processors left to the rest of the computer (PENHAN's default, «--reserve 1»)
# Graphics cards: compute capability 6.0 (Pascal, GTX 10xx) or later, and a driver of 2023 or later. 0.23.1: when ARGUS
# can read which cards the GPU programs have code for (``gpu_code``), that decides instead of MIN_COMPUTE.
MIN_COMPUTE = (6, 0)
MIN_DRIVER = {"windows": 528, "linux": 525}
GPU_TIMEOUT = 15.0  # s: nvidia-smi


def _exe_name(stem: str, host: str = HOST) -> str:
    return stem + (".exe" if host == "windows" else "")


@dataclass(frozen=True)
class PenhanBundle:
    """A PENHAN 2026.5 folder (the one shipped with ARGUS or ``ARGUS_PENHAN_HOME``)."""

    root: Path
    version: str = ""
    package_sha256: str = ""
    host: str = HOST

    @property
    def bin(self) -> Path:
        return self.root / "bin"

    @property
    def database(self) -> Path:
        return self.root / "database"

    def program(self, stem: str) -> Path:
        return self.bin / _exe_name(stem, self.host)

    @property
    def penhmain(self) -> Path:
        return self.program("penhmain")

    @property
    def penhmat(self) -> Path:
        return self.program("penhmat")

    @property
    def penhmain_sum(self) -> Path:
        return self.program("penhmain-sum")

    def gpu_program(self, variant: str = GPU_FAST) -> Path:
        return self.program("penhan-gpu-exacto" if variant == GPU_EXACT else "penhan-gpu-rapido")

    @property
    def label(self) -> str:
        """«PENHAN 2026.5 of ARGUS»."""
        return f"PENHAN {self.version} of ARGUS" if self.version else "PENHAN of ARGUS"

    @property
    def ct_fixed(self) -> bool:
        """0.23.3: does it use the density of each voxel in a CT (``CT_FIXED_VERSION``)?"""
        return ct_fixed(self.version)

    def problems(self) -> list[str]:
        """Why it cannot be used ([] if it can)."""
        out = []
        if not self.penhmain.is_file():
            out.append(f"{self.penhmain} is missing")
        missing = [p for p in DATABASE_PARTS if not (self.database / p).is_dir()]
        if missing:
            out.append(f"its database ({self.database}) lacks {', '.join(missing)}")
        return out

    @property
    def ok(self) -> bool:
        return not self.problems()

    def gpu_problem(self, variant: str = GPU_FAST) -> str:
        """Why the GPU programs cannot be used ('' if they are there)."""
        p = self.gpu_program(variant)
        return "" if p.is_file() else f"{p.name} is not in {self.bin}"

    def env(self) -> dict[str, str]:
        """What ARGUS adds to the environment of its programs: the database (also given with ``--data`` to
        penhmain), no «press Enter» at the end (a program without a console would wait for ever) and the output of
        gfortran unbuffered (the Terminal of ARGUS shows it as it is written).

        0.23.2: also the number of processes (``CHILD_ENV``; «-j N» says it when there are more) and the reserve of
        PENHAN (its PENHAN_RESERVE could give fewer processes than the Run window says).

        In the packaged ARGUS of Linux, PyInstaller points LD_LIBRARY_PATH to the libraries of ARGUS: the programs
        of the graphics card (linked to the C library of the system) get the one ARGUS was started with."""
        env = {"PENHAN_DATA": str(self.database), **CHILD_ENV, "PENHAN_RESERVE": str(RESERVE),
               "GFORTRAN_UNBUFFERED_PRECONNECTED": "y"}
        if self.host == "linux" and getattr(sys, "frozen", False):
            env["LD_LIBRARY_PATH"] = os.environ.get("LD_LIBRARY_PATH_ORIG", "")
        return env

    def owns(self, path: str | os.PathLike | None) -> bool:
        """Is ``path`` one of its programs?"""
        if not path:
            return False
        try:
            return Path(path).resolve().parent == self.bin.resolve()
        except OSError:
            return False

    def penhmain_args(self, engine: str, jobs: int = 1, gpu: str = GPU_FAST) -> list[str]:
        """The options of penhmain for ``engine`` (before the name of the .in)."""
        args: list[str] = []
        if engine == ENGINE_GPU:
            args.append("--gpu-exact" if gpu == GPU_EXACT else "--gpu")
        else:  # 0.23.2: also «-j 1» (without it, penhmain takes PENHAN_JOBS)
            args += ["-j", str(max(int(jobs), 1))]
        args += ["--data", str(self.database)]
        return args


def ct_fixed(version: str) -> bool:
    """0.23.3 (ADR-039): is this version of PENHAN («2026.6») one with the CT corrected? An unknown one is not."""
    return _version_tuple(version) >= CT_FIXED_VERSION


def version_of_database(database: str | os.PathLike | None) -> str:
    """0.23.3: the version of the PENHAN whose database is ``database`` (its folder ``database``), which is how the
    checks of a case receive the PENHAN that will run it; '' if it is not known."""
    return _read_version(Path(database).parent)[0] if database else ""


def _read_version(root: Path) -> tuple[str, str]:
    """(version, SHA-256 of the package) from ``argus-penhan.json`` (written by packaging/construir.py) or from
    ``.penhan`` («PENHAN 2026.5»)."""
    try:
        data = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("version"), str):
            return data["version"].strip(), str(data.get("sha256", "") or "")
    except (OSError, ValueError):
        pass
    try:
        text = (root / VERSION_FILE).read_text(encoding="utf-8", errors="replace")
        m = re.search(r"PENHAN\s+(\S+)", text)
        if m:
            return m.group(1), ""
    except OSError:
        pass
    return "", ""


def bundle_at(root: str | os.PathLike, host: str = HOST) -> PenhanBundle | None:
    """The PENHAN folder at ``root`` (None if it has no ``bin/penhmain``)."""
    r = Path(root)
    if not (r / "bin" / _exe_name("penhmain", host)).is_file():
        return None
    version, sha = _read_version(r)
    return PenhanBundle(r, version, sha, host)


def candidates() -> list[Path]:
    """Where PENHAN of ARGUS is looked for: ``ARGUS_PENHAN_HOME``; then, in the packaged ARGUS, ``penhan`` next to its
    executable (Windows: ``{app}\\penhan``; Linux: ``ARGUS/penhan``) or one folder above."""
    out: list[Path] = []
    env = os.environ.get(BUNDLE_ENV, "").strip()
    if env:
        out.append(Path(env).expanduser())
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        out += [exe_dir / BUNDLE_DIR, exe_dir.parent / BUNDLE_DIR]
    return out


_CACHE: dict[str, PenhanBundle | None] = {}
_LOCK = threading.Lock()


def find_bundle(refresh: bool = False) -> PenhanBundle | None:
    """PENHAN of ARGUS, if it is installed (None if not). Looked for once per session (``refresh``: again)."""
    with _LOCK:
        key = os.environ.get(BUNDLE_ENV, "")
        if not refresh and key in _CACHE:
            return _CACHE[key]
        found = None
        for c in candidates():
            b = bundle_at(c)
            if b is not None:
                found = b
                break
        _CACHE.clear()
        _CACHE[key] = found
        return found


# ---------------------------------------------------------------------------------------------------------------------
# Processors
# ---------------------------------------------------------------------------------------------------------------------

def processors() -> int:
    """Processors that this process can use (on Linux, those of its affinity: taskset, SLURM, containers)."""
    try:
        return max(len(os.sched_getaffinity(0)), 1)  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        pass
    fn = getattr(os, "process_cpu_count", None) or os.cpu_count
    return max(fn() or 1, 1)


def max_jobs(n: int | None = None, reserve: int = RESERVE) -> int:
    """The most processes of a parallel run: all the processors but ``reserve`` (at least 1), as PENHAN does."""
    n = processors() if n is None else n
    return max(n - reserve, 1)


# ---------------------------------------------------------------------------------------------------------------------
# Which NVIDIA cards the GPU programs have code for (0.23.1, ADR-037)
# ---------------------------------------------------------------------------------------------------------------------
# Rafael (14-12-2026): a user may have a GTX 1060 or an RTX 5060. A CUDA program carries, in its «fat binary», machine
# code (SASS) made for some generations of cards and, possibly, PTX, an intermediate code that the NVIDIA driver
# translates for a newer card the first time (and keeps). The SASS of compute capability X.Y runs on the cards X.Z with
# Z >= Y (same X). PENHAN 2026.5 («compilar-gpu ... todas», CUDA 12.9) has SASS for 6.1 (GTX 10xx), 7.0, 7.5 (GTX 16xx,
# RTX 20xx), 8.0, 8.6 (RTX 30xx), 8.9 (RTX 40xx) and 12.0 (RTX 50xx), and PTX 9.0 for H100, B200 and later cards.
# ARGUS reads that list from the programs themselves, so it says the truth for whatever PENHAN it carries (a GPU
# program compiled with the default «-arch=native» has code only for the card of the computer that compiled it).

FATBIN_MAGIC = 0xBA55ED50
COVER_NATIVE, COVER_JIT, COVER_NONE = "native", "jit", "none"
# The generations that a package of ARGUS must have their own code for (packaging/construir.py checks it).
REQUIRED_ARCHS = ((6, 1), (7, 0), (7, 5), (8, 0), (8, 6), (8, 9), (12, 0))
# A module of the fat binary whose images are all smaller than this has no kernels (the Windows programs carry one,
# without PTX): it does not decide which cards the program can use.
EMPTY_MODULE = 4096
# The driver that translates PTX of each version (CUDA 12.8, 12.9, 13.0), by system: only for the cards without SASS.
PTX_DRIVER = {(8, 7): {"windows": 570, "linux": 570}, (8, 8): {"windows": 576, "linux": 575},
              (9, 0): {"windows": 581, "linux": 580}}


def generation(cc: tuple[int, ...]) -> str:
    """«Pascal (GTX 10xx)» for compute capability 6.1, and so on."""
    if len(cc) < 2:
        return ""
    major, minor = cc[0], cc[1]
    if major < 5:
        return "Kepler or older"
    if major == 5:
        return "Maxwell (GTX 9xx)"
    if major == 6:
        return "Pascal (Tesla P100)" if minor == 0 else "Pascal (GTX 10xx)"
    if major == 7:
        return "Volta (V100, Titan V)" if minor < 5 else "Turing (GTX 16xx, RTX 20xx)"
    if major == 8:
        return {0: "Ampere (A100)", 6: "Ampere (RTX 30xx)", 7: "Ampere (Jetson Orin)",
                9: "Ada Lovelace (RTX 40xx)"}.get(minor, "Ampere")
    if major == 9:
        return "Hopper (H100)"
    if major in (10, 11):
        return "Blackwell (B200)" if major == 10 else "Blackwell (Thor)"
    if major == 12:
        return "Blackwell (RTX 50xx)"
    return "newer than PENHAN"


def _cc_text(cc: tuple[int, int]) -> str:
    return f"{cc[0]}.{cc[1]}"


@dataclass(frozen=True)
class GpuModule:
    """One module of a fat binary: the generations it has SASS and PTX for, and its largest image (bytes)."""

    sass: tuple[tuple[int, int], ...] = ()
    ptx: tuple[tuple[int, int], ...] = ()
    ptx_isa: tuple[int, int] | None = None  # the newest PTX version in it («8.8»: CUDA 12.9)
    size: int = 0

    @property
    def has_code(self) -> bool:
        return self.size >= EMPTY_MODULE

    def coverage(self, cc: tuple[int, int]) -> str:
        if any(a[0] == cc[0] and a[1] <= cc[1] for a in self.sass):
            return COVER_NATIVE
        if any(a <= cc for a in self.ptx):
            return COVER_JIT
        return COVER_NONE


@dataclass(frozen=True)
class GpuCode:
    """The cards the GPU programs of PENHAN have code for (read from them: ``gpu_code``)."""

    modules: tuple[GpuModule, ...] = ()

    @property
    def code_modules(self) -> tuple[GpuModule, ...]:
        return tuple(m for m in self.modules if m.has_code)

    @property
    def sass(self) -> tuple[tuple[int, int], ...]:
        """The generations with their own code in every module."""
        mods = self.code_modules
        if not mods:
            return ()
        common = set(mods[0].sass)
        for m in mods[1:]:
            common &= set(m.sass)
        return tuple(sorted(common))

    @property
    def ptx(self) -> tuple[tuple[int, int], ...]:
        mods = self.code_modules
        if not mods or not all(m.ptx for m in mods):
            return ()
        return (max(min(m.ptx) for m in mods),)

    @property
    def ptx_isa(self) -> tuple[int, int] | None:
        isas = [m.ptx_isa for m in self.code_modules if m.ptx_isa]
        return max(isas) if isas else None

    def coverage(self, compute: str | tuple[int, ...]) -> str:
        """``COVER_NATIVE`` (code made for that card), ``COVER_JIT`` (the driver translates the PTX the first time),
        ``COVER_NONE`` or '' (compute capability unknown)."""
        cc = _version_tuple(compute) if isinstance(compute, str) else tuple(compute)
        mods = self.code_modules
        if len(cc) < 2 or not mods:
            return "" if len(cc) < 2 else COVER_NONE
        order = (COVER_NONE, COVER_JIT, COVER_NATIVE)
        return min((m.coverage((cc[0], cc[1])) for m in mods), key=order.index)

    def missing(self, required=REQUIRED_ARCHS) -> list[tuple[int, int]]:
        """The generations of ``required`` without their own code."""
        return [cc for cc in required if self.coverage(cc) != COVER_NATIVE]

    def text(self) -> str:
        """«own code for 6.1, 7.0, … and 12.0; PTX 9.0 for newer cards»."""
        own = ", ".join(_cc_text(a) for a in self.sass) or "no card"
        out = "own code for " + own
        if self.ptx:
            out += f"; PTX {_cc_text(self.ptx[0])} for newer cards"
        return out


def parse_fatbins(data) -> GpuCode:
    """The modules of the fat binaries in ``data`` (the bytes of a program, or an mmap of it). Each one: a header
    (magic 0xBA55ED50, version 1, header size, size) and its images, each with a header of its own (kind 1 PTX, 2 SASS;
    header size; padded size; at byte 24 the version, at 28 the compute capability ×10, at 56 the size before
    compression)."""
    mods: list[GpuModule] = []
    magic = struct.pack("<I", FATBIN_MAGIC)
    n = len(data)
    i = data.find(magic, 0)
    while 0 <= i and i + 16 <= n:
        version, hsize = struct.unpack_from("<HH", data, i + 4)
        fat = struct.unpack_from("<Q", data, i + 8)[0]
        start, end = i + hsize, i + hsize + fat
        sass, ptx, isa, size, ok = [], [], None, 0, version == 1 and 16 <= hsize <= 64 and end <= n and fat > 0
        j = start
        while ok and j < end:
            if j + 32 > end:
                ok = False
                break
            kind, _v, ehs = struct.unpack_from("<HHI", data, j)
            padded = struct.unpack_from("<Q", data, j + 8)[0]
            ver, arch = struct.unpack_from("<II", data, j + 24)
            if kind not in (1, 2) or not 32 <= ehs <= 1024 or j + ehs + padded > end or not 10 <= arch <= 2000:
                ok = False
                break
            raw = struct.unpack_from("<Q", data, j + 56)[0] if ehs >= 64 else 0
            size = max(size, raw if 0 < raw < 1 << 40 else padded)
            cc = (arch // 10, arch % 10)
            if kind == 2:
                sass.append(cc)
            else:
                ptx.append(cc)
                v = (ver >> 16, ver & 0xFFFF)
                if 1 <= v[0] <= 20:
                    isa = max(isa, v) if isa else v
            j += ehs + padded
        if ok and (sass or ptx):
            mods.append(GpuModule(tuple(sorted(set(sass))), tuple(sorted(set(ptx))), isa, size))
            i = data.find(magic, end)
        else:
            i = data.find(magic, i + 4)
    return GpuCode(tuple(mods))


_CODE_CACHE: dict[tuple, GpuCode | None] = {}


def gpu_code(path: str | os.PathLike) -> GpuCode | None:
    """Which cards the GPU program at ``path`` has code for (None if it cannot be read or has no CUDA code). Read once
    per file and date."""
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return None
    key = (str(p), st.st_mtime_ns, st.st_size)
    with _LOCK:
        if key in _CODE_CACHE:
            return _CODE_CACHE[key]
    code: GpuCode | None = None
    try:
        with open(p, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            code = parse_fatbins(mm)
    except (OSError, ValueError):
        code = None
    if code is not None and not code.modules:
        code = None
    with _LOCK:
        _CODE_CACHE[key] = code
    return code


def bundle_gpu_code(bundle: PenhanBundle | None) -> GpuCode | None:
    """What the two GPU programs of PENHAN have code for (the modules of both: a card counts only if both can use it);
    None if there are none or they cannot be read."""
    if bundle is None:
        return None
    mods: list[GpuModule] = []
    for v in GPU_VARIANTS:
        c = gpu_code(bundle.gpu_program(v))
        if c is not None:
            mods += c.modules
    return GpuCode(tuple(mods)) if mods else None


# ---------------------------------------------------------------------------------------------------------------------
# The NVIDIA card
# ---------------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class GpuCard:
    name: str
    driver: str = ""
    compute: str = ""  # «6.1»
    problem: str = ""  # why PENHAN cannot use it ('' if it can)
    coverage: str = ""  # 0.23.1: COVER_NATIVE, COVER_JIT ('' if unknown)

    @property
    def generation(self) -> str:
        return generation(_version_tuple(self.compute))

    @property
    def ok(self) -> bool:
        return not self.problem


@dataclass(frozen=True)
class GpuStatus:
    cards: list[GpuCard] = field(default_factory=list)
    note: str = ""  # why there is none (no NVIDIA card or driver, nvidia-smi failed...)

    @property
    def ok(self) -> bool:
        return any(c.ok for c in self.cards)

    @property
    def usable(self) -> GpuCard | None:
        return next((c for c in self.cards if c.ok), None)

    def text(self) -> str:
        c = self.usable
        if c is not None:
            extra = ", ".join(x for x in (f"compute capability {c.compute}" if c.compute else "",
                                          f"driver {c.driver}" if c.driver else "") if x)
            out = c.name + (f" ({extra})" if extra else "")
            # 0.23.1: whether PENHAN carries code made for it (ADR-037)
            if c.coverage == COVER_NATIVE:
                out += f"; PENHAN has code made for it ({c.generation})" if c.generation else \
                    "; PENHAN has code made for it"
            elif c.coverage == COVER_JIT:
                out += ("; PENHAN has no code made for it: the driver translates it the first time (a few minutes; "
                        "then it is kept)")
            return out
        if self.cards:
            return "; ".join(f"{c.name}: {c.problem}" for c in self.cards)
        return self.note or "no NVIDIA graphics card"


def nvidia_smi(host: str = HOST) -> str | None:
    """The ``nvidia-smi`` of the NVIDIA driver (None if it is not there)."""
    w = shutil.which("nvidia-smi")
    if w:
        return w
    if host == "windows":
        root = os.environ.get("SystemRoot") or r"C:\Windows"
        for p in (Path(root) / "System32" / "nvidia-smi.exe",
                  Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "NVIDIA Corporation" / "NVSMI" /
                  "nvidia-smi.exe"):
            if p.is_file():
                return str(p)
    return None


def _version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", text)[:2])


def card_problem(driver: str, compute: str, host: str = HOST, code: GpuCode | None = None) -> str:
    """Why PENHAN cannot use a card with this driver and compute capability ('' if it can). 0.23.1: with ``code``
    (what its GPU programs have code for), that decides which cards it can use (ADR-037)."""
    cc = _version_tuple(compute)
    cover = code.coverage(cc) if code is not None and len(cc) >= 2 else ""
    if cover == COVER_NONE:
        gen = generation(cc)
        return (f"compute capability {compute}" + (f", {gen}" if gen else "") + f"; PENHAN has {code.text()}, "
                "not for this card")
    if not cover and cc and cc < MIN_COMPUTE:
        return (f"compute capability {compute}; PENHAN needs {MIN_COMPUTE[0]}.{MIN_COMPUTE[1]} or later "
                "(GTX 10xx or later)")
    drv = _version_tuple(driver)
    need = MIN_DRIVER.get(host, 525)
    if cover == COVER_JIT and code is not None and code.ptx_isa in PTX_DRIVER:
        need = max(need, PTX_DRIVER[code.ptx_isa].get(host, need))  # the driver must translate that PTX
    if drv and drv[0] < need:
        return f"driver {driver}; PENHAN needs {need} or later: update the NVIDIA driver"
    return ""


def card_coverage(compute: str, code: GpuCode | None) -> str:
    return code.coverage(compute) if code is not None else ""


def parse_smi(text: str, host: str = HOST, code: GpuCode | None = None) -> list[GpuCard]:
    """The cards in the output of ``nvidia-smi --query-gpu=name,driver_version,compute_cap --format=csv,noheader``
    (an old driver without compute_cap: only name and driver). ``code``: what PENHAN has code for (0.23.1)."""
    out = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if not parts or not parts[0] or parts[0].lower().startswith(("name", "field", "error", "nvidia-smi")):
            continue
        name = parts[0]
        driver = parts[1] if len(parts) > 1 else ""
        compute = parts[2] if len(parts) > 2 and re.fullmatch(r"\d+\.\d+", parts[2]) else ""
        out.append(GpuCard(name, driver, compute, card_problem(driver, compute, host, code),
                           card_coverage(compute, code)))
    return out


_GPU_CACHE: dict[str, GpuStatus] = {}


def gpu_status(refresh: bool = False, host: str = HOST, runner=subprocess.run, code: GpuCode | None = None
               ) -> GpuStatus:
    """The NVIDIA cards of this computer, as ``nvidia-smi`` says (asked once per session: it takes a moment; not from
    the thread of the interface). 0.23.1: ``code`` (by default, what the GPU programs of PENHAN of ARGUS have code
    for) decides which cards it can use."""
    with _LOCK:
        if not refresh and "status" in _GPU_CACHE:
            return _GPU_CACHE["status"]
    if code is None:
        code = bundle_gpu_code(find_bundle())
    smi = nvidia_smi(host)
    if smi is None:
        st = GpuStatus(note="no NVIDIA graphics card (or its driver) was found")
    else:
        st = None
        for query in ("name,driver_version,compute_cap", "name,driver_version"):
            try:
                r = runner([smi, f"--query-gpu={query}", "--format=csv,noheader"], capture_output=True,
                           timeout=GPU_TIMEOUT, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
            except (OSError, subprocess.TimeoutExpired) as exc:
                st = GpuStatus(note=f"nvidia-smi could not be run ({getattr(exc, 'strerror', None) or exc})")
                break
            text = decode_output(r.stdout)
            cards = parse_smi(text, host, code) if r.returncode == 0 else []
            if cards:
                st = GpuStatus(cards)
                break
            st = GpuStatus(note="nvidia-smi: " + (decode_output(r.stdout + r.stderr).strip().splitlines() or
                                                  ["no NVIDIA card"])[-1][:200])
    with _LOCK:
        _GPU_CACHE["status"] = st
    return st


def gpu_cached() -> GpuStatus | None:
    with _LOCK:
        return _GPU_CACHE.get("status")


# ---------------------------------------------------------------------------------------------------------------------
# What the graphics card cannot simulate (penhgpu.f, PMGPU)
# ---------------------------------------------------------------------------------------------------------------------

def gpu_blockers(doc, geo=None) -> list[str]:
    """Why this case cannot run on the graphics card: penhmain would then simulate it on the CPU, as usual (it says so
    in its output). The same checks as PMGPU (penhgpu.f), with what ARGUS knows from the .in and the geometry
    (``geo``: the compiled geometry, if there is one)."""
    from . import sections as sc

    out: list[str] = []
    try:
        src = doc.model.source
    except AttributeError:
        return out
    if src.from_psf:
        out.append("the source is a phase-space file (IPSFN)")
    elif src.kparp < 1 or src.kparp > 5:
        out.append("radioactive, user-defined or neutron source" if src.kparp == 0 else
                   "user-defined or neutron source")
    if src.kparp == 2 and max(abs(v) for v in src.polarization) > 1e-16:
        out.append("polarised photons (SGPOL)")
    if doc.find("EFIELD") or doc.find("BFIELD"):
        out.append("electromagnetic fields")
    for ln in doc.find("IFORCE"):
        try:
            forcer = float(ln.values[2])
        except (AttributeError, IndexError, TypeError, ValueError):
            forcer = 2.0
        if abs(forcer) > 1.01:  # (a negative FORCER is divided by the mean number of collisions: counted too)
            out.append("interaction forcing (IFORCE)")
            break
    for ln in doc.find("IXRSPL"):
        try:
            ixr = int(float(ln.values[-1]))
        except (AttributeError, IndexError, TypeError, ValueError):
            ixr = 2
        if ixr > 1:
            out.append("x-ray splitting (IXRSPL)")
            break
    if doc.find(sc.kw6("IMPDET")):
        out.append("impact detectors (IMPDET)")
    if doc.find(sc.kw6("ANGDET")):
        out.append("angular detectors (ANGDET)")
    if doc.find("EPROF "):
        out.append("map of an external process (EPROF)")
    if geo is not None:
        if getattr(geo, "ct", None) is not None or getattr(geo, "ct_file", None):
            out.append("CT box in the geometry")
        if getattr(geo, "nbodys", 0) > 99:
            out.append(f"{geo.nbodys} bodies (at most 99 on the graphics card)")
        if getattr(geo, "nsurf", 0) > 128:
            out.append(f"{geo.nsurf} surfaces (at most 128 on the graphics card)")
    return out


# ---------------------------------------------------------------------------------------------------------------------
# A parallel run that RESUME would continue
# ---------------------------------------------------------------------------------------------------------------------

def parallel_dumps(folder: str | os.PathLike, dump_name: str) -> int:
    """How many processes of a previous «-j N» run left their dump file (``penhmain-par/w001/<dump>``,
    ``w002``...): with RESUME, penhmain continues from them only with the same number of processes."""
    base = Path(folder) / PARALLEL_DIR
    name = dump_name.strip().replace("\\", "/")
    if not name or not base.is_dir():
        return 0
    n = 0
    while True:
        p = base / f"w{n + 1:03d}" / name
        try:
            if not p.is_file() or p.stat().st_size == 0:
                break
        except OSError:
            break
        n += 1
    return n


__all__ = ["BUNDLE_ENV", "COVER_JIT", "COVER_NATIVE", "COVER_NONE", "ENGINES", "ENGINE_CPU", "ENGINE_GPU",
           "ENGINE_OWN", "GPU_DIR", "GPU_EXACT", "GPU_FAST", "GPU_VARIANTS", "GpuCard", "GpuCode", "GpuModule",
           "GpuStatus", "MANIFEST", "PARALLEL_DIR", "PenhanBundle", "REQUIRED_ARCHS", "STOP_FILE", "bundle_at",
           "bundle_gpu_code", "candidates", "card_problem", "find_bundle", "generation", "gpu_blockers", "gpu_cached",
           "gpu_code", "gpu_status", "max_jobs", "nvidia_smi", "parallel_dumps", "parse_fatbins", "parse_smi",
           "processors"]
