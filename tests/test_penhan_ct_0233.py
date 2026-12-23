"""0.23.3 (ADR-039): PENHAN 2026.6 of ARGUS, with the dose in CTs, the times of flight and the detectors behind a CT
corrected; what ARGUS says of each program about them, and the tissues of a CT, which it does not need split.

Each test fails on 0.23.2. Those marked ``real`` run the PENHAN 2026.6 programs of Linux (ARGUS_TEST_PENHAN_HOME); the
measurements behind the correction (protons, electrons, photons; fields; layers) are in the ADR.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from argus.pengeom.compiler import compile_geometry
from argus.pengeom.parser import load_geometry
from argus.penhan import bundle as bd
from argus.penhan.inputfile import parse_in_file
from argus.penhan.validate import validate_case

sys.path.insert(0, str(Path(__file__).parent))
from test_penhan_bundle_0230 import REAL, REAL_HOME, fake_bundle  # noqa: E402

real = pytest.mark.skipif(REAL is None or not REAL.ok or not bd.ct_fixed(REAL.version),
                          reason="no PENHAN 2026.6 of Linux (ARGUS_TEST_PENHAN_HOME)")

Z = "0" * 64
GEO = f"""CT box and a detector behind it
{Z}
CTBOX   ( CTB)   CT structure
CTFNAME=(box.ct      )
{"1" * 64}
C Rotation angles and position of the CT vertex
  OMEGA=(+90.00000000000000E+00,   0) DEG          (DEFAULT=0.0)
  THETA=(+0.000000000000000E+00,   0) DEG          (DEFAULT=0.0)
    PHI=(+0.000000000000000E+00,   0) DEG          (DEFAULT=0.0)
X-SHIFT=({{half:+.15E}},   0)              (DEFAULT=0.0)
Y-SHIFT=({{mhalf:+.15E}},   0)              (DEFAULT=0.0)
Z-SHIFT=( 0.000000000000000E+00,   0)              (DEFAULT=0.0)
{Z}
SURFACE (   1)   Plane
INDICES=( 0, 0, 0, 1, 0)
Z-SHIFT=({{z1:+.15E}},   0)
{Z}
SURFACE (   2)   Plane
INDICES=( 0, 0, 0, 1, 0)
Z-SHIFT=({{z2:+.15E}},   0)
{Z}
SURFACE (   3)   Cylinder
INDICES=( 1, 1, 0, 0,-1)
X-SCALE=(+9.000000000000000E+01,   0)
Y-SCALE=(+9.000000000000000E+01,   0)
{Z}
BODY    (   2)   Detector
MATERIAL(   1)
SURFACE (   1), SIDE POINTER=(+1)
SURFACE (   2), SIDE POINTER=(-1)
SURFACE (   3), SIDE POINTER=(-1)
{Z}
END      0000000000000000000000000000000000000000000000000000000
"""


def ct_case(folder: Path, *, rho: float = 1.0, kpar: int = 1, energy: float = 10e6, depth: float = 20.0,
            gap: float = 0.5, showers: int = 300, age: str = "") -> Path:
    """Water in a CT whose voxels have ``rho`` times the density of the .mat, with its lengths divided by ``rho`` (what
    each particle finds, in g/cm2, is the same), and a detector ``gap`` cm behind it."""
    folder.mkdir(parents=True, exist_ok=True)
    side, h, nz = 20.0 / rho, depth / rho, 40
    (folder / "box.ct").write_text(f"# CT\n {side:.8E} {side:.8E} {h:.8E}\n 5 5 {nz}\n"
                                   + f" 1 {0.99821 * rho:.8E}\n" * (25 * nz) + "\n")
    (folder / "ctbox.geo").write_text(GEO.format(half=side / 2, mhalf=-side / 2, z1=h + gap, z2=h + gap + 1))
    (folder / "caso.in").write_text(f"""TITLE  CT density
       .
SKPAR  {kpar}
SENERG {energy:g}
SPOSIT 0 0 0
SCONE  0 0 0
       .
