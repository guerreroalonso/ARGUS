# ADR-027 · The interface in English, with the nomenclature of the manuals (0.18.0)

**Status:** accepted (version 0.18.0)

## Context

On 2026-10-30 Rafael passed on several improvements that had been asked of him: the terminal inside the program, the
choice of what happens to a running simulation when ARGUS closes, restoring the previous session, several files and
simulations open in tabs (in the main window and in the simulation window), multi-simulation, a real-time countdown
of the simulation, an editor for the `.in` like the “Complex geometries (PenGeomJar)” tab with a creator of new
`.in` files in the spirit of PenGUIn and, as "the jewel in the crown", the whole program in English, the original
language of the codes, following strictly the nomenclature of the penhan/PENELOPE manuals.

He chose: English only (no language switch), English first, both kinds of multi-simulation (several cases at once,
and one case split into parallel runs combined with penhmain-sum), and the `.in` creator inside the `.in` tab. The
work is split into four versions: 0.18.0 (English), 0.19.0 (running: embedded terminal, background or kill on close,
countdown, parallel runs managed by ARGUS), 0.20.0 (tabs, multi-simulation, session) and 0.21.0 (the `.in` tab and
its creator). This record covers 0.18.0.

## Decisions

### 1. English only, with one reference for every text

Every text a person reads is English: labels, menus, tooltips, messages, dialogs, plots, CSV headers, reports, the
`--check` report, the scripts ARGUS writes, `materials.txt`, the installers and the README. There is no translation
layer and no language setting: one language keeps the program, its tests and the manuals aligned.

`docs/terminology.md` is the single reference: the style (sentence case, “…” quotes, numbers, units, plurals), the
Spanish terms of earlier versions with their English equivalent taken from the manuals (penhan section 6, PENELOPE
2024, PENGEOM, PenGUIn), the fixed names of menus, panels, dialogs and tabs, what is never translated, and the file
names. Keywords stay as the manuals write them (NSIMSH, DUMPP, IMPDET…), and the output of penhmain is quoted as it
is ("Coherent (Rayleigh)", "*** END ***").

### 2. Numbers with a decimal point everywhere

ARGUS no longer turns decimal points into commas. `argus.app` sets Qt's C locale whatever the language of the system
(a spin box on a Spanish Windows would otherwise show “12,5”), and `argus.core.numfmt` writes thousands with commas
(`fmt_int`, `fmt_count`) and English plurals (`plural(n, "body")` → “2 bodies”). Fields that take numbers still accept
a comma typed by the user. `--check` reports the decimal point that Qt uses.

### 3. English file names; the old ones are still read and never deleted

The files and folders that ARGUS writes in the user's folders have English names (terminology section 5):
`materials.txt`, `argus-run.*` and `argus-run.log`, `previous-…` with `argus-previous.txt`, `showers/` with
`argus-showers.json`, `argus-cuts.json`, `argus-launcher.out`, `launch.*`, `combine.*`, the folder `sum`,
`argus-parallel.json`, `argus-campaign.json`, `custom_materials.json`, `argus_errors.log` and `argus_check.txt`.
Each module keeps the names of 0.17 as `LEGACY_*` constants and reads them: a case, a shower simulation, a parallel
run or a campaign made with 0.17 opens, follows and continues as before (in its own folder), and the custom materials
are found in the old file if the new one does not exist. Nothing is renamed or deleted in the user's folders.

The same holds for the texts that ARGUS reads back: the composition comment of an MFNAME line (“composition by atoms;
density … g/cm3; I from ARGUS”, or the Spanish one of 0.16–0.17), the header of a spectrum file, the error mark of
the run scripts, the MFNAME description of the CT tissues (“(CT)”, or “(TAC)” of earlier versions), and the names of
PENELOPE materials (the Spanish names are still search words: “agua” finds water).

### 4. What stays in Spanish

Internal identifiers that are stored or compared (QSettings keys, keys and kinds of the JSON files ARGUS writes,
states of a run, keys of the output cards), so that settings and folders of earlier versions keep working; code
comments and docstrings, and the earlier ADRs. New comments and this ADR are in English. The repository keeps its file
names (`instalar_argus.bat`, `packaging/LEEME.txt`, `packaging/construir.py`…): the release workflow uses some of them
and renaming the others would mean deleting files in Rafael's folder.

### 5. Command line and packages

`argus --check [REPORT]` writes `argus_check.txt` by default; `--comprobar` is still accepted, because the release
workflow (not changed) calls the build with it and uploads `build/comprobacion-*.txt`. The packages are
`ARGUS-<version>-Windows-installer.exe`, `-macOS-AppleSilicon.dmg`, `-macOS-Intel.dmg` and `-Linux-x86_64.tar.gz`,
with `README.txt` (from `packaging/LEEME.txt`, also the release notes) and, on Linux, `install.sh`. The Windows
installer is in English (it removes the `LEEME.txt` of earlier versions), and so are the Windows file properties and
the macOS document types and folder permissions.

### 6. How it was translated

The string literals of `src/argus` were extracted as units (runs of adjacent literals, with hints of the ones that
are identifiers); twelve translators worked in parallel on disjoint groups of files with the same guide and glossary,
and a final pass looked for Spanish left over (by word frequency), cross-file consistency (names of menus and buttons
quoted in messages, plurals, dates in ISO format) and the look of the main windows and dialogs. The tests were updated
to the English texts, and new ones check that the files of 0.17 are still read.

## Consequences

* The interface, the messages and the files that ARGUS writes use the words of the manuals; a user can look up any
  term in them.
* Cases, folders, settings and custom materials of 0.17 keep working without any change.
* Every new text follows `docs/terminology.md`; a term that is not there is added there first.
