"""0.22.4 (ADR-035): sixteenth review, cases that penhmain stops on and ARGUS did not see coming.

Rafael (2026-12-14): «Haz otra iteración en busca de más fallos en nuestro programa». This review ran several hundred
random variants of the electron case (1_electrones_agua) with the real penhmain and compared what happened with what
ARGUS predicted. Each test below fails with 0.22.3: ARGUS said nothing about an electric field that accelerates the
particles above the energy of the tables (penhmain stops with “START. E out of range”, IRETRN 1201, or crashes), nor
about a source below the absorption energies of every material (“The energy interval is too narrow.”, IRETRN 1004;
for protons of exactly 100 keV, IRETRN 40005), and RSEED 0 0, which makes penhmain hang, was only a warning. (This
module does not import the other test modules: it runs in the public repository.)
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

from argus.core.diagnostics import Severity
from argus.pengeom.compiler import compile_geometry
from argus.pengeom.parser import parse_geo_text
from argus.penhan.inputfile import parse_in_text
from argus.penhan.validate import validate_case

SEP = "0" * 64
GEO = "\n".join([
    "Dos esferas: agua dentro de aire (prueba de ARGUS 0.22.4)", SEP,
    "SURFACE (  S1)   Esfera de 5 cm", "INDICES=( 1, 1, 1, 0,-1)",
    "X-SCALE=(+5.000000000000000E+00,   0)", "Y-SCALE=(+5.000000000000000E+00,   0)",
    "Z-SCALE=(+5.000000000000000E+00,   0)", SEP,
    "SURFACE (  S2)   Esfera de 10 cm", "INDICES=( 1, 1, 1, 0,-1)",
    "X-SCALE=(+1.000000000000000E+01,   0)", "Y-SCALE=(+1.000000000000000E+01,   0)",
    "Z-SCALE=(+1.000000000000000E+01,   0)", SEP,
    "BODY    (   1)   Agua", "MATERIAL(   1)", "SURFACE (  S1), SIDE POINTER=(-1)", SEP,
    "BODY    (   2)   Aire", "MATERIAL(   2)", "SURFACE (  S2), SIDE POINTER=(-1)", "BODY    (   1)", SEP,
    "END      0000000000000000000000000000000000000000000000000000000", ""])


def _in(*, kparp: int = 1, energy: str = "10E6", msimpa_water: str = "1E5 1E4 1E5 0.05 0.05 1E5 1E4",
        msimpa_air: str = "1E5 1E4 1E5 0.1 0.1 1E5 1E4", extra: str = "") -> str:
    return "\n".join([
        "TITLE  Prueba de ARGUS 0.22.4",
        f"SKPAR  {kparp}              [Primary particles: 1=e-, 2=ph, 3=e+, 4=h, 5=a]",
        f"SENERG {energy}             [Initial energy (monoenergetic sources only)]",
        "SPOSIT 0 0 -20                            [Coordinates of the source]",
        "SCONE  0 0 0                            [Conical beam; angles in deg]",
        "MFNAME agua.mat                         [Agua líquida (PENELOPE 278)]",
        f"MSIMPA {msimpa_water}",
        "MFNAME aire.mat                            [Aire seco (PENELOPE 104)]",
        f"MSIMPA {msimpa_air}",
        "GEOMFN esferas.geo                    [Geometry file, up to 20 chars]",
        *([extra] if extra else []),
        "NSIMSH 1e5                      [Desired number of simulated showers]", ""])


def _mat(path: Path, name: str, pid: int, density: float) -> None:
    """The header of a material data file: what ARGUS reads of it (the density, here)."""
    path.write_text("\n".join([" PENELOPE (v. 2018)  Material data file ...............",
                               f" Material: {name}  ({pid})", f" Mass density = {density:.8E} g/cm**3",
                               " Number of elements in the molecule =  2", " ..."]) + "\n", encoding="latin-1")


def _check(folder: Path, text: str, *, mats: bool = True):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "esferas.geo").write_text(GEO, encoding="latin-1")
    if mats:
        _mat(folder / "agua.mat", "WATER, LIQUID", 278, 1.0)
        _mat(folder / "aire.mat", "AIR, DRY (NEAR SEA LEVEL)", 104, 1.20479e-3)
    doc = parse_in_text(text, str(folder / "caso.in"))
    assert doc.model.ok
    geo = compile_geometry(parse_geo_text(GEO, str(folder / "esferas.geo")))
    assert geo.ok
    return list(validate_case(doc, geo, folder))


def _codes(diags, severity) -> set:
    return {x.code for x in diags if x.severity == severity}


# ---------------------------------------------------------------------------------------------------------------------
# EFIELD: charged particles that gain energy in the field (IRETRN 1201 or a crash of penhmain)
# ---------------------------------------------------------------------------------------------------------------------


def test_an_accelerating_field_in_air_is_reported(tmp_path):
    # With the real penhmain, 10 MeV electrons and EFIELD in air: 1e3 V/cm runs; 1e4 V/cm stops with IRETRN 1201.
    diags = _check(tmp_path / "a", _in(extra="EFIELD 2 0 0 -1E4"))
    warn = [x for x in diags if x.code == 1201]
    assert warn and warn[0].severity == Severity.WARNING
    assert "E out of range" in warn[0].message and "SPECTR" in warn[0].message
    assert "material 2" in warn[0].message  # it says why: stronger than the energy loss in the air
    # Without the .mat files ARGUS does not know the density: it warns from 1e3 V/cm, as in a gas.
    assert 1201 in _codes(_check(tmp_path / "b", _in(extra="EFIELD 2 0 0 -1E4"), mats=False), Severity.WARNING)


def test_a_field_weaker_than_the_energy_loss_is_not_reported(tmp_path):
    # Water: 1e5 V/cm ran with the real penhmain (the electrons lose ~2 MeV/cm); air: 1e3 V/cm also ran.
    assert 1201 not in {x.code for x in _check(tmp_path / "a", _in(extra="EFIELD 1 0 0 1E5"))}
    assert 1201 not in {x.code for x in _check(tmp_path / "b", _in(extra="EFIELD 2 0 0 1E2"))}


def test_the_workaround_of_the_warning_is_a_spectrum_with_room_above(tmp_path):
    # The warning names the highest energy of the tables: a spectrum whose last energy is higher shows it.
    text = _in(extra="EFIELD 2 0 0 -1E4").replace(
        "SENERG 10E6             [Initial energy (monoenergetic sources only)]",
        "SPECTR 1.0E7 1\nSPECTR 1.00001E7 0\nSPECTR 2.0E7 -1")
    warn = [x for x in _check(tmp_path, text) if x.code == 1201]
    assert warn and "20 MeV" in warn[0].message


# ---------------------------------------------------------------------------------------------------------------------
# PEINIT and PHINIT: no interval of energies for the tables (IRETRN 1004 and 40005)
# ---------------------------------------------------------------------------------------------------------------------


def test_a_source_below_every_absorption_energy_stops_penhmain(tmp_path):
    # Real penhmain: SENERG 1000 eV with MSIMPA 1e5 1e4 1e5 in every material → IRETRN 1004 before simulating.
    diags = _check(tmp_path / "a", _in(energy="1000"))
    err = [x for x in diags if x.code == 1004]
    assert err and err[0].severity == Severity.ERROR
    assert "too narrow" in (err[0].fortran_reason or "")
    assert "MSIMPA" in err[0].message
    # ... and ran to the end when one material has an absorption energy well below the source energy.
    ok = _check(tmp_path / "b", _in(energy="1000", msimpa_air="500 1E4 1E5 0.1 0.1 1E5 1E4"))
    assert 1004 not in {x.code for x in ok}


def test_the_interval_needs_ten_ev_above_50_ev(tmp_path):
    # Real penhmain with every EABS at 50 eV: SENERG 55 → IRETRN 1004; SENERG 65 → runs.
    low = "50 50 50 0.05 0.05 1E5 1E4"
    assert 1004 in _codes(_check(tmp_path / "a", _in(energy="55", msimpa_water=low, msimpa_air=low)),
                          Severity.ERROR)
    assert 1004 not in {x.code for x in _check(tmp_path / "b", _in(energy="65", msimpa_water=low, msimpa_air=low))}


def test_protons_of_exactly_100_kev_stop_penhmain(tmp_path):
    # Real penhmain: SKPAR 4 with SENERG 1e5 → IRETRN 40005 (HEGRID); with 1.01e5 it goes on (to the ENDF files).
    diags = _check(tmp_path / "a", _in(kparp=4, energy="1E5"))
    assert 40005 in _codes(diags, Severity.ERROR)
    assert 3043 not in {x.code for x in diags}  # 100 keV is the least energy penhmain accepts for protons
    assert 40005 not in {x.code for x in _check(tmp_path / "b", _in(kparp=4, energy="1.01E5"))}


def test_the_usual_cases_say_nothing_of_it(tmp_path):
    for k, kparp in enumerate((1, 2, 3)):
        codes = {x.code for x in _check(tmp_path / str(k), _in(kparp=kparp))}
        assert not codes & {1004, 40005, 1201}


# ---------------------------------------------------------------------------------------------------------------------
# RSEED 0 0: RAND gives always the same number and penhmain hangs
# ---------------------------------------------------------------------------------------------------------------------


def _seeds(folder: Path, seeds: str):
    text = _in() + f"RSEED  {seeds}             [Seeds of the random-number generator]\n"  # (after NSIMSH)
    return [x for x in _check(folder, text) if x.message.startswith("RSEED")]


def test_both_seeds_zero_hang_penhmain(tmp_path):
    # Real penhmain: RSEED 0 0 (and 2147483563 2147483399, the moduli of RAND) did not end; 0 5 and 5 0 ran.
    for k, seeds in enumerate(("0 0", "2147483563 2147483399", "0 -2147483399")):
        found = _seeds(tmp_path / str(k), seeds)
        assert found and found[0].severity == Severity.ERROR and "hang" in found[0].message, seeds
    for k, seeds in enumerate(("0 5", "5 0")):
        found = _seeds(tmp_path / f"w{k}", seeds)
        assert found and found[0].severity == Severity.WARNING, seeds
    assert not _seeds(tmp_path / "ok", "12345 54321")
    assert not _seeds(tmp_path / "par", "-2 0")  # what ARGUS writes for parallel runs: RAND0 sets both


# ---------------------------------------------------------------------------------------------------------------------
# NBE: penhmain does not check the window; it runs, and the spectrum of emerging particles is wrong
# ---------------------------------------------------------------------------------------------------------------------


def test_an_empty_nbe_window_says_what_penhmain_does(tmp_path):
    # Real penhmain, NBE 12E6 2E6 10: *** END ***, energy-up.dat with the bins in reverse order and all at 1e-35.
    found = [x for x in _check(tmp_path / "a", _in(extra="NBE    12E6 2E6 10")) if x.message.startswith("NBE")]
    assert found and found[0].severity == Severity.ERROR
    assert "does not check it" in found[0].message and "reverse order" in found[0].message
    # NBE with 0 bins does stop penhmain, when it reads the line (IRETRN 3025): the reader of ARGUS says so.
    doc = parse_in_text(_in(extra="NBE    0 1E7 0"))
    assert not doc.model.ok and 3025 in {x.code for x in doc.diagnostics if x.severity == Severity.ERROR}


# ---------------------------------------------------------------------------------------------------------------------
# tools/run_oracle.py: the files of the case are copied, never linked (penhmain writes its outputs over what it finds)
# ---------------------------------------------------------------------------------------------------------------------


def test_the_run_oracle_never_writes_in_the_folder_of_the_case(tmp_path):
    # Its first version linked the files of the case: penhmain then wrote geometry.rep in the folder of the case.
    path = Path(__file__).resolve().parents[1] / "tools" / "run_oracle.py"
    spec = importlib.util.spec_from_file_location("argus_run_oracle", path)
    oracle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oracle)
    case = tmp_path / "caso"
    case.mkdir()
    (case / "caso.in").write_text(_in(), encoding="latin-1")
    (case / "esferas.geo").write_text(GEO, encoding="latin-1")
    _mat(case / "agua.mat", "WATER, LIQUID", 278, 1.0)
    for out in ("geometry.rep", "z-dose.dat", "penhmain-res.dat", "dump.dmp"):
        (case / out).write_text("salida del usuario\n")
    d = tmp_path / "v0000"
    d.mkdir()
    (d / "caso.in").write_text(_in(energy="1E6"), encoding="latin-1")
    copied = oracle._copy_inputs(case / "caso.in", d)
    assert sorted(f.name for f in copied) == ["agua.mat", "esferas.geo"]  # neither the outputs nor the .in
    for f in copied:
        assert os.stat(f).st_ino != os.stat(case / f.name).st_ino
        f.write_text("penhmain")  # what is written in the variant stays there
    assert (case / "agua.mat").read_text(encoding="latin-1").startswith(" PENELOPE (v. 2018)")
    (d / "geometry.rep").write_text("penhmain")
    oracle._clean(d, "caso.in")
    assert sorted(f.name for f in d.iterdir()) == ["caso.in"]
    assert (case / "geometry.rep").read_text() == "salida del usuario\n"
