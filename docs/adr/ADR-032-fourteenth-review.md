# ADR-032 · Fourteenth review: everything again, and the Terminal with the real penhmain on Linux and on Windows with WSL (0.22.1)

**Status:** accepted (version 0.22.1)

## Context

Rafael asked on 2026-12-02 for another round looking for errors and things that do not work, in everything, and to
check at the end that the Terminals of the simulation work as they were meant to (0.19.0, ADR-028; one for each
simulation tab since 0.20.0, ADR-029). Like the thirteenth (ADR-031), this review was made by a different model from
the one that writes ARGUS (ARGUS is written with Claude Opus 5.5; this review was made by Claude Fable 5.2). This ADR
is the record for whoever continues, with the README, the tests of `tests/test_review14_0221.py` and the comments at
each change, which say “0.22.1”.

## How it was reviewed

Starting from 0.22.0 with its 2,770 tests passing, on Linux (Python 3.12, PySide6 6.11, the real penhmain and
penhmain-sum compiled with gfortran):

* **Static analysis**: pyright over `src/` (nothing real: what it reports are Qt types and optional attributes) and
  ruff.
* **The two fuzzers of the repository**: `tools/fuzz_in_reader.py` against the reading subroutines of `penhmain.f`
  (260 of 260 files read the same) and `tests/editor_fuzz.py` (14 chains, 97 random edits, every result read by the
  real PENGEOM): no differences.
* **A random-action test of the whole window** (not in the repository: it depends on the environment): 11 seeds of
  300 actions each over the menus, the panels, the case tabs, the “.in” tab, the simulation window and its views,
  and “Run penhmain…” with a fake penhmain, with a timer that closes every dialog that opens: no exceptions.
* **The texts of the interface** searched for Spanish left behind: only internal keys.
* **The views of the simulation window** photographed with a real case (summary, depth dose, dose map, spectrum, the
  “Complex geometries” tab).
* **The Terminal, with the real penhmain, through the real window** (driven without a display), on Linux: the list is
  in “What the Terminal was seen to do”.
* **The Terminal on Windows with WSL**, on Rafael's computer, with his Linux penhmain: see the same section.
* **The whole test suite on that Windows**, which had not been run there before (ARGUS is written and tested on
  Linux): see “The tests on Windows”.

## What was wrong, and what was done

1. **Closing ARGUS with “Stop penhmain and close” was news the next time.** The run that the user had just stopped
   was still “not seen” in the registry of runs (`runs/known`), so the next time ARGUS was opened it said “penhmain
   finished while ARGUS was closed”, opened the Terminal of that run and reopened the files of the session without
   asking, as if a simulation had ended on its own. Now `MainWindow._confirm_runs_on_close` marks as seen what it
   has just stopped (`execution.mark_seen`), and `RunManager.adopt` does not treat as news a run stopped from ARGUS
   (`runs.stopped_by_user`: the run has `stopped` in its `argus-run.json` and its output ends with the mark of
   ARGUS; a batch, `argus-rc` = `stopped`), whichever session stopped it.
2. **“penhmain finished while ARGUS was closed” was said of every run that had ended**, also of one that penhmain
   stopped (IRETRN) or that ended with an error. `MainWindow._runs_restored` now says how it ended, with
   `runs.item_phase`: “finished”, “stopped (see its Terminal)”, “ended with an error (see its Terminal)”.
3. **Between “*** END ***” and the end of the process the Terminal contradicted itself.** For that moment (penhmain
   has written its last line and is writing its files) the state read “Finished” and, under it, “Time left: unknown
   until the first report”. `terminal_view.left_text` now says “finishing…” while the process is still there after
   its last line, and “–” for a run that penhmain stopped or that ended with an error.
4. **The speed in the Terminal read “4844.16 per second”.** It is a count of primary particles per second:
   `terminal_view.rate_text` writes “4,844 per second” (one decimal from 10 to 100, three significant figures below
   10).
5. **The “Simulation summary” mixed two notations in one column**: “5.74e+04” above “2.78e5”. `summary_view._num`
   used `%g`, which changes to the exponent when the number has more figures than those asked for; such a number is
   now written out (“57400”), as the rest of the column.
6. **Qt warned “objectName not set for QToolBar '3D view'”** each time the window saved its state. The toolbar of
   the 3D view is now named (`toolbar_view3d`).
