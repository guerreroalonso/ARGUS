# ADR-033 · Fifteenth review: everything again; the depth-dose measurements of a beam towards −z (0.22.2)

**Status:** accepted (version 0.22.2)

## Context

Rafael asked on 2026-12-13 for another iteration looking for errors that the earlier reviews might have missed. The
thirteenth and fourteenth reviews (ADR-031, ADR-032) were made by Claude Fable 5.2; this one was made by Claude
Opus 5.5, the model that writes ARGUS, in a session of its own, without the context of the sessions that wrote the
code, and reading those two reviews first so as not to repeat what they had already found. This ADR is the record for
whoever continues, with the README, the tests of `tests/test_review15_0222.py` and the comments at each change, which
say “0.22.2”.

## How it was reviewed

Starting from 0.22.1 as it is in Rafael's folder (nothing had changed there since 2026-12-06), on Linux (Python 3.12,
PySide6 6.11, the real penhmain and penhmain-sum and the PENGEOM probes compiled with gfortran from his
`ProgramasBase/penhan`):

* **The whole test suite**: 2,758 passed, 47 skipped, 1 failed. The failure was the environment (git refused the
  copy of the repository as “dubious ownership”, so `test_argus_itself_passes_the_repository_check` could not list
  its files); with the copy marked as safe it passed.
* **Static analysis**: ruff (clean) and pyright over `src/` (1,945 diagnostics, all Qt types and optional
  attributes; nothing real).
* **The two fuzzers of the repository with new seeds**: `tests/editor_fuzz.py` 150 chains with seed 777 (900 random
  edits, every result read by the real PENGEOM): no problems; 120 chains with seed 4242 and `--borrar` (883 edits,
  387 of them deletions): 6 reports, none of them ARGUS (see “What the fuzzers reported”). `tools/fuzz_in_reader.py`
  with seed 98765 and 120 variants of each of the 24 files of the corpus (2,422 files, the original and its
  variants): all of them read the same as penhmain's PMRDR0.
* **The analysis of the results read line by line against `penhmain.f`**, the part of ARGUS that the earlier reviews
  had looked at least: the measurements (`results/metrics.py`), the comparisons (gamma index, χ²), the combination
  of runs, the profiles, the dose-volume histograms, the fits, the units, the measured data, the spectra, the
  readers and the bin edges; and around them the DICOM and CT readers, the seeds of the parallel runs and of the
  campaigns, the source lines of the creator and of the Source panel (SRECTA, SCONE, the polar angles), the
  maximum particle energy of the checks (EPMAX/EHMAX, with the positron factor), the goals of a run and the
  campaign view.
* **A real case** (`Pruebas_ARGUS/1_electrones_agua`): its summary read by ARGUS against `penhmain-res.dat`, and
  its depth dose and measurements.

## What was wrong, and what was done

1. **The measurements of a depth dose of photons or electrons whose beam goes towards −z were looked for on the
   wrong side.** The “Depth dose (photons, electrons)” preset (`metrics._pdd`) always searched R90, R80, R50 and the
   practical range Rp towards increasing z, and took the PDD at 10 and 20 cm at z = +10 and +20 cm. penhmain gives
   the depth dose as a function of z, and a source with `SCONE 180 0 0` (or any beam towards −z) gives the mirror
   image of the usual curve: R90, R80 and R50 came out at the entrance or did not come out at all, Rp at the
   entrance and the PDD at 10 and 20 cm empty. With an electron curve whose maximum is at −2 cm: R90 = −0.81 cm,
   R50 = none and Rp = −1.01 cm, instead of −2.58, −3.60 and −4.56 cm. The ninth review had done this for the Bragg
   peak (“Bragg peak in both directions”, `beam_forward`), not for this preset. Now:
   * the direction of the beam is taken from the source of the `.in` when the curve goes along z:
     `metrics.beam_cosine` gives the z direction cosine of the beam axis (SCONE: cos θ when the aperture is below
     90°; SRECTA: the mean of cos θ over its window, which penhmain samples uniformly; neither: +1, a pencil beam
     towards +z; no direction for a radioactive source, a phase-space file or an aperture of 90° or more), and
     `metrics.along_z` says which curves go along z (the depth doses, the z doses and the z profiles; not those of
     a CT, whose axes can be rotated);
   * `metrics._pdd` measures in the depth along the beam and gives the positions back in z; the Bragg preset
     (`metrics._bragg`) also uses the direction of the source when there is one (`metrics._direction`: only when
     the beam goes clearly along the curve, |cos| ≥ 0.5);
   * without a source (a folder without its `.in`, a lateral beam, a radioactive source), the curve decides, as
     the Bragg peak did: the bremsstrahlung tail at the end of small z and the maximum in the half of large z. A
     photon curve does not drop enough at the far end to tell, so it is measured towards +z as before; a photon
     curve towards +z with a low surface dose is not taken for one towards −z;
   * the simulation window passes the direction of the `.in` of the folder (or of the run) to the Measurements
     panel, and the campaign view that of each variant (a campaign can change SCONE).

   It does not change anything that penhmain reads or writes, nor what ARGUS saves.

