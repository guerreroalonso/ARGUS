# ADR-037 · PENHAN of ARGUS prepared for each computer, without compiling it there (0.23.1)

**Status:** accepted (version 0.23.1). Whether to compile PENHAN on each computer anyway was put to Rafael on
2026-12-14 with the measurements below; he chose “detect the computer, without compiling” the same day.

## Context

After 0.23.0 (ADR-036) Rafael wrote, on 2026-12-14 (in Spanish): “Is there no way for it to be compiled on the
computer when it is installed, so that it does not fail?”; “think that there may be people who have a 5060 instead of
a 1060”; “the point is that when the program is installed it can see what computer the user has, and it is installed
and compiled optimised for the user's machine”; and “someone may have a very good CPU but no NVIDIA GPU, so they will
use the program on their CPU”. He left the method to Claude (“do what you have to do”).

This ADR was written by Claude Opus 5.5 (the model that writes ARGUS). The changes are commented “0.23.1” in the
code; the tests are in `tests/test_penhan_machine_0231.py` (22 tests, which fail with 0.23.0; two run the real
PENHAN 2026.5 of Linux with `ARGUS_TEST_PENHAN_HOME`).

## 1. What was measured

**The processors.** PENHAN 2026.5 is compiled with `-O2 -ffp-contract=off -fno-tree-vectorize -static` and its own
mathematical functions (from musl) so that Windows and Linux give the same files byte for byte (its guide: 338 of 338).
The example `disc` (30,000 protons of 200 MeV in water, one process) was run here (Intel Xeon with AVX-512, gfortran
13.3) with:

| penhmain | showers/s | files identical to the package's |
| --- | --- | --- |
| the one of the package | 418 to 425 | — |
| compiled here with PENHAN's options (`compilar.sh`) | 423 | 18 of 18 |
| the same plus `-march=native` (the Fortran; see below for the C) | 423 | 18 of 18 |
| `-O2` without `-ffp-contract=off -fno-tree-vectorize` | 438 | 18 of 18 |
| `-O2 -march=native`, without them | 440 | 3 of 18 |
| `-O3 -march=native`, without them | — | segmentation fault at the start |

With `-march=native` the C mathematical functions do not even compile on a processor with AVX-512 FP16
(`FLT_EVAL_METHOD` becomes 16 and `__rem_pio2.c` has no `EPS`). So compiling on each computer gives, at best, about 4 %,
and only by giving up the identical results that PENHAN was validated with; with its own options it gives the same
program. What makes PENHAN fast on a computer is using **all its processors** (`-j N`) or its **graphics card**, and
both depend on the computer, not on the compiler.

**The graphics cards.** The GPU programs of PENHAN 2026.5 (Windows and Linux, read from their fat binaries) carry
machine code (SASS) made for compute capability 6.1, 7.0, 7.5, 8.0, 8.6, 8.9 and 12.0 — every generation from the
GTX 10xx to the **RTX 50xx (Blackwell, 12.0)** — and PTX 9.0, which the driver translates for the H100, the B200 and
later cards. The driver picks the code made for the card; compiling with `nvcc -arch=native` on a GTX 1060 or an RTX
5060 produces the code those entries already are. Compiling there would also need CUDA 12.8 or 12.9 (CUDA 13 no longer
compiles for the GTX 10xx) and, on Windows, Visual Studio 2022: several GB that no ordinary user has. And when the
card cannot do it (any CUDA error: `exit(3)`), penhmain says why and simulates on the processors.

## 2. Decision

PENHAN is not compiled on the computer. ARGUS **examines the computer** and leaves PENHAN ready for it
(`argus/penhan/machine.py`):

1. **What it has.** The processor (its name, its processors, its instruction set: `/proc/cpuinfo`, or the registry
   and `IsProcessorFeaturePresent` on Windows) and the NVIDIA cards (`nvidia-smi`: name, compute capability, driver).
2. **Whether PENHAN has code for the card.** `bundle.parse_fatbins` reads the fat binaries of the GPU programs
   (magic `0xBA55ED50`; each image says whether it is SASS or PTX and for which compute capability). A card is
   *native* (SASS of its major version and a minor version not above its own), *jit* (PTX not above it: the first run
   waits for the driver, and the driver must be new enough for that PTX: 575 on Linux, 576 on Windows for CUDA 12.9)
   or not usable. A module without kernels (the Windows programs carry one of 1.3 kB) does not count. That replaces
   0.23.0's fixed “compute capability 6.0 or later” whenever the programs can be read (the Tesla P100, 6.0, has no
   code in PENHAN 2026.5: now ARGUS says so).
