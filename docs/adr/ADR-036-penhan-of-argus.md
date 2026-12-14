# ADR-036 · PENHAN of ARGUS: the improved penhan shipped with ARGUS, on the processors or on the graphics card (0.23.0)

**Status:** accepted (version 0.23.0). How PENHAN reaches each computer (prebuilt, not compiled at install time) is
the recommendation put to Rafael on 2026-12-14; the code follows it while he answers.

## Context

On 2026-12-14 Rafael wrote (in Spanish): he has improved penhan and wants it **inside ARGUS**, “so that when it is
installed we have the code already compiled and installed for that computer”; each user can **still point to their
own penhan**, and **when simulating they choose** between their own penhan, “penhan CPU” and “penhan GPU”. And: from
now on only the **Windows and Linux** versions matter.

The improved penhan is **PENHAN 2026.5** (`SOBP_Investigacion\MejoraPenhan`): the same physics as penhmain 2025, 1.9
times faster per process on Windows, parallel runs (`-j N`), a cache of tables, materials generated on the fly, and a
version for NVIDIA graphics cards (`--gpu`, single precision where it is safe; `--gpu-exact`, double precision),
validated with χ² against long reference simulations on Rafael's GTX 1060. It is distributed as a Windows installer,
a Windows portable `.zip` (319 MB) and a Linux self-extracting `.run` (208 MB), with static executables and its
database (891 MB).

This ADR was written by Claude Opus 5.5 (the model that writes ARGUS). The changes are commented “0.23.0” in the code;
the tests are in `tests/test_penhan_bundle_0230.py` (34 tests, all of which fail with 0.22.4, which has no
`argus.penhan.bundle`). Six of them run the real PENHAN 2026.5 of Linux (`ARGUS_TEST_PENHAN_HOME`, and
`ARGUS_TEST_PENHAN_RUN` for the package).

## 1. Prebuilt, not compiled at install time

Compiling on each computer would need gfortran and, for the graphics card, the CUDA toolkit with its C++ compiler
(on Windows, Visual Studio): no ordinary user has them, and the programs that ran would not be the ones that were
validated. PENHAN 2026.5 already ships **static executables for any x86-64 processor** (the GPU ones built for every
NVIDIA card from the GTX 10xx on), so “compiled and installed for that computer” is what installing them does. The
ARGUS packages carry them as they were validated, identified by the SHA-256 of the PENHAN package
(`packaging/penhan.lock`).

## 2. Where it is: `penhan` next to ARGUS

```
{app}\penhan\ (Windows)  ·  ARGUS/penhan/ (Linux)
    bin/        penhmain, penhmat, penhmain-sum, penhan-gpu-rapido, penhan-gpu-exacto (.exe on Windows)
    database/   the PENELOPE/PENHAN database
    doc/        its guide and LICENCIA.txt (the copyright notice of PENELOPE)
    src/, examples/
    argus-penhan.json   version, SHA-256 of the package, SHA-256 of each program, what `penhmain --version` said
```

`argus/penhan/bundle.py` finds it (`find_bundle`): `ARGUS_PENHAN_HOME` (development and tests: an extracted PENHAN
package works as it is), then, in the packaged ARGUS, `penhan` next to the executable or one folder up. The tests
never see a bundle unless they put one there (conftest moves `ARGUS_PENHAN_HOME` to `ARGUS_TEST_PENHAN_HOME`).

## 3. Choosing the program when simulating

“Run penhmain” has three options in its “penhmain” box:

* **Your penhmain**: the path field as before (it is copied to the folder of the `.in`).
* **PENHAN 2026.5 of ARGUS, on the processors (CPU)**, with “Processes: N of M processors (1 is left for the rest
  of the computer)”: `penhmain -j N` (N = 1, a single process).
* **PENHAN 2026.5 of ARGUS, on the NVIDIA graphics card (GPU)**, “Fast (single precision; recommended)” or “Exact
  (double precision, as PENELOPE)”, with the card that `nvidia-smi` reports (asked in another thread, once per
  session) and **why this case cannot run on the card yet**, if it cannot.

