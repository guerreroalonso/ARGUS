"""Thirteenth review (0.22.0, ADR-031): the “.in” tab and its creator, the extended sources and the shower viewer.

Rafael (2026-12-01) asked for a review of ARGUS by another model: in general, and above all of the integrated .in
editor (the tab of 0.21.0), of the extended sources and of the shower viewer (“if it should be more intuitive, or you
have better displays in mind, change it”). What the review found and changed is in ADR-031; each test here fails with
0.21.0."""

from __future__ import annotations

import math
import shutil
from pathlib import Path

import numpy as np
import pytest

from argus.core.diagnostics import Severity
from argus.penhan import source_edit as se
from argus.penhan.inputfile import parse_in_file, parse_in_text, write_in_text
from argus.penhan.template import (
    MSIMPA_DEFAULT,
    complete_for_geometry,
    msimpa_for,
    new_input_document,
    new_input_text,
    scratch_input_document,
)
from argus.penhan.validate import validate_case

CAJA = Path(__file__).parent / "corpus" / "resultados" / "caja"

# A nuclide file PENNUC0 reads (one beta branch and two gammas), as small as they come.
NUC = ("NUC Zz-60\nAZ  60; 30\nND  1\nDAU Ww-60\nDDE 1.0; 0.0; 2; 1\nQ   3000.0; 0.0\nBEP 1.0; 0.0; 2; 2000.0; 0.0; 0\n"
       "LED 2600.0; 0.0; 0; 1.0E-12; 0.0\nLED 100.0; 0.0; 1; 1.0E-12; 0.0\nGA  1.0; 0.0; 100.0; 0.0; 0\n")


def _database(tmp_path: Path, nuclides=("Co-60.nuc", "Co-57.nuc", "I-125.nuc", "In-111.nuc", "Cs-137.nuc"),
              relaxation: bool = True) -> Path:
    """A folder laid out as the database of penhan: nucleide-files and pdfiles."""
    db = tmp_path / "database"
    (db / "nucleide-files").mkdir(parents=True)
    (db / "pdfiles").mkdir()
    for name in nuclides:
        (db / "nucleide-files" / name).write_text(NUC)
    if relaxation:
        for name in ("pdrelax.p11", "pdatconf.p14"):
            (db / "pdfiles" / name).write_text("x\n")
    return db


def _case(tmp_path: Path, name: str = "caja") -> Path:
    d = tmp_path / name
    d.mkdir(parents=True)
    for n in ("caja.in", "caja.geo", "mcs-null.mcs"):
        shutil.copy(CAJA / n, d / n)
    return d / "caja.in"


def _errors(diags) -> list:
    return [d for d in diags if d.severity == Severity.ERROR]


# ---------------------------------------------------------------------------------------------------------------------
# The creator of a .in (no window)
# ---------------------------------------------------------------------------------------------------------------------

def test_a_new_in_with_a_radioactive_source_names_its_nuclide():
    """«New .in…» with “Radioactive source” wrote SKPAR 0 and SENERG: without the SRNUCL line right after SKPAR
    penhmain stops (IRETRN 3003), so the new .in was born with an error and its source could not be edited."""
    text = new_input_text("caja.geo", ["water.mat", "bone.mat"], kparp=0, nuclide="Co-60.nuc")
    kws = [ln[:6].strip() for ln in text.splitlines() if ln[:6].strip()]
    i = kws.index("SKPAR")
    assert kws[i:i + 3] == ["SKPAR", "SRNUCL", "SPOSIT"]
    assert "SENERG" not in kws and "SCONE" not in kws  # (penhmain uses neither with a radioactive source)
    doc = parse_in_text(text)
    assert doc.model.ok and not _errors(doc.diagnostics)
    assert doc.model.source.radioactive and doc.model.source.nuclide == "Co-60.nuc"
    # Without a name, a placeholder (to be changed in the Source section); from scratch, the same.
    assert parse_in_text(new_input_text("caja.geo", ["w.mat"], kparp=0)).model.source.nuclide == se.DEFAULT_NUCLIDE
    scratch = scratch_input_document(kparp=0, nuclide="I-125.nuc")
    assert [d.code for d in scratch.diagnostics] == [3013]  # (only what any .in from scratch lacks)
    assert scratch.first("SRNUCL").text.strip() == "I-125.nuc"
    # The other sources, as before.
    kws = [ln[:6].strip() for ln in new_input_text("caja.geo", ["w.mat"], kparp=2, energy=1e6).splitlines()]
    assert "SENERG" in kws and "SCONE" in kws and "SRNUCL" not in kws


def test_the_absorption_energies_of_a_new_in_let_its_source_be_simulated():
    """A new .in for 10 keV electrons had EABS(1) = 10 keV (the parameters of a 100 MeV proton case): every primary
    was absorbed where it was born."""
    assert msimpa_for(4, 100e6) == MSIMPA_DEFAULT and msimpa_for(0, None) == MSIMPA_DEFAULT
    assert msimpa_for(1, 1e6) == MSIMPA_DEFAULT and msimpa_for(2, 1.25e6) == MSIMPA_DEFAULT
    low = msimpa_for(1, 1e4)
    assert low[:3] == [100.0, 100.0, 100.0] and low[5:] == [100.0, 100.0] and low[3:5] == MSIMPA_DEFAULT[3:5]
    assert msimpa_for(2, 3e4)[1] == 300.0 and msimpa_for(3, 1.5e5)[2] == 2000.0
    assert msimpa_for(1, 1e3)[0] == 50.0  # (never below the minimum of PENELOPE)
    doc = new_input_document("caja.geo", ["water.mat", "bone.mat"], kparp=1, energy=1e4)
    assert all(m.msimpa[0] == 100.0 for m in doc.model.materials)
    scratch = scratch_input_document(kparp=1, energy=1e4)
    complete_for_geometry(scratch, "caja.geo", 2)
    assert scratch.model.ok and all(m.msimpa[0] == 100.0 for m in scratch.model.materials)
    for m in new_input_document("caja.geo", ["water.mat"], kparp=4, energy=100e6).model.materials:
        assert list(m.msimpa) == MSIMPA_DEFAULT


