# ADR-035 · Sixteenth review: random `.in` files run with the real penhmain (0.22.4)

**Status:** accepted (version 0.22.4)

## Context

On 2026-12-14 Rafael asked for another iteration looking for errors (“Haz otra iteración en busca de más fallos en
nuestro programa”). The earlier reviews (ADR-031 to ADR-034) had compared ARGUS with the real programs at the level
of *reading*: the geometry of the corpus with the real PENGEOM, random `.in` files with the reading subroutines of
`penhmain.f` (the probes), random chains of edits. What had never been compared systematically is the step after
reading: **does penhmain really run the `.in` that ARGUS accepts, and does it really stop where ARGUS says it will?**
Many checks of `simcheck.py` reproduce code of `penhmain.f`, `penelope.f` and `penhan.f` that runs after PMRDR
(PEINIT, PHINIT, HEGRID, HNANG0, the random-number generator...), and none of them had been confronted with the
program itself.

This ADR was written by Claude Opus 5.5 (the model that writes ARGUS), in the same project as ADR-033 and ADR-034.
The changes are commented “0.22.4” in the code; the tests are in `tests/test_review17_0224.py` (the test modules
count the passes: 16 was the second pass of 0.22.3; 10 tests, each of the ones that check a change fails with 0.22.3).

## Method: a differential oracle with full runs

The probe of the checks (`argus_simprobe`, ADR-006) compiles `penhmain.f` with PEINIT and PHINIT replaced by empty
routines and stops before simulating, so nothing after reading had a real counterpart. A script takes a base case
(now `tools/run_oracle.py`, see below), applies 1 to 3 random
mutations at the level of values (MSIMPA/MSIMPH/MSIMPN, SENERG/SPECTR, SKPAR, SPOSIT/SCONE/SRECTA/SBOX/SBODY,
GRIDX/Y/Z/R, NBE/NBANGL, ENDETC/EDBODY, IMPDET with IDAGEL/IDBODY/IDKPAR, ANGDET/ADENER/ADKPAR, DSMAX, EABSB,
EABSBH, IFORCE, IBRSPL, IXRSPL, EFIELD, BFIELD, EMPARC, PARINP, EPROF/EPROPM, NSIMSH/TIME, RSEED), runs the real
penhmain on it with a few showers, a memory limit and a time limit, and records how it ended: `*** END ***`, an
IRETRN, a crash or a time-out. Then ARGUS reads the same folder exactly as the Run dialog does (the errors of the
reader, of `validate_case` and of the session) and its prediction is compared with what happened: an agreement is
“no error and penhmain ended”, “an error with the IRETRN penhmain gave”, or “a predicted hang and a time-out”.

Three batches:

| Base case | Variants | Agree with 0.22.3 | The rest |
|---|---|---|---|
| `1_electrones_agua` (electrons, 3 materials) | 500 | 485 (489 with 0.22.4) | 5 real omissions of ARGUS (findings 1-3 below), 10 explained |
| the same with photons (SKPAR 2) | 300 | 293 | 7 explained, nothing new |
| the proton example of penhan (`multiruns/example`, MSIMPH, MSIMPN, EPROF, PARINP) | 160 | see the handover | |

“Explained” means that the difference is deliberate: ARGUS calls an error something on which penhmain has
undefined behaviour and happened to end (a field or a local parameter for a label that no body has: penhmain writes
it outside its arrays; GRIDZ without a radius: it uses an undefined one), or penhmain only took longer than the time
limit (TIME 0 is 100 s; the initialisation of alphas takes more than 45 s and then stops where ARGUS said).

## Findings and decisions

### 1. An electric field that accelerates the particles above the tables (IRETRN 1201 or a crash)

penhmain calls PEINIT with the highest energy of the source, and PENELOPE builds its tables only up to
`EU = 1.00001·EPMAX`. In an electric field, a charged particle can gain energy; if it goes above EU, START stops the
run with “START. E out of range” (IRETRN 1201), or penhmain crashes (SIGSEGV) in the interpolation. With the real
penhmain, 10 MeV electrons and EFIELD in the air of the test case: 1e3 V/cm ran, 1e4 and 1e5 V/cm stopped with
IRETRN 1201, 1e6 V/cm crashed; in water, 1e5 V/cm ran. ARGUS said nothing.

