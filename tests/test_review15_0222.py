"""Fifteenth review (0.22.2, ADR-033): another round looking for errors that the earlier ones missed.

Rafael (2026-12-13) asked for another iteration looking for errors. What was done and found is in ADR-033; each test
here fails with 0.22.1. (This module does not import the other test modules: it runs in the public repository.)
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from argus.results import metrics as mt

# ---------------------------------------------------------------------------------------------------------------------
# Depth-dose measurements of a beam towards −z
# ---------------------------------------------------------------------------------------------------------------------


def _electron_pdd(t: np.ndarray) -> np.ndarray:
    """An electron depth dose along the beam (t = depth, cm): a slow rise, the maximum at 2 cm and a steep falloff
    down to a bremsstrahlung tail of 2 %."""
    return np.where(t < 2.0, 80.0 + 10.0 * t, np.maximum(100.0 - 25.0 * np.clip(t - 2.0, 0.0, None) ** 1.5, 2.0))


def _photon_pdd(t: np.ndarray) -> np.ndarray:
    """A photon depth dose along the beam: 15 % at the surface, the maximum at 1.5 cm and an exponential decay
    (33 % at 20 cm): neither end of the curve is a low tail."""
    return np.where(t < 1.5, 15.0 + 85.0 * t / 1.5, 100.0 * np.exp(-0.06 * (t - 1.5)))


def _values(preset, x, y, **kw):
    return {m.key: m.value for m in mt.compute(preset, x, y, **kw)}


def test_pdd_ranges_follow_a_beam_towards_minus_z():
    """With the source shooting towards −z the depth dose is the mirror image of the one towards +z: R90, R80, R50
    and Rp are the same depths on the other side, and the PDD at 10 and 20 cm the same values (up to 0.22.1 they
    were looked for towards +z, at the entrance: R90 = −0.81 cm and no R50 instead of −2.58 and −3.60 cm)."""
    t = np.linspace(0.25, 29.75, 60)
    y = _electron_pdd(t)
    fwd = _values("pdd", t, y, beam=1.0)
    for beam in (-1.0, None):  # from the source of the .in, or (without it) from the shape of the curve
        rev = _values("pdd", -t[::-1], y[::-1], beam=beam)
        for k in ("R90", "R80", "R50", "Rp"):
            assert rev[k] == pytest.approx(-fwd[k], rel=1e-9), (beam, k)
        for k in ("pdd10", "pdd20", "pdd2010"):
            assert (rev[k] is None and fwd[k] is None) or rev[k] == pytest.approx(fwd[k], rel=1e-9), (beam, k)
    assert fwd["R50"] == pytest.approx(3.601, abs=1e-3)


def test_photon_pdd_towards_minus_z_needs_the_source_and_plus_z_is_unchanged():
    """A photon depth dose does not say by itself where the beam comes from (the deep end does not drop much): with
    the direction of the source it is measured on the right side; without it, towards +z as before (a curve towards
    +z with a low surface dose is not taken for one towards −z)."""
    t = np.linspace(0.0, 20.0, 81)
    y = _photon_pdd(t)
    fwd = _values("pdd", t, y)
    assert 12.5 < fwd["R50"] < 13.2  # (1.5 cm + ln 2/0.06 cm = 13.05 cm, with the maximum fitted by a parabola)
    assert _values("pdd", t, y, beam=1.0) == fwd
    rev = _values("pdd", -t[::-1], y[::-1], beam=-1.0)
    assert rev["R50"] == pytest.approx(-fwd["R50"], rel=1e-9)
    assert rev["R80"] == pytest.approx(-fwd["R80"], rel=1e-9)
    assert rev["pdd10"] == pytest.approx(fwd["pdd10"], rel=1e-9)


def test_bragg_follows_the_source_when_it_is_known():
    """The Bragg preset already guessed the direction from the curve; with the source of the .in it uses that (and
    a beam across the curve, |cos| < 0.5, leaves the guess)."""
    t = np.linspace(0.1, 15.0, 150)
    y = np.where(t < 10.0, 40.0 + 2.0 * t + 60.0 * np.exp(-(t - 10.0) ** 2 / 0.3), 100.0 * np.exp(-(t - 10.0) ** 2
                                                                                                  / 0.3))
    fwd = _values("bragg", t, y)
    for beam in (-1.0, None, 0.2):
        rev = _values("bragg", -t[::-1], y[::-1], beam=beam)
        assert rev["R80"] == pytest.approx(-fwd["R80"], rel=1e-9), beam


def test_beam_cosine_of_the_source():
    from argus.penhan.inputfile import SourceDef

    assert mt.beam_cosine(SourceDef()) == 1.0  # without SCONE nor SRECTA: a pencil beam towards +z
    assert mt.beam_cosine(SourceDef(cone=(180.0, 0.0, 0.0))) == pytest.approx(-1.0)
    assert mt.beam_cosine(SourceDef(cone=(150.0, 30.0, 10.0))) == pytest.approx(math.cos(math.radians(150.0)))
    assert mt.beam_cosine(SourceDef(cone=(0.0, 0.0, 180.0))) is None  # isotropic
    assert mt.beam_cosine(SourceDef(kparp=0, nuclide="Co-60.nuc")) is None  # radioactive: isotropic
    assert mt.beam_cosine(SourceDef(psf=["a.psf"])) is None
    assert mt.beam_cosine(SourceDef(rect=(170.0, 180.0, 0.0, 360.0))) < -0.9
    assert mt.along_z("depth-dose") and mt.along_z("z-dose") and mt.along_z("profile", "z") and mt.along_z("p3d-depth")
    assert not mt.along_z("x-dose") and not mt.along_z("ct-ddose") and not mt.along_z("profile", "x")


DEPTH_HEADER = (" #  Results from PENHMAIN. Depth-dose distribution.\n"
                " #  (integrated over X and Y within the volume of the dose box).\n"
                " #  1st column: z coordinate (cm).\n"
                " #  2nd column: depth-dose (eV/(g/cm^2)).\n"
                " #  3rd column: statistical uncertainty (3 sigma).\n")


def _photon_folder(folder, theta: float):
    folder.mkdir()
    (folder / "case.in").write_text(
        "TITLE  photons\nSKPAR  2\nSENERG 1.25E6\nSPOSIT 0 0 30\n"
        f"SCONE  {theta:g} 0 0\nMFNAME water.mat\nMSIMPA 1E5 1E4 1E5 0.1 0.1 1E5 1E4\nGEOMFN tank.geo\n"
        "GRIDZ  -20 0 80\nNSIMSH 1E6\n", encoding="latin-1")
    t = np.linspace(0.125, 19.875, 80)
    y = _photon_pdd(t) * 1e4
    rows = "".join(f"{-ti:14.6E}{yi:14.6E}{0.003 * yi:10.2E}\n" for ti, yi in zip(t[::-1], y[::-1]))
    (folder / "depth-dose.dat").write_text(DEPTH_HEADER + rows, encoding="latin-1")


def test_read_input_info_keeps_the_beam_direction(tmp_path):
    from argus.results.folder import read_input_info

    _photon_folder(tmp_path / "a", 180.0)
    info = read_input_info(tmp_path / "a" / "case.in")
    assert info is not None and info.beam_cos == pytest.approx(-1.0)


@pytest.mark.gui
def test_results_window_measures_a_depth_dose_towards_minus_z(qtbot, monkeypatch, tmp_path):
    """The results window takes the direction of the beam from the .in of the folder: a photon depth dose towards −z
    has its R50 about 13 cm below the surface (up to 0.22.1, −0.8 cm: in the build-up region)."""
    pytest.importorskip("PySide6")
    pytest.importorskip("matplotlib")
    from PySide6.QtWidgets import QMessageBox

    from argus.ui.results.window import ROLE, Ref, ResultsWindow
    from argus.ui.settings import app_settings

    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: QMessageBox.StandardButton.Ok)
    _photon_folder(tmp_path / "case", 180.0)
    app_settings().clear()
    win = ResultsWindow(settings=app_settings())
    qtbot.addWidget(win)
    win.resize(1400, 860)
    win.show()
    try:
        win.open_folder(tmp_path / "case")
        qtbot.waitUntil(lambda: win.loaded_token >= win._token, timeout=30000)
        stack = [win.tree.topLevelItem(i) for i in range(win.tree.topLevelItemCount())]
        ref = None
        while stack:
            it = stack.pop(0)
            r = it.data(0, ROLE)
            if isinstance(r, Ref) and r.output == "depth-dose":
                ref = r
            stack.extend(it.child(i) for i in range(it.childCount()))
        assert ref is not None
        win.select(ref)
        qtbot.waitUntil(lambda: win.loaded_token >= win._token, timeout=30000)
        assert win.metrics.beam == pytest.approx(-1.0)
        r50 = next(m for m in win.metrics.results if m.key == "R50")
        assert -13.2 < r50.value < -12.5
    finally:
        win.close()