7. **A test of the thirteenth review failed on Windows.**
   `test_the_automatic_framing_of_the_slice_follows_the_size_of_the_view` (`tests/test_review13_022.py`) resized the
   window from 1500 × 900 to 960 × 600 and expected a new framing. Measured there: the window cannot be narrower
   than 1225 px with the font of the tests on Windows (see “The tests on Windows”), so the view kept its 394 px of
   width and only got lower; the width is what decides the framing of that geometry, and the framing, rightly, did
   not change. The test depended on what each system's window gives the view. It now changes the size of the view
   itself, to a height so low that the height decides. Checked on Linux with both screens, against the code without
   the re-framing (it fails there, as it must) and on Windows.
8. **Reading a CT (`.ct`) was twenty times slower on Windows.** A file of 34 MB (2.4 million voxels) took 8.8 s to
   read on Rafael's computer and 0.4 s on Linux, each time it was read. `np.fromstring` grows its result 4096
   numbers at a time, and on Windows that copies the whole result each time (measured: the same text in pieces of
   1 MB took 1.3 s, in pieces of 8 MB 3.1 s, in one piece 8.8 s). `pengeom.ct._numbers` now reads the text in
   pieces of 1 MB (`NUMBERS_CHUNK`) cut at a line end, with the same numbers (compared with the single call on 1,500
   random bodies with blank lines, CRLF, `D` exponents, long lines and wrong tokens). On his computer: 1.2 s. A
   piece without numbers is skipped, because for blanks only `np.fromstring` returns a −1.

None of the eight changes anything that penhmain reads or writes.

## What the Terminal was seen to do

On Linux, through the window, with the real penhmain:

| What | Result |
|---|---|
| One run | “Initializing”, then the countdown: “at most” what is left of TIME before the first report, “≈” after it; it reaches the end within one second of penhmain |
| “Stop penhmain” | stopped in 0.4 s; the mark of ARGUS at the end of the output; “Stopped from ARGUS”; the results of the last dump stay and can be viewed |
| RESUME | the run continues from the dump; one already completed says so (“The simulation was already completed”) |
| Closing ARGUS with “Keep simulating in the background” | penhmain goes on; ARGUS, opened again, shows it without asking, with its clock running and “Stop penhmain” enabled; its end is noticed; the third time it asks about the session as usual |
| Closing ARGUS with “Stop penhmain and close” | penhmain stops; see 1 above for what was wrong the next time |
| Two simulations at once | in two case tabs and two simulation tabs, each with its Terminal and its “●”; the button of the status bar (“▶ 2 simulations · next ends in …”) and Simulation → “Simulations launched from ARGUS” |
| Three runs in parallel, two at a time | the third starts when one ends; penhmain-sum combines them in `sum` |
| Edges | a run stopped by penhmain (IRETRN), a crash (exit 139), a Fortran run-time error, a file that is not a program, a folder with only an output launched by hand, an output of 72 MB (the worst refresh took 0.1 s) |
| “Run penhmain…” where one is running | refused, saying that penhmain seems to be simulating in that folder |
| Closing the simulation window | the run goes on; the button of the status bar brings its Terminal back |

On Windows with WSL (Rafael's computer: WSL with Ubuntu 24.04.3 LTS, Python 3.12.14, his `penhmain.x`, a Linux
executable), with a script that uses what “Run penhmain…” uses (`penhan.run.plan_run` and `install_exe`,
`penhan.execution.start`, `attach` and `Execution`, `cascade.pid_alive`), in new folders, without the window:

| What | Result |
|---|---|
| `programs.wsl_status()` and `launch_for` | WSL works (8.6 s the first time, with WSL asleep); “runs with WSL (Ubuntu 24.04.3 LTS)” |
| A. Start without a window and follow it | started in 0.2 s; the PID written from inside WSL after 1 s; “simulating” after 5 s with “at most 5:00”; the process checked by its PID in 0.2 s |
| A. `stop()` | True in 0.2 s; `argus-rc` = `stopped`; the mark of ARGUS in the output; the process gone; `stopped` in `argus-run.json` (what 1 above relies on) |
| B. “Keep”: the process that launched it ends | penhmain goes on in WSL; another process finds it with `attach` (alive, not its own), follows it through its reports (“≈ 0:14” after the first) to “finished”, `argus-rc` = `0`, “*** END ***” |
| C. The same, launched through `uv run` (as `ARGUS.bat` does) | the same: penhmain outlives uv and its Python |

