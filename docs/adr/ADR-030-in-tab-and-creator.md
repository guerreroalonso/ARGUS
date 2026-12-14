# ADR-030 · The “.in” tab and the creator of a new .in (0.21.0)

**Status:** accepted (version 0.21.0)

## Context

Rafael asked on 2026-10-30 (ADR-027 has the whole request) for an editor of the `.in` like the “Complex geometries
(PenGeomJar)” tab, with a creator of new `.in` files inspired by PenGUIn, inside that tab. On 2026-11-11 he added:
PenGUIn has the philosophy of what is needed to modify an input, but it is very unintuitive; ARGUS must be much more
intuitive, practical and useful, able to modify the whole `.in` although often only parts of it are changed, and
compatible with the nomenclature, the structure and the way of working of PENELOPE/penhan.

PenGUIn (the GUI of penmain, Salvat and Schwarz) shows the whole input in one window, in six areas (job parameters,
source, materials, geometry, variance reduction, detectors and output), with tables, “Check_input”, saving the file,
copying the geometry and material files to the working directory and running. Each value is a bare field named after
its Fortran variable, with no units, no explanation and no hint of what is missing.

Until 0.20.0 ARGUS edited the `.in` in the “Source” and “Simulation” panels of the Geometry tab; the `.in text` panel
was read-only, the title (TITLE) and the geometry file (GEOMFN) could not be changed, and a `.in` was only created for
the open geometry.

## Decisions

### 1. A third central tab: “.in (penhmain input)”

Next to “Geometry” and “Complex geometries (PenGeomJar)” (View → “.in (penhmain input)”, `F7`). Like “Complex
geometries”, it hides the panels while it is shown and brings the views of the window to its right column (the
“Geometry” checkbox hides them); going back, everything is as it was. It follows the tab of each case (0.20.0). Three
columns:

* **The text of the `.in`**, numbered, one line per record as penhmain reads them, with the keywords in color (a
  keyword penhmain does not know, underlined in red), the comments in grey, the lines changed and not saved in yellow,
  those where penhmain would stop in red. A click on a line opens its section and shows the help of its keyword.
  **Edit the text** writes in it directly, as in a text editor: what is written is checked while writing (as penhmain
  would read it) and **Apply the text** makes it the `.in` (one undo step; Cancel forgets it). Saving, undoing, closing
  or leaving the tab applies it first. Below, **Help** and **Messages**.
* **The checklist and the sections.** The sections of the `.in` in the order in which penhmain reads them, with the
  names of `penhmain-layout.in` (Title; Source definition and input phase-space files; Material data and simulation
  parameters; Geometry and local simulation parameters; Electromagnetic fields; Variance reduction; Emerging particles;
  Impact detectors; Outer angular detectors; Energy-deposition detectors; Absorbed dose distribution; Mapping an
  external process; Job properties). Each one is folded to a line with what it says (“1.25 MeV photons · pencil beam
  along +z · from (0, 0, −2.5) cm”) and a mark if penhmain would complain, so the whole `.in` is read at a glance and
  only the part to change is opened. A search box finds a keyword or a setting (“dose”, “seeds”, “pencil”, “SENERG”).
* **The geometry** in 2D and 3D, with the source, the dose grid and the detectors, as they are being edited.

The forms are those of the panels of the Geometry tab (new instances: the same checks and the same way of writing the
lines in their place, `penhan.sections`), plus two that only this tab has: the **title** (TITLE, up to 65 characters)
and the **geometry file** (GEOMFN: “Choose…”, “New geometry…”, or typing its name). Every change is a step of the undo
of the window.

### 2. The help of each keyword

`penhan/keyword_help.py` has, for the 61 keywords of penhmain 2025, what the line does, what each value is (with the
names of the manual and their units), what penhmain does without the line, and notes. It is written for ARGUS from the
penhan manual (section 6.1) and checked against penhmain.f 2025; where they differ, it says what penhmain 2025 does
(as ARGUS reads the `.in`): without NBE the window is 0 to 1 GeV with 100 bins, without MSIMPA the absorption energies
are 50 eV, WGTWIN is 0.5–1.5, DUMPP dumps once a day and is kept between 30 s and one day, TIME below 1 s is 100 s.
The same module defines the sections (in order, with their PenGUIn area) and the search.

### 3. The checklist

What a `.in` needs, in seven steps, each with its state (done, to do, error, optional) and the buttons that do what is
missing: the geometry (GEOMFN: none yet, not in the folder of the `.in` — “Copy it there” —, with errors), the
materials (one MFNAME for each material of the geometry; “Assign materials…” when ARGUS does not know what they are
made of; “Generate .mat and ENDF files…” when the files are missing), the source, what penhmain scores (optional:
“Choose the outputs…”), the job (“Report every 60 s” if DUMPP is missing or long), the folder of the simulation (“Save
as…”, “Prepare simulation folder…”) and checking and running (“Go to the line”, “Check input”, “Run penhmain…”). It is
PenGUIn's way of preparing a simulation, said in words.

### 4. The creator: File → “New .in…”

`Ctrl+N` (it replaces “New .in for this geometry”, which is one of its options) asks only what decides the rest: the
geometry (the one of the tab, a `.geo` file, a new geometry, or none yet) and the primary particles and their energy
(and the title). Then the `.in` tab opens, in a tab of its own (0.20.0), with the checklist:

* with a geometry, as “New .in for this geometry” did: the source in front of the geometry along +z, a material for each
  material of the geometry (the tissues of a CT with their names) and the PARINP it uses;
* without one, the title, the source and the job, with the headers of `penhmain-layout.in`; when the geometry is chosen
  (from the checklist or the Geometry section), ARGUS adds GEOMFN, the materials and the PARINP in their sections, with
  their headers, places the source in front of the geometry and shows it. Nothing that is already there is changed.

A geometry chosen from elsewhere is copied into the folder of the `.in` (asking; never replacing a different file of
the same name). Checked with the real penhmain: a `.in` made from scratch by ARGUS is read and run to the end.

### 5. What is not done

* No new physics checks: the messages are those of ARGUS (penhmain's reader, PMRDR and the files of the folder).
* The tables of PenGUIn are not copied: ARGUS keeps its forms (units, lists of bodies, checkboxes), which say more.
* The `.in` text panel of the Geometry tab stays read-only; the text is written in the `.in` tab.

## Consequences

New modules `penhan/keyword_help.py` and `ui/input_tab/` (`workspace.py`, `forms.py`, `text.py`, `guide.py`,
`new_input_dialog.py`); `penhan/template.py` makes a `.in` from scratch (`scratch_input_text`) and completes it for a
geometry (`complete_for_geometry`). The settings keep `intab/expanded/<section>`, `intab/geometry`, `new_in/kparp` and
`new_in/energy`.
