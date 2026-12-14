# ADR-031 · Thirteenth review: the “.in” tab, the extended sources and the shower viewer (0.22.0)

**Status:** accepted (version 0.22.0)

## Context

Rafael asked on 2026-12-01 for a review of ARGUS by a different model from the one that writes it (ARGUS is written
with Claude Opus 5.5; this review was made by Claude Fable 5.2): errors in general, above all the integrated `.in`
editor of 0.21.0 (the “.in” tab and the creator of a new `.in`, inspired by PenGUIn but meant to be more intuitive),
and the extended sources and the shower viewer, with freedom to change their displays if a better one was at hand. He
also asked that every change be left where the model that continues the work can read it: this ADR is that record
(with the README, `docs/terminology.md`, the tests of `tests/test_review13_022.py` and the comments at each change,
which say “0.22.0”).

How it was reviewed: ARGUS 0.21.0 in a Linux environment equal to that of the tests (Python 3.12, PySide6 6.11, the
real penhmain, penhmain-sum and PENGEOM probes compiled with gfortran), with the 2,752 tests passing before touching
anything; the code of the “.in” tab, of the creator, of the source and of the shower viewer read against `penhmain.f`
and the PenGUIn manual; the window driven without a display and photographed (each form of the “.in” tab, the Source
panel, the slice, the 3D view and the shower viewer, with the user's cases and the ORNL phantom); and a random-action
test of the “.in” tab (thousands of random clicks, edits, undos and tab changes, watching for exceptions).

## What was wrong, and what was done

### The creator of a `.in` and the “.in” tab

1. **A new `.in` with “Radioactive source” could not be read by penhmain.** The creator wrote `SKPAR 0` followed by
   `SENERG` and `SCONE`: without the `SRNUCL` line right after `SKPAR 0` penhmain stops (IRETRN 3003). The new `.in`
   was born with an error, its source could not be read and the Source form was empty. Now
   `template.source_lines` writes `SKPAR 0`, `SRNUCL` and `SPOSIT` (no energy and no direction: penhmain does not use
   them for a radioactive source), and the “New .in” dialog asks for the **nuclide file** instead of the energy, with
   the list of the `.nuc` files of the penhan database (`database/nucleide-files`) when ARGUS knows where it is.
2. **A `.in` from scratch could not get its geometry from the Geometry section.** While penhmain cannot read the `.in`
   to its end, the forms that need it read are disabled; but the whole frame of each section was disabled, including
   the geometry file with “Choose…” and “New geometry…” and the table of materials — and a `.in` from scratch cannot
   be read until it has its geometry. Now only the forms that need the `.in` read are disabled; the note that says why
   is above the sections (it was after the last one, out of sight), and tells an unfinished `.in` (“This .in has no
   geometry or materials yet: choose its geometry…”, in amber) from one with an error (“penhmain stops at line N: …”,
   in red).
3. **Messages that sent the user to a panel where nothing can be written.** The Source and Simulation panels said to
   correct the `.in` “in the .in text panel”, which is read-only since 0.21.0. They now say: in the “.in (penhmain
   input)” tab (F7 → “Edit the text”).
4. **“Run penhmain…” refused to run a radioactive source whose nuclide it was going to copy.** The `.nuc` that is not
   yet in the folder was error 3120, although “Run penhmain…” and “Prepare simulation folder…” copy it from the penhan
   database. `validate_case` now takes the database: a nuclide (and `pdrelax.p11`, `pdatconf.p14`) that ARGUS will
   copy is an information, not an error; one that is nowhere is still the error, with what to do about it.
5. **The field of the geometry file kept what was not accepted.** Emptied, it stayed empty while the `.in` kept its
   GEOMFN; with a name that could not be used, the name stayed in the field. It goes back to the name of the `.in`.
6. **The creator accepted a source energy below 50 eV**, for which penhmain silently uses 1 GeV (`penhmain.f`, after
   reading the source). It asks for at least 50 eV.
7. **A new `.in` for low-energy electrons simulated nothing.** The starting MSIMPA (those of a 100 MeV proton case)
   have EABS = 10 keV for electrons: with a 10 keV electron source every primary was absorbed where it was born.
   `template.msimpa_for` keeps those values unless the absorption energy of the primary particle is more than a
   twentieth of the source energy; then EABS, WCC and WCR are 1 % of the source energy (never below 50 eV).
8. **The checklist counted the job in “showers”.** In ARGUS, “showers” are those viewed in 3D; NSIMSH is “primary
   particles” (ADR-027). The checklist says “primary particles” (“decays” with a radioactive source).
9. **Acting on a form of a `.in` that had been closed raised an exception** (found by the random-action test: the
   forms of the tab keep their `.in` while the tab is not shown, and the undo stack of a closed `.in` is deleted). The
   change is now dropped if the window shows another `.in`.
10. **The slice was cut when the views went to the “.in” tab.** The views are smaller there, and the slice kept the
    zoom it had. The automatic framing now follows the size of the view (`SliceViewWidget.auto_fitted`): if nobody has
    zoomed or panned, the slice is framed again when its size changes, and a case tab remembers that it was the
    automatic framing; a zoom chosen by the user is kept as always.
11. **The tab shown was not the one reopened when a file of the session was gone.** `read_session` drops the cases
    whose files no longer exist, but the number of the tab shown counted them. It is now the place of that case among
    those that are left.

Added, because the tab is meant to be the whole `.in` in one place: the **polarization of the primary photons**
(`SGPOL`, the only line of the source without a form: three Stokes parameters in the Source form, shown with photons;
a degree of polarization over 1 is not accepted), the nuclide of a radioactive source offered **while typing** from the
penhan database and the folder of the `.in` (it had to be known by heart), and **“Open folder”** in the checklist
(PenGUIn's “Show_dir”).

### The extended sources

What was confusing: the slice hatched the region that emits, but drew *how* it emits (the star of an isotropic source,
the arrow of a beam) once, at the centre of the box, like a point source placed there — even when the centre was not
in an active body; in 3D only the box and that central emission were seen; and nothing said how much of the box emits
or what the rejection sampling costs.

* **In the slice**, the emission is drawn at the nodes of a lattice inside the emitting region (box ∩ active bodies):
  a short arrow with the direction of the beam, ⊙/⊗ if it leaves or enters the slice, or a small star if it is
  isotropic. The lattice is anchored to the plane (a round step of about 34 pixels), so the marks do not move when
  panning, and a mark is drawn only where penhmain can start a particle (`source2d.emission_lattice`).
* **In 3D**, a cloud of up to 900 points sampled in the emitting volume as penhmain does (uniform in the box, kept if
  LOCATE puts them in an active body), dimmer where the geometry hides them, and a short arrow on some of them for a
  beam: the lungs are seen inside the phantom.
* **In the Source panel**: “Emitting volume: ≈ 3,410 cm³, 35 % of the box. penhmain samples ≈ 2.86 points per
  particle”, estimated with the same sampling (`source_edit.emission_sample`, 20,000 points; kept with the geometry
  while the box and the bodies do not change). With thin or small bodies in a big box it says for what fraction of
  the particles penhmain would write its warning “the sampling of initial positions may be very inefficient” (more
  than 200 tries; 100 with a radioactive source), and a box that does not reach its active bodies is said as such.
* A pencil beam from an extended source says what it means (“Every point of the extended source emits in this one
  direction: a parallel beam with the shape of the source. For an activity spread in a volume, choose ‘Isotropic’”).
* The list of bodies has **“Only checked”** and goes to the first active body when the active bodies change from
  outside the list (in a phantom of 169 bodies the seven of the lungs were lost in it).

### The shower viewer

The tracks were only lines: nothing said which particle one was, of which shower, with what energy, whose daughter,
or where it ended; and seeing one shower alone meant finding its number by trial.

* **Pointing at a track** shows its card and highlights the whole track from where it is born: “Photon · shower 13 ·
  generation 1 / Energy: 157.6 keV → 87.52 keV at its last point / Path: 53.2 cm in 1.77 ns (from t = 0.697 ns) /
  Daughter of an electron, no daughters / Last point: Body ‘AIRE’ (no. 3), material 2 · aire”. Only what is drawn can
  be pointed at (the particles and showers shown, what has already happened in the animation, what the opaque
  geometry does not hide). Picking is done on the projected segments (`track_layer.pick_segments`): 20–30 ms the
  first time with 300 showers, 1–2 ms afterwards with the same camera.
* **The right button** on a track: “Show only shower N”, “Fit this track”; anywhere: “Show all N showers”, “Fit
  tracks”.
* The legend names only the particles of the showers that are seen (with a shower without photons it still said
  “photons”), and the title of the energy scale no longer overlaps its first label.
* Without a GPU, the note that says so is drawn below the labels when the view is too narrow for it beside the title.

## What was reviewed and left as it was

* The help of the 61 keywords (`keyword_help.py`), checked against `penhmain.f` by samples: accurate, including where
  penhmain 2025 differs from its manual.
* The text editor of the tab (checked while writing, one undo step), the checklist, the sections and the search: no
  errors found beyond those above. The random-action test (11 seeds × 400 actions before the changes, 17 × 450 after)
  found only the exception of point 9.
* `SGPOL` with a radioactive source is harmless (penhmain marks the photons of a decay as unpolarized): the form hides
  the row then, and the line can be removed in the text.

## Not verified

* **Running on Windows and with WSL** (ADR-028): the launch, stop and “still running?” paths of
  `penhan/execution.py` were read, not run (the review was made on Linux). Nothing wrong was seen in them.
* **The 3D view on a GPU**: without a display with OpenGL the tests and the photographs use the CPU ray tracer. The
  cloud of the extended source and the card of a track are drawn in the overlay (QPainter), the same with both.

## Proposals, not done

* A “Preview” of the nuclide in the Source form (its emissions: lines and beta spectra read from the `.nuc`), like the
  plot of a spectrum.
* The card of a track could also list its interactions (the vertices where daughters are born) and go to the mother
  or to a daughter with a click.
* In the checklist, an estimate of the time of the job from a short test run (penhmain reports its speed), next to
  “Check input”.

## Tests

`tests/test_review13_022.py` (18 tests, each failing with 0.21.0): the template of a radioactive source and
`msimpa_for`; the nuclide files of the database and their validation; `set_polarization`; `emission_sample` against a
cylinder of known volume and `emission_lattice`; `track_summary`, `pick_segments` and `visible_kinds`; `read_session`;
and, in the window, the creator with a radioactive source, an unfinished `.in`, the checklist, the Source panel
(polarization, nuclides, emitting volume, “Only checked”), the marks of the emission in the slice and the cloud in 3D,
the automatic framing, the forms of a closed `.in`, and the card and the menu of a track. With them: 2,770 tests pass
(28 skipped, as before: those that need a display with OpenGL, penhmat or Windows).

## For whoever continues: what changed, file by file

| File | Change |
|---|---|
| `penhan/template.py` | `msimpa_for(kparp, energy)`; `source_lines(kparp, energy, position, nuclide=None)`; `new_input_text` and `scratch_input_text` take `nuclide`; `complete_for_geometry` uses `msimpa_for` |
| `penhan/source_edit.py` | `NUCLIDE_MAX`, `nuclide_files(*folders)`; `EmissionSample`, `emission_sample`, `emission_sample_cached` (kept as `geo._argus_emission`), `emission_text`; `set_polarization(doc, stokes)` |
| `penhan/validate.py` | `validate_case(..., database=None)`; `_check_nuclide(doc, folder, d, database)`; `_database_file` |
| `render/source2d.py` | `_lattice_step`, `emission_lattice(res, region, target_px=34, max_points=400)` |
| `render/track_layer.py` | `visible_kinds`, `segment_pixels`, `pick_segments` |
| `results/shower.py` | `ShowerSet.track_summary(i)` |
| `ui/input_tab/new_input_dialog.py` | `NewInputDialog(..., nuclides=())`, `nuclide_edit`, `nuclide()`, `NUCLIDE_KEY`; energy ≥ 50 eV |
| `ui/input_tab/forms.py` | `SectionsPanel.refresh` disables the forms, not the frames; `status` above the sections, `_unread_text`; `GeometryFileBox.restore`; the guard in `_apply` |
| `ui/input_tab/guide.py` | the job in “primary particles”/“decays”; “Open folder” (`open_folder`) |
| `ui/input_tab/workspace.py` | `open_folder`; the Source form gets `database_fn` |
| `ui/main_window.py` | `new_input(..., nuclide=None)`; `new_input_dialog` passes the nuclides; `validate_case(..., database=…)`; `set_input_geomfn` restores the field; `source_panel.database_fn` |
| `ui/run_dialog.py` | the database to `validate_case`; a `.nuc` in `plan.to_copy` does not block “Run” |
| `ui/source_panel.py` | the row “Polarization” (`stokes`, `stokes_row`, `stokes_info`, `_on_polarization`); `nuclide_completer`, `database_fn`; `volume_info`, `_show_volume`; `only_checked`; the hint of the pencil beam; the messages |
| `ui/sim_panel.py` | the message |
| `ui/slice_view.py` | `_emission_points`, `_draw_emission_points`; `auto_fitted`, `resizeEvent` |
| `ui/case_tabs.py` | `auto_fit` in the state of a tab; `read_session` (the tab shown) |
| `ui/view3d.py` | `hoverMoved`; `_draw_emission_points`, `_Batch.dots`; where the no-GPU note goes |
| `ui/results/shower_view.py` | `track_at`, `track_lines`, `_on_hover`, `_paint_hover`, `_on_context`, `_exec_menu`, `show_only_shower`, `show_all_showers`, `fit_track`; the legend and the energy scale |

The interface strings added are in `docs/terminology.md` (section 3).