The script, its report and the three folders are in Rafael's `Claude outputs\prueba_terminal\`
(`prueba_terminal_windows.py`, `informe.txt`); they are not part of the repository.

## The tests on Windows

The whole suite, on Rafael's computer, with 0.22.1 as it was first delivered: 2,233 passed, 550 skipped (those that
need the Fortran probes, a fake penhmain written in `sh`, OpenGL or penhmat), **21 failed and 2 errors**. None of
them in what this review or the thirteenth changed, except the test of 7, and only one was ARGUS at fault (8). By
cause:

| Cause | Tests | What was done |
|---|---|---|
| A geometry read from a file and written back with `Path.write_text`. `write_geo_text` keeps the line ends of the file; on Windows the file had been written with “\r\n” and text mode turned them into “\r\r\n”. ARGUS itself writes bytes (`write_geo_file`, `write_latin1`) | `test_review11_pengeom` (the thin lamina, 2), `test_ct_editor` (1), `test_review9_ct` (4); `test_legacy_names_018` (1) read back “new\r\n” | `newline=""` in the ten places of the tests that write a geometry that way (eight files) and where the launcher output is written; the note is in `tests/conftest.py` |
| penhan next to ARGUS. Without a database, ARGUS looks for it around the case and around its own folder (`materials.find_material_list`); on his computer `ProgramasBase/penhan/database/ENDF_data` is there, and the tests that need the ENDF files to be missing found them | `test_review016` (4), `test_gui_review016` (1) | the fixture `no_penhan_nearby` (`tests/conftest.py`), used by those tests. Reproduced on Linux with ENDF files next to ARGUS |
| The keys of the cache of the showers written by hand, not as `load_run` makes them (`normcase`: lower case on Windows) | `test_review016` (a cascade read twice at once) | the keys as `load_run` makes them |
| The names pytest gives the cases: the bytes of an executable of 8 kB, which do not fit in an environment variable of Windows (32,767 characters) | `test_penhmat` (executables recognised by their content): the 2 errors | `ids` |
| `/tmp` | `test_simfolder` (absolute and parent paths) | skipped on Windows (it needs a short absolute path) |
| A file rewritten in place with the same size and date. `shower._trk_signature` tells it by its index and its change time, which on Windows are the file index and the creation time: they do not change | `test_cascade_speed` (another run with the same size and date) | skipped on Windows. A limit there, of no practical weight: it takes the same size and the same date to the nanosecond |
| A `penhmain.exe` that is not a program. On Windows `subprocess.Popen` does not return: the system shows a dialog and waits until someone closes it (measured: `Popen` still waiting after 40 s, with a window of the Python process on the screen that went away with the process; its text was not read). The test waited 60 s for what on Linux is said at once | `test_cascade_review6` (a launch that fails is said) | skipped on Windows |
| The font of the tests. Qt's “offscreen” platform finds no fonts on Windows (Qt no longer ships any) and uses one much wider than any real one: the main window with a case open measured 1225 px of minimum width, and two tests that put the focus in a field of the window timed out. With the real platform and Segoe UI 9 (measured without showing a window, on a 1536 × 864 screen at 125 %) the minimum is 884 × 478, and 959 × 478 with a case open, as on Linux | `test_small_screen` (1), `test_gui_review08` (the depth box), `test_review3_ui` (the view keys); and the test of 7 | `tests/conftest.py` sets `QT_QPA_FONTDIR` to the fonts of Windows when the tests run there. The whole suite passed again with it |
| The CT reader (8) | `test_ct_import` (the check is fast for big files: 8.4 s, limit 5 s) | fixed in ARGUS |
| Two writes of a dump file in the same tick of the clock of Windows, with the same size: `read_dump` knows a file by its date and size and gave the one before. It failed in the second run, not in the first | `test_simcheck` (the states of RESUME) | the test drops what `read_dump` keeps before each check |

After that, the whole suite again with the fonts of Windows: 2,250 passed, 552 skipped and 3 failed (the CT reader,
the launch that fails and the dump, the three then dealt with as the table says). And, with everything in place, the
29 test files of all the tests that had failed, of the CT and of the two last reviews: 448 passed, 68 skipped, none
failed.

`tests/conftest.py` cannot give the tests their 1920 × 1080 screen on Windows (the “:” of “C:\…” would split the
arguments of the platform): the screen there is the 800 × 800 one of “offscreen”. No test failed because of it.