Without PENHAN of ARGUS the two last options are disabled (“not installed with this ARGUS”). The choice is
remembered (`run/engine`, `run/jobs`, `run/gpu`); the first time it is PENHAN on the processors with all but one
processor if the user has not chosen a penhmain of their own, and their penhmain otherwise.

## 4. It runs in its place, with its database

Copied to the folder of the case, the penhmain of PENHAN would not find its database (it looks next to itself). So
it is **not copied**: ARGUS runs `…/penhan/bin/penhmain [-j N | --gpu | --gpu-exact] --data …/penhan/database
case.in` in the folder of the `.in` (on Linux through `argus-penhmain.sh`, as always; on Windows directly, with the
`.in` named on the command line), with `PENHAN_DATA`, `PENHAN_NOPAUSE=1` (no “press Enter” at the end) and the
unbuffered output. In the packaged ARGUS of Linux, `LD_LIBRARY_PATH` is restored for its programs (PyInstaller points
it to the libraries of ARGUS; the GPU programs use the C library of the system).

The ENDF, `.nuc`, `pdatconf.p14` and `pdrelax.p11` files are read from its database: the plan marks them “read by
PENHAN of ARGUS from its database (not copied)” (`simfolder.plan_folder(from_database=True)`), and the checks of the
dialog do not count them as missing. With the user's own penhmain they are copied as before, now also from the
database of PENHAN of ARGUS when the user has not chosen one.

The run record (`argus-run.json`) keeps the program, its options and its processes (`engine`, `exe_path`, `args`,
`jobs`); the Terminal says “PENHAN of ARGUS (CPU, 3 processes)” or “(NVIDIA GPU, exact)”. Checking that the process
is still the one of the folder accepts on Windows the image of PENHAN's folder (`cascade.pid_alive(exe_dir=…)`).

## 5. Parallel runs and the graphics card in the Terminal

The master of a parallel run prints `HH:MM:SS  1.23450E+04 showers ( 12.3 %),   3 workers running` every 10 s (60 s
after five minutes). `OutputParser` turns these lines into progress reports (the time of day relative to the first
line, which comes 10 s after the start, across midnight), the number of processes, and the “Adding up the results”
step. On the card penhmain says nothing until it ends: the Terminal says “Simulating on the graphics card (the
showers are known when it ends)”. When the card cannot do the case, penhmain simulates it on the CPU and says why
(“GPU: this simulation cannot run on the graphics card yet (…)”, “GPU: PENHAN-GPU ended with code N …”): the
Terminal shows it after the phase.

**RESUME with `-j N`**: each process keeps its dump in `penhmain-par/wNNN/` and continues from it only with the same
number of processes (checked with the real program: 400 + 400 showers give the results of 800). The plan says so,
and the dialog sets the processes once to those of the dumps it finds.

## 6. What the card cannot simulate (yet)

`bundle.gpu_blockers` mirrors PMGPU (`penhgpu.f`): a source that is not a particle beam of KPARP 1–5 (radioactive,
user or neutron), a phase-space file, polarised photons, electromagnetic fields, IFORCE with |FORCER| > 1.01,
IXRSPL > 1, IMPDET, ANGDET, EPROF, a CT box, more than 99 bodies or 128 surfaces. The card needs compute capability
6.0 and a driver ≥ 528 (Windows) or ≥ 525 (Linux) (`card_problem`). None of these stop the run: penhmain falls back
to the CPU by itself; the dialog only says so beforehand.

## 7. Stopping: in order first