def test_the_nuclide_files_of_the_penhan_database_are_listed_in_order(tmp_path):
    db = _database(tmp_path)
    (db / "nucleide-files" / ("X" * 60 + ".nuc")).write_text(NUC)  # (does not fit in a SRNUCL line)
    (db / "nucleide-files" / "readme.txt").write_text("no")
    folder = tmp_path / "sim"
    folder.mkdir()
    (folder / "Mine-1.nuc").write_text(NUC)
    (folder / "co-60.NUC").write_text(NUC)  # (the same file as that of the database, for Windows: once)
    names = se.nuclide_files(folder, db, tmp_path / "missing", None)
    assert names == ["Co-57.nuc", "co-60.NUC", "Cs-137.nuc", "I-125.nuc", "In-111.nuc", "Mine-1.nuc"]
    assert se.nuclide_files(None) == [] and se.nuclide_files(tmp_path / "missing") == []


def test_a_nuclide_that_argus_will_copy_is_not_an_error(tmp_path):
    """The .nuc of the penhan database is copied by “Run penhmain…” and “Prepare simulation folder…”, but until it
    was in the folder the .in had error 3120 and “Run” refused to start."""
    in_path = _case(tmp_path)
    doc = parse_in_file(in_path)
    doc_text = write_in_text(doc)
    radio = parse_in_text(doc_text.replace("SKPAR  2 ", "SKPAR  0 ", 1))
    se.set_particle(radio, 0, "Co-60.nuc")
    radio.analyze()
    assert radio.model.source.radioactive
    db = _database(tmp_path)
    # Without the database: the error, and what to do about it.
    alone = [d for d in validate_case(radio, None, in_path.parent) if d.code == 3120]
    assert len(alone) == 1 and alone[0].severity == Severity.ERROR and "penhan programs" in alone[0].message
    # With it: an information (it will be copied), and the relaxation files, the same.
    diags = list(validate_case(radio, None, in_path.parent, database=db))
    assert not [d for d in diags if d.code == 3120]
    info = [d for d in diags if "not in the folder yet" in d.message]
    assert len(info) == 1 and info[0].severity == Severity.INFO and "Co-60.nuc" in info[0].message
    relax = [d for d in diags if "pdrelax.p11" in d.message]
    assert len(relax) == 1 and relax[0].severity == Severity.INFO
    # A nuclide the database does not have is still the error; and a database without pdfiles, the warning.
    se.set_nuclide(radio, "Xx-1.nuc")
    radio.analyze()
    bad = [d for d in validate_case(radio, None, in_path.parent, database=db) if d.code == 3120]
    assert len(bad) == 1 and bad[0].severity == Severity.ERROR and "Source section" in bad[0].message
    bare = _database(tmp_path / "bare", relaxation=False)
    se.set_nuclide(radio, "Co-60.nuc")
    radio.analyze()
    relax = [d for d in validate_case(radio, None, in_path.parent, database=bare) if "pdrelax.p11" in d.message]
    assert len(relax) == 1 and relax[0].severity == Severity.WARNING
    # Once in the folder, nothing is said.
    shutil.copy(db / "nucleide-files" / "Co-60.nuc", in_path.parent / "Co-60.nuc")
    assert not [d for d in validate_case(radio, None, in_path.parent, database=db) if "Co-60.nuc" in d.message]


def test_the_tab_shown_is_reopened_when_a_file_of_the_session_is_gone(tmp_path):
    """The session noted the number of the tab that was shown; with a file deleted or moved since, that number
    pointed to another case (or to none, and the first one was shown)."""
    import json

    from argus.ui.case_tabs import SESSION_KEY, read_session

    class Settings:
        def __init__(self, data):
            self.text = json.dumps(data)

        def value(self, key, default=None):
            return self.text if key == SESSION_KEY else default

    paths = []
    for name in ("a", "b", "c"):
        paths.append(tmp_path / f"{name}.in")
        paths[-1].write_text("TITLE  x\n")
    cases = [{"in": str(p), "geo": None} for p in paths]
    assert read_session(Settings({"cases": cases, "active": 2}))["active"] == 2
    gone = [{"in": str(tmp_path / "gone.in"), "geo": None}]
    sess = read_session(Settings({"cases": gone + cases, "active": 2}))  # (the tab of b.in was shown)
    assert [Path(c["in"]).name for c in sess["cases"]] == ["a.in", "b.in", "c.in"] and sess["active"] == 1
    sess = read_session(Settings({"cases": cases[:1] + gone + cases[1:], "active": 3}))
    assert sess["active"] == 2  # (c.in)
    # The tab shown is the one that is gone, or the number is not one: the first.
    assert read_session(Settings({"cases": cases[:1] + gone + cases[1:], "active": 1}))["active"] == 0
    for bad in (7, -1, "1", True, None):
        assert read_session(Settings({"cases": cases, "active": bad}))["active"] == 0


# ---------------------------------------------------------------------------------------------------------------------
# The source: polarized photons and where an extended source emits (no window)
# ---------------------------------------------------------------------------------------------------------------------

