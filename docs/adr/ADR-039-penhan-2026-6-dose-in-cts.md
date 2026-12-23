# ADR-039 · PENHAN 2026.6: the dose in CTs, corrected at its origin (0.23.3)

**Status:** accepted (version 0.23.3)

## Context

ADR-010 found that penhmain 2025, inside a CT, takes the continuous energy loss of charged particles with the density
of the `.mat` and not with that of each voxel (CTTRACK). ARGUS could only warn and reduce the error, splitting each
tissue by density (ADR-011). ADR-038 found the same fault in PENHAN 2026.5, the one ARGUS ships, and left it open: it
is a fault of that program. On 2026-12-22 Rafael answered: “si puedes solucionarlo, solucionalo en todos los sitios,
incluso en MejoraPenhan”.

## The fault

`CTSTEP` moves the particle through the voxels, deposits in each one the energy lost with the density of that voxel and
leaves in `E` the energy that remains. `CTTRACK` then threw that `E` away and calculated it again from the whole step
with `SSOFT`, the stopping power for the density of the `.mat`:

```fortran
          E0SEGM=EORIG
          DEE=MIN(SSOFT*DSEF,EORIG)      ->      DEE=EORIG-E
          E=MAX(EORIG-DEE,2.0D-16)               (removed)
```

So the energy that was deposited and the energy that the particle lost were different numbers. The check used here
does not need a reference: if the density of every voxel is multiplied by ρ and every length divided by ρ, nothing
changes in g/cm², and with the same seeds the results must be the same numbers.

| Water, same seeds | ρ = 1 | ρ = 1.3 before | ρ = 1.3 now | ρ = 0.5 before | ρ = 0.5 now |
|---|---|---|---|---|---|
| 150-MeV protons: energy deposited by each (MeV) | 146.7 | 187.0 | 146.7 | 75.9 | 146.5 |
| the same: depth of 80 % of the peak (g/cm²) | 15.90 | 20.32 | 15.90 | 8.28 | 15.89 |
| 10-MeV electrons: energy deposited (MeV) | 9.78 | 11.93 | 9.77 | 5.47 | 9.82 |
| 6-MeV photons: energy deposited (MeV) | 2.28 | 2.86 | 2.27 | 1.43 | 2.60 (±0.2) |

With layers of densities 0.5 and 1.5 in turn, or 2.0 and empty voxels, the depths (in g/cm²) at which 10, 50, 90 and
99 % of the energy has been left are those of uniform water within the uncertainty.

## Found while checking it, corrected too

* **Fields in a CT.** With an electric or magnetic field, the distance to the next interaction was not converted to
  the density of the voxel either (`JUMP` works with that of the `.mat`). Checked in the same way, with B multiplied
  by ρ: 10-MeV electrons, 4.38, 3.89 and 6.11 MeV before (ρ = 1, 1.3, 0.5); 4.38, 4.50 and 4.44 (±0.15) now.
* **Times of flight.** `SHOWER` called `DPAGE` twice for each step, in every geometry, and once more in a CT: the age
  distributions of the impact detectors (`IDAGEL`, `IDAGEF`) had all their times multiplied by two. 10-MeV photons
  crossed 30 cm of water in 2.01 ns; light takes 1.00 ns, and now they do too.
* **Detectors behind a CT.** A particle that went out of the CT to vacuum was ended there even with a body farther on,
  and one that went to a body in contact with the CT was not counted by the impact detector of that body. Now it is
  followed and counted as at any other surface.

The four are in the original code of the University of Barcelona (version 2025). They are the scripts `p16` to `p19` of
`src/cambios` in PENHAN 2026.6, and they apply without changes to the original `penhmain.f`.

What does not have voxels, times or detectors behind a CT does not change: with the same seeds, the eight examples of
PENHAN without a CT give the same files as PENHAN 2026.5; in `ctbox`, whose CT has the density of its `.mat`, only the
last figure of some tracks changes. The GPU programs do not simulate CTs, fields or impact detectors (those cases go to
the processors), so they are the same files as in 2026.5, as are penhmat and penhmain-sum. The new `penhmain.exe` was
compared with that of Linux in twelve cases with Wine: 358 of 358 files are identical.

## Decision

1. ARGUS ships PENHAN 2026.6 (`packaging/penhan.lock`). The GitHub workflow will look for its packages in the draft
   release `penhan-v2026.6`.
2. Whether a warning is needed depends on the program that will run the case. For PENHAN of ARGUS its version says it
   (`bundle.CT_FIXED_VERSION`, `bundle.ct_fixed`); “My penhmain has CTTRACK fixed” is still about the user's own
   penhmain. An unknown version is taken as not corrected.
3. ARGUS now also warns about the times of flight and the detectors behind a CT, for the programs that have those
   faults.
4. When PENHAN 2026.6 is the program chosen to run the simulations, a CT is imported with “Do not split” by default:
   each tissue is one material, with less to prepare and more of the ten materials of penhmain free. “Automatic” is
   still there for those who will run it with another penhmain, and if a CT that was not split is going to be run with
   one of those, ARGUS warns as before.

## Consequences

* The doses in CTs calculated with penhmain 2025 or PENHAN up to 2026.5 are wrong wherever the density of the voxels is
  not that of the `.mat`. With tissues split by density the error is the one that ARGUS estimated on import; without
  that, the simulations should be run again.
* The user's own penhmain has to be compiled again from the corrected source, and the option checked.

## Not done

* The corrected `penhmain.exe` ran under Wine, not on a real Windows from here.
