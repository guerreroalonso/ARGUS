# ARGUS

**Advanced Radiation Geometry & User-interface System**: viewer and builder of
PENGEOM geometry definition files (`.geo`) and penhan input files (`.in`) for
PENELOPE. Like Argus Panoptes, the giant with a hundred eyes, it aims to let
you see everything there is in a simulation before you launch it.

ARGUS builds, reads, displays and modifies the files, prepares the folders
where the simulation runs (also many at a time, in parallel or in campaigns),
**runs penhmain** in the folder of the `.in` (with the “Run”
button, without a window: its output, the time left and “Stop” are in the
Terminal of the results window, and it can keep simulating with ARGUS closed)
and shows and analyzes what it returns, while it simulates and afterwards. Several cases and simulations
are open at once, each in its tab, and ARGUS offers the files of the last
session when it is opened. With the same penhmain it separately simulates the
**showers**: the real tracks of the first showers, in 3D and animated.

Since 0.23.0 (ADR-036) the packages of ARGUS come with **PENHAN** (2026.6 since
0.23.3), the improved penhan, already compiled: when simulating, the user chooses **their
own penhmain**, **PENHAN of ARGUS on the processors** (several processes at
once) or **PENHAN of ARGUS on an NVIDIA graphics card**. Its penhmat
generates the `.mat` files of those who have no penhan of their own. The
sources of ARGUS (this repository) never include PENELOPE or penhan. Since
0.23.1 (ADR-037) ARGUS examines each computer (its processors, its NVIDIA
card and a short test of PENHAN on them) and chooses the card or the
processors for it; PENHAN carries code made for every NVIDIA generation from
the GTX 10xx to the RTX 50xx.

## Status

Version 0.23.3:

* phases F0 to F8;
* the executables for Windows and Linux (no need to install Python), with
  PENHAN 2026.6 inside (ADR-036, ADR-039; no more macOS packages from 0.23.0),
  prepared for each computer (ADR-037);
* the complete `.in`;
* the complete editor;
* the “Complex geometries (PenGeomJar)” tab, with the PenGeomJar format;
* detectors with common shapes, and detector cells;
* seventeen bug reviews and a second pass (the thirteenth, of the “.in” tab, the extended sources
  and the shower viewer, the fourteenth, of everything again, of the
  Terminal with the real penhmain on Linux and on Windows with WSL, and of the
  tests on Windows, both by a different model from the one that writes
  ARGUS, the fifteenth, of everything again, by the same model in a
  session of its own, the sixteenth, with random `.in` files run with the
  real penhmain, and the last one, of everything again with PENHAN 2026.5, by
  another model: ADR-031 to ADR-035 and ADR-038);
* the CT importer, with the tissues split by density when the penhmain that
  will run them needs it (PENHAN 2026.6 does not: ADR-039);
* the simulation folder;
* the `.mat` files generated with the user's penhmat (from the PENELOPE
  material list, which is searched while typing, from each user's custom
  materials or with a custom composition), or the `.mat` files the user
  already has, copied to the folder of the `.in` (ADR-034);
* the penhmain results: viewing and analyzing them;
* parallel simulations and campaigns;
* running penhmain inside ARGUS (ADR-028): without a window, with its
  Terminal (the output, the time left as a countdown, “Stop penhmain”), the
  choice of stopping it or letting it keep simulating when ARGUS is closed
  (ARGUS finds it again when it is opened), and the parallel runs launched by
  ARGUS, J at a time, combined with penhmain-sum;
* several cases and simulations in tabs (ADR-029): a tab for each case in
  the main window and for each simulation in the simulation window, several
  of them simulating at once, and the session: the files of the last session
  are offered when ARGUS is opened, and reopened without asking (with the
  Terminal of each simulation) when a simulation kept running;
* the “.in” tab and the creator of a new `.in` (ADR-030): the whole `.in` as
  text and as forms, section by section in the order of penhmain, with the
  help of each keyword, a checklist of what it needs, and File → “New .in…”
  (for a geometry or from scratch), in PenGUIn's spirit but with the forms of
  ARGUS;
* the showers in 3D, with the exact shower of each track;
* the interface in English, with the nomenclature of the penhan, PENELOPE and
  PENGEOM manuals (ADR-027). The files and folders that ARGUS writes have
  English names too (`materials.txt`, `showers`, `previous-…`…); those written
  by earlier versions under their former names are still read.