def test_the_polarization_of_the_primary_photons():
    """SGPOL was the only line of the source without a form."""
    doc = parse_in_file(CAJA / "caja.in")
    se.set_polarization(doc, [0.0, 0.0, 1.0])
    doc.analyze()
    assert doc.model.source.polarization == (0.0, 0.0, 1.0) and doc.first("SGPOL") is not None
    lines = [ln.kw.strip() for ln in doc.lines if ln.kw.strip()]
    assert lines.index("SGPOL") > lines.index("SKPAR")  # (in the source, where penhmain reads it)
    with pytest.raises(ValueError, match="cannot be greater than 1"):
        se.set_polarization(doc, [0.8, 0.0, 0.8])
    with pytest.raises(ValueError):
        se.set_polarization(doc, [0.0, 1.0])
    se.set_polarization(doc, [0.6, 0.0, 0.8])  # (degree 1: allowed)
    se.set_polarization(doc, [0.0, 0.0, 0.0])
    doc.analyze()
    assert doc.first("SGPOL") is None and doc.model.source.polarization == (0.0, 0.0, 0.0)


@pytest.fixture(scope="module")
def caja_geo():
    from argus.session import open_geometry

    s = open_geometry(CAJA / "caja.geo", search_input=False)
    assert s.ok
    return s.geo


def _extended(position, box, bodies=()):
    text = (CAJA / "caja.in").read_text()
    text = text.replace("SPOSIT 0 0 -5 ", "SPOSIT {} {} {} ".format(*position), 1)
    extra = "SBOX   {} {} {}\n".format(*box) + "".join(f"SBODY  {kb}\n" for kb in bodies)
    head, sep, tail = text.partition("SCONE ")
    return parse_in_text(head + extra + sep + tail)


def test_where_an_extended_source_emits_is_sampled_as_penhmain_does(caja_geo):
    """The Source panel only said “box ∩ active bodies”: now, the volume that emits, the part of the box it is and
    what each particle costs penhmain (it samples points in the box until LOCATE puts one in an active body)."""
    slab = next(b.index for b in caja_geo.bodies if b.label.strip() == "SLAB")  # (a cylinder R = 10 cm, z 0 to 5)
    plan = next(b.index for b in caja_geo.bodies if b.label.strip() == "PLAN")  # (the same, 2 mm thick)
    doc = _extended((0, 0, 2.5), (20, 20, 5), [slab])
    src = doc.model.source
    assert src.extended and se.active_bodies(doc, caja_geo) == {slab}
    s = se.emission_sample(caja_geo, src, {slab}, n=20000)
    assert s.restricted and s.tried == 20000 and s.box_volume == pytest.approx(2000.0)
    assert s.fraction == pytest.approx(math.pi / 4, abs=0.012) and s.volume == pytest.approx(500 * math.pi, rel=0.02)
    assert s.tries == pytest.approx(4 / math.pi, rel=0.02) and s.warned() < 1e-12
    assert 0 < len(s.points) <= se.EMISSION_KEEP
    r = np.hypot(s.points[:, 0], s.points[:, 1])
    assert r.max() <= 10.0 and s.points[:, 2].min() >= 0.0 and s.points[:, 2].max() <= 5.0
    text, warn = se.emission_text(s)
    assert not warn and text.startswith("Emitting volume: ≈ 1,5") and "% of the box" in text
    assert "points per particle" in text
    # Without active bodies, the whole box.
    whole = se.emission_sample(caja_geo, src, set(), n=500)
    assert not whole.restricted and whole.fraction == 1.0 and whole.accepted == 500
    assert se.emission_text(whole) == ("The whole box emits (2,000 cm³), with the same probability at every point.",
                                      False)
    # A thin body in a big box: penhmain would write its warning for some particles (more with a radioactive source,
    # which warns from the 100th try).
    thin = se.emission_sample(caja_geo, _extended((0, 0, 5), (20, 20, 10), [plan]).model.source, {plan}, n=20000)
    assert thin.fraction == pytest.approx(math.pi / 4 * 0.02, rel=0.25)
    assert 0.0 < thin.warned() < thin.warned(radioactive=True) < 1.0
    text, warn = se.emission_text(thin, radioactive=True)
    assert warn and "may be very inefficient" in text and "more than 100 tries" in text
    # A box that does not reach its body: said, and it is a warning.
    none = se.emission_sample(caja_geo, _extended((50, 0, 2.5), (2, 2, 2), [slab]).model.source, {slab}, n=2000)
    assert none.accepted == 0 and none.tries == math.inf and none.warned() == 1.0
    text, warn = se.emission_text(none)
    assert warn and text.startswith("None of 2,000 points")
    # A point source has no such thing; and the sample is kept while the box and the bodies are the same.
    assert se.emission_sample(caja_geo, parse_in_file(CAJA / "caja.in").model.source, set()) is None
    assert se.emission_text(None) == ("", False)
    a = se.emission_sample_cached(caja_geo, src, {slab})
    assert a is se.emission_sample_cached(caja_geo, src, {slab})
    assert se.emission_sample_cached(caja_geo, src, set()) is not a


