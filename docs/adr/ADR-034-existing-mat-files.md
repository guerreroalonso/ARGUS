# ADR-034 · The .mat files the user already has, the positrons of the showers and a second pass (0.22.3)

**Status:** accepted (version 0.22.3)

## Context

On 2026-12-13, after the fifteenth review (ADR-033), Rafael asked for three things:

1. Another pass looking for errors (“dale otra pasada por si encuentras más”).
2. “Very important”: when a material is chosen, ARGUS should offer to **generate** its `.mat` or to **use one that
   already exists**, in the Materials panel (bottom left) and wherever else it is needed: many people have material
   files made years ago and only want to link them to the simulation.
3. His professor expected **positrons** in the showers of the test case of electrons, and there were none: is it
   ARGUS not drawing them? And, where possible, a more modern and clean interface.

This ADR was written by Claude Opus 5.5 (the model that writes ARGUS) in the same session as ADR-033. The changes are
commented “0.22.3” in the code; the tests are in `tests/test_review16_0223.py` (15 tests, all of which fail with
0.22.2).

## 1. Using a .mat file the user already has

### What penhmain needs

penhmain reads the file of each MFNAME line from the folder of the `.in`, with a name of at most 20 characters
(columns 8-27, no blanks). PEMATR (`penelope.f`) reads the first line of the file and stops with “Corrupt material
data file” (IRETRN 1009) unless it is exactly the one of PENELOPE 2018
(`" PENELOPE (v. 2018)  Material data file ..............."`), so a file made with PENELOPE 2008 or 2014 cannot be
used. With heavy-particle data, the `.mat` lists ENDF files that penhmain reads from the same folder.

### Decision

“Linking” a file means: **copy it to the folder of the `.in`** and write its name in the MFNAME line, with the name
of the material from its header. The rules are in `argus/penhan/mat_link.py` (no Qt):

* `plan_link` says what would be done, without touching anything: the file name (the file's own name if it is valid
  and free; if another material of the `.in` uses it or a *different* file with that name is in the folder, a similar
  free one, “aire2.mat”; at most 20 characters, no accents or blanks, case-insensitive as on Windows); whether it has
  to be copied (not if it is already in the folder or an identical copy is there); the name of the material (“Air,
  dry (near sea level) (PENELOPE 104)” as ARGUS writes list materials, or the name in the header); the ENDF files it
  lists (those next to it are copied with it; the rest are reported, and “Generate .mat and ENDF…” takes them from
  the ENDF folder as for any `.mat`); and why it cannot be used (not a material data file; one of an older PENELOPE,
  with “Generate the material with penhmat instead”).
* `apply_link` copies through a temporary file and **never replaces a different file** (`FileExistsError` if one
  appeared in the meantime).

Where it is offered (`argus/ui/existing_mat.py` and the dialogs):

* **Materials panel**: when the selected material's `.mat` is missing, the line under the table says “generate it
  with penhmat or use a .mat file you already have”; the general line says the same for all the missing ones
  (several files at once: they are paired with the materials by their file name, then by the number of the PENELOPE
  list in their header, then one-to-one; what cannot be paired is asked). With the `.mat` there, “Use another .mat
  file”. The context menu has “Use a .mat file you already have for material N…” and “Add a material from a .mat
  file you have…”.
* **The dialog of a material** (“Add a material”, “Composition of material N”): “Its .mat file: Generate it with
  penhmat / Use a .mat file I already have”, with the file, what will be done with it (or why it cannot be used) and
  the file name, which can be changed.
* **“Assign materials…”**: “My .mat file…” on each row.
* **The “.in” tab**: “Use my .mat files…” in the steps of the missing and the unknown materials.
* The Messages panel and the dialog say it too when a `.mat` is missing.