3. **A short test of PENHAN.** 2,000 photons of 1 MeV in the water of its example `agua-disco` on one processor
   (about 1.5 s) and, if there is a card it can use, 200,000 on the card. On a card without code of its own that also
   leaves the driver's translation done.
4. **The profile**, `penhan-equipo.json` in the user's data folder of ARGUS (with the key of PENHAN, the processor and
   each card with its driver).

When it runs: the **Windows installer** runs `ARGUS.exe --equipo` at the end (hidden, as the user who installs, only
with the PENHAN component; a few seconds, at most about 5 minutes; whatever happens, it ends with 0 and the
installation goes on). ARGUS itself runs it **in the background when it starts** if PENHAN, the processor, the cards
or their driver changed (on Linux, which has no installer, that is the first start). `ARGUS --equipo [REPORT]` also
works by hand.

What it changes: the Run window shows “This computer — Processor: …; Graphics card: … — PENHAN has code made for it
(Blackwell (RTX 50xx)) — tested on the NVIDIA card: it works”. The first time (until the user chooses), it chooses
**the card when the test ran on it** and **the processors, with all but one, otherwise** — and the processors also
when the case cannot run on the card (penhmain would fall back to one process). A choice saved as “the card” with
PENHAN lacking its GPU programs becomes the processors (0.23.0 went back to the user's own penhmain). `ARGUS --check`
says which cards the GPU programs have code for.

The packages: `construir.py` refuses GPU programs without code of their own for any of 6.1, 7.0, 7.5, 8.0, 8.6, 8.9
and 12.0 (“compílalo para todas”): `compilar-gpu` without `todas` builds only for the card of the computer that
compiles, and an RTX 5060 would then fall back to the processors. `argus-penhan.json` records what each GPU program
has code for.

## 3. Consequences

* A user with a GTX 1060, an RTX 5060 or no NVIDIA card gets PENHAN on what suits their computer, with the results
  Rafael validated, and nothing can fail at install time.
* If compiling on each computer is ever wanted (Rafael chose not to, 2026-12-14), the profile and the test are what
  that needs too: compile in a folder of its own, run the same test, compare it with the prebuilt one and keep
  whichever passes. It would need gfortran in the package (about 0.5 GB more on Windows) and would not include the GPU.
* Untested here: the installer step on Windows (Inno Setup is not available in the cloud) and a real card (the test
  machines have none; the fallback to the processors was run with the real PENHAN).

## 4. Building on GitHub without a second repository (14-12-2026)

Rafael chose to let the GitHub workflow build the 0.23.1 packages, “as before”, and asked Claude to do the GitHub
setup itself. ADR-036 had the workflow download the PENHAN packages from a private repository (`REPO_PENHAN`) with a
token (`TOKEN_PENHAN`). Claude cannot create a repository, a token or an Actions secret for him (and must not type a
token into a form), so the workflow now also works without them:

* With no `REPO_PENHAN`, it looks for the release `penhan-v<version of packaging/penhan.lock>` (or
  `PENHAN_ETIQUETA`) of the ARGUS repository itself, through the API with the workflow's own token
  (`github.token`, which can read drafts because the `construir` job has `contents: write`), and downloads the asset
  of its system by id. `construir.py` still accepts it only if its SHA-256 is the one in the lock.
* That release must be a **draft**: a draft is seen only by people who can write to the repository, so PENELOPE is
  not public. If it is not a draft any more, the workflow stops (“PENHAN (y PENELOPE) estarían a la vista de
  todos”). If it does not exist, it stops as before unless `ARGUS_SIN_PENHAN` is `si`.
* `REPO_PENHAN`/`TOKEN_PENHAN` keep working exactly as in 0.23.0 when they are set.

This Claude session could not create the draft release either (GitHub refuses creating releases for it), so Rafael
creates it on github.com (Releases > Draft a new release, tag `penhan-v2026.5`, the two packages of
`MejoraPenhan\instaladores`: `penhan-2026.5-windows-x64-portable.zip` and `penhan-2026.5-linux-x86_64.run`,
then **Save draft**, never “Publish”); the workflow builds the packages when the tag `v0.23.1` is pushed. Test: `tests/test_penhan_machine_0231.py::test_the_workflow_reads_penhan_from_a_draft_release`.

First run (run 49316445689) failed in that step on both systems, fixed the same day: on Windows the line printed by
`python` ends in `\r`, so the file name never matched an asset (now `| tr -d '\r'`; the 0.23.0 path with
`REPO_PENHAN` had the same fault), and the runner's `gh api` refuses to write a binary to standard output
(“terminal escape sequences”), so the asset is downloaded with `curl` (which does not forward the token on the
redirect to GitHub's storage). Both were reproduced and checked locally against the real draft (SHA-256 equal).