def test_the_emission_of_an_extended_source_is_drawn_where_it_emits(caja_geo):
    """The slice drew the emission (the star of an isotropic source, the arrow of a beam) at the centre of the box,
    like a point source there, even when the centre did not emit."""
    from argus.pengeom.extent import locator_for
    from argus.render.slice2d import SliceView, compute_slice, standard_plane
    from argus.render.source2d import _lattice_step, emission_lattice, source_region

    loc = locator_for(caja_geo)

    assert [_lattice_step(v) for v in (0.9, 1.3, 1.5, 3.0, 4.0, 7.5, 34.0)] == [1.0, 1.0, 2.0, 2.0, 5.0, 10.0, 50.0]
    slab = next(b.index for b in caja_geo.bodies if b.label.strip() == "SLAB")
    src = _extended((0, 0, 2.5), (30, 30, 5), [slab]).model.source
    res = compute_slice(loc, SliceView(standard_plane("XY", 2.5), (0.0, 0.0), 0.1), 400, 400)  # (10 px per cm)
    reg = source_region(res, src, {slab})
    pts = emission_lattice(res, reg)
    assert len(pts) >= 9
    assert np.allclose(pts / 5.0, np.round(pts / 5.0))  # (nodes of a lattice of a round step: 34 px are 3.4 cm → 5)
    r = np.hypot(pts[:, 0], pts[:, 1])
    assert r.max() <= 10.0 + 1e-9  # (all of them in the cylinder that emits, none in the rest of the box)

    def inner(q):  # (the nodes that are not on the very edge of the cylinder, where a pixel decides)
        return {tuple(p) for p in np.round(q[np.hypot(q[:, 0], q[:, 1]) < 9.9], 6)}

    assert inner(pts) == {(a, b) for a in (-5.0, 0.0, 5.0) for b in (-5.0, 0.0, 5.0)}
    # They do not move with the view: the same nodes after panning by a fraction of the step.
    res2 = compute_slice(loc, SliceView(standard_plane("XY", 2.5), (1.3, -0.7), 0.1), 400, 400)
    again = emission_lattice(res2, source_region(res2, src, {slab}))
    assert inner(again) == inner(pts)
    assert len(emission_lattice(res, reg, max_points=7)) == 7
    assert emission_lattice(res, None).shape == (0, 2)
    # A region thinner than the step: some of its pixels, so that the emission is still drawn.
    plan = next(b.index for b in caja_geo.bodies if b.label.strip() == "PLAN")
    res3 = compute_slice(loc, SliceView(standard_plane("XZ", 0.0), (0.0, 6.1), 0.1), 400, 200)
    thin = source_region(res3, _extended((0, 0, 6.1), (30, 30, 1), [plan]).model.source, {plan})
    few = emission_lattice(res3, thin, target_px=120.0)
    assert 0 < len(few) <= 9


# ---------------------------------------------------------------------------------------------------------------------
# The tracks of the showers (no window)
# ---------------------------------------------------------------------------------------------------------------------

def _line(a, b, n, e0, e1):
    pts = np.zeros((n, 4))
    pts[:, :3] = np.linspace(a, b, n)
    pts[:, 3] = np.linspace(e0, e1, n)
    return pts


def _showers():
    """Shower 1: an electron (z = 3) that leaves a photon at its middle vertex; shower 2: a photon behind (z = −3)."""
    from argus.results.data import Tracks
    from argus.results.shower import reconstruct

    el = _line((-3, 0, 3), (3, 0, 3), 31, 1.0e6, 7.0e5)
    child = _line(el[15, :3], (0, 3, 3), 11, 2.0e5, 2.0e5)
    back = _line((-3, 0.3, -3), (3, 0.3, -3), 31, 5.0e5, 5.0e5)
    return reconstruct([Tracks(1, el, np.array([0, 31])), Tracks(2, np.vstack([child, back]), np.array([0, 11, 42]))])


def test_what_is_known_of_a_track():
    s = _showers()
    assert s.particle.tolist() == [1, 2, 2] and s.shower.tolist() == [0, 0, 1]
    el, child, back = (s.track_summary(i) for i in range(3))
    assert el["particle"] == 1 and el["generation"] == 0 and el["parent"] == -1 and el["daughters"] == 1
    assert el["e_start"] == pytest.approx(1e6) and el["e_end"] == pytest.approx(7e5)
    assert el["length"] == pytest.approx(6.0) and el["points"] == 31 and el["t_start"] == 0.0 < el["t_end"]
    assert child["parent"] == 0 and child["parent_particle"] == 1 and child["generation"] == 1
    assert child["daughters"] == 0 and child["t_start"] == pytest.approx(float(s.time[15]))
    assert np.allclose(child["start"], [0, 0, 3]) and np.allclose(child["end"], [0, 3, 3])
    assert back["shower"] == 1 and back["parent_particle"] == 0 and back["length"] == pytest.approx(6.0)


def test_the_track_under_a_point_of_the_view():
    from argus.render.track_layer import TrackStyle, layer_from_showers, pick_segments, segment_pixels, visible_kinds

    s = _showers()
    d = layer_from_showers(s).prepare()
    # A view from +Z, 50 px per cm: (x, y) → (300 + 50 x, 300 − 50 y); everything in front of the camera.
    px = np.column_stack([300 + 50 * d.points[:, 0], 300 - 50 * d.points[:, 1]])
    pixels = segment_pixels(d, px, np.ones(len(px)))
    style = TrackStyle()
    track_of = np.repeat(np.arange(s.count), s.lengths())

    def tracks(x, y, st=style, **kw):
        return [int(track_of[d.seg_a[seg]]) for seg, _dist, _t in pick_segments(d, st, pixels, x, y, **kw)]

    assert tracks(300 + 50 * 2.0, 300.0)[0] == 0  # (on the electron)
    assert set(tracks(300.0, 300 - 50 * 2.0)) == {1}  # (on its photon)
    assert tracks(300 + 50 * 2.0, 300 - 50 * 0.3 - 3)[0] == 2  # (3 px from the photon behind, 12 from the electron)
    assert tracks(300.0, 300 + 50) == []  # (nothing within reach)
    hit = pick_segments(d, style, pixels, 300 + 50 * 2.0, 302.0)[0]
    assert hit[1] == pytest.approx(2.0, abs=1e-3) and 0.0 <= hit[2] <= 1.0
    assert len(pick_segments(d, style, pixels, 300.0, 300.0, radius=30.0, limit=3)) == 3
    # Only what is drawn: the particles and showers of the style, and in the animation what has already started.
    assert tracks(300 + 50 * 2.0, 300.0, TrackStyle(particles=frozenset({2}))) == []
    assert set(tracks(300 + 50 * 2.0, 300.0, TrackStyle(particles=frozenset({2})), radius=20.0)) == {2}
    assert set(tracks(300 + 50 * 2.0, 300.0, TrackStyle(shower_lo=1, shower_hi=2), radius=20.0)) == {2}
    assert set(tracks(300 + 50 * 2.0, 300.0, TrackStyle(shower_lo=0, shower_hi=1), radius=20.0)) == {0}
    assert tracks(300 + 50 * 2.0, 300.0, TrackStyle(animate=True, time=0.0), radius=3.0) == []
    behind = segment_pixels(d, px, -np.ones(len(px)))
    assert pick_segments(d, style, behind, 300 + 50 * 2.0, 300.0) == []
    # The legend names the particles of the showers that are seen (shower 2 has no electrons).
    assert visible_kinds(d, style) == [1, 2] and visible_kinds(d, TrackStyle(shower_lo=1, shower_hi=2)) == [2]
    assert visible_kinds(d, TrackStyle(particles=frozenset({1}))) == [1]
    assert visible_kinds(d, TrackStyle(particles=frozenset())) == []