## Not verified

* On Windows: the window of ARGUS itself driven by hand (what was run there is the code under the Terminal, not
  its widgets); a penhmain compiled for Windows (`penhmain.exe`, started directly, without WSL); a batch of runs in
  parallel; closing the console of `ARGUS.bat` while penhmain keeps simulating (penhmain has no console of its own
  to lose: it is started with `CREATE_NO_WINDOW`, in its own process group and outside the job of ARGUS, and
  outlived uv and Python in C).
* macOS, and the 3D view with a GPU.

## Ideas, not done

* While the runs of a batch wait for a free processor, the button of the status bar shows no time left.
* The chooser of the run in the Terminal of a batch stays on a run that has ended; it could go to one that is
  running.
* The three tests of 1 and 2 are skipped on Windows, like those of `test_execution_019.py` they are modelled on
  (their fake penhmain is a `sh` script). A fake penhmain that runs on Windows (a Python script started as a native
  program) would let the tests of the Terminal run there.
* The fake 1920 × 1080 screen of the tests on Windows (see “The tests on Windows”).
* When a `penhmain.exe` is not a program, Windows shows its dialog and the thread that launches it waits. ARGUS could
  ask Windows not to show it (`SetErrorMode`) and say it itself at once.
* A fingerprint of the content (the first and last bytes) in `shower._trk_signature` and in the key of `read_dump`
  would tell a file rewritten with the same size and date also on Windows.
* Running the suite on Windows from time to time: the scripts used here are in Rafael's
  `Claude outputs\prueba_terminal\` (`pasar_pruebas_windows.bat` runs it in eight groups and leaves a summary).

## Tests

`tests/test_review14_0221.py` (8 tests, each failing with 0.22.0): what the Terminal says between “*** END ***” and
the end of the process; the speed as a count; a run stopped from ARGUS is not news the next time; closing ARGUS with
“Stop penhmain and close” and opening it again; how a run that ended while ARGUS was closed is described; the name
of the toolbar of the 3D view; one notation in the numbers of the summary; the numbers of a CT read in pieces. With
them, on Linux: 2,778 tests pass (28 skipped, as before). On Windows: see “The tests on Windows”.

## For whoever continues: what changed, file by file

| File | Change |
|---|---|
| `ui/main_window.py` | `_confirm_runs_on_close` marks as seen what it stops; `_runs_restored` says how the run ended |
| `ui/runs.py` | `stopped_by_user(item)`; `RunManager.adopt` uses it |
| `ui/results/terminal_view.py` | `rate_text(rate)`; `left_text`: “finishing…”, and “–” for a run stopped by penhmain or ended with an error; `details_text` uses `rate_text` |
| `ui/results/summary_view.py` | `_num` writes out what `%g` would give with an exponent between 1e-3 and 1e5 |
| `ui/view3d.py` | the toolbar has an object name |
| `pengeom/ct.py` | `NUMBERS_CHUNK`; `_numbers` reads the text in pieces cut at a line end |
| `tests/test_review14_0221.py` | new |
| `tests/test_review13_022.py` | the test of the automatic framing changes the size of the view, not of the window |
| `tests/conftest.py` | the fixture `no_penhan_nearby`; `QT_QPA_FONTDIR` on Windows; the note about `newline=""` |
| `tests/test_ct_editor.py`, `test_ct_import.py`, `test_review4_ct.py`, `test_review5_results.py`, `test_review9_ct.py`, `test_review11_ct.py`, `test_review11_pengeom.py`, `test_review_editor.py`, `test_legacy_names_018.py` | `newline=""` where a geometry that was read is written back, and for the launcher output |
| `tests/test_review016.py`, `test_gui_review016.py` | `no_penhan_nearby` in the tests that need the ENDF files to be missing; the keys of the cache of the showers |
| `tests/test_penhmat.py` | `ids` for the executables |
| `tests/test_simcheck.py` | the states of RESUME drop what `read_dump` keeps |
| `tests/test_simfolder.py`, `test_cascade_speed.py`, `test_cascade_review6.py` | one test each skipped on Windows, with the reason |
| `pyproject.toml`, `src/argus/__init__.py`, `uv.lock` | version 0.22.1 |

The only new interface strings are the three ways of saying how a run ended (2), in `docs/terminology.md`
(section 3); “finishing…” was already what the Terminal said in the last half second of the countdown.