**Decision:** a warning (code 1201) for EFIELD when the field is not weaker than the smallest (restricted) energy
loss of electrons and positrons in the material of the body, about 1 MeV·cm²/g times its density (read from the
header of its `.mat`); without the density, from 1e3 V/cm. It is a warning, not an error: whether a particle really
gains that much depends on the direction of the field and the paths. The warning says how to leave room: give the
energy as a spectrum (SPECTR) whose last energy is the highest one the particles can reach, with probability 0 in
the bins above the real energies (verified with the real penhmain: SPECTR 1e7 1 / 1.00001e7 0 / 2e7 0 with
1e4 V/cm in air ran to the end). With phase-space files: raise EPMAX.

### 2. A source below the absorption energies: “The energy interval is too narrow.” (IRETRN 1004 and 40005)

PEINIT tabulates from EMIN, the lowest absorption energy of all the declared materials (the ones that are not below
EMAX are lowered to 0.9999·EMAX; never below 50 eV), to EMAX, and stops with IRETRN 1004 if `EMAX < EMIN + 10 eV`.
With the usual MSIMPA (1e5 1e4 1e5) and a source of a few keV, EMIN = 0.9999·EMAX and the run stops before
simulating anything. With protons and alphas, HEGRID (`penhan.f`) does the same with EABSH (never below 100 keV) and
stops if `EMIN > EMAX − 1 eV` (IRETRN 40005): a source of exactly 100 keV, which the check of IRETRN 3043 lets
through. ARGUS only warned that the primary particles are absorbed as soon as they enter the material.

**Decision:** errors 1004 and 40005 with the same arithmetic, on the line of the source energy, saying what to
lower (MSIMPA of at least one material) or to raise (the energy of the protons). When one of them is given, the
warning about absorbed primaries is not (penhmain does not get to simulate). Verified with the real penhmain:
SENERG 1000 eV → 1004; the same with EABS(e−) = 500 eV in one material → runs; all EABS at 50 eV: SENERG 55 → 1004,
SENERG 65 → runs; protons of 1e5 eV → 40005, of 1.01e5 eV → go on.

### 3. RSEED 0 0 makes penhmain hang

RAND (`rita.f`) is the combination of two multiplicative generators; a seed 0 (or equal to the modulus,
2147483563 or 2147483399) stays 0 forever. With **both** at 0, RAND returns always the same number,
1 − 4.7e-10, and the rejection loops of the sampling never end: two of the random variants with `RSEED 0 0` did not
end, while 0 5 and 5 0 ran (RAND goes on with the other generator). ARGUS treated `0 0` as one more case of
“the seeds must be positive integers” (a warning).

**Decision:** an error (“penhmain would hang in its sampling loops”) when both seeds are 0 or equal to their
modulus, with a first seed that is not negative (a negative first seed selects a pre-calculated pair: RAND0 sets
both). One seed at 0 stays a warning.

### 4. NBE with an empty window: what penhmain really does

penhmain does not check the energy window of the emerging particles (HNANG0): with EU below EL, it runs to the end
and `energy-up.dat`/`energy-down.dat` list the bins in reverse order, all with probability 1e-35 (verified with
`NBE 12E6 2E6 10`). ARGUS gave an error that suggested penhmain would stop; in the three random variants penhmain
ended. **Decision:** it stays an error (the spectrum is useless) but the message says that penhmain does not check
it and what comes out. (NBE with 0 bins does stop penhmain when it reads the line, IRETRN 3025: unchanged.)

## Consequences

* The differential oracle is a new kind of review: it confronts the checks of ARGUS with the whole program, not only
  with its reading. It stays in the repository as `tools/run_oracle.py CASE.in --out DIR --n N --seed S
  --penhmain EXE` (generic: it changes the values of the lines of the case and adds keywords where penhmain reads
  them, with the labels of the bodies of its geometry; `--compare-only` compares again after changing ARGUS), so that
  a later review can run it with other cases and seeds. It is not part of the test suite (each variant runs
  penhmain for seconds). It **copies** the files of the case into the folder of each variant and deletes them
  afterwards: its first version made hard links, and penhmain, which writes its outputs (`geometry.rep`, the `.dat`
  files...) over whatever is there, wrote through them into the folder of the case. A test checks it.
* `simcheck.py` gains `_energy_interval`, `_peinit_emax`, `_field_energy` and `_material_density`; the constants
  `FIELD_LOSS`, `FIELD_UNKNOWN`, `RAND_M1`, `RAND_M2`.
* No change in the files ARGUS writes; only in what it says before running.