# ---------------------------------------------------------------------------------------------------------------------
# In the window
# ---------------------------------------------------------------------------------------------------------------------

pytest.importorskip("PySide6")

from test_input_tab_021 import window  # noqa: E402, F401


def _type(edit, text: str) -> None:
    """Typing ``text`` in a field and leaving it."""
    edit.setText(text)
    edit.setModified(True)
    edit.editingFinished.emit()


def _in_lines(w, *kws) -> list[str]:
    return [" ".join(ln.split("[")[0].split()) for ln in w.input.doc.display_lines() if ln.startswith(kws)]


@pytest.fixture
def database(tmp_path):
    from argus.ui.settings import PENHAN_DB_KEY, app_settings

    s = app_settings()
    db = _database(tmp_path / "penhan")
    s.setValue(PENHAN_DB_KEY, str(db))
    yield db
    s.remove(PENHAN_DB_KEY)


@pytest.mark.gui
def test_new_in_with_a_radioactive_source_from_the_window(qtbot, window, tmp_path, monkeypatch, database):  # noqa: F811
    from PySide6.QtWidgets import QDialog

    from argus.ui.input_tab.new_input_dialog import NewInputDialog
    from argus.ui.main_window import MainWindow

    w = window
    seen = {}
    answer = {"nuclide": "Cs-137.nuc", "energy": "1 MeV", "kparp": 0}

    def fake_exec(self, dlg):
        assert isinstance(dlg, NewInputDialog)
        dlg.show()
        dlg.rb_later.setChecked(True)
        dlg.particle.setCurrentIndex(dlg.particle.findData(answer["kparp"]))
        radio = answer["kparp"] == 0
        seen["rows"] = (dlg.nuclide_edit.isVisibleTo(dlg), dlg.energy_edit.isVisibleTo(dlg))
        seen["offered"] = [dlg.nuclide_edit.itemText(i) for i in range(dlg.nuclide_edit.count())]
        dlg.energy_edit.setText(answer["energy"])
        dlg.nuclide_edit.setEditText(answer["nuclide"])
        dlg._accept()
        seen["error"] = dlg.error.text()
        seen["nuclide"] = dlg.nuclide()
        if dlg.result() != QDialog.DialogCode.Accepted:
            dlg.reject()
        return radio and dlg.result() == QDialog.DialogCode.Accepted

    monkeypatch.setattr(MainWindow, "_exec_dialog", fake_exec)
    # A name penhmain could not read is not accepted.
    answer["nuclide"] = "my nuclide's.nuc"
    w.new_input_dialog()
    assert w.input is None and "apostrophes" in seen["error"]
    # Below 50 eV penhmain would take 1 GeV: not accepted either.
    answer.update(kparp=2, energy="20 eV")
    w.new_input_dialog()
    assert w.input is None and "at least 50 eV" in seen["error"] and seen["rows"] == (False, True)
    assert seen["nuclide"] is None
    # The nuclide, from those of the penhan database.
    answer.update(kparp=0, nuclide="Cs-137.nuc")
    w.new_input_dialog()
    assert seen["rows"] == (True, False) and seen["error"] == ""
    assert seen["offered"] == ["Co-57.nuc", "Co-60.nuc", "Cs-137.nuc", "I-125.nuc", "In-111.nuc"]
    assert w.input is not None and w.input.is_new
    assert _in_lines(w, "SKPAR", "SRNUCL", "SENERG") == ["SKPAR 0", "SRNUCL Cs-137.nuc"]
    assert [d.code for d in w.input.doc.diagnostics] == [3013]  # (no 3003: the source is read)
    assert w.input.doc.model.source_read and w.input.doc.model.source.nuclide == "Cs-137.nuc"
    # Its geometry chosen and the .in saved: the nuclide is not in the folder yet, and that is not an error.
    geos = tmp_path / "geos"
    geos.mkdir()
    shutil.copy(CAJA / "caja.geo", geos / "caja.geo")
    assert w.choose_input_geometry(geos / "caja.geo")
    assert w._save_input_to(geos / "decays.in")
    diags = list(w.in_tab._diags)
    assert not [d for d in diags if d.code == 3120]
    assert [d.severity for d in diags if "not in the folder yet" in d.message] == [Severity.INFO]
    job = next(s for s in w.in_tab.checklist.steps if s.key == "job")
    assert "decays" in job.text and "showers" not in job.text