| Component | Status |
|---|---|
| `.geo` reader faithful to GEOMIN (PENGEOM 2024), with the `IRETRN` error codes | done |
| `.geo` writer: without changes it rewrites byte for byte; with changes it regenerates in PENGEOM format | done |
| Compiler that reproduces the internal tables of GEOMIN (surfaces, module tree, clones, `INCLUDE`, `CTBOX`, enclosure, duplicate surfaces) | done, bit-for-bit identical to PENGEOM in the 43 geometries of the corpus |
| Vectorized `LOCATE` (which body is at each point) | done, identical to PENGEOM (random points and points on surfaces) |
| 2D slice viewer with the body tree and properties | done |
| Reading and writing the `.in` (keyword order, free format, body labels) | done, verified against the real reader of penhmain 2025 |
| Source in the slice: point or extended (box and active bodies), emission arrows (pencil beam, cone, isotropic, θ-φ window) and dose grid | done |
| Source editing: by dragging in the slice or in the “Source” panel, with undo and saving (`.bak` copy) | done |
| New `.in` for a geometry | done |
| 3D viewer: ray tracing of the quadric surfaces on the GPU (OpenGL 4.1, Intel UHD) or on the CPU, with the source, clipping, transparency and selection | done, verified against `STEP` of PENGEOM |
| Geometry editor: material, name, surfaces and modules; adding spheres, cylinders, boxes and slabs; deleting bodies; undo and save (`.geo.bak`) | done, verified with real PENGEOM |
| Modules: creating them, attaching them face to face, moving them and converting bodies into modules | done, verified with real PENGEOM |
| Complete editor: new geometry from scratch; rotating and moving modules and clones with the mouse (2D slice) or about their center; duplicating (independent copies or `CLONE` clones); wrapping bodies in a new module (“Wrap in a module…”); user labels; side pointers of the surfaces; adding or removing surfaces (planes and implicit quadrics); coefficients of the implicit form | done, verified with real PENGEOM (identical tables and `LOCATE` in more than 2,200 random edits) |
| The `.in` follows the geometry: when PENGEOM renumbers the bodies (or when labels are changed or bodies are deleted), the references of the `.in` are updated in the same undo step | done, verified with the real PMRDR |
| Overlap search (bodies that share volume without one being a limiting body of the other, daughters that stick out of their module), which PENGEOM does not check | done |
| Named materials (the `.mat` file of each `MFNAME` and a description), view colors and `materials.txt` | done |
| The whole `.in` in forms (“Simulation” panel): simulation parameters of the materials, `PARINP`, local parameters of the bodies, fields, variance reduction, emerging particles, detectors, dose grid, external process and job properties | done, verified against the real reader of penhmain 2025 |
| Spectrum editor (`SPECTR`/`SLINES`) with the plot of what penhmain will sample; spectra from a file (ARGUS format, tables, lines of another `.in` or a penhmain spectrum) with a preview and regrouped to 250 rows | done, verified with the counters of real dump files |
| penhmain checks (PMRDR) of all the sections, with their `IRETRN`, and of the `RESUME`/`DUMPTO` dump files | done, verified against the real PMRDR (probe `argus_simprobe`) |
| Bug review of 0.7 (ADR-008): interrupted drags, typed values not confirmed, the mouse wheel over fields, Numba on Windows without TBB or OpenMP, more than 248 daughters in a module, commas in numeric fields, “…” in comments, changes that affected other bodies, thin slabs, spreadsheets in Spanish | done, each bug with its test |
| Importing a CT (DICOM) as a voxel box (`CTBOX`): axial, coronal, sagittal and oblique series and “enhanced” CTs; crop, voxel size (volume average), HU → material and density calibration (Schneider 2000, 5 tissues with 17 ENDF isotopes by default; editable; own curve in CSV), placement and `.ct` in the PENGEOM format, with the materials in the `.in` and the `penhmat` steps in `materials.txt` (ADR-009) | done, verified with real PENGEOM (`CTLOCATE`: same voxel, material and density) |
| CT voxels in the 2D slices (color of the material, lighter the denser) and in 3D (GPU and CPU, with hidden or translucent materials and clipping) | done, the GPU verified against the CPU |
| Preparing the simulation folder: copies the `.in`, the geometry and its `INCLUDE` files, the `.ct`, the `.mat` files, the ENDF files they list, the files of a radioactive source or of input phase-space files, `EPROF`, `RESUME` and the penhmain executable; it never overwrites | done |
| Bug review of 0.8 (ADR-010): the CT with the editor (modules that contain it, `PARINP`, material 9999, deleting it), real DICOM series (localizers, duplicates, padding outside the field of view, a single slice), exact “Same as the CT”, curves from spreadsheets, complete penhmat steps with the mean density of the voxels, writes that are never left half-done, the simulation folder (never overwrites, not even with race conditions; cancelling; absolute paths; DLLs; phase-space files), orthographic view and slices on voxel planes, half-typed values in the panels, `Inf`/`NaN`, numbers with a decimal point on a Spanish-language system | done, each bug with its test; real penhmat and penhmain |
| Third review (ADR-011): reading as gfortran does (stray carriage returns, repetitions, also between different types, A20 names, SRNUCL, `PARINP`, null values, decimal comma), `INCLUDE` and `.ct` in the folder of the `.in` (also the imported `.ct` and when the `.in` is saved in another folder), references to bodies as PMRDR does (0 and blank labels), saving the `.geo` and the `.in` together or neither, a warning about `.in` files that would name other bodies (also other `.in` files of the folder), changes made by another program and “Reload” of what has changed, moving modules that share surfaces, adding bodies that surround others or outside the enclosure, clones, thin slabs, hidden bodies and selection after editing, shortcuts, interrupted drags, unexpected errors in a log (`argus_errors.log`) | done, each bug with its test; probes compiled with `-Os` like penhmain |
| CT and CTTRACK (ADR-011): on import, each tissue is split into several materials by density (same composition, mean density of its voxels) with the free materials of the `.in`, and the remaining range error is estimated; Options → “My penhmain has CTTRACK fixed (DEE = EORIG − E)” turns it off. Mean excitation energy with a general rule (Bragg with condensed-phase values from ICRU 37 and water at 78 eV) | done; in three real chest CTs, p95 of the error from 13–26 mm to 2–4 mm |
| Detectors (ADR-012): square, rectangle, circle, triangle, pentagon and hexagon with their height, and in the `.in`, in the same undo step, their penhmain detector (energy-deposition or impact, a new one or one that already exists), with the limits of penhmain (5 detectors of each type, 100 or 50 bodies) | done, verified with real PENGEOM and penhmain |
| Detector cells (ADR-012): a box filled with identical detectors in rows, columns and layers (in a grid, in a honeycomb, staggered...), with gap, wall and materials; one or more penhmain detectors (the whole cell, per row, column or layer, or one per detector); it organizes itself in modules to respect the PENGEOM limits and writes a single surface per plane | done, verified with `STEP` and `LOCATE` of real PENGEOM in 235 cells and with real penhmain |
| Fourth review (ADR-012): different surfaces on the same plane between a module and a daughter (`STEP` may not see the wall; there is a warning, and “Wrap in a module…” leaves 1e-5 cm), more than 248 surfaces in an element of the top level, radioactive source and `EPROF` as PMRDR reads them, output files, column 127, large dump files, cancelling a CT import halfway, editor dialogs that test the change before closing, menus and dialogs that stayed in memory, `Ctrl+Y`, numbers such as “1e3” and “1.000,5” | done, each bug with its test |
| The user's penhan programs (ADR-013): Options → “penhan programs (penhmat and penhmain)…” (penhan folder, penhmat and penhmain, or “Not needed: I generate the .mat files myself”); Windows, Linux or macOS executables recognized by their content, and the Linux ones on Windows with WSL; “Generate .mat and ENDF…” generates with the user's penhmat the missing `.mat` files (materials of the PENELOPE list, those with a custom composition and the tissues of the CT) and copies the ENDF files they need to the folder where the simulation runs, never replacing a file | done, verified with the real penhmat (Linux); WSL untested on Windows |
| penhmain results (ADR-014): a window with all the outputs, recognized by their content (curves, maps, summary, particle tracks, phase-space file, material data); it updates itself while penhmain simulates; units and normalization (Gy, per particle or per decay, for N particles or an activity); exporting figures (PDF, SVG, PNG) and data (CSV) | done, verified with real penhmain and penhmain-sum |
| Analysis (ADR-014): measurements on curves and profiles with their uncertainty (Bragg peak, depth dose, profiles, spectra, DVH), comparison with other simulations and with measurements (difference, ratio, χ², 1D and 2D gamma index), mean dose per body, dose-volume histograms per body and per CT tissue, spectrometry like mcdet (detector resolution, energy windows, conversion coefficients) | done |
| Results on the geometry (ADR-014): the dose map with isolines on the 2D slices, profiles along any line of the slice and the `LTRACK` particle tracks in 2D and 3D | done |
| Which outputs the `.in` requests (ADR-014): by goals (3D dose, spectrum, fluence, phase-space file, deposited energy, angles, particle tracks, following the simulation), with the rules of penhmain | done |
| Parallel simulations and campaigns (ADR-014): folders with independent seeds (like MultiRuns), variants that change one or two parameters, commands to launch them on Windows, Linux, macOS and WSL, and the results window, which follows them, combines them and compares the variants (a measurement against the parameter, with its fit) | done, verified with real penhmain and penhmain-sum (Linux); WSL untested on Windows |
| Fifth review (ADR-016), with an environment equal to that of the PC (Python 3.12, numpy 2.5, matplotlib 3.11) and the 87 result folders of `SOBP`: different cases in one folder are no longer combined as replicas (it is checked that they are the same case with different seeds), renamed copies of a result, means of the summary as penhmain-sum computes them, half-written files in a dump, results per body with a geometry changed after simulating, exact gamma in 1D and 2D, an extended source whose box does not touch the active bodies (penhmain would never finish), the exact energy of the SOBP when importing `psource.dat`, campaigns that did not change what they said, relaunching a batch on top of its results, Windows paths (spaces, parentheses, network) | done, each bug with its test |
| Running penhmain (ADR-017): “Run penhmain…” (F9) copies the chosen penhmain to the folder of the `.in` (without replacing another one without asking) and whatever is missing (ENDF…), keeps the previous results in `previous-…`, does not run with errors in the `.in`, opens a terminal with `penhmain < case.in` (on Windows, the Linux one with WSL or the Windows console; Linux; macOS) and the results window, which follows it | done, verified with the real penhmain (Linux); WSL untested on Windows |
| Showers (ADR-017): the first showers (1,000 by default) simulated with the same penhmain as the simulation, in parallel runs of 50 (what penhmain keeps), the first one identical to the simulation; also with a radioactive source (`SRNUCL`) or a phase-space file (`IPSFN`); reconstruction of each shower (mother, generation, flight time); 3D viewer on the translucent geometry (GPU or CPU), showers, particles, colors, animation in the real flight time, and export to PNG, MP4 and GIF | done, verified with the real penhmain (electrons, photons, protons, Co-60 and phase-space files) |
| The exact shower of each track (ADR-017, 0.13.2): nothing is guessed; when the `.trk` files do not say it (above all with a point radioactive source), the same run is repeated with the same seeds, stopping after b showers (“cut runs”: their `.trk` files are the exact beginning of those of the whole run); the “Particle tracks” view of the simulation also separates what penhmain joins together | done, compared with a penhmain that writes the shower of each track: 11,574 of 11,574 in 10 cases (point and extended Co-60, in matter and in void, I-125, phase-space files, electron, photon and proton beams) |
| Materials with a custom composition (ADR-018, 0.14.0): besides a material of the PENELOPE list (penhmat option 2), the composition given to it (option 1): chemical formula or elements with their amounts (atoms per molecule or mass fraction), density and mean excitation energy (ARGUS rule, the one PENELOPE calculates or another value); it is saved in the `.in` next to its `MFNAME` (comments that penhmain skips), “Generate .mat and ENDF…” uses it, `materials.txt` gives the answers, and there is a warning if the existing `.mat` does not have it | done, verified with the real penhmat: elements, proportions, density and I identical in 9 compositions |
| The terminal when running (ADR-018, 0.14.0): the simulation is seen as it runs in the terminal of each system; on Windows you choose the Linux terminal (WSL) or the Windows console: a Linux penhmain, in the Linux one; a Windows one, in either (in the Linux one, WSL runs it and the output is also kept in `penhmain.out`) | done; WSL untested on Windows. Since 0.19.0 penhmain runs without a window and is seen in the Terminal of ARGUS (ADR-028) |
| “Job properties” (ADR-018, 0.14.0): “Primary particles” (`NSIMSH`), the allotted time with units (s, min, h, days, weeks; up to 10⁹ s) and, when running, “Showers”: the first ones, followed to view them in 3D (the showers, at most 1,000) | done |
| “Complex geometries (PenGeomJar)” (ADR-019, 0.15.0): a tab with the format of the PenGeomJar “Edition Tabs” (Surface, Surface (implicit), Body, Module, Clone, Include and CT, with Delete, Modify, New, Add/Duplicate and Cancel, Relabel and Manual edit) next to the text of the `.geo` and the geometry in 2D and 3D, which is shown in real time (also what is being typed, before it is applied); each change, one undo step, only if PENGEOM would accept it | done, verified with real PENGEOM (identical tables and `LOCATE` after chains of random changes); Modify without changes leaves the file byte for byte the same in the whole corpus |
| Seventh review (ADR-019, 0.15.1): the “Complex geometries (PenGeomJar)” tab (the bodies of a file included twice or with `INCLUDE*`, Relabel and moving blocks that would change the geometry, values and names that were rewritten without being touched, Manual edit against edits made elsewhere and against “Keep editing”, what was typed and not applied being lost without asking, the lines of the `.in` that are removed when rewriting or deleting, PARINP without a `.in`, the File Viewer as in PenGeomJar, tables, shortcuts and messages, and the speed in geometries of thousands of lines) | done, each bug with its test (58, 45 of which fail with 0.15.0); real PENGEOM |
| Materials (ADR-020, 0.16.0): the material field drops down the 280 of the PENELOPE list and narrows them while typing (in English or Spanish, without accents, by number or symbol), with the name of the list in the `.in` (“Water, liquid (PENELOPE 278)” since 0.18.0; the Spanish names written by 0.16–0.17 are still recognized); each user's **custom materials** (in their data folder: saving, editing, duplicating to vary an alloy, deleting, exporting and importing them); **“Assign materials…”** for those of a `.in` that ARGUS does not identify (with what the file name suggests, already proposed); and a fix for the bug when switching from “From the PENELOPE list” to “Custom composition” and back | done, with its tests (46) |
| ENDF files and texts (ADR-020, 0.16.0): the ENDF folder is chosen in “penhan programs” (by default, `database/ENDF_data`) and from “Generate .mat and ENDF…” if they are missing; they are copied from it to where the simulation runs (also for the showers, the parallel simulations and the simulation folder). “Particle tracks” (`LTRACK`: the first showers of the simulation in its `.trk` files; penhmain writes one more, at most 51) and “Showers” (the showers to view in 3D, in runs of as many as the penhmain keeps, 50 if it has not been changed), explained where they are chosen | done |
| The shower viewer, faster without changing anything of what is seen (ADR-020, 0.16.0): opening 1,000 showers of 10 MeV electrons (541,217 segments) goes from 8–11 s to 1.4 s (opening them again, 0.3 s); rotating does not go through the data; each point is uploaded once to the GPU; only the segments of what is seen go to the GPU; the particles in flight of each frame of the animation, 6 times faster | done, the same images pixel for pixel (19 states, with and without GPU) and the same data in the whole corpus (62 shower simulations and 340 folders with `.trk` files) |
| The extended source in a body (ADR-020, 0.16.1): with the right button, in the slice or in 3D, “Extended source in” a body, its part of the organ (one lung) or the whole organ (both; the bodies with the same description and material, like the seven “BODY LUNGS” pieces of the phantoms): the box just around them (their exact box, in round numbers), with those bodies as the active bodies, so that particles are emitted only from them; when adding a body that the box does not cover entirely, the box is fitted; the “Source” panel warns if the box cuts any active body and fits it with one click | done, checked with Rafael's penhmain in all the organs of the adult phantom (before, in the lung, particles came from 45% of it; now from all of what was chosen and only from there, uniformly) |
| Eighth review (ADR-020, 0.16.2): the box of the extended source with LOCATE, as penhmain samples (with rays, in the pediatric phantoms, boxes of meters came out, or boxes that left out part of the organ), and the limit of 200 active bodies; the proton showers without cut runs (a slow alpha that does not move in its first steps no longer passes for the mother of its sisters) and their signature not depending on where the ENDF files are; the radioactive source asks for the ENDF files only if the nucleide emits alphas of more than 100 keV; the ENDF folder follows the database and the files are found with other capitalization; the proposed `.mat` is never that of another material already in the folder; Enter does not choose the first row of the list; the custom materials keep what this version does not understand and what another open ARGUS saved; proposals with chemical formulas, codes and units; “Custom composition…” inside “Assign materials” in the same undo step; the shower viewer safe between threads. In a second pass (reviewers of the changes and a monkey test): the box of bodies far from the scene or sticking out of it, and of thin ends, the menu of organs with many pieces at once, the signature of the 0.16.0–0.16.1 shower simulations with radioactive sources without alphas, the runs with the penhmain that replaces the one in the folder, two custom compositions with the same `.mat` when assigning, the library written by hand or by another version (infinite Z, what it does not understand, changes of the same size, permissions when exporting), the `.mat` of another material with an unidentified name, and the texts | done, each bug with its test; the proton showers of case 2, exact without cut runs and against the showers of the simulation itself; the source box against LOCATE in the 789 bodies of the six ORNL phantoms |
| Ninth review, of the whole of ARGUS (ADR-021, 0.16.3): results (the material of the CT in `geometry.rep`, the initialization that does not count in TIME, the measurements without multiplying by N, the Bragg peak in both directions, the exact energy of the source, the CSV); the CT (void voxels when averaging, the materials of the `.in` that it reuses, the dialog and the Excel curves); the editor (a clone of a clone, converting into a module and wrapping with an INCLUDE*, the labels with their four columns, the PARINP warnings when duplicating); the `.in` (names with a leading blank or with accented letters that penhmain would not find, SRNUCL without a name, stop messages, a source that cannot be read is not edited, the spectrum editor, checking a body without rewriting the others); running on Windows with WSL (an old PID is not killed, two sessions, edited scripts, WSL outside the interface thread, `combine.bat`, the results subfolder, penhmat), and the window (“Reload” only what changed, “Manual edit” with the `.in` kept in step, what was typed in the complex tab, errors when saving) | done, each of the 51 bugs with its test (113 new); the editor against real PENGEOM (54 random chains, 0 problems) |
| Dose grid and outputs to request (ADR-017): the outputs dialog stays open, each output with its editor; the grid by voxel size (with the limits of penhmain), the voxels in the slice and in 3D, and stretching or moving the grid with the mouse in 2D and 3D without changing the voxel | done |
| Sixth review (ADR-017, 0.13.1): the showers (repeated seeds, NPSHOW, radioactive sources and phase-space files, runs that die or continue from another session), the viewer (without GPU, exporting, shower numbers), “Run penhmain…” (Windows console, empty dump files, cancelled or failed copies, the same penhmain for the showers, the `.bat` with accented characters), the grid (undo, drags, `RESUME` with another grid, “Follow the simulation”, the grid on the surface) and the texts | done, each bug with its test; real penhmain |
| Small screens (ADR-017): with the screen at 125% or 150% (a 1920 × 1080 laptop at 150% has 1280 × 720 points) the windows and dialogs fit: rows of controls continue on another line if they do not fit, and the initial size does not exceed the free space of the screen | done, with a test that simulates that screen |
| Executables (ADR-022, 0.17.0): Windows (installer; by default only for the user, without administrator rights), macOS (`.dmg`, Apple Silicon and Intel) and Linux (`.tar.gz`), without installing Python or uv; with PyInstaller and the versions of `uv.lock`; `ARGUS --check` opens ARGUS without asking anything, tests Numba, the window with a geometry, reading a CT, the plots (PNG, PDF, SVG, EPS...), GIFs, video and OpenGL, and writes a report; packages with a password if wanted (installer with encrypted files, encrypted `.dmg` and `.7z`); the GitHub workflow that builds and publishes the four packages, and the check that the repository has no PENELOPE, PenGeomJar or DICOM sources or compiled files | done: Windows and Linux built and checked here (Windows with Wine: the executable, the installer and the one with a password); the four built, checked and published on GitHub (0.17.0, 2026-10-18) |
| The drop-down, the 3D view and “Showers” (ADR-023, 0.17.1): without the penhan folder (the executable without “penhan programs” set up), the material drop-down uses the PENELOPE list that comes with ARGUS (the same one); in 3D, the wheel zooms towards what is under the cursor (a surface or a track) without overshooting, and the view rotates about what you grab and pans at its scale: small things are not lost; “Showers”, a single number (from 1 to 1,000) without runs or folders, and “Particle tracks” (`LTRACK`) is no longer chosen separately; “Save” no longer loses the name of a material just typed with its list dropped down | done, with its tests; still to be tested on Windows (with GPU) |
| Tenth review, random bug search (ADR-024, 0.17.2): with real PENGEOM and PMRDR (1,407 mutated `.geo` files, 1,297 generated `.in` files, random editor chains), damaged files (about 16,000 results, dump files, spectra, libraries, DICOM, `.ct`), a monkey test of the window and the 3D navigation: the GEOMIN errors without END, with a missing PARINP and in the first element; “Delete…” no longer leaves a module alone with a daughter that sticks out; formulas with non-ASCII characters, meaningless headers, PixelSpacing 0, a NUL in the dump file, spectra that overflow or go backwards and a huge GRIDR are reported instead of failing; “Run penhmain…” also saves the geometry; the editor dialogs stop their check when they close; in “Job properties”, the seeds that RANECU accepts and the fields that can be emptied; in 3D only what is drawn is picked | done, each of the 21 bugs with its test (49 new; except three controls, all of them fail with the code of 0.17.1) |
| Eleventh review: PENGEOM, the showers and the voxels (ADR-025, 0.17.3): with real PENGEOM, PMRDR and penhmain (1,900 random geometries, 23 shower simulations against the ground truth, 1,366 CT series, 51 simulated dose grids): the exact box of each body and module, derived from its surfaces (wrapping, duplicating, the extended source and the scene no longer lose thin or rotated parts); the 3D view does not go into what sticks out of a root module; with a phase-space file, the showers by groups of the file (the requested showers, none of them empty, each run with its piece) and its lines as penhmain reads them (136 characters; if it cannot read any, 3117); without GPU, the tracks are drawn once per frame; damaged points, orphan cut runs, copies without dates and shower simulations without `.trk` files; the 3D clipping on a face or on a voxel plane, without speckling; the voxel of CTLOCATE on the planes between voxels; names and `.ct` as PENGEOM reads them; the crop and the memory when importing a CT, and micro-CTs; the dose grid with tiny voxels, with RESUME and when it is moved in 3D | done, each of the 33 bugs with its test (66 new; except seven controls, all of them fail with the code of 0.17.2) |
| Twelfth review: the penhmain dump files (ADR-026, 0.17.4): RESUME, DUMPTO and DUMPP against the real penhmain and penhmain-sum (16 real dump files, 31 changes with RESUME, 14 damaged ones): what penhmain will do with the dump file is decided in a single place, and the messages, “Run penhmain…”, “Job properties” and the views say it the same way (from scratch, continues, already finished with the time at 0, stops, or would destroy another file); RESUME or DUMPTO with the name of another file (a `.mat`, the geometry, the `.in`) no longer lets penhmain replace it; with a detector that writes a phase-space file (IPSF 1), penhmain 2025 cannot resume without losing what was simulated: this is said beforehand, with how to avoid it; the input phase-space files, IDCUT, the ages, ADKPAR and the names of the files that penhmain takes from the dump file; dump files without “*** END ***” that are valid, and damaged counters that are not; the `argus-run.*` script of “Run penhmain…” after an IRETRN, and `combine.*` when penhmain-sum fails; the folder that resumes and has not dumped yet, the remaining time with TIME, the fractions combined as penhmain-sum does, the showers without dump files, and the texts of “Job properties” and “Follow the simulation” | done, each of the 42 bugs with its test (92 new, eight with the real penhmain; except seven controls, all of them fail with the code of 0.17.3) |
| The interface in English (ADR-027, 0.18.0): every text with the nomenclature of the penhan, PENELOPE and PENGEOM manuals (`docs/terminology.md`), numbers with a decimal point, English names for the files that ARGUS writes (the former ones are still read), and the installers and packages in English | done, with the tests updated to the English texts and new ones that read the folders and files of 0.17 |
| Running inside ARGUS (ADR-028, 0.19.0): penhmain without a window (on Windows a Linux penhmain with WSL, hidden), its output in the **Terminal** of the results window with the elapsed time, the **time left** (the smaller of what is left of TIME and of reaching NSIMSH at the speed between reports; it counts down between them) and “Stop penhmain”; before running, **stop it or keep it simulating in the background** when ARGUS is closed (asked again when closing; when ARGUS is opened it shows those that kept running or ended meanwhile); the parallel runs and campaigns **run by ARGUS**, J at a time, combined with penhmain-sum when they end | done, with fake penhmains and the real one (Linux); Windows checked with a fake process and, since 0.22.1, with the real penhmain and WSL (starting it without a window, following it, stopping it, and keeping it simulating after the process that launched it ends: ADR-032) |
| The “.in” tab and the creator (ADR-030, 0.21.0): the `.in` as **text** (numbered, keywords in color, problems marked; a click opens the section of the line and shows the **help of its keyword**; “Edit the text” writes in it, checked while writing, one undo step) and as **sections** in the order of penhmain (each folded to a line with what it says, its forms when opened; a search finds a keyword or a setting), with the **checklist** of what it needs and the geometry beside it; the title and the geometry file (GEOMFN) can be changed; File → **“New .in…”** (`Ctrl+N`): for the geometry of the tab, a `.geo` file, a new geometry or none yet (it is chosen later and the `.in` gets its materials and PARINP) | done, with its tests (a `.in` made from scratch is read and run by the real penhmain) |
| Tabs and session (ADR-029, 0.20.0): a **tab for each case** in the main window (each one with its unsaved changes, its undo, its slice and its 3D camera; “Open…” goes to its tab or a new one; `Ctrl+T`, `Ctrl+W`, `Ctrl+Tab`) and a **tab for each simulation** in the simulation window (each one with what was chosen in it; “●” while penhmain runs), so several cases can simulate at once; the **session**: when ARGUS is opened it offers the files of the last session, and reopens them without asking, with each simulation in its tab and its Terminal, when a simulation kept running or ended while it was closed | done, with its tests |
| Thirteenth review: the “.in” tab, the extended sources and the shower viewer (ADR-031, 0.22.0): a new `.in` with a radioactive source lacked its `SRNUCL` (IRETRN 3003) and now asks for the nuclide, from the penhan database; a `.in` from scratch could not get its geometry from the Geometry section (disabled); “Run” refused a nuclide it was going to copy; messages that pointed to the read-only “.in text” panel; a source energy below 50 eV; EABS above the energy of a low-energy source; the slice cut when the views go to the “.in” tab; the tab reopened when a file of the session is gone. New: the polarization of the photons (`SGPOL`), the **emission of an extended source drawn where it emits** (marks in the slice, a cloud of sampled points in 3D) with its **emitting volume** and what the sampling costs penhmain, and in the shower viewer the **card of a track** (pointing at it) and “Show only shower N” (right button) | done, with 18 new tests |
| Fourteenth review: everything again, the Terminal and the tests on Windows (ADR-032, 0.22.1): static analysis, the two fuzzers against the real penhmain and PENGEOM, a random-action test of the whole window, the Terminal with the real penhmain through the window on Linux (one run, “Stop penhmain”, RESUME, closing ARGUS with “keep” and with “stop”, two simulations at once, runs in parallel combined with penhmain-sum, crashes and errors) and the code under it on Windows with WSL, and the whole test suite on Windows for the first time. Wrong: closing ARGUS with “Stop penhmain and close” made the next start say “penhmain finished while ARGUS was closed” and reopen the session with its Terminal; that message said “finished” of a run that had stopped or failed; “Time left: unknown until the first report” under “Finished” while penhmain wrote its last files; the speed as “4844.16 per second”; two notations in one column of the summary; a Qt warning about the toolbar of the 3D view; **reading a CT took twenty times longer on Windows** (8.8 s for 34 MB; now 1.2 s); and 21 tests that failed on Windows because of how they were written (line ends, `/tmp`, the font of the tests, a penhan installed next to ARGUS) | done, with 8 new tests; on Windows the window itself driven by hand, a `penhmain.exe` and the runs in parallel are not verified |
| Fifteenth review: everything again (ADR-033, 0.22.2): the whole test suite with the real penhmain, penhmain-sum and the probes, the two fuzzers with new seeds (270 chains of random edits read by the real PENGEOM, 2,422 random `.in` files read by the reading subroutines of `penhmain.f`, all read the same), static analysis, and the analysis of the results read against `penhmain.f` and the real cases of `Pruebas_ARGUS`. Wrong: the **measurements of a depth dose of photons or electrons whose beam goes towards −z** (R90, R80, R50, Rp, PDD at 10 and 20 cm) were looked for towards +z, at the entrance (R90 = −0.8 cm and no R50 instead of −2.6 and −3.6 cm); now the direction of the beam is taken from the source of the `.in` (SCONE, SRECTA), also for the Bragg peak and in the campaigns, and without it from the shape of the curve | done, with 6 new tests |
| The `.mat` files the user already has, the positrons of the showers and a second pass (ADR-034, 0.22.3): wherever a material is chosen (the Materials panel, the dialog of a material, “Assign materials…”, the “.in” tab) ARGUS offers to **generate its `.mat` with penhmat or to use one the user already has**: it is copied to the folder of the `.in` (never replacing a different file: “aire2.mat” if needed; at most 20 characters), its ENDF files next to it come with it, the material takes the name of its header, in one undoable step; a `.mat` of a PENELOPE before 2018 is refused, and one already in the folder is now reported (penhmain stops with “Corrupt material data file”, IRETRN 1009). The **positrons** of the showers of 10 MeV electrons in water: not an error (penhmain makes one every ~790 showers; with the real penhmain one appeared in 2,400 showers and ARGUS drew it); the shower view now shows “positrons (0)” and says how many penhmain makes. Cleaner Materials panel. Second pass: the geometry of the whole corpus against the real PENGEOM without differences, 2,407 random `.in` files read the same as by penhmain, 100 chains of random edits with deletions read by the real PENGEOM (only the known nanometre shells of `onion`) | done, with 15 new tests |
| Sixteenth review: random `.in` files run with the real penhmain (ADR-035, 0.22.4): a new differential oracle runs random variants of the test cases with the real penhmain and compares how it ends (`*** END ***`, an IRETRN, a crash, a hang) with what ARGUS predicts. 500 variants of electrons, 300 of photons and the proton example of penhan (MSIMPH, MSIMPN, EPROF, PARINP). Four things ARGUS did not see coming: an **electric field that accelerates the particles above the energy of the tables** (penhmain stops with “START. E out of range”, IRETRN 1201, or crashes: now a warning, with how to leave room: a spectrum whose last energy is the highest one reachable); **a source below the absorption energies of every material** (“The energy interval is too narrow.”, IRETRN 1004; protons of exactly 100 keV, IRETRN 40005: now errors, before ARGUS only said that the primaries are absorbed); **RSEED 0 0**, with which the random-number generator always gives the same number and penhmain hangs (now an error; it was a warning); and the message of an empty NBE window, which suggested that penhmain would stop (it runs and writes a useless spectrum). The oracle stays as `tools/run_oracle.py` (`CASE.in --out DIR --n N --penhmain EXE`): it copies the files of the case to each variant, never linking them, so that penhmain never writes in the folder of the case | done, with 10 new tests |
| PENHAN of ARGUS (ADR-036, 0.23.0): Rafael's improved penhan, **PENHAN 2026.5**, ships with ARGUS, already compiled (its static programs as they were validated, identified by the SHA-256 of its package in `packaging/penhan.lock`), in `penhan` next to ARGUS: penhmain, penhmat, penhmain-sum, the two programs for NVIDIA cards and its database. “Run penhmain” chooses **your penhmain** (copied to the folder, as before), **PENHAN of ARGUS on the processors** (“Processes: N of M”, `-j N`, one processor left free) or **on the NVIDIA graphics card** (fast or exact; which card, and why a case cannot run on it yet: penhmain then simulates on the CPU). PENHAN of ARGUS runs in its place with its database (nothing copied: ENDF and `.nuc` files are read from it); the Terminal follows its parallel progress lines and the card; “Stop” first asks it to end in order (`penhmain.stop`: it writes its results); RESUME continues a parallel run with its processes; its penhmat generates `.mat` files (in a temporary folder: its database may be read-only); the showers in 3D use it too; more than 30 isotopes do not stop it. Packages: `construir.py --penhan` (Windows `.zip` or Linux `.run`, checked against the lock), a checked component of the Windows installer, `ARGUS/penhan` in the Linux `.tar.gz`, `ARGUS --check` runs it; macOS packages dropped (Rafael, 14-12-2026); the workflow takes PENHAN from a private repository; `revisar_repo.py` keeps it out of the public one | done, with 34 new tests (6 with the real PENHAN 2026.5 of Linux: parallel run stopped in order, RESUME in parallel, GPU falling back to the CPU, penhmat, showers, the package); Windows installer and GPU untested here |
| PENHAN of ARGUS for each computer (ADR-037, 0.23.1): Rafael asked for PENHAN to be installed “compiled and optimised” for each computer — a GTX 1060 or an RTX 5060, or a good processor without NVIDIA. Measured: compiled here with PENHAN's options or `-march=native` it gives the same 18 files byte for byte and the same speed (423 against 425 showers/s); without its options, about 4 % more and different results; `-O3 -march=native` crashes. Its GPU programs (read from their fat binaries) already carry code made for 6.1, 7.0, 7.5, 8.0, 8.6, 8.9 and 12.0 (GTX 10xx to RTX 50xx) and PTX 9.0 for later cards. So ARGUS does not compile it: it examines the computer (`argus/penhan/machine.py`: processor, processors, NVIDIA cards and whether PENHAN has code for each, a 1.5-s test on the processors and one on the card) and saves it in `penhan-equipo.json`; the Windows installer runs `ARGUS --equipo` at the end and ARGUS does it again in the background when PENHAN, the processor, the cards or the driver change (on Linux, at the first start). The Run window shows it and, the first time, chooses the card when its test ran there and the processors (all but one) otherwise, or when the case cannot run on the card. `construir.py` refuses GPU programs built for one card only; `--check` says which cards they cover | done, with 22 new tests (2 with the real PENHAN 2026.5 of Linux); the installer step and a real card untested here; Rafael chose not to compile on each computer (14-12-2026) |
| Review of everything with PENHAN 2026.5 (ADR-038, 0.23.2): what ARGUS says before and after running had never been compared with the rules of the PENHAN it ships. Corrected: **`PENHAN_JOBS`** in the environment (“1 process” used several; the user's own PENHAN 2026.5 failed at once); with **several processes**, `RSEED` and `RESUME` do not do what the `.in` says, and ARGUS now says it and offers to keep the results; **`MFNAME @N`** (materials that PENHAN generates) can be run, also in the showers in 3D; names of more than 20 characters are an error; the ENDF files and isotopes that PENHAN reads from its database are not errors in the main window; **batches and campaigns** run with the penhmain of ARGUS when the user has none, and with protons whose ENDF files are in the database; **“Stop”** no longer kills PENHAN while it writes its results; the **results window** follows a run with several processes, says when it was asked to end early and when a process failed, and takes the `.in` that was run | done, with 33 new tests (3 with the real PENHAN 2026.5 of Linux) |
| PENHAN 2026.6, with the dose in CTs corrected (ADR-039, 0.23.3): Rafael asked for the fault that 0.23.2 left open to be solved “everywhere”. Corrected in PENHAN itself: inside a CT, the **energy lost by charged particles** is taken with the density of each voxel (CTTRACK used that of the `.mat`: 187 MeV deposited by each 150-MeV proton in water of 1.3 g/cm³, 76 MeV in water of 0.5), also with electric and magnetic fields; the **times of flight** (`IDAGEF`) are no longer twice the real ones; the **impact detectors** count what leaves the CT. ARGUS ships PENHAN 2026.6, takes from its version whether the warnings are needed (the user's own penhmain and earlier PENHANs still have them), warns about the other two faults, and does not split the tissues of a CT by density when PENHAN 2026.6 is going to run it | done, with 12 new tests (3 with the real PENHAN 2026.6); the checks of PENHAN are in the ADR and in its guide |

## Quick guide

* **Open** (“Open…”, `Ctrl+O`): a `.in` also opens its geometry (`GEOMFN`,
  with its `PARINP`). A `.geo` opens with the `.in` of its folder whose
  `GEOMFN` is that geometry (the one penhmain would use with it); if there are
  several, ARGUS asks which one (title, particle and energy, `PARINP` and date
  of each) or whether to open the geometry alone, and the next time it
  proposes what was chosen. File → “Open geometry only…” (`Ctrl+Shift+O`)
  opens it without any `.in`. If the geometry takes dimensions from `PARINP`
  and is opened without a `.in`, it is shown with the numbers written in the
  `.geo` itself, with a warning (penhmain will use those of the `.in`); a new
  `.in` for it (“New .in…”) copies them into its `PARINP` lines.
* **New .in** (File → “New .in…”, `Ctrl+N`, 0.21.0): it asks for the geometry
  (the one of the tab, a `.geo` file, a new geometry or none yet) and the
  primary particles with their energy, and opens the “.in” tab with a
  **checklist** of what the `.in` still needs, each step with the button that
  does it: the geometry (GEOMFN; one chosen from another folder is copied into
  the folder of the `.in`, asking), a material for each material of the
  geometry (“Assign materials…”, “Generate .mat and ENDF files…”), the source,
  what penhmain scores (“Choose the outputs…”), the job (“Report every 60 s”),
  the folder (“Save as…”, “Open folder”, “Prepare simulation folder…”) and
  “Check input” and “Run penhmain…”. The source starts in front of the
  geometry along +z. With “Radioactive source” it asks for the nuclide file
  (`SRNUCL`) instead of the energy, from the list of the penhan database
  (0.22.0): ARGUS copies it to the folder when the simulation is run or its
  folder is prepared.
* **The “.in” tab** (View → “.in (penhmain input)”, `F7`, 0.21.0): the whole
  `.in` in one place. On the left, its text, numbered, with the keywords in
  color and the lines with problems marked: a click on a line opens its
  section and shows the help of its keyword (what it does, each value with its
  unit, what penhmain does without the line); “Edit the text” writes directly
  in it (checked while writing; “Apply the text” is one undo step). In the
  middle, the checklist and the sections in the order of penhmain, with the
  names of the manual, each folded to a line that says what it contains (“1.25
  MeV photons · pencil beam along +z · from (0, 0, −2.5) cm”) and opened to
  change it, with the same forms as the panels plus the title (TITLE) and the
  geometry file (GEOMFN); “Find a keyword or a setting” goes to it (“dose”,
  “seeds”, “SENERG”). On the right, the geometry (“Geometry” hides it).
* **Tabs** (0.20.0): each case (a `.in` with its geometry, or a geometry
  alone) is in its tab, above the views, with its unsaved changes, its undo,
  its slice and its 3D camera. “Open…”, the recent files and a file dropped on
  the window go to the tab of the file if it is already open, to the tab shown
  if it is empty, and if not, to a new tab; “New geometry…” and the geometry
  of a CT go in a new tab. File → “New tab” (`Ctrl+T`) and “Close tab”
  (`Ctrl+W`, it asks about the unsaved changes of that case); `Ctrl+Tab` and
  `Ctrl+Shift+Tab` go from one to another, and the tabs can be dragged. The
  name of a tab has “*” when something is not saved and “●” while penhmain
  runs in its folder. The menus act on the case shown: several cases can
  simulate at once, and each simulation has its tab in the simulation window.
* **Session** (0.20.0): when ARGUS is closed it notes the files open in its
  tabs and the simulations open in the simulation window. When it is opened,
  it asks “Reopen the files of the last session?”; if a simulation launched
  from ARGUS kept running while it was closed (or ended meanwhile), it reopens
  everything without asking, with each of those simulations in its tab, in its
  Terminal.
* **Views**: `F2` 2D slice, `F3` 3D view, `F4` both side by side (View →
  “2D”, “3D”, “2D + 3D”).
* **Slices**: keys `1`, `2`, `3` (“Plane XY”, “Plane XZ”, “Plane YZ”), wheel
  to zoom, drag to pan, `F` to fit (“Fit view”), `G` to go to the source (“Go
  to the source”), `PgUp`/`PgDn` to change the depth of the slice.
* **Source**: drag the star (position), the tip of the arrow (beam direction)
  or the square at the corner of the box (size of the extended source).
  `Shift` gives large steps and `Ctrl` fine steps; `Esc` cancels the drag.
  With the right button: place the source at a point (“Place the source here
  …”), aim the beam at it (“Aim the beam here”) or set up an **extended
  source** (“Extended source in”): only in that body, in the part of its
  organ it belongs to, or in the whole organ. An organ is the set of bodies
  with the same description and the same material (in the ORNL phantoms, the
  seven “BODY LUNGS” of the lungs), and its parts are the bodies that touch
  each other: “This “BODY LUNGS” (4 joined bodies)” is one lung and
  “The 2 “BODY LUNGS” (7 bodies)” is both (the same with the kidneys, the
  arms, the ribs…). The `SBOX` box is placed just around what was chosen,
  which becomes the active bodies (`SBODY`): penhmain samples points in the
  box and only accepts those that fall in them, so particles are emitted from
  all of what was chosen and only from there, not from the rest of the box
  (hatched in the slice). With the source already extended, the body is
  checked or unchecked as an active body (“Active source body: …”) and “Add to
  the active bodies” adds its part or its whole organ; if the box does not
  cover what was added, it is fitted (“Undo” leaves it as it was). Since
  0.22.0 the emission of an extended source is drawn where it emits: in the
  slice, a short arrow (or ⊙/⊗, or a small star if it is isotropic) at each
  node of a lattice inside the region that emits; in 3D, a cloud of points
  sampled as penhmain samples them; and the “Source” panel says the volume
  that emits, what part of the box it is and how many points penhmain samples
  for each particle (“Emitting volume: ≈ 3,410 cm³, 35 % of the box…”), with
  a warning when the box is much bigger than its bodies. “Only checked” leaves
  only the active bodies in the list. Primary photons can be polarized
  (“Polarization”: the Stokes parameters of `SGPOL`).
* **3D view**: drag to rotate (about what you grab), `Shift`+drag or right
  button to pan (what you grabbed follows the mouse), wheel to zoom towards
  what is under the cursor (a surface or a track: it stays in place and never
  overshoots, so small things are not lost), double-click to rotate about a
  point, click to select a body, `Home` to fit. In the toolbar of the view:
  orientations (±X, ±Y, ±Z, isometric), “Orthographic projection (no
  perspective)” and **clipping** (“Hide x > x₀”, “Hide y > y₀”, “Hide z > z₀”,
  “Hide a corner”, or everything in front of the 2D slice, “At the 2D slice
  plane”). With the right button on a body: aim the beam or place the source
  there (on the surface or halfway through its thickness), the extended source
  in the body, in its part of the organ or in the whole organ (as in the
  slice), move the 2D slice to that point, hide the body or make its material
  translucent. The “3D” column of the “Materials” panel switches each material
  between opaque, translucent and hidden. The source, its box, the emission
  cone, the dose grid and the plane of the 2D slice are drawn on top; what the
  geometry hides is drawn dotted. If the graphics card does not have OpenGL 4.1
  (remote desktop, virtual machine), the 3D view is computed on the CPU;
  `argus --cpu3d` or View → “3D view without GPU (CPU ray tracing)” force it.
* **Editing the geometry** (“Edit” panel): material, name, parameters of the
  surfaces of the selected body (scale factors, Euler angles, shifts) and
  rotation and translation of the modules. With the right button in the
  slice, in 3D or in the tree, or with `Ctrl+B` (Edit → “Add a body…”): **add
  a body** (sphere, cylinder, box or slab) inside the body clicked; ARGUS
  first checks that it fits entirely (PENGEOM does not accept overlapping
  bodies) and writes it with the PENGEOM rules (limiting body, daughter of the
  module...). **Deleting** (`Del`, Edit → “Delete the selected body or
  module…”) gives the volume back to the body that contained it. Each change
  is checked with the verified compiler: if PENGEOM would not accept it, it is
  not made. `Ctrl+Z` undoes the last change, whether of the `.in` or of the
  `.geo`.
* **Where new elements go**: a new body must lie entirely inside the body or
  module in which it is created (“Inside”, which can be changed to any of the
  elements that contain it, up to the enclosure). If it does not fit, the
  dialog says which part falls in which bodies and, if it would fit in another
  container, proposes it.
* **Modules**: “Add a module here…” creates a sphere, a cylinder or a box that
  can then have bodies inside and moves with everything it contains. “Add a
  module attached to …” (right button on a face in 3D, or in the slice)
  creates it touching that face, centered on it. “Attach to another…” moves an
  existing module until it touches the face of another one (or, with the
  module selected, right button on the face of the other one: “Attach … (the
  selected one) to …”). “Convert to a module” turns a body into a module with
  the same volume, so that it can be moved and attached.
* **New geometry** (File → “New geometry…”, `Ctrl+Shift+N`): title, file
  (penhmain only reads 20 characters in `GEOMFN`), and empty or with a first
  body or module (box, cylinder or sphere, with its material). It is saved
  when it is created and, if requested, its `.in` is created too.
* **Complex geometries** (the “Complex geometries (PenGeomJar)” tab above the
  views, or View → “Complex geometries (PenGeomJar format)”, `F6`): the `.geo`
  with the PenGeomJar format.
  The panels are hidden (they come back on leaving) and what remains is the
  text with line numbers, the PenGeomJar tabs and the geometry in 2D and 3D.
  Clicking a line selects its block and its tab shows it: **“Modify”** rewrites
  it, **“New”** + **“Add”** adds a new one after it (with a block selected,
  “Duplicate” copies what is in the tab), **“Delete”** deletes it (not if
  another block uses it) and **“Cancel”** discards what was typed. If deleting
  or rewriting a block would remove lines of the `.in` (those of its bodies),
  they are shown and ARGUS asks; what was typed in a tab and not applied is
  not lost without asking either (when choosing another block, “New”,
  moving…). The tables of the “Body” and “Module” tabs (surfaces with their
  side pointer, bodies and modules) are filled with the field and “Add”;
  clicking “SURFACE :” or “INCLUDE :” switches to the starred form. Each
  change is one undo step and is made only if PENGEOM would accept the
  geometry (if not, the text below says why). With “Preview while typing”,
  what is typed is already seen in the text (in orange) and in the geometry,
  before it is applied. A selected surface is drawn in the slice (dashed) and
  the bodies it limits are highlighted. **“Manual edit”** lets you type the
  text by hand (the geometry is shown if PENGEOM accepts it; “End manual edit”
  applies it, “Cancel edit” discards it; meanwhile, the geometry is not edited
  from other places); it also serves to fix a `.geo` that cannot be read.
  **“Relabel”** sets the PENGEOM numbers as labels (those of `geometry.rep`
  and those of the `.in`).
  Blocks: `Alt+F`, `Alt+P`, `Alt+N`, `Alt+L` (first, previous, next, last)
  and `Alt+↑`/`Alt+↓` (move it up or down; if that would change the geometry,
  ARGUS says so and asks). “File Viewer”, as in PenGeomJar: “Update the File
  Viewer” (`Alt+U`) copies the text there as it is, a fixed copy to keep in
  view while making changes.
* **Rotating and moving modules with the mouse**: with a module or a clone
  selected, a purple ring appears in the 2D slice; the cross at the center
  moves it in the plane of the slice and the ball on the ring rotates it about
  the axis perpendicular to the slice through its center (`Shift`: 15° steps;
  `Ctrl`: fine steps; `Esc` cancels). It is shown live and, on release, if it
  would overlap something it goes back to where it was. In the “Edit” panel,
  “Rotate about its center” (axis and angle, then “Rotate”) and, with the
  right button, rotations of ±90° (“Rotate …”). If a module is the only thing
  in the geometry (like the `disc.geo` of the penhan examples), it is the
  whole geometry: PENGEOM puts no enclosure around it and outside it there is
  nothing, so it can be moved and rotated freely. To have a medium around it
  (air, for example), use “Wrap in a module…” with a margin and that material.
* **Duplicate** (`Ctrl+D` or right button): N copies, “Shifted” or “Attached
  by the face” (±x, ±y, ±z, with or without a gap), inside the same container
  or another one. **Independent copies** (each one with its own labels, edited
  separately) or **linked clones** (PENGEOM `CLONE`: they repeat the original
  module; if the original changes, all of them change; the bodies of a clone
  have no label and in the `.in` they are referred to by number). A clone is
  moved, rotated, attached and deleted like a module, and “Convert to an
  independent copy” replaces it with an ordinary copy in the same place.
* **Wrap in a module**: a new module (box, cylinder or sphere, fitted to the
  elements, with a margin) around one or more bodies or modules that are
  inside the same container; they become its daughters and the gap in the
  module is filled with the material of the container, so the simulation does
  not change. It serves to move, rotate or duplicate several elements
  together. With margin 0 it leaves 1e-5 cm between the flat faces and the
  wall: a wall in the same place as the face of a daughter, with a different
  surface, can confuse PENGEOM during transport (ADR-012).
* **Add a detector** (Edit → “Add a detector…” or right button): a body shaped
  as a square, rectangle, circle, triangle, pentagon or hexagon, with its
  height along x, y or z, its rotation and its material, and in the `.in`, in
  the same undo step, its penhmain detector: a new energy-deposition detector
  (`ENDETC`) or impact detector (`IMPDET`), with its energy window and its
  bins, or one of those that already exist. penhmain accepts 5 detectors of
  each type, with up to 100 bodies for energy-deposition detectors and 50 for
  impact detectors; the dialog does not let you go beyond that and checks the
  resulting `.in` as penhmain does (e.g. an energy-deposition detector cannot
  be combined with interaction forcing). Even if a body is in no detector,
  penhmain gives the mean energy deposited in it in `penhmain-res.dat`.
* **Add a detector cell** (Edit → “Add a detector cell…”): a box (a module)
  filled with identical detectors in rows, columns and layers, in a grid or
  with offset rows (“Grid” or “Offset rows”: the hexagons in a honeycomb, the
  circles staggered, the triangles alternating, the others like bricks), with
  the gap between detectors and between layers, the wall of the box and the
  materials of the detectors and of the box. They can be put in penhmain
  detectors: the whole cell in one, one per row, per column or per layer, or
  one per detector. Each detector carries its row, its column and its layer in
  its description. ARGUS organizes the cell in modules (by layers or by rows)
  when needed so as not to exceed the limits of PENGEOM (248 daughters per
  module, 248 surfaces in an element of the top level, 5,000 bodies, 10,000
  surfaces).
* **User labels, side pointers and surfaces** (“Edit” panel): the label of
  each body, module, clone or surface (its references in the `.geo` and in the
  `.in` change too); the side pointer (−1/+1) of each surface of a body
  (“Change side” or double-click); removing a surface (“Remove”) or **adding**
  another one (“Add…”): one that already exists, a new plane (point and
  normal) or a quadric surface in implicit form (the dialog says which part of
  the body is kept). Surfaces in implicit form are edited coefficient by
  coefficient (`AXX`…`A0`, and their rotation and translation), and any
  surface can be converted to implicit form without changing it (“Convert to
  implicit form”). For each surface, ARGUS says which quadric it is (sphere,
  ellipsoid, cylinder, cone, hyperboloid, paraboloid...). Changes that would
  make two bodies overlap are not made.
* **The `.in` follows the geometry**: PENGEOM numbers the bodies in the order
  in which they are defined, and a new body goes before its container, so
  adding one renumbers those that come after it. The references of the `.in`
  to bodies by number (`DSMAX 2`, `EDBODY 3`, `IFORCE 1`...) are changed to
  the new numbers; when a label is changed, the references by label are
  changed; when a body is deleted, its lines are removed. All in the same undo
  step as the change of the geometry. When the geometry is saved under another
  name in the same folder, the `GEOMFN` of the `.in` becomes the new one.
* **Find overlaps** (Edit → “Find overlaps in the geometry”): bodies that share
  volume without one being a limiting body of the other, and daughters that
  stick out of their module. PENGEOM does not check this, but in those places
  a particle crosses the boundary without seeing it.
* **“Source” panel**: particle, energy (it accepts `100 MeV`, `15 keV`...),
  position, box, active bodies and type of emission. Each change is seen at
  once in the slice and in the “.in text” panel (changed lines in yellow). The
  list of active bodies shows the description of each body (and is filtered by
  it: “lungs”); if the box does not cover the active bodies entirely (only
  what is inside it would emit), the panel warns and “Fit the box to the
  active bodies” places it just around them.
* **“Materials” panel**: number, `.mat` file and name of each material
  (double-click to change them). The name field drops down with ▾ the 280
  materials of the PENELOPE list (its `database/material-list.txt`) and your
  custom materials (★), and narrows them as you type: in English or Spanish,
  without accents, in any order, by number or by symbol (“water”, “bone
  cort”, “pmma”, “278”, “Pb”). The name is saved as a comment on the `MFNAME`
  line of the `.in`; penhmain does not read it. Double-click the color to
  change it in the view. **“＋ Material”** (or the last row of the table, or
  the right button) declares a new material without having to create a body
  first; the last one, if nobody uses it, can be removed. The `.mat` of each
  material is generated with penhmat in one of its two ways (the tooltip of
  the name says which):
  * **from the PENELOPE list** (option 2): the chosen one is written with the
    name of the list, “Water, liquid (PENELOPE 278)”, and that number is the
    one given to penhmat (the Spanish names written by versions 0.16 and 0.17
    are still recognized). The file is proposed with the first word of the
    name, without accents (`water.mat`, `water2.mat` if that one is already
    there), and can be changed (20 characters, what penhmain reads);
  * **custom composition** (option 1; when adding it, or right button →
    “Composition of material N…”): a chemical formula (`C5H8O2`, `H2O`,
    `Ca10(PO4)6(OH)2`) or the elements with their amounts
    (`H 0.111894 O 0.888106`, also with the atomic number or in %), in atoms
    per molecule or as mass fractions, the density and the mean excitation
    energy (the “ARGUS rule”, the same as for the tissues of a CT; the one
    “calculated by PENELOPE”; or another value, e.g. that of ICRU). Each
    element is shown with its mass fraction. It is saved in the `.in`, in
    comments right after its `MFNAME` that penhmain skips
    (`[ARGUS pmma.mat: composition by atoms; density 1.19 g/cm3; I from ARGUS]`
    and `[ARGUS pmma.mat: C 5 H 8 O 2]`). If the `.mat` already in the folder
    does not have that composition, ARGUS says so (it does not replace it: give
    the file another name and generate it). “Also save it in my
    custom materials” saves it under its name, to choose it later in any case
    like one of the list;
  * **custom materials** (Options → “Custom materials…”, or the right button
    in the panel): the saved custom compositions of each user (in their data
    folder, `custom_materials.json`: `%APPDATA%\ARGUS` on Windows,
    `~/Library/Application Support/ARGUS` on macOS, `~/.local/share/ARGUS` on
    Linux). “New…”, “Edit…”, **“Duplicate and edit…”** (a copy to vary the
    proportions of an alloy; the original is not touched), “Delete”, “Export…”
    and “Import…” (to take them to another computer or to a colleague; what
    you already have is not duplicated); from the material dialog, also “Save
    the one I am editing…”;
  * **“Assign materials…”** (the link in the panel, the right button or
    “Generate .mat and ENDF…”): if the `.in` declares materials that ARGUS
    does not identify (a geometry and a `.in` brought in ready-made, without
    the name of the material in their `MFNAME`), each one is chosen from the
    list or from the custom materials, or its composition is typed; what the
    file name suggests (`water.mat`, `bone_cort.mat`) is already proposed. All
    of it, a single undo step.
  * **a `.mat` you already have** (0.22.3, ADR-034): instead of generating
    it, a material file made before (with penhmat or by a colleague). When
    the selected material's `.mat` is missing, the line under the table offers
    “generate it with penhmat” or “use a .mat file you already have”; also in
    the material dialog (“Use a .mat file I already have”), “Assign
    materials…” (“My .mat file…”), the right button and the steps of the
    “.in” tab. ARGUS copies it to the folder of the `.in` (where penhmain
    reads it), with its own name or, if that one is taken or another file
    has it, a similar one (`aire2.mat`; at most 20 characters): it never
    replaces a file. The material takes the name of its header (“Air, dry
    (near sea level) (PENELOPE 104)”), the ENDF files next to it are copied
    with it, and one of a PENELOPE before 2018 is refused (penhmain would
    stop with “Corrupt material data file”). Several files at once are paired
    with the materials by their names or their PENELOPE number. One undo step.
* **Source spectrum** (“Source” panel → “Edit the spectrum…”; with a single
  energy, the “Spectrum…” button asks whether to type it by hand or to read it
  from a file): a table of energies and probabilities that can be typed (it
  accepts `91.2 MeV`), pasted from a spreadsheet or from another `.in`,
  imported from a file and saved for other cases. Files that are read, with a
  preview of how they have been understood (which can be changed):
  * the **ARGUS format** (written by “Save…”): text with a header that says
    how to read the numbers, e.g.
    ```
    # Source energy spectrum for penhmain (ARGUS)
    # unit: MeV
    # type: continuous
    # energy: lower end
    # value: probability
    90      0.10
    95      0.25
    100     -1
    ```
    `unit`: eV, keV, MeV or GeV; `type`: continuous (`SPECTR`) or lines
    (`SLINES`); `energy`: lower end of each bin, center, or edges (three
    columns: Emin, Emax, value); `value`: probability of each bin, density (per
    unit energy) or counts. In a continuous spectrum the last row is the
    maximum energy. Files saved by earlier versions, with the keys in Spanish,
    are still read;
  * **tables** of two or three columns, with or without titles (the unit comes
    from them: `E (keV)`, `Energy [MeV]`; a value per keV is taken as a density
    at the center of each bin), with a decimal point or comma;
  * **`SPECTR`/`SLINES` lines** of another `.in`;
  * **a penhmain spectrum** (impact detector, emerging particles, source…), of
    the chosen particle: what reaches a detector in one simulation can be the
    source of another.

  penhmain accepts at most 250 rows: if there are more, neighboring bins of
  low probability are merged (the peaks keep their detail). penhmain accepts a
  single source per simulation (one particle, one energy or one spectrum, one
  position and one direction).
  The plot shows the spectrum **as penhmain will sample it**: sorted, with the
  negative probabilities set to zero, and normalized. In a continuous spectrum
  (`SPECTR`) each line is a bin: the energy is uniform between its E and that
  of the next line, and the probability of the last one is not used. A
  repeated energy gives a bin of zero width: a fraction of the particles is
  emitted with exactly that energy (red line). For exact energies (discrete
  peaks) there are the discrete lines (`SLINES`); “Convert to discrete lines
  (SLINES)…” does it.
* **“Simulation” panel**: the rest of the `.in` in collapsible sections, each
  one with a summary and a warning if penhmain would complain about something:
  * “Materials: simulation parameters”: `MSIMPA`, `MSIMPH` and `MSIMPN` of
    each material, with the default values in gray and what penhmain will
    really use when it clips a value (e.g. `C1` > 0.2 or `EABS` < 50 eV);
    “Apply these values to all materials”.
  * “Geometry: PARINP and local parameters”: the `PARINP` (changing them
    recomputes the geometry) and the lists `DSMAX`, `EABSB` and `EABSBH` per
    body.
  * “Electromagnetic fields” (`PFIELD`, `EFIELD`, `BFIELD`) and “Variance
    reduction” (`IFORCE` with the interactions each particle admits, `IBRSPL`,
    `IXRSPL`; per body or per material).
  * “Emerging particles” (`NBE`, `NBANGL`).
  * “Impact detectors”, “Angular detectors” and “Energy-deposition
    detectors”: energy window, bins (linear or logarithmic), particles,
    phase-space file, ages and bodies. The bodies of the detector are
    **highlighted in magenta** in the slice and in 3D; with the right button on
    a body, “Detectors with …” adds it to or removes it from a detector.
  * “Absorbed dose distribution”: box, cylinder or sphere, with the voxel
    size; “Fit to the geometry”, “Show in the slice” and, in the slice,
    handles to drag it (corners and center of the box; radius and ends of the
    cylinder).
  * “External process” (`EPROF`) and “Job properties”: primary particles
    (`NSIMSH`), allotted time (with units, up to 10⁹ s), seeds (or a
    pre-calculated pair), `RESUME`, `DUMPTO` and `DUMPP`, with what there is in
    the dump files of the folder. (`LTRACK` is no longer chosen here: the
    showers to view in 3D are “Showers”, when running; if the `.in` has it, it
    is respected.)
* **penhmain checks**: besides those of the source and the materials, ARGUS
  reproduces all those of the PMRDR subroutine with their `IRETRN` codes
  (bodies that do not exist or are void, fields in void, incompatible forcing,
  `IBRSPL` without forcing, detectors, dose grid...) and warns about what
  penhmain changes without saying anything: values it clips, `TIME` < 1
  (100 s), `IDFLNC` (penhmain 2025 does not use it), an `EPROF` file that does
  not exist (it creates it empty and records the fluence)... With `RESUME` it
  reads the header of the dump file: if it is empty, the simulation starts
  from scratch; if it is from another simulation (another title), penhmain
  would stop (3112); and if it is from this one, it says how many showers it
  holds and whether it was made with another spectrum or another geometry
  (penhmain only compares the title and would mix the two simulations).
* **Import a CT** (File → “Import a CT (DICOM)…”): you choose the folder with
  the DICOM files, the series, the crop (“Fit to the body”), the voxel size
  (with the number of voxels, the size of the `.ct` and the memory penhmain
  will allocate; penhmain accepts at most 512 slices), the calibration and
  where the CT goes (“CT center at the origin”, “CT coordinates (DICOM)” or
  “A point of the CT at the origin (e.g. the isocenter)”; and then shifted as
  much as you want) and inside which body or module. The `.ct` (12 characters
  at most) and its CT info file `.ct.json` (series without patient data, crop,
  calibration and composition of each tissue) are written where PENGEOM will
  look for them: in the folder of the open `.in` (the working folder of
  penhmain) or, without a `.in`, next to the geometry; the `CTBOX` is added to
  the geometry and the materials of the tissues to the `.in` (a single undo
  step). The default calibration is the curve of Schneider et al. (2000) with
  five tissues (air, lung, adipose, soft tissue and bone) with only H, C, N, O,
  P and Ca (and Ar in the air): 17 ENDF isotopes, below the limit of 30 of
  penhan with protons. Their `.mat` files are generated with `penhmat`, option
  1; `materials.txt` gives the exact answers, with the mean density of the
  voxels of each material and the mean excitation energy from the general
  rule of ARGUS (ADR-011). penhmain (2025) subtracts the continuous energy
  loss with the density of the `.mat` (CTTRACK, ADR-010): that is why, on
  import, each tissue whose voxels have very different densities (the lung,
  the bone) is split into several materials by density (`ct_lung_1.mat`…),
  with the materials that are left free in the `.in` (penhmain accepts 10),
  and the remaining range error is reported. If a tissue that would need
  splitting cannot be split (the `.in` already has its `.mat`, e.g. from a CT
  imported earlier, or there are no free materials left), ARGUS says why and
  what to do. If you have fixed CTTRACK in your penhmain, check it in Options:
  the tissues are not split and there is no warning. In the 3D view, the air
  of the CT starts hidden (the “Materials” panel shows it or hides other
  tissues). View → “Zoom to the CT”. Compressed (JPEG) series must be exported
  without compression.
* **Prepare simulation folder** (File → “Prepare simulation folder…”): copies
  into a new folder next to the `.in` (`case_sim` for `case.in`) everything
  penhmain needs; the `.mat` and ENDF files are looked for next to the `.in`
  and in the penhan database (`database/ENDF_data`), and the executable (with
  the MinGW DLLs it has next to it), wherever you choose the first time. It
  neither overwrites nor deletes anything; “Cancel” stops the copy and deletes
  what was half-copied. If a `.mat` is missing, “Generate the missing .mat
  files…” generates them with your penhmat. Then, in that folder, the dialog
  says how to launch your penhmain: `penhmain < case.in` in cmd or
  `cmd /c "penhmain < case.in"` in PowerShell with a Windows one;
  `./penhmain.x < case.in` in a WSL (Linux) terminal with a Linux one.
* **penhan programs** (Options → “penhan programs (penhmat and penhmain)…”):
  where your penhan folder (its `database`), penhmat and penhmain are,
  compiled by you on your computer (ARGUS does not include them). They can be
  Windows, Linux or macOS programs: ARGUS recognizes them by their content
  and, on Windows, runs the Linux ones with WSL. “Test penhmat” checks that it
  works. If you prefer to generate the `.mat` files yourself, choose
  “Not needed: I generate the .mat files myself”. **“ENDF files”**: the folder
  from which the ENDF files needed by the `.mat` files with protons or alphas
  are copied (by default, the `ENDF_data` of the database; it says how many it
  has).
* **Generate .mat and ENDF** (“Generate .mat and ENDF…” in the “Materials”
  panel, in bold when something is missing; Simulation → “Generate missing
  .mat and ENDF files…”): generates with your penhmat the missing `.mat` files
  next to the `.in` (the materials of the PENELOPE list, by their name in the
  “Material” column; those with a custom composition; and the tissues of an
  imported CT, with their composition and the mean density of their voxels)
  and copies there the ENDF files they list (with protons or alphas: penhmain
  reads them from the folder where it simulates), from the ENDF folder. If any
  is missing, “ENDF folder…” chooses it; if there are materials that ARGUS does
  not identify, “Assign materials…”. It does not replace any file.
* **Which outputs to request** (Simulation → “Choose the outputs requested by
  the .in…”): the dose (voxel grid: box, cylinder or sphere), what enters a
  body (spectrum, fluence, phase-space file), the deposited energy, the
  angular detectors, what leaves the geometry, and following the simulation.
  Checking one requests it with reasonable values (respecting the rules of
  penhmain) and shows its editor below: the grid with its voxel size (Δx, Δy,
  Δz: the number of bins is calculated, odd in X and Y if wanted, with the
  limits of penhmain and what `3d-dose-map.dat` will take up), the energy
  windows and the bins of the detectors, the bodies… Unchecking it removes it
  from the `.in`. Each change can be undone. The dialog does not close: the
  grid is seen in the slice (with its voxels, when they measure at least 4
  pixels) and in 3D (on its back faces), and it is stretched by its handles or
  moved with the mouse in 2D and in 3D (when it is stretched, the voxel does
  not change; with `Ctrl`, it does).
* **Run** (Simulation → “Run penhmain…”, `F9`, or “Run” in the toolbar): it
  first says what it is going to do (the penhmain that is copied to the folder
  of the `.in` and how it runs, the files that are missing or copied, the
  outputs requested, the job properties, what happens to the previous results
  and **what happens to penhmain when ARGUS is closed**: “Stop penhmain” or
  “Keep simulating in the background”) and then does it: it copies, keeps the
  previous results in `previous-YYYY-MM-DD_HH-MM-SS` (or lets them be
  overwritten), starts `penhmain < case.in` without a window (on Windows, a
  Linux penhmain, the `penhmain.x` compiled in WSL, runs with WSL) and opens
  the results window in its **Terminal**: the output of penhmain as it is
  written (also in `penhmain.out`), the elapsed time, the **time left**
  (counting down; penhmain says how far it has got each time it writes its
  results, every DUMPP s: “Report every 60 s” sets DUMPP when it is missing or
  long), the progress, “Stop penhmain” and, while it runs, the choice for when
  ARGUS is closed. When ARGUS is opened again, the simulations that kept
  running (or ended meanwhile) are shown in their Terminal; Simulation →
  “Terminal of the simulation” and “Simulations launched from ARGUS”, and the
  button in the status bar, go back to them. In “Job
  properties”: **“Primary particles”** (`NSIMSH`: the primary particles that
  are simulated, each one with its shower), the **“Allotted time”** in s, min,
  h, days or weeks (at most 10⁹ s; empty, no limit) and **“Showers”**: how
  many of the first ones are seen in 3D (from 1 to 1,000; “none”, without
  them). That is all there is to choose: ARGUS simulates them separately, at
  the same time as the simulation (the showers). With `RESUME`, penhmain
  continues the saved simulation with its grids and bins: if the `.in` asks
  for others, ARGUS says so. With errors that would stop penhmain, it does not
  run (unless told to); the missing `.mat` files are generated from the same
  dialog.
* **Showers** (when running, “Showers” in “Job properties”; Simulation →
  “View showers (3D)”; or in the results window, “Showers (3D)”): the first
  showers of the case (1,000 by default and at most) simulated with your
  penhmain in the folder `showers` next to the `.in`, in the background, with
  the same penhmain as the simulation. Each track goes in its shower without
  guessing anything: when the `.trk` files are not enough to know it (a point
  radioactive source), ARGUS repeats that run with the same seeds, stopping
  earlier (cut runs: a few seconds each, in parallel). In 3D on the
  translucent geometry: the first N showers or a single one, which particles,
  color by particle, energy, shower or generation, which materials are seen,
  and the animation with the real flight time (speed, “Logarithmic time”,
  “Staggered” showers, “Trail”, particles “In flight”). “Image…” and
  “Animation…” save them (PNG, MP4 or GIF) for teaching. Pointing at a track
  (0.22.0) highlights it and shows its card: which particle it is, of which
  shower and generation, its energy when it is born and at its last point,
  what it travels and how long it takes, whose daughter it is and how many
  daughters it has, and in which body and material it ends. With the right
  button on a track: “Show only shower N” and “Fit this track”; “Show all N
  showers” goes back. Every kind of particle the case makes has its check
  box, also when none is in the showers shown (0.22.3: “positrons (0)”, with
  how many penhmain makes per shower, from its `penhmain-res.dat`: with 10 MeV
  electrons in water, about one every 790 showers).
* **Viewing the results** (Results → “Show the results of this case”,
  `Ctrl+R`, or “Open the results of a folder…”, `Ctrl+Shift+R`): all the
  penhmain outputs of the folder, in a tree, each simulation in its tab
  (0.20.0: “Open folder…” opens another tab; each tab keeps what was chosen in
  it; `Ctrl+W` closes it, and penhmain goes on). While penhmain simulates, they
  are read again automatically. On the right: “Measurements” (those of the
  curve shown, with their uncertainty; along z, in the direction of the beam of
  the `.in`: 0.22.2), “Compare” (other folders or runs,
  measured data in text or CSV, gamma index), “Spectrum” (detector resolution,
  energy windows, conversion coefficients) and “Units”. The summary gives the
  mass and the mean dose of each body. “View on the geometry” puts the dose
  map, with isolines, on the slices of the main window, or the particle tracks
  in 2D and 3D; with the right button in the slice, “Profile of the results
  map along … through here”. “Export figure…” (PDF, SVG, PNG) or “Export data
  (CSV)…”.
* **Parallel simulations** (Results → “Parallel simulations…”): the same `.in`
  in several folders (`run-01`…) with independent seeds and the primary
  particles shared out among them, like MultiRuns. With “Run them in ARGUS when
  they are prepared”, ARGUS runs them without windows, “At a time” at once (the
  others wait for a free processor), with the same choice for when ARGUS is
  closed; their Terminal shows each one and “Stop all”, and when they all end
  well ARGUS combines them with penhmain-sum in the folder `sum` if it finds it
  next to penhmain. Without it, in that folder, double-click `launch.bat`
  (Windows; with a Linux penhmain it uses WSL) or run `sh launch.sh` (Linux,
  macOS or WSL), which launches them N at a time (those already launched are
  not launched again). Without a penhmain of your own, each folder gets a copy
  of that of PENHAN of ARGUS (0.23.2). “Follow them in Results” shows each run
  and all of them combined. `combine.sh` or `combine.ps1` combine them with penhmain-sum, in
  the folder `sum`, if you want it (it is not needed to see them in ARGUS). A folder with subfolders of
  results that does not have the ARGUS index (`argus-parallel.json`) is
  combined only if they are the same case with different seeds; if they are
  different cases, they are shown one by one (“Each case separately”).
* **Campaigns** (Results → “Simulation campaign…”): variants of the case that
  change one or two parameters (energy, position, aperture, a `PARINP`, a
  material or any keyword), with values such as `50 100 150`, `50:150:25` or
  `50-150/5`, and, if you want, several runs of each one. In the results
  window: “Compare the N variants” (each output of all of them at once) and
  “Measurements vs. parameter” (e.g. the range against the energy, with a
  straight-line, parabola or power-law fit).
* **Checking many `.in` files at once** (without opening the window):
  `uv run python tools/revisar_in.py ..\SOBP --avisos` goes through the folder
  and its subfolders and lists, for each `.in`, what penhmain would reject and
  (with `--avisos`) what it accepts but is probably not what was wanted.
* **Icon**: Help → “ARGUS icon” (“Radiation trefoil”, “Atom” or “Eye (the old
  one)”).
* **Save** (“Save”, `Ctrl+S`): saves the `.in` and the geometry if they have
  changed; only the changed lines (or elements of the `.geo`) are rewritten
  and the rest stays byte for byte the same. The previous version is kept in
  `name.in.bak` and `name.geo.bak`. Next to the `.in`, `materials.txt` is
  written with the `.mat` files it needs, those that are missing and how to
  generate them with `penhmat` (or with “Generate .mat and ENDF…”, if ARGUS
  knows their composition). If there is already a `materials.txt` that is not
  from ARGUS, it is not touched and `materials_ARGUS.txt` is written.
* **Checking the existing `.mat` files**: ARGUS reads the end of each `.mat`
  (the list of ENDF files) and warns about what would make penhmain fail: a
  truncated file, more than 30 isotopes with ENDF data (MNIS of penhan), ENDF
  files that are not in the folder (IRETRN 40028) or more than 30 different
  isotopes among all the materials (IRETRN 40029).

## Requirements

* Windows 10/11 or Linux (the packages, from 0.23.0); from the sources, also macOS 13 or later (the minimum of
  Qt 6.11).
* Python 3.11 or later (3.12 recommended).
* Graphics: the 2D slice works on the CPU. The 3D view uses OpenGL 4.1
  (Intel UHD Graphics, NVIDIA/AMD GPUs and Macs); without it, it is computed on
  the CPU.

## Executables (without installing Python)

For those who only want to use ARGUS: one package per system (ADR-022), with everything inside.

| System | Package | First time |
|---|---|---|
| Windows 10/11 | `ARGUS-<version>-Windows-installer.exe` | if “Windows protected your PC” appears: “More info” → “Run anyway” |
| Linux (glibc 2.35+: Ubuntu 22.04, Debian 12...) | `ARGUS-<version>-Linux-x86_64.tar.gz` (or `.7z` with a password) | `tar xzf …` and `./install.sh` (applications menu) |

`packaging/LEEME.txt` (in each package, as `README.txt`) explains it step by step. If something fails,
`ARGUS --check` writes a report (`argus_check.txt`) with the versions and the result of each
test.

**Building them.** Each system builds its own (PyInstaller does not make executables for
another system). The GitHub workflow builds the two, checks them and publishes them in
“Releases”: it is started from the Actions tab → “Ejecutables” → “Run workflow”, or by pushing
a `vX.Y.Z` tag. Its copy is in `packaging/github/ejecutables.yml`; in the repository it goes in
`.github/workflows/`. By hand, on a computer with each system:

```
uv sync --frozen --no-dev
uv pip install pyinstaller==6.22.3 pyinstaller-hooks-contrib==2026.8
uv run --no-sync python packaging/construir.py --penhan PENHAN-PACKAGE   # leaves the package in dist/paquetes
```

`--penhan` (0.23.0, ADR-036) is the PENHAN 2026.6 package of that system, the one in
`packaging/penhan.lock`: `penhan-2026.6-windows-x64-portable.zip` or `penhan-2026.6-linux-x86_64.run` (or a folder
where one of them was extracted, to try things out); `--sin-penhan` builds a package without it. On GitHub the
workflow downloads it from the release of a private repository (variable `REPO_PENHAN`, secret `TOKEN_PENHAN`,
optional `PENHAN_ETIQUETA`, default `v2026.6`) or, without `REPO_PENHAN` (0.23.1), from the **draft** release
`penhan-v2026.6` of this same repository with the workflow's own token (a draft is seen only by those who can write
to the repository; if it is ever published, the workflow stops). Without either, it stops unless the variable
`ARGUS_SIN_PENHAN` is `si`.

On Windows, [Inno Setup](https://jrsoftware.org/isinfo.php) 6.4 or later is also needed. With
the environment variable `ARGUS_CLAVE`, the packages carry that password.
On GitHub it is a repository secret; without it, the workflow stops before building anything
(unless the variable `ARGUS_SIN_CLAVE` is `si`). Options of `packaging/construir.py`:
`--sin-comprobar` (it does not open the executable to check it), `--solo-paquete` (it does not
build the executable again: it uses `dist/`), `--sin-numba` (a package without Numba), `--iscc`
(the path of `ISCC.exe`, on Windows), `--penhan`, `--sin-penhan` and `--penhan-otro` (a PENHAN package that is not
the one of the lock: it prints its SHA-256, to put it there).
`python packaging/revisar_repo.py` checks that nothing that must not be uploaded is about to be
(PENELOPE, PenGeomJar or DICOM sources, compiled files, PENHAN packages).

## Installation on Windows (from the source code)

**The easy way:** double-click `instalar_argus.bat` (only the first time).
It installs [uv](https://docs.astral.sh/uv/) if it is not there, and downloads Python 3.12 and
the libraries (PySide6, NumPy, Numba, pydicom, Matplotlib) into the `.venv` folder of ARGUS; it
takes a few minutes. Then, to open ARGUS, double-click `ARGUS.bat`, or drag a `.in` or a `.geo`
onto `ARGUS.bat`.

**By hand, in PowerShell:**

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
# close and reopen PowerShell so that it finds uv
cd C:\Users\Rafa\Desktop\SOBP_Investigacion\ARGUS
uv sync --extra dev
uv run argus ..\SOBP\SOBP_Program\100Mev15Final\100Mev15-174\maniqui.in
```

(uv can also be installed with `winget install --id=astral-sh.uv -e`).

Without uv, with Python 3.11 or 3.12 already installed:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -e .[dev]
argus
```

On macOS and Linux the commands are the same (`source .venv/bin/activate`).

Command line: `argus [file]` opens a `.in` or a `.geo`; `argus --cpu3d` uses the 3D view
without GPU; `argus --check [REPORT]` checks the installation and writes a report (by default
`argus_check.txt`, in the current folder; the former name of the option, `--comprobar`, is
still accepted).

## Tests

```powershell
uv run pytest
```

The tests marked *oracle* compare ARGUS with the real PENGEOM and penhmain.
For that, three small Fortran probes are compiled with **your** code
(`gfortran` is needed): the PENGEOM one links `pengeom.f`; the reader one, the
reading subroutines of `penhmain.f` without modifying them; and the checks one
(`argus_simprobe`) compiles `penhmain.f` with the libraries it includes
(`penelope.f`, `penhan.f`...) without its main program and without reading the
materials (PEINIT and PHINIT are replaced by empty routines), so that
penhmain makes all its checks of the `.in` without simulating anything:

```powershell
uv run python tools/build_probe.py          # uses ..\ProgramasBase\penhan\programs\
uv run python tools/compare_oracle.py --points 20000
uv run python tools/fuzz_in_reader.py --n 2000
uv run python tests/editor_fuzz.py 200      # chains of random edits read by PENGEOM
```

The checks probe does not get to PEINIT, PHINIT or the simulation itself.
`tools/run_oracle.py` (ADR-035) runs **whole simulations** of random variants
of a case with your penhmain (a few showers each) and compares how penhmain
ends (`*** END ***`, an IRETRN, a crash, a hang) with what ARGUS said before
running:

```powershell
uv run python tools/run_oracle.py ..\Pruebas_ARGUS\1_electrones_agua\electrones.in --out oraculo --n 200 --penhmain C:\ruta\penhmain.exe
```

Without `gfortran`, those tests are skipped and the rest run anyway.
The tests do not touch the user's ARGUS settings (colors, recent files...):
they use a temporary `.ini` file (variable `ARGUS_SETTINGS`).
The GPU tests (the *shader* against the CPU ray tracer) need a
display with OpenGL 4.1; by default the tests use a virtual display without
OpenGL and they are skipped. To run them on Windows:

```powershell
$env:ARGUS_TEST_GPU = "1"; uv run pytest tests/test_view3d.py
```

Those that use the real penhmat (the answers of `materials.txt` and “Generate
.mat and ENDF…”) need `ARGUS_PENHMAT` (the executable) and `ARGUS_PENHAN_DB`
(the `database` folder); those of the fake penhmat are skipped on Windows.
ARGUS does not need the probe to work.

On Windows the tests use the fonts of Windows (`tests/conftest.py` sets
`QT_QPA_FONTDIR`: Qt's “offscreen” platform has none of its own there), and
those that need a fake penhmain written in `sh`, the Fortran probes or `/tmp`
are skipped. With 0.22.1 the whole suite passes there (ADR-032).

The public repository does not include the PENELOPE, PenGeomJar and penhan
examples of `tests/corpus` (they cannot be redistributed) nor the user's cases
(`.gitignore`): in a clone of the repository, the tests that use them are
skipped.

## Structure

```
ARGUS/
  src/argus/
    app.py       startup (and --check: checking the installation, comprobar.py)
    core/        I/O with Fortran formats, diagnostics and files (copies and writes that never
                 overwrite and are never left half-done) and each user's data folder (userdata)
    pengeom/     model, reader, writer, quadrics, compiler, LOCATE, bounds, CT, editing, exact
                 boxes of the elements (for attaching), PARINP, placement of modules and clones
                 (placement), duplicating (duplicate), wrapping (wrap), surfaces, side pointers
                 and user labels (surfaces), overlaps (overlap), identity of the bodies
                 (identity), new geometry (newgeo), detector cells (detcell) and the blocks of
                 the “Complex geometries (PenGeomJar)” tab as PenGeomJar edits them (blocks)
    penhan/      penhmain input file: reader (PMRDR0), sections (materials, bodies, detectors,
                 dose, job properties, spectrum), checks (PMRDR), dump files, the user's penhan
                 programs (programs) and .mat files generated with penhmat (matgen), custom
                 compositions of the materials (composition), the names of the PENELOPE list
                 (also in Spanish) and their search (material_names), the custom materials
                 (library), running penhmain (run) and the showers (cascade), source editing,
                 materials, the template of a new .in, the .in that follows the geometry
                 (follow), the simulation folder (simfolder), which outputs to request (goals),
                 parallel simulations and campaigns (batch) and source spectra from files
                 (spectrum_file)
    ct/          importing CTs: DICOM series, HU → material and density calibration, grid and
                 placement, .ct file and its CT info file, tissues split by density (subdivide)
                 and data of the elements and mean excitation energy (elements)
    results/     penhmain results: recognizing and reading the outputs, summary, combining runs,
                 the folder and its state, units, measurements, profiles, comparison and gamma,
                 dose per body (bodies), dose-volume histograms (dvh), spectrometry (spectro) and
                 fits
    oracle/      Fortran probes (PENGEOM and penhmain reader) and comparisons
    render/      2D slices, 3D ray tracing (CPU with Numba and GLSL shaders), 3D scene, the dose
                 map on the slices (dose_overlay) and the trace of a surface (quadric_trace)
    ui/          Qt interface (PySide6); the results window, with Matplotlib (ui/results), and
                 the “Complex geometries (PenGeomJar)” tab with the PenGeomJar tabs
                 (ui/complex_geo)
  tests/         tests and corpus (copies of PENELOPE and PenGeomJar examples and of the user's
                 geometries, which are not in the public repository, and penhmain outputs)
  tools/         building the probes, comparing with PENGEOM and checking folders of .in files
  packaging/     the executables: PyInstaller recipe, icons, Windows installer, building and
                 checking each package, checking the contents of the repository and the GitHub
                 workflow that builds and publishes them (github/; ADR-022)
  docs/          architecture decision records (adr/) and the terminology and style guide of
                 the interface (terminology.md; ADR-027)
```

## Principles

1. **Fidelity to PENGEOM.** What ARGUS shows is what PENGEOM is going to
   simulate: the reader, the compiler and the locator reproduce the Fortran
   code and are verified against it.
2. **Do not destroy the user's work.** A file opened and saved without
   changes stays identical; changes only touch the edited elements and keep
   the comments.
3. **Errors with a name.** Each problem is shown on its line, with the
   `IRETRN` code with which PENGEOM or penhmain would abort.
4. **Work on a laptop with Intel UHD.** Everything that does not need a GPU is
   done on the CPU with NumPy; the GPU is used with a moderate OpenGL profile.