MFNAME H2O.mat                        [Material file]
MSIMPA 1e6 1e5 1e6 0.1 0.1 1e5 1e5
       .
GEOMFN ctbox.geo                      [Geometry file]
       .
IMPDET 0 {energy * 1.01:g} 100 0 1            [E-window, no. of bins, IPSF, IDCUT]
{age}IDBODY 2                              [Active body]
       .
NSIMSH {showers}
TIME   2e9
RSEED  1 1
""")
    return folder / "caso.in"


def _check(in_path: Path, **kw) -> list[str]:
    doc = parse_in_file(in_path)
    geo = compile_geometry(load_geometry(in_path.parent / "ctbox.geo"), base_dir=in_path.parent)
    assert geo.ok and geo.ct is not None, [d.message for d in geo.diagnostics]
    return [d.message for d in validate_case(doc, geo, in_path.parent, **kw)]


# ---------------------------------------------------------------------------------------------------------------------
# Which PENHAN has it corrected
# ---------------------------------------------------------------------------------------------------------------------

def test_the_version_says_whether_the_ct_is_corrected(tmp_path):
    assert all(bd.ct_fixed(v) for v in ("2026.6", "2026.10", "2027.1"))
    assert not any(bd.ct_fixed(v) for v in ("", "2026.5", "2026.4", "2025", "x"))
    new = bd.bundle_at(fake_bundle(tmp_path / "new", version="2026.6"))
    old = bd.bundle_at(fake_bundle(tmp_path / "old", version="2026.5"))
    assert new.ct_fixed and not old.ct_fixed
    assert bd.version_of_database(new.database) == "2026.6" and bd.version_of_database(None) == ""


def test_the_packages_of_argus_carry_the_corrected_penhan():
    lock = json.loads((Path(__file__).resolve().parents[1] / "packaging" / "penhan.lock").read_text(encoding="utf-8"))
    assert bd.ct_fixed(lock["version"])
    assert all(lock["version"] in p["file"] and p["bytes"] > 1e8 for p in lock["packages"].values())


# ---------------------------------------------------------------------------------------------------------------------
# What ARGUS says before running
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("version", ("2026.5", "2026.6", None))
def test_the_warnings_are_those_of_the_program_that_will_run_it(version, tmp_path):
    """Density of the voxels, times of flight and detectors behind the CT: three faults of penhmain 2025 that PENHAN had
    until 2026.5."""
    in_path = ct_case(tmp_path / "caso", age="IDAGEL 0 4e-9 300\n")
    db = fake_bundle(tmp_path / "penhan", version=version) / "database" if version else None
    said = _check(in_path, penhan=db)
    wrong = version != "2026.6"
    for text in ("(CTTRACK; ARGUS", "twice the real ones", "do not count in it the particles that leave the CT box"):
        assert any(text in m for m in said) == wrong, (text, said)
    # «My penhmain has CTTRACK fixed» is about the density and about the user's penhmain only.
    told = _check(in_path, penhan=db, cttrack_fixed=True)
    assert any("(CTTRACK; ARGUS" in m for m in told) == (version == "2026.5")
    assert any("twice the real ones" in m for m in told) == wrong


def test_a_detector_that_is_the_ct_box_is_not_behind_it(tmp_path):
    in_path = ct_case(tmp_path / "caso")
    in_path.write_text(in_path.read_text().replace("IDBODY 2 ", "IDBODY 1 "))
    said = _check(in_path)
    assert any("it counts the particles that enter the box" in m for m in said)
    assert not any("that leave the CT box" in m or "twice the real" in m for m in said)


@pytest.mark.gui
@pytest.mark.parametrize("version, engine, mode", (("2026.6", "cpu", "none"), ("2026.6", "own", "auto"),
                                                  ("2026.5", "cpu", "auto")))
def test_a_ct_is_split_by_density_only_for_the_programs_that_need_it(version, engine, mode, qtbot, tmp_path,
                                                                     monkeypatch):
    pytest.importorskip("PySide6")
    from argus.ui import settings as st
    from argus.ui.ct_import_dialog import CtImportDialog

    monkeypatch.setenv("ARGUS_SETTINGS", str(tmp_path / "argus.ini"))
    monkeypatch.setenv(bd.BUNDLE_ENV, str(fake_bundle(tmp_path / "penhan", version=version)))
    bd.find_bundle(refresh=True)
    try:
        st.app_settings().setValue(st.RUN_ENGINE_KEY, engine)
        dlg = CtImportDialog(None, None, None, str(tmp_path))
        qtbot.addWidget(dlg)
        assert dlg.split_mode() == mode and st.ct_density_fixed() == (mode == "none")
        assert ("density of each voxel: each tissue can be a single material" in dlg.split_note.text()) \
            == (mode == "none")
        dlg.split_combo.setCurrentIndex(dlg.split_combo.findData("auto"))  # (it can still be asked for)
        assert dlg.split_mode() == "auto" and not st.cttrack_fixed()
    finally:
        monkeypatch.delenv(bd.BUNDLE_ENV)
        bd.find_bundle(refresh=True)


# ---------------------------------------------------------------------------------------------------------------------
# With the real PENHAN 2026.6 of Linux
# ---------------------------------------------------------------------------------------------------------------------

def _run(in_path: Path) -> tuple[list[float], np.ndarray]:
    """Runs it with the penhmain of ARGUS: energy deposited in each body per shower (eV) and the age distribution."""
    b = bd.bundle_at(REAL_HOME)
    shutil.copy(b.root / "examples" / "emfield" / "CT" / "H2O.mat", in_path.parent / "H2O.mat")
    r = subprocess.run([str(b.penhmain), *b.penhmain_args(bd.ENGINE_CPU, 1), in_path.name], cwd=in_path.parent,
                       env={"PATH": "/usr/bin:/bin", **b.env()}, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-500:]
    res = (in_path.parent / "penhmain-res.dat").read_text(encoding="latin-1")
    part = res[res.index("Average deposited energies (bodies)"):]
    dep = [float(x) for x in re.findall(r"Body\s+\d+ \.+\s+(\S+) \+-", part.split("charge")[0])][:2]
    age = in_path.parent / "age.dat"
    return dep, np.loadtxt(age) if age.is_file() else np.empty((0, 3))


@real
@pytest.mark.oracle
def test_real_the_dose_in_a_ct_depends_on_the_density_of_its_voxels(tmp_path):
    """10-MeV electrons in 20 g/cm2 of water: each leaves the same energy whatever the density of the voxels. PENHAN
    2026.5 gave 11.9 MeV to the CT of 1.3 times the density of the .mat and 5.5 MeV to that of half of it."""
    dep = {rho: _run(ct_case(tmp_path / str(rho), rho=rho))[0][0] / 1e6 for rho in (1.0, 1.3, 0.5)}
    assert 9.3 < dep[1.0] < 10.0
    assert dep[1.3] == pytest.approx(dep[1.0], rel=0.03) and dep[0.5] == pytest.approx(dep[1.0], rel=0.04), dep


@real
@pytest.mark.oracle
@pytest.mark.parametrize("gap", (0.0, 0.5))
def test_real_the_photons_that_cross_a_ct_arrive_at_the_detector_on_time(gap, tmp_path):
    """10-MeV photons through 20 cm of water: the detector behind the CT counts them, in contact with it or not, and
    they arrive when light does (0.67 ns), not in twice the time."""
    _dep, age = _run(ct_case(tmp_path, kpar=2, gap=gap, showers=1500, age="IDAGEL 0 2e-9 200\nIDAGEF age.dat\n"))
    assert age.shape[0] == 200 and age[:, 1].max() > 1e6  # (empty bins: 1e-35)
    assert age[age[:, 1].argmax(), 0] == pytest.approx((20.0 + gap) / 2.99792458e10, abs=1.5e-11)