@pytest.mark.gui
def test_an_unfinished_in_can_get_its_geometry_from_the_geometry_section(qtbot, window, tmp_path):  # noqa: F811
    """The whole Geometry section was disabled while penhmain could not read the .in to the end — and a .in from
    scratch cannot be read until it has its geometry: the section that said “choose its .geo file” could not."""
    from argus.ui.input_controller import InputController

    w = window
    doc = scratch_input_document(kparp=2, energy=1e6)
    doc.path = None
    w.set_case(None, InputController(doc, None, new=True), problem="Choose the geometry of the .in (GEOMFN).")
    w.central.setCurrentIndex(2)
    f = w.in_tab.forms
    assert w.input is not None and not w.input.doc.model.ok
    gf = f.geometry_file
    assert gf.isEnabled() and gf.btn_choose.isEnabled() and gf.btn_new.isEnabled()
    assert not f.geometry.isEnabled()  # (the form of the parameters of the bodies, which needs the .in read)
    assert f.status.isVisibleTo(f) and "no geometry or materials yet" in f.status.text()
    assert "b42318" not in f.status.text()  # (unfinished, not wrong: not in the red of the errors)
    # With its geometry, everything is enabled and nothing is said.
    shutil.copy(CAJA / "caja.geo", tmp_path / "caja.geo")
    assert w.choose_input_geometry(tmp_path / "caja.geo")
    assert w.input.doc.model.ok and f.geometry.isEnabled() and not f.status.isVisibleTo(f)
    # The name of the geometry cannot be left empty, and one that is not accepted goes back to that of the .in.
    assert gf.name.text() == "caja.geo"
    _type(gf.name, "")
    assert gf.name.text() == "caja.geo" and w.input.doc.model.geomfn == "caja.geo"
    _type(gf.name, "a name far too long for a line of the .in.geo")
    assert gf.name.text() == "caja.geo" and w.input.doc.model.geomfn == "caja.geo"
    # A .in with a real error says which, and where.
    w.input.edit("an error", lambda d: d.set("SKPAR", [9]))
    assert "penhmain stops at line" in f.status.text() and "b42318" in f.status.text()


@pytest.mark.gui
def test_the_checklist_opens_the_folder_and_speaks_of_primary_particles(qtbot, window, tmp_path, monkeypatch):  # noqa: F811
    from PySide6.QtGui import QDesktopServices

    w = window
    in_path = _case(tmp_path)
    w.open_in_tab(in_path)
    w.central.setCurrentIndex(2)
    steps = {s.key: s for s in w.in_tab.checklist.steps}
    assert "primary particles" in steps["job"].text and "showers" not in steps["job"].text
    assert steps["save"].actions == [("Open folder", "open_folder"), ("Prepare simulation folder…", "prepare")]
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toLocalFile()) or True)
    w.in_tab._on_action("open_folder")
    assert [Path(p) for p in opened] == [in_path.parent]
    # What the panels say when the source cannot be read points to where the text is edited now (the “.in text”
    # panel is read-only since 0.21.0).
    w.input.edit("an error", lambda d: d.set("SKPAR", [9]))
    for text in (w.source_panel.empty_label.text(), w.sim_panel.empty_label.text()):
        assert "“.in text” panel" not in text and "text panel" not in text
    assert "“.in (penhmain input)” tab" in w.source_panel.empty_label.text()


@pytest.mark.gui
def test_the_source_panel_polarization_nuclides_and_emitting_volume(qtbot, window, tmp_path, database):  # noqa: F811
    w = window
    in_path = _case(tmp_path)
    w.open_in_tab(in_path)
    sp = w.source_panel
    form = sp.form_particle
    # Photons: the Stokes parameters, with undo; a degree of polarization over 1 is not accepted.
    assert form.isRowVisible(sp.stokes_row) and "unpolarized" in sp.stokes_info.text()
    _type(sp.stokes[2], "1")
    assert _in_lines(w, "SGPOL") == ["SGPOL 0.0 0.0 1.0"] and "100 % polarized" in sp.stokes_info.text()
    assert w._undo_text() == "Polarization of the primary photons"
    _type(sp.stokes[0], "0.9")
    assert _in_lines(w, "SGPOL") == ["SGPOL 0.0 0.0 1.0"] and "cannot be greater than 1" in sp.status.text()
    assert sp.stokes[0].value() in (0.0, None)  # (the field goes back to what the .in has)
    w.undo()
    assert _in_lines(w, "SGPOL") == [] and "unpolarized" in sp.stokes_info.text()
    # Electrons have no such row, unless the .in has the line (to be able to remove it).
    w.input.edit("e", lambda d: se.set_particle(d, 1))
    assert not form.isRowVisible(sp.stokes_row)
    w.input.edit("p", lambda d: se.set_polarization(d, [0, 0, 0.5]))
    assert form.isRowVisible(sp.stokes_row) and "only used with photons" in sp.stokes_info.text()
    # A radioactive source: the nuclides of the penhan database and of the folder are offered while typing.
    (in_path.parent / "Mine-1.nuc").write_text(NUC)
    w.input.edit("r", lambda d: se.set_particle(d, 0))
    assert not form.isRowVisible(sp.stokes_row)
    assert sp._nuclide_model.stringList() == ["Co-57.nuc", "Co-60.nuc", "Cs-137.nuc", "I-125.nuc", "In-111.nuc",
                                              "Mine-1.nuc"]
    sp.nuclide_completer.setCompletionPrefix("125")
    assert sp.nuclide_completer.completionCount() == 1 and sp.nuclide_completer.currentCompletion() == "I-125.nuc"
    sp._on_nuclide_chosen("I-125.nuc")
    assert _in_lines(w, "SRNUCL") == ["SRNUCL I-125.nuc"]
    assert [d.severity for d in w.in_tab._diags if "I-125.nuc" in d.message] == [Severity.INFO]
    # An extended source in the slab: the volume that emits and the bodies checked, alone.
    geo = w.session.geo
    slab = next(b.index for b in geo.bodies if b.label.strip() == "SLAB")
    assert not sp.form_position.isRowVisible(sp.volume_info)
    w.extended_source_in([slab])
    assert sp.form_position.isRowVisible(sp.volume_info)
    text = sp.volume_info.text()
    assert text.startswith("Emitting volume: ≈ 1,5") and "cm³" in text and "% of the box" in text
    assert sp.only_checked.isEnabled()
    sp.only_checked.setChecked(True)
    shown = [sp.body_list.item(i).text() for i in range(sp.body_list.count()) if not sp.body_list.item(i).isHidden()]
    assert len(shown) == 1 and "SLAB" in shown[0]
    sp.only_checked.setChecked(False)
    assert sum(not sp.body_list.item(i).isHidden() for i in range(sp.body_list.count())) == sp.body_list.count() > 1
    # A pencil beam from an extended source: said in so many words (every point emits in that one direction).
    w.input.edit("g", lambda d: se.set_particle(d, 2))
    w.input.edit("b", lambda d: se.set_emission(d, "pencil"))
    assert "Every point of the extended source emits in this one direction" in sp.emission_info.text()