## What the fuzzers reported, and why none of it is ARGUS

* `onion`: “move 21” and “move 22” (four times): PENGEOM's own GEOMIN refuses the moved geometry with IRETRN 2072
  (“Body 1 is limited by two equivalent surfaces with opposite sides”), and so does ARGUS's compiler, as it must.
  The onion example has shells of radius 1e-9 cm; moving it puts two of those surfaces at the same place within
  PENGEOM's precision.
* `onion`: “delete 1”: ten points out of 3,670 change body, all of them within 1e-9 cm of the origin, inside those
  same nanometre shells.
* `example1`: “remove a surface of body 1”: 32 points out of 2,680 move from body 2 to body 1. Removing a surface
  of body 1 enlarges it, and body 2 is limited by body 1, so body 1 takes that space: it is what PENGEOM does with
  the definition as written; the fuzzer expected body 2 to keep it.

## Observed, not changed

* The PDD at 10 and 20 cm assume that the surface of the phantom is at z = 0 (now in the direction of the beam).
  This was so before and is said only in the code, not in the interface; a phantom whose surface is elsewhere
  gives them at the wrong depth.
* A profile of a CT along its own z axis does not take the direction of the source (a CT can be rotated in the
  geometry, and then its z is not that of the source); the curve decides, as before.
* penhmain writes “Delta interactions” twice in `penhmain-res.dat` for the absorbed primaries; ARGUS reads it well.
  It is penhmain's, not ARGUS's.

## Not verified

* Windows, macOS and the 3D view with a GPU: this review ran on Linux only. The change is in the analysis of the
  results and in two panels of the simulation window, with nothing that depends on the system.
* The window driven by hand: the panel was checked through the real `ResultsWindow`, without a display (the last
  test of `tests/test_review15_0222.py`).

## Ideas, not done

* A field for the depth of the surface of the phantom in the depth-dose preset (for the PDD at 10 and 20 cm).
* Showing in the Measurements panel which direction of the beam was used (“beam towards −z, from the source of the
  .in”), so that the user sees it without reading this ADR.

## Tests

`tests/test_review15_0222.py` (6 tests, each failing with 0.22.1): the electron ranges of a beam towards −z, with the
direction of the source and without it; a photon depth dose towards −z with the source, and towards +z unchanged
without it; the Bragg preset following the source; `beam_cosine` and `along_z`; the direction read from the `.in` of a
folder; and the Measurements panel of the real simulation window with a folder whose `.in` shoots towards −z.
With them, on Linux, the whole suite: 2,765 tests pass (47 skipped, the same ones as with 0.22.1 in this environment).

## For whoever continues: what changed, file by file

| File | Change |
|---|---|
| `results/metrics.py` | `beam_cosine(src)`, `along_z(kind, x_name)`, `_direction(beam, fallback)`; `_pdd` measures along the beam; `_bragg` and `_pdd` take `beam`; `compute(..., beam=None)` passes it to those two presets |
| `results/folder.py` | `InputInfo.beam_cos`, filled in by `read_input_info` |
| `ui/results/panels.py` | `MetricsPanel.beam`, passed to `compute` for the curves along z |
| `ui/results/window.py` | `_folder_input(f)`; `ResultsWindow._input_info_of`; `_show` gives the panel the direction of the `.in`; the campaign data carry that of each variant |
| `ui/results/campaign_view.py` | `CampaignData.beam` (one per variant), passed to `compute` |
| `tests/test_review15_0222.py` | new |
| `README.md` | version, the list of reviews, the measurements paragraph and the row of this review |
| `pyproject.toml`, `src/argus/__init__.py`, `uv.lock` | version 0.22.2 |

No new interface strings: `docs/terminology.md` does not change.