The `.in` changes in one undoable step (MFNAME file name and material name; the custom composition, if there was one,
is removed: the material is the file's). The name of the material is kept when the file is of the same PENELOPE list
material (“Aire seco (PENELOPE 104)” with a file of No. 104). The copy is not undone with the `.in` (it is a file the
user chose, and it never replaces anything). The last folder used is remembered (`materials/existing_dir`).

### Also: an old .mat in the folder is now an error

Until 0.22.2 a `.mat` of PENELOPE 2014 next to the `.in` was taken as good. `read_mat_header` now notes the year of
its first line (`MatHeader.current`), and the materials table reports IRETRN 1009 for a year before 2018. A first line
without a year, or with a later one, is not flagged (the test files of ARGUS write shortened headers).

## 2. The positrons of the showers

Not an ARGUS error. In the test case (10 MeV electrons in water, `Pruebas_ARGUS/1_electrones_agua`) the
`penhmain-res.dat` of the simulation (321,984 showers) gives 1.26e-3 positrons per shower (1.23e-3 absorbed and
3.4e-5 leaving upwards): about one every 790 showers. The two cascades of the case had 300 showers each, so 0.4
positrons were expected in each, and neither had a `positron.trk`. Running the real penhmain 48 times with 50 showers
each, one run produced a `positron.trk`; ARGUS read it (270 electrons, 44 photons, 1 positron, in shower 11, from a
photon) and drew it in its color, with “positrons (1)” in the legend and its check box.

What changed is the view, so that it does not look as if positrons were missing: `expected_secondaries` reads the
table “Secondary-particle generation probabilities” of the `penhmain-res.dat` of the case (if it is of the same
primary particle; otherwise that of the runs of the cascade, weighted by their showers), and the shower view

* shows a check box for every kind the case makes, also with none in the showers (“positrons (0)”, disabled);
* says next to the number of tracks “no positrons here: penhmain makes about one every 790 showers”;
* gives in the tooltip of each kind how many there are, how many penhmain makes per shower and how many were expected
  in the showers shown (and “Simulate more showers to see some”, while fewer than 1,000 are shown).

## 3. A cleaner interface

* Materials panel: shorter texts under the table (the table showed two rows and a half), the help line hidden when a
  material is selected (its own line says what to do), and the missing line without repeating the two links.
* The shower view: the note of the rare kinds instead of a silent absence.

## 4. The second pass

* `tools/compare_oracle.py` (tables, LOCATE and STEP of every geometry of the corpus against the PENGEOM probe):
  no differences.
* `tools/fuzz_in_reader.py` with a new seed (424242, 120 variants of each corpus file): 2,407 of 2,407 files read the
  same as penhmain's PMRDR0.
* `tests/editor_fuzz.py` with deletions and a new seed (100 chains, seed 2027, 796 edits, 384 of them deletions): one
  report, the one ADR-033 already explained (`onion`, “move 21”: PENGEOM's own GEOMIN refuses the moved geometry with
  IRETRN 2072 because of its shells of 1e-9 cm; ARGUS refuses it too, as it must). Nothing of ARGUS.
* The new code was tried in the real window (Xvfb), with files of PENELOPE 2018 and 2014.
* Found in the new code while testing it: using another file with the name of the `.mat` already there (“agua.mat”
  from an old folder when the folder of the `.in` has a different agua.mat) was refused instead of being copied as
  agua2.mat; fixed before release (`test_another_file_with_the_name_of_the_one_there_is_used_with_a_similar_name`).

## Consequences

* A user with old material files can use them from three places, without penhmat, and ARGUS tells them before
  copying whether penhmain will read them.
* ARGUS never writes over a file of the folder of the `.in`; at worst it copies with a similar name and says so.
* The shower view explains rare particles with the numbers of penhmain itself.

## Observed, not changed

* At most 1,000 showers can be seen (Rafael's decision, 2026-10-10): in the case of the electrons in water about 1.3
  positrons are expected in them. The view says so; it does not raise the limit.
* Copying a file the user chose is not undone with the `.in` (undo only changes the MFNAME line): the copy never
  replaces anything, and a file left in the folder of the `.in` does no harm.