@pytest.mark.gui
def test_the_views_draw_where_an_extended_source_emits(qtbot, window, tmp_path):  # noqa: F811
    from PySide6.QtGui import QImage, QPainter

    w = window
    in_path = _case(tmp_path)
    w.open_in_tab(in_path)
    geo = w.session.geo
    slab = next(b.index for b in geo.bodies if b.label.strip() == "SLAB")
    w.extended_source_in([slab])
    from argus.render.source2d import emission

    v = w.view
    qtbot.waitUntil(v.is_idle, timeout=60000)
    qtbot.waitUntil(lambda: v._emission_points is not None and len(v._emission_points) > 0, timeout=20000)
    pts = np.asarray(v._emission_points)
    world = v.plane.origin[None, :] + pts[:, :1] * v.plane.u[None, :] + pts[:, 1:2] * v.plane.v[None, :]
    px = 2.0 * float(v.scale)  # (every mark, where penhmain can emit: in the slab, to the pixel)
    assert np.hypot(world[:, 0], world[:, 1]).max() <= 10.0 + px
    assert world[:, 2].min() >= -px and world[:, 2].max() <= 5.0 + px
    img = QImage(v.width(), v.height(), QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    try:
        assert v._draw_emission_points(p, emission(w.input.doc.model.source)) is True
    finally:
        p.end()
    assert any(img.pixelColor(x, y).alpha() > 0 for x in range(0, img.width(), 2) for y in range(0, img.height(), 2))
    # In 3D, the cloud of the points sampled in the emitting volume.
    from argus.ui import view3d as v3

    drawn = []
    real = v3._Batch.dots
    try:
        v3._Batch.dots = lambda self, pts, rgb, size=3.0, hidden_alpha=105: (drawn.append(np.asarray(pts)),
                                                                             real(self, pts, rgb, size, hidden_alpha))
        img3 = QImage(w.view3d.overlay.width(), w.view3d.overlay.height(), QImage.Format.Format_ARGB32_Premultiplied)
        img3.fill(0)
        p = QPainter(img3)
        try:
            w.view3d.paint_overlays(p, img3.width(), img3.height())
        finally:
            p.end()
    finally:
        v3._Batch.dots = real
    assert drawn and 100 < len(drawn[-1]) <= w.view3d.EMISSION_DOTS
    cloud = drawn[-1]
    assert np.hypot(cloud[:, 0], cloud[:, 1]).max() <= 10.0 and 0.0 <= cloud[:, 2].min() and cloud[:, 2].max() <= 5.0


@pytest.mark.gui
def test_the_automatic_framing_of_the_slice_follows_the_size_of_the_view(qtbot, window, tmp_path):  # noqa: F811
    """With the views in the “.in” tab (smaller), the slice kept the zoom it had in the main tab and the geometry
    was cut. The framing ARGUS chose follows the size of the view; a zoom chosen by the user is kept."""
    w = window
    w.open_in_tab(_case(tmp_path))
    v = w.view
    qtbot.waitUntil(v.is_idle, timeout=60000)
    assert v.auto_fitted()
    # The size of the view itself is changed, not that of the window (0.22.1): what a window gives the view depends on
    # the screen and on the fonts of each system. On Windows this test failed as it was written (the window from
    # 1500 × 900 to 960 × 600): the view got lower and its framing stayed the same, which is right when the view keeps
    # its width, because the width is what decides the framing of this geometry (ADR-032). So low that its height
    # decides, on any system:
    v.setMinimumSize(16, 16)
    scale, height = v.scale, v.height()
    v.setMaximumHeight(max(16, v.width() // 8))
    qtbot.waitUntil(lambda: v.height() < 0.5 * height, timeout=10000)
    assert v.auto_fitted() and v.scale > 1.05 * scale  # (fewer pixels for the same geometry: more cm in each)
    framed = (tuple(v.center), v.scale)
    v.fit()
    assert (tuple(v.center), v.scale) == framed  # (what “Fit” would do with this size)
    # The user zooms: not automatic any more, and a new size keeps it.
    v.scale = v.scale * 0.5
    v.viewChanged.emit()
    assert not v.auto_fitted()
    mine, height = (tuple(v.center), v.scale), v.height()
    v.setMaximumHeight(16777215)
    qtbot.waitUntil(lambda: v.height() > 1.5 * height, timeout=10000)
    assert (tuple(v.center), v.scale) == mine
    v.fit()
    assert v.auto_fitted()
    # The state of the tab of a case says which of the two it was.
    from argus.ui.case_tabs import capture_view_state

    assert capture_view_state(v, w.view3d)["auto_fit"] is True
    v.scale = v.scale * 0.5
    assert capture_view_state(v, w.view3d)["auto_fit"] is False


@pytest.mark.gui
def test_forms_of_a_closed_in_change_nothing(qtbot, window, tmp_path):  # noqa: F811
    """Found by the random-action test: the forms of the “.in” tab keep the .in they had while the tab is not shown;
    acting on them after that .in was closed raised (the undo stack of a closed .in is deleted)."""
    w = window
    w.open_in_tab(_case(tmp_path))
    w.central.setCurrentIndex(2)
    f = w.in_tab.forms
    old = f.ctrl
    assert old is w.input
    w.central.setCurrentIndex(0)
    assert w.close_case_tab(w.case_bar.currentIndex())
    assert w.input is not old
    from PySide6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)  # (what was closed is deleted)
    qtbot.wait(20)
    assert f.ctrl is old  # (the forms of the hidden tab still have the closed .in)
    f._apply("Title", lambda d: d.set("TITLE", text="x"))
    f.flush_pending()


# ---------------------------------------------------------------------------------------------------------------------
# The shower viewer: what a track is
# ---------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def shower_view(qtbot):
    from argus.render.track_layer import layer_from_showers
    from argus.results.case import load_case_geometry
    from argus.ui.results.shower_view import CascadeData, ShowerView
    from argus.ui.settings import app_settings

    s = _showers()
    in_path = CAJA / "caja.in"
    data = CascadeData(CAJA, in_path, showers=s, layer=layer_from_showers(s).prepare(),
                       case=load_case_geometry(in_path))
    v = ShowerView(settings=app_settings())
    qtbot.addWidget(v)
    v.resize(1000, 700)
    v.show()
    qtbot.waitExposed(v)
    v.set_data(data, "Showers (3D)")
    qtbot.waitUntil(lambda: v.view3d is not None and v.view3d.is_idle(), timeout=60000)
    yield v
    v.shutdown()


def _pixel(v, point):
    c = v.view3d.canvas
    px, z = v.view3d.camera.project(np.asarray(point, float)[None, :], max(1, c.width()), max(1, c.height()))
    assert z[0] > 0
    return float(px[0, 0]), float(px[0, 1])


@pytest.mark.gui
def test_pointing_at_a_track_says_what_it_is(qtbot, shower_view, monkeypatch):
    """The tracks were only lines: nothing said which particle one was, of which shower, with what energy, whose
    daughter, or where it ended; and to see one shower alone its number had to be found by trial."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QImage, QPainter

    v = shower_view
    s = v.data.showers
    assert v.mode_first.isChecked() or v.mode_one.isChecked()
    v.show_all_showers()
    st = v.track_style
    st_hidden = st.hidden_alpha
    # (The tracks cross the bodies of the geometry: what an opaque body hides is not drawn, and is not picked.)
    on = {i: _pixel(v, 0.5 * (s.points[s.track(i)][2] + s.points[s.track(i)][3])) for i in range(s.count)}
    picked = {i: v.track_at(*on[i]) for i in on}
    assert set(picked.values()) - {None} <= set(on) and any(p is not None for p in picked.values())
    seen = [i for i, p in picked.items() if p == i]
    assert seen, (picked, st_hidden)
    i = seen[0]
    assert v.track_at(5.0, 5.0) is None
    lines = v.track_lines(1)
    assert lines[0] == "Photon · shower 1 · generation 1"
    assert lines[1] == "Energy: 200 keV → 200 keV at its last point"
    assert lines[2].startswith("Path: 3 cm in ") and "(from t = " in lines[2]
    assert lines[3] == "Daughter of an electron, no daughters"
    assert v.track_lines(0)[0] == "Electron · shower 1 · primary particle"
    assert v.track_lines(0)[3] == "1 daughter" and v.track_lines(2)[0] == "Photon · shower 2 · primary particle"
    assert all(ln.startswith("Last point: ") for ln in (v.track_lines(k)[-1] for k in range(3)))
    # The cursor stops on it: its card, and the track highlighted from where it is born.
    v._on_hover(on[i])
    assert v._hover is not None and v._hover["track"] == i and v._hover["lines"] == v.track_lines(i)
    img = QImage(v.view3d.overlay.width(), v.view3d.overlay.height(), QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    try:
        v._paint_hover(p, img.width(), img.height())
    finally:
        p.end()
    x, y = on[i]
    assert any(img.pixelColor(int(x) + dx, int(y) + dy).alpha() > 0 for dx in (-2, 0, 2) for dy in (-2, 0, 2))
    v._on_hover((5.0, 5.0))
    assert v._hover is None
    v._on_hover(on[i])
    v._on_hover(None)
    assert v._hover is None
    # The right button: that shower alone, all of them again.
    menus = []
    monkeypatch.setattr(v, "_exec_menu", lambda menu, *_a: menus.append([a.text() for a in menu.actions()]))
    v._on_context(v.view3d.canvas.mapToGlobal(QPoint(int(round(x)), int(round(y)))), None)
    k = int(s.shower[i]) + 1
    assert menus[-1][0] == v.track_lines(i)[0] and f"Show only shower {k}" in menus[-1]
    assert "Fit this track" in menus[-1] and menus[-1][-1] == "Fit tracks"
    v.show_only_shower(1)
    assert v.mode_one.isChecked() and v.one_k.value() == 2
    assert (v.track_style.shower_lo, v.track_style.shower_hi) == (1, 2)
    v._on_context(v.view3d.canvas.mapToGlobal(QPoint(3, 3)), None)
    assert menus[-1] == ["Show all 2 showers", "Fit tracks"]
    v.show_all_showers()
    assert v.mode_first.isChecked() and v.first_n.value() == v.first_n.maximum()
    cam = v.view3d.camera.state()
    v.fit_track(1)
    assert v.view3d.camera.state() != cam