PENHAN looks for `penhmain.stop` in the working folder every 5 s while it simulates on the CPU: it ends the shower,
writes its results (a parallel run adds up those of its processes) and ends. “Stop penhmain” on a run of PENHAN of
ARGUS writes it, waits up to 30 s (`execution.GRACE_WAIT`) and only then stops the process as before (while it
initializes or simulates on the card it does not look for the file). Ended this way it is “finished” with the
showers simulated so far: the Terminal says “Ended at your request (its results, of the showers simulated until
then, are written)”, it is not news when ARGUS opens again, and ARGUS removes the empty `penhmain.stop` it wrote. Its
processes die with it (on Windows they are in its job object; on Linux they have `PR_SET_PDEATHSIG`).

## 8. The penhmat and the database of ARGUS

`settings.effective_penhan_setup` gives what the user has not chosen from PENHAN of ARGUS: its penhmat (unless they
chose theirs or said they make the `.mat` files themselves) and its database. Its penhmat runs in a temporary folder
of its own (`argus-penhmat-…`), because its database may be read-only (ARGUS installed for all users), with the
same questions and answers as any penhmat; the temporary folder is removed. The showers in 3D (the cascade) use the
penhmain of PENHAN of ARGUS when it is the chosen program, with its database through the environment.

## 9. The packages

* `packaging/construir.py --penhan PACKAGE` (or `ARGUS_PENHAN_PAQUETE`; `--sin-penhan` for a package without it; one
  of the two is required) unpacks the Windows `.zip` or the Linux `.run` (`--extract`), checks its SHA-256 against
  `packaging/penhan.lock` (`--penhan-otro` accepts another and prints its SHA-256), copies the five programs,
  `database`, `doc`, `src` and `examples` to `dist/ARGUS/penhan`, runs `penhmain --version` and writes
  `argus-penhan.json`. Checked here with the real `.run`: 1.07 GB, “PENHMAIN 2025 + mejoras 2026.5”.
* **Windows installer** (`argus.iss`): when the build has `penhan`, a component “PENHAN 2026.5…”, checked by default
  (types “ARGUS with PENHAN 2026.5 (recommended)”, “ARGUS only”, “Custom”); the previous `penhan` is removed before
  installing, and its cache on uninstalling. Installed for all users, PENHAN keeps its cache in
  `%LOCALAPPDATA%\PENHAN\cache`.
* **Linux**: `ARGUS/penhan` inside the `.tar.gz`, with its programs executable.
* **macOS**: no more packages (Rafael's decision). `construir.py` stops on macOS; the workflow builds Windows and
  Linux; `LEEME.txt` says so. ARGUS itself still runs from the sources on macOS.
* **Workflow**: the PENHAN package of each system comes from the release `PENHAN_ETIQUETA` (default `v2026.5`) of a
  private repository (`REPO_PENHAN`, token `TOKEN_PENHAN`); without it the workflow stops unless `ARGUS_SIN_PENHAN`
  is `si`. (0.23.1, ADR-037 §4: without `REPO_PENHAN`, from the draft release `penhan-v2026.5` of the ARGUS
  repository itself, with no token.) PENELOPE never goes in the public repository: `revisar_repo.py` now also rejects `.run`/`.zip` files and a
  `penhan/bin` or `penhan/database` folder.
* `ARGUS --check` runs the penhmain of PENHAN (`--version`) and reports the NVIDIA card it could use.

## Not done yet (next steps)

* The Windows installer has not been compiled here (no Inno Setup in this environment): it must be built on Windows
  (or by the workflow) and tried, with the GPU on the GTX 1060.
* The checks of the `.in` still follow the original penhmain 2025. The one difference handled now: PENHAN 2026.5
  has no limit of 30 isotopes with ENDF data (up to 300 per material and 400 in all), so with PENHAN of ARGUS the
  Run dialog does not count that error (IRETRN 40029; ICRP lung or soft tissue with protons). Not yet: `MFNAME @N`
  (a material of the database generated on the fly), technetium, and a file name longer than 20 characters, which
  PENHAN 2026.5 rejects with an error instead of cutting it.
* Parallel folders and campaigns (ADR-014) still use the user's own penhmain.
