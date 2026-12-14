"""The sections of the penhmain .in and the help of each keyword (0.21.0, ADR-030).

The sections are those of ``penhmain-layout.in`` (penhan manual, section 6.1), in the order in which penhmain
reads them, grouped in the six areas of the PenGUIn window (job, source, materials, geometry, variance reduction,
detectors and output). The help of each keyword says what the line does, what each value is (with its unit) and what
penhmain does without the line. It is written for ARGUS from the penhan manual (2025) and checked against penhmain.f
2025, which sometimes differs from the manual: where they differ, the help says what penhmain 2025 does (as ARGUS
reads the .in).
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from .keywords import SPEC

# ---------------------------------------------------------------------------------------------------------------------
# Sections and areas
# ---------------------------------------------------------------------------------------------------------------------

AREAS = ("Job", "Source", "Materials", "Geometry", "Variance reduction", "Detectors and output")


@dataclass(frozen=True)
class InSection:
    key: str
    title: str  # the name of the penhan manual (penhmain-layout.in)
    keywords: tuple[str, ...]
    area: str
    what: str  # one line for the outline and the search


SECTIONS: tuple[InSection, ...] = (
    InSection("title", "Title", ("TITLE",), "Job",
              "The title of the job: the first line of the .in"),
    InSection("source", "Source definition",
              ("SKPAR", "SRNUCL", "SENERG", "SPECTR", "SLINES", "SGPOL", "SPOSIT", "SBOX", "SBODY", "SCONE",
               "SRECTA"), "Source",
              "Primary particles, their energy, where they start and in which directions"),
    InSection("psf", "Input phase-space files", ("IPSFN", "IPSPLI", "WGTWIN", "EPMAX"), "Source",
              "Particles read from phase-space files instead of the source"),
    InSection("materials", "Material data and simulation parameters", ("MFNAME", "MSIMPA", "MSIMPH", "MSIMPN"),
              "Materials", "The .mat file of each material and its simulation parameters"),
    InSection("geometry", "Geometry and local simulation parameters",
              ("GEOMFN", "PARINP", "DSMAX", "EABSB", "EABSBH"), "Geometry",
              "The geometry file, its replacement parameters and the parameters of some bodies"),
    InSection("fields", "Electromagnetic fields", ("PFIELD", "EFIELD", "BFIELD"), "Geometry",
              "Electric and magnetic fields in bodies"),
    InSection("variance", "Variance reduction (interaction forcing, bremsstrahlung and x-ray splitting)",
              ("IFORCE", "IBRSPL", "IXRSPL"), "Variance reduction",
              "Interaction forcing, bremsstrahlung splitting and x-ray splitting"),
    InSection("emerging", "Emerging particles: energy and angular distributions", ("NBE", "NBANGL"),
              "Detectors and output", "Energy and angular distributions of the particles that leave the system"),
    InSection("impact", "Impact detectors",
              ("IMPDET", "IDSPC", "IDPSF", "IDFLNC", "IDAGEL", "IDAGEF", "IDBODY", "IDKPAR"),
              "Detectors and output", "Spectra (and phase-space file) of the particles that enter bodies"),
    InSection("angular", "Outer angular detectors", ("ANGDET", "ADENER", "ADKPAR", "ADSPC"),
              "Detectors and output", "Spectra of the particles that leave the system in a range of directions"),
    InSection("energy", "Energy-deposition detectors", ("ENDETC", "EDSPC", "EDBODY"), "Detectors and output",
              "Distribution of the energy deposited in bodies (pulse height)"),
    InSection("dose", "Absorbed dose distribution", ("GRIDX", "GRIDY", "GRIDZ", "GRIDR"), "Detectors and output",
              "Dose map in a box, a cylinder or a sphere of voxels"),
    InSection("external", "Mapping an external process", ("EPROF", "EPROPM"), "Detectors and output",
              "Map of an external process given by its cross section"),
    InSection("job", "Job properties", ("RESUME", "DUMPTO", "DUMPP", "LTRACK", "NSIMSH", "TIME", "RSEED"), "Job",
              "Number of showers, time, dump files, track files and seeds"),
)

SECTION_BY_KEY = {s.key: s for s in SECTIONS}
_SECTION_OF = {kw: s for s in SECTIONS for kw in s.keywords}


def section_of(keyword: str) -> InSection | None:
    """The section of a keyword ("SENERG", or "SENERG" padded to 6 characters)."""
    return _SECTION_OF.get(keyword.strip().upper())


# ---------------------------------------------------------------------------------------------------------------------
# Help of each keyword
# ---------------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class KeywordHelp:
    keyword: str
    what: str  # what the line does (one or two sentences)
    values: tuple[tuple[str, str], ...] = ()  # (name in the manual, meaning and unit)
    default: str = ""  # what penhmain does without the line
    notes: tuple[str, ...] = ()
    lines: str = ""  # how many lines ("One line for each body, up to 50")


_PARTICLES = "1 electrons, 2 photons, 3 positrons, 4 protons, 5 alphas, 6 neutrons"
_FILE20 = "file name, up to 20 characters, in the folder of the .in"
_BINS = ("number of bins; with a negative value, |NBE| bins of equal width on a logarithmic scale")
_BODY = ("body: its number (the one PENGEOM assigns, as in geometry.rep) or its user label between apostrophes "
         "('BOD1'); bodies of a cloned module or of an INCLUDE have no label")
_BODY_OR_MAT = _BODY + "; a negative value −M means all the bodies made of material M"


def _h(keyword, what, values=(), default="", notes=(), lines=""):
    return KeywordHelp(keyword, what, tuple(values), default, tuple(notes), lines)


_HELP = [
    # -- Title -----------------------------------------------------------------------------------------------------
    _h("TITLE", "The title of the job, up to 65 characters. It must be the first line of the .in.",
       [("Title", "free text (columns 8 to 72)")],
       "None: penhmain stops if the .in does not start with TITLE.",
       ["penhmain writes the title in the dump files and checks it when it resumes (RESUME): change the title when "
        "the problem changes, so that a dump file of another problem is not resumed by mistake."]),
    # -- Source definition -----------------------------------------------------------------------------------------
    _h("SKPAR", "Type of the primary particles.",
       [("KPARP", "1 electrons, 2 photons, 3 positrons, 4 protons, 5 alphas; 0 a radioactive source (requires the "
                  "SRNUCL line). Primary neutrons are not allowed")],
       "KPARP = 1 (electrons)."),
    _h("SRNUCL", "Radioactive source: the decay data of one radionuclide, in the PenNuc format of the NUCLEIDE "
                 "database (http://www.lnhb.fr/nuclear-data/nuclear-data-table/).",
       [("FNAME", "the .nuc file of the nuclide, in the folder of the .in")],
       "None (only with SKPAR 0).",
       ["The files pdrelax.p11 and pdatconf.p14 of the PENELOPE database must also be in the folder of the .in.",
        "The particles of each decay are emitted isotropically, whatever the energy and direction lines say.",
        "Keep the source close to the origin of coordinates (rounding errors)."]),
    _h("SENERG", "Initial energy of the primary particles of a monoenergetic source.",
       [("SE0", "energy, in eV")],
       "None: the source needs SENERG, an energy spectrum (SPECTR or SLINES), a radioactive source or phase-space "
       "files."),
    _h("SPECTR", "Continuous energy spectrum, as a histogram: each line gives the lower end of an energy bin and its "
                 "relative probability.",
       [("Ei", "lower end of the bin, in eV"), ("Pi", "relative probability of the bin (integrated over the bin)")],
       "None.",
       ["The upper end of the spectrum is given by a last line with Ei equal to that energy and a negative Pi.",
        "The lines can be in any order; the probabilities need not add up to 1."],
       "Up to 250 lines."),
    _h("SLINES", "Energy spectrum made of discrete lines: each line gives an energy and its relative probability.",
       [("Ei", "energy of the line, in eV"), ("Pi", "relative probability of the line")],
       "None.", ["The lines can be in any order."], "Up to 250 lines."),
    _h("SGPOL", "Polarized primary photons: activates the polarization effects in photon scattering.",
       [("SP1", "degree of linear polarization at 45° azimuth"), ("SP2", "degree of circular polarization"),
        ("SP3", "degree of linear polarization at 0° azimuth")],
       "SP1 = SP2 = SP3 = 0 (unpolarized).",
       ["Secondary photons are emitted unpolarized; other particles are always unpolarized."]),
    _h("SPOSIT", "Position of the source: the point source, or the center of the source box (SBOX).",
       [("SX0, SY0, SZ0", "coordinates, in cm")], "SX0 = SY0 = SZ0 = 0."),
    _h("SBOX", "Extended source: a box (right prism with edges along the axes) centered at SPOSIT, with uniform "
               "activity.",
       [("SSX, SSY, SSZ", "lengths of the sides of the box, in cm")], "0, 0, 0 (a point source).",
       ["With SBODY lines, only the points of the box inside those bodies emit."]),
    _h("SBODY", "Active body of an extended source: only the points of the source box that are inside the active "
                "bodies emit.",
       [("KB", _BODY)], "None (the whole box emits).",
       ["penhmain samples points in the box and keeps those inside the active bodies: the fraction of the box they "
        "occupy is the efficiency of the sampling (penhmain warns when it is below 0.005).",
        "It requires the SBOX line."],
       "One line for each active body."),
    _h("SCONE", "Conical beam: the initial directions are uniformly distributed within a cone.",
       [("THETA, PHI", "polar and azimuthal angles of the axis of the beam, in deg"),
        ("ALPHA", "semi-aperture of the cone, in deg: 0 a pencil beam (one direction), 180 isotropic")],
       "THETA = PHI = ALPHA = 0: a pencil beam along +z.",
       ["If the .in has both SCONE and SRECTA, the conical beam is used."]),
    _h("SRECTA", "Rectangular beam: the initial directions are uniformly distributed within a rectangular window on "
                 "the unit sphere.",
       [("THETAL, THETAU", "limits of the polar angle, in deg"),
        ("PHIL, PHIU", "limits of the azimuthal angle, in deg")],
       "All 0: a pencil beam along +z.",
       ["THETAL = THETAU and PHIL = PHIU give one direction; 0, 180, 0, 360 give an isotropic source."]),
    # -- Input phase-space files -----------------------------------------------------------------------------------
    _h("IPSFN", "Input phase-space file: the initial states of the particles (primary and secondary) are read from "
                "these files, one after another, instead of the source.",
       [("FNAME", _FILE20)], "None.",
       ["The source lines are then ignored, and photons are taken as unpolarized.",
        "Each line of a phase-space file has: KP, E (eV), X, Y, Z (cm), U, V, W, WGHT, ILB(1:4) and NSHI (the "
        "increment of the shower number). penhmain writes them with an impact detector with IPSF = 1.",
        "EPMAX must be at least the highest energy in the files: penhmain crashes if it finds a larger one."],
       "Up to 100 files."),
    _h("IPSPLI", "Splitting of the particles of the phase-space files: each one is split into NSPLIT copies with the "
                 "weight divided by NSPLIT.",
       [("NSPLIT", "splitting number")], "NSPLIT = 1 (no splitting).",
       ["The files have a latent uncertainty: too much splitting gives smooth results with large error bars."]),
    _h("WGTWIN", "Weight window of the particles of the phase-space files: lighter ones play Russian roulette, heavier "
                 "ones are split.",
       [("WGMIN, WGMAX", "lower and upper limits of the window")],
       "WGMIN = 0.5, WGMAX = 1.5 in penhmain 2025 (the manual says 1e-35 and 1e35, no action).",
       ["The window takes precedence over IPSPLI."]),
    _h("EPMAX", "Highest energies of the particles in the phase-space files: the upper limits of the simulation "
                "tables.",
       [("EPMAX", "highest energy of electrons, photons and positrons, in eV"),
        ("EHMAX", "highest energy of protons, alphas and neutrons, in eV")],
       "1e9 eV (1 GeV) for both: valid, but the interpolation is not optimal.",
       ["Needed with phase-space files; penhmain crashes if a particle has a higher energy.",
        "Above 1 GeV (the database limit) the cross sections are extrapolated."]),
    # -- Materials -------------------------------------------------------------------------------------------------
    _h("MFNAME", "The material data file (.mat) of a material, generated with penhmat. The first MFNAME line is "
                 "material 1 of the geometry, the second material 2, and so on.",
       [("FNAME", _FILE20)], "None: penhmain stops without at least one material.",
       ["Each material is a block of four lines: MFNAME, MSIMPA, MSIMPH and MSIMPN.",
        "The same .mat can be declared twice to give different simulation parameters to different bodies.",
        "Up to MAXMAT materials (10 in the distributed penelope.f)."],
       "One block for each material, in the order of the material numbers."),
    _h("MSIMPA", "Simulation parameters of electrons, photons and positrons in this material.",
       [("EABS(1:3)", "absorption energies of electrons, photons and positrons, in eV (at least 50 eV)"),
        ("C1, C2", "elastic scattering parameters (between 0 and 0.2)"),
        ("WCC", "cutoff energy loss for hard inelastic collisions, in eV"),
        ("WCR", "cutoff energy loss for hard bremsstrahlung emission, in eV (at least 10 eV; a negative value is "
                "passed to PENELOPE as −10 eV)")],
       "EABS = 50 eV, C1 = C2 = 0.05, WCC = WCR = 500 eV (the initial values in penhmain 2025; the manual describes "
       "other defaults).",
       ["Particles are absorbed (their simulation ends) when their energy falls below EABS: larger values make the "
        "simulation faster where the details do not matter.",
        "Section 6.2 of the penhan manual explains how to choose them."]),
    _h("MSIMPH", "Simulation parameters of protons, alphas and neutrons in this material.",
       [("EABSH(1:3)", "absorption energies of protons, alphas and neutrons, in eV (at least 100 keV)"),
        ("C1H, C2H", "elastic scattering parameters (between 0 and 0.2)"),
        ("WCCH", "cutoff energy loss for hard inelastic collisions of protons and alphas, in eV")],
       "EABSH = 100 keV, C1H = C2H = 0.05, WCCH = 2 keV (the initial values in penhmain 2025).",
       ["Only used with protons, alphas or a radioactive source (SKPAR 4, 5 or 0)."]),
    _h("MSIMPN", "Parameters of the neutrons in this material.",
       [("FNABS", "fraction of the kinetic energy of a neutron absorbed on the spot in its nuclear reactions"),
        ("FORCEN", "forcing factor of the elastic collisions of neutrons")],
       "FNABS = 1, FORCEN = 500.",
       ["Only used with protons, alphas or a radioactive source (SKPAR 4, 5 or 0)."]),
    # -- Geometry --------------------------------------------------------------------------------------------------
    _h("GEOMFN", "The PENGEOM geometry definition file.",
       [("FNAME", _FILE20)], "None: penhmain stops without it.",
       ["With a CT (voxel) box, penhmain tracks photons in it with Woodcock (delta) scattering and writes the dose "
        "in each voxel.",
        "The bodies are named in the .in by their PENGEOM number or by their user label between apostrophes."]),
    _h("PARINP", "Replacement parameter: its value replaces the numbers of the geometry file marked with index IP.",
       [("IP", "index of the parameter"), ("PARINP(IP)", "the value")], "None.",
       ["A short description (10 characters) can follow the value: penhmain does not read it."],
       "One line for each parameter."),
    _h("DSMAX", "Maximum step length of charged particles in a body.",
       [("KB", _BODY), ("DSMAX", "maximum step length, in cm")], "1e9 cm (no limit).",
       ["It only matters in thin bodies: about one tenth of their thickness, or less."],
       "One line for each body, up to 50."),
    _h("EABSB", "Local absorption energies of electrons, photons and positrons in a body.",
       [("KB", _BODY), ("EABSB(1:3)", "absorption energies of electrons, photons and positrons in the body, in eV")],
       "Those of the material (no action).",
       ["They only take effect when they are larger than those of the material: to stop the simulation sooner in "
        "regions of no interest."],
       "One line for each body, up to 50."),
    _h("EABSBH", "Local absorption energies of protons, alphas and neutrons in a body.",
       [("KB", _BODY), ("EABSBH(1:3)", "absorption energies of protons, alphas and neutrons in the body, in eV")],
       "Those of the material (no action).", lines="One line for each body, up to 50."),
    # -- Fields ----------------------------------------------------------------------------------------------------
    _h("PFIELD", "Accuracy of the tracking in electromagnetic fields.",
       [("ULDE", "maximum relative change of the energy along a step"),
        ("ULDV", "maximum relative change of the velocity along a step")],
       "ULDE = ULDV = 0.05."),
    _h("EFIELD", "Uniform electric field in a body or module.",
       [("KB", "body or module: its number or its label"), ("EX, EY, EZ", "components of the field, in V/cm")],
       "No field.",
       ["Particles cross the voids (material 0) in straight lines: fill a void with a very thin material to have a "
        "field in it.",
        "A field in a body is incompatible with interaction forcing and bremsstrahlung splitting in it."],
       "One line for each body or module, up to 100."),
    _h("BFIELD", "Uniform magnetic field in a body or module.",
       [("KB", "body or module: its number or its label"), ("BX, BY, BZ", "components of the field, in gauss")],
       "No field.",
       ["Particles cross the voids (material 0) in straight lines: fill a void with a very thin material to have a "
        "field in it.",
        "A field in a body is incompatible with interaction forcing and bremsstrahlung splitting in it."],
       "One line for each body or module, up to 100."),
    # -- Variance reduction ----------------------------------------------------------------------------------------
    _h("IFORCE", "Interaction forcing: interactions of type ICOL of particles KP happen FORCER times more often in a "
                 "body, with their weights reduced accordingly.",
       [("KB", _BODY_OR_MAT), ("KP", "particle: " + _PARTICLES.replace(", 6 neutrons", "") + " (not neutrons)"),
        ("ICOL", "interaction (Table 2 of the manual): for electrons and positrons 1 hinge, 2 hard elastic, 3 hard "
                 "inelastic, 4 bremsstrahlung, 5 inner-shell ionization (6 annihilation of positrons); for photons "
                 "1 Rayleigh, 2 Compton, 3 photoelectric, 4 pair production; for protons and alphas 6 nuclear"),
        ("FORCER", "forcing factor (> 1). A negative value −F: charged particles undergo on average F interactions "
                   "in their range; photons have a mean free path F"),
        ("WLOW, WHIG", "weight window where forcing is applied")],
       "No forcing.",
       ["The gain (or loss) of efficiency is hard to predict: try several values of FORCER.",
        "Energy-deposition detectors are not allowed with interaction forcing or splitting."],
       "One line for each body and interaction, up to 100."),
    _h("IBRSPL", "Bremsstrahlung splitting in a body: each bremsstrahlung photon of electrons and positrons is split "
                 "into IBRSPL photons.",
       [("KB", _BODY_OR_MAT), ("IBRSPL", "splitting factor")], "No splitting.",
       ["It only acts where interaction forcing is active (in the same body), within its weight window."],
       "One line for each body, up to 100."),
    _h("IXRSPL", "X-ray splitting in a body: each characteristic x ray (of the second generation) is split into IXRSPL "
                 "x rays emitted in random directions.",
       [("KB", _BODY_OR_MAT), ("IXRSPL", "splitting factor")], "No splitting.",
       lines="One line for each body, up to 100."),
    # -- Emerging particles ----------------------------------------------------------------------------------------
    _h("NBE", "Energy distributions of the particles that leave the system: the energy window and its bins.",
       [("EL, EU", "lower and upper limits of the window, in eV; with EU below 50 eV (0, say), the upper limit is "
                   "the highest energy of the source"), ("NBE", _BINS + " (at most 1,000)")],
       "EL = 0, EU = 1 GeV, 100 bins (the initial values in penhmain 2025).",
       ["“Upbound” and “downbound” in the output files are the particles that leave moving up (w > 0) and down "
        "(w < 0)."]),
    _h("NBANGL", "Angular distributions of the particles that leave the system: the bins of the polar and azimuthal "
                 "angles.",
       [("NBTH", "bins of the polar angle θ (at most 900); negative: on a logarithmic scale above 0.01°"),
        ("NBPH", "bins of the azimuthal angle φ (at most 180); 1 is the azimuthal average")],
       "NBTH = 90, NBPH = 1."),
    # -- Impact detectors ------------------------------------------------------------------------------------------
    _h("IMPDET", "Starts an impact detector: it scores the particles that enter its active bodies (IDBODY) from a "
                 "body that is not part of it.",
       [("EL, EU", "energy window, in eV; with EU below 50 eV (0, say), the upper limit is the highest energy of the "
                   "source"), ("NBE", _BINS + " (at most 1,000)"),
        ("IPSF", "1: write a phase-space file with the particles that enter (only one detector); 0: no"),
        ("IDCUT", "0: the particles that enter are absorbed; 1: they go on unaffected; 2: they go on, and the "
                  "fluence spectrum in the detector is also scored")],
       "None.",
       ["The spectrum is given per primary particle and per eV; a particle that enters again is counted again "
        "(unless IDCUT = 0).",
        "Phase-space files grow fast: use IPSF = 1 with care."],
       "Up to 5 detectors; each one is a block of lines that starts with IMPDET."),
    _h("IDSPC", "Name of the spectrum file of the impact detector.", [("FNAME", "file name, up to 20 characters")],
       "spc-impdet-##.dat (## the number of the detector)."),
    _h("IDPSF", "Name of the phase-space file of the impact detector (with IPSF = 1).",
       [("FNAME", "file name, up to 20 characters")], "psf-impdet.dat."),
    _h("IDFLNC", "Name of the file with the fluence spectrum of the impact detector (only with IDCUT = 2).",
       [("FNAME", "file name, up to 20 characters")], "fln-impdet-##.dat."),
    _h("IDAGEL", "Age distribution of the detected particles: the time since their primary particle (or decay) "
                 "started.",
       [("AGEL, AGEU", "age interval, in s (AGEU must always be given)"),
        ("NAGE", "number of bins; negative: on a logarithmic scale (from 1e-20 s)")],
       "No age distribution."),
    _h("IDAGEF", "Name of the file with the age distribution of the impact detector.",
       [("FNAME", "file name, up to 20 characters")], "age-impdet-##.dat."),
    _h("IDBODY", "Active body of the impact detector.",
       [("KB", _BODY)], "None.",
       ["A body cannot belong to two impact detectors, and it cannot be a void (material 0): fill a detector outside "
        "the system with a very thin material."],
       "One line for each body, up to 50."),
    _h("IDKPAR", "Type of particle that the impact detector detects (the others cross it as if it were not there).",
       [("KP", _PARTICLES)], "All the particles are detected.",
       ["It can make bodies opaque to one kind of particle (with IDCUT = 0)."],
       "One line for each type."),
    # -- Outer angular detectors -----------------------------------------------------------------------------------
    _h("ANGDET", "Starts an outer angular detector: it scores the particles that leave the system with directions in "
                 "a window of polar and azimuthal angles.",
       [("THETA1, THETA2", "limits of the polar angle, in deg"),
        ("PHI1, PHI2", "limits of the azimuthal angle, in deg: both in (0, 360] or both in [−180, 180)")],
       "0, 90, 0, 360.",
       ["The spectrum is given per primary particle, per eV and per unit solid angle.",
        "With axial symmetry around z, annular detectors (φ from 0 to 360°) are more efficient."],
       "Up to 5 detectors; each one is a block that starts with ANGDET."),
    _h("ADENER", "Energy window and bins of the angular detector.",
       [("EL, EU", "energy window, in eV; with EU below 50 eV (0, say), the upper limit is the highest energy of the "
                   "source"), ("NBE", _BINS + " (at most 1,000)")],
       "EL = 0, EU = the highest energy of the source, 100 bins (penhmain 2025)."),
    _h("ADKPAR", "Type of particle that the angular detector detects (only one).", [("KP", _PARTICLES)],
       "All the particles are detected."),
    _h("ADSPC", "Name of the spectrum file of the angular detector.", [("FNAME", "file name, up to 20 characters")],
       "spc-angdet-##.dat."),
    # -- Energy-deposition detectors -------------------------------------------------------------------------------
    _h("ENDETC", "Starts an energy-deposition detector: the distribution of the energy deposited in its active bodies "
                 "per primary shower (pulse-height spectrum).",
       [("EL, EU", "energy window, in eV; with EU below 50 eV (0, say), the upper limit is the highest energy of the "
                   "source"), ("NBE", _BINS + " (at most 1,000)")],
       "None.",
       ["Not allowed with interaction forcing or bremsstrahlung or x-ray splitting: the spectrum would be biased."],
       "Up to 5 detectors; each one is a block that starts with ENDETC."),
    _h("EDSPC", "Name of the spectrum file of the energy-deposition detector.",
       [("FNAME", "file name, up to 20 characters")], "spc-enddet-##.dat."),
    _h("EDBODY", "Active body of the energy-deposition detector.", [("KB", _BODY)], "None.",
       ["A body cannot belong to two energy-deposition detectors."], "One line for each body, up to 100."),
    # -- Absorbed dose distribution --------------------------------------------------------------------------------
    _h("GRIDX", "Dose box: its limits along x and the number of voxels.",
       [("XL, XU", "x coordinates of the faces of the box, in cm"), ("NDBX", "number of bins (at most 101)")],
       "None.",
       ["Odd numbers of bins put the central axes through the centers of the voxels.",
        "With a CT, align the dose planes with the CT planes to avoid artifacts."]),
    _h("GRIDY", "Dose box: its limits along y and the number of voxels.",
       [("YL, YU", "y coordinates of the faces of the box, in cm"), ("NDBY", "number of bins (at most 101)")],
       "None."),
    _h("GRIDZ", "Dose box: its limits along z and the number of voxels.",
       [("ZL, ZU", "z coordinates of the faces of the box, in cm"), ("NDBZ", "number of bins (at most 401)")],
       "None."),
    _h("GRIDR", "Dose in a cylinder around the z axis (with GRIDZ alone) or in a sphere around the origin (alone).",
       [("RU", "radius, in cm"), ("NDBR", "number of radial bins (at most 101)")], "None.",
       ["Only one dose distribution is allowed: a box (GRIDX, GRIDY, GRIDZ), a cylinder (GRIDZ, GRIDR) or a sphere "
        "(GRIDR).",
        "If the symmetry does not hold, the masses of the voxels may be wrong."]),
    # -- External process ------------------------------------------------------------------------------------------
    _h("EPROF", "Map of an external process (on the dose grid): the table of its molecular cross section.",
       [("FNAME", "file with two columns: kinetic energy of the projectile (eV, strictly increasing) and cross "
                  "section per molecule (cm²)")],
       "None.",
       ["Only one process, in one material; it needs the dose grid.",
        "With a zero or negative cross section, the map is the fluence of the activating particles (cm⁻²)."]),
    _h("EPROPM", "Particle that activates the external process and the material where it acts.",
       [("KP", _PARTICLES), ("MAT", "material number")], "None (it must follow EPROF)."),
    # -- Job properties --------------------------------------------------------------------------------------------
    _h("RESUME", "Resume the simulation from a dump file: the counters of the previous run are read and the "
                 "simulation goes on.",
       [("FNAME", _FILE20)], "Off.",
       ["The .in must be consistent with the one that wrote the dump file (same geometry, source and tallies): "
        "penhmain checks the title.",
        "If the desired number of showers had not been reached, more time is added."]),
    _h("DUMPTO", "Write a dump file at the end of the run (and at each dump), to resume it later.",
       [("FNAME", _FILE20)], "Off (but see DUMPP).", ["An existing file with that name is overwritten."]),
    _h("DUMPP", "Dumping period: every DUMPP seconds penhmain writes the results and the dump file.",
       [("DUMPP", "period, in s")],
       "penhmain 2025 dumps once a day (dump.dmp if there is no DUMPTO); with DUMPP ≥ 1e10 it never dumps.",
       ["The value is kept between 30 s and one day.",
        "Each dump halts the simulation for a moment: not too short. ARGUS uses the dumps to follow the simulation "
        "and to compute the time left."]),
    _h("LTRACK", "Write the tracks of the first NSHOW showers in files (electron.trk, photon.trk…) to view them.",
       [("NSHOW", "number of showers (at most 50)")], "None (no track files).",
       ["ARGUS simulates its own showers to view them in 3D (Simulation → “View showers (3D)”)."]),
    _h("NSIMSH", "Desired number of simulated showers (primary particles).",
       [("DSHN", "number of showers")], "2e9.",
       ["The run ends when NSIMSH showers are simulated or the time (TIME) is over, whichever comes first.",
        "A value below 1 is taken as 2e9."]),
    _h("TIME", "Allotted simulation time.", [("TIMEA", "time, in s (from the end of the initialization)")],
       "2e9 s.", ["A value below 1 s is taken as 100 s."]),
    _h("RSEED", "Seeds of the random-number generator.",
       [("ISEED1, ISEED2", "the two seeds; with ISEED1 = −N, the seeds of the independent sequence N are used "
                           "(RAND0)")],
       "ISEED1 = ISEED2 = 1.",
       ["Runs with different seeds are independent and can be combined (penhmain-sum)."]),
]

HELP: dict[str, KeywordHelp] = {h.keyword: h for h in _HELP}


def keyword_help(keyword: str) -> KeywordHelp | None:
    return HELP.get(keyword.strip().upper())


def help_html(keyword: str, line_text: str | None = None) -> str:
    """The help of a keyword, for the help panel of the .in tab (``line_text``: the line of the .in it is about)."""
    h = keyword_help(keyword)
    if h is None:
        kw = html.escape(keyword.strip())
        if not kw:
            return ("<p><b>Comment line</b> (six blanks): penhmain ignores it. It can go anywhere in the .in.</p>")
        return (f"<p><b>{kw}</b> is not a penhmain keyword: penhmain would stop here. Keywords are 6 characters "
                "(columns 1 to 6), in capitals, followed by a blank.</p>")
    sec = section_of(h.keyword)
    out = [f"<p style='margin:0'><b style='font-size:110%'>{h.keyword}</b>"
           + (f" &nbsp;<span style='color:#666'>· {html.escape(sec.title)}</span>" if sec else "") + "</p>",
           f"<p style='margin:4px 0'>{html.escape(h.what)}</p>"]
    if line_text:
        out.append(f"<p style='margin:4px 0'><code>{html.escape(line_text.rstrip())}</code></p>")
    if h.values:
        out.append("<table cellspacing=0 cellpadding=1>")
        for name, text in h.values:
            out.append(f"<tr><td valign=top style='padding-right:8px'><b>{html.escape(name)}</b></td>"
                       f"<td>{html.escape(text)}</td></tr>")
        out.append("</table>")
    if h.lines:
        out.append(f"<p style='margin:4px 0'>{html.escape(h.lines)}</p>")
    if h.default:
        out.append(f"<p style='margin:4px 0'><i>Without the line:</i> {html.escape(h.default)}</p>")
    for n in h.notes:
        out.append(f"<p style='margin:2px 0 2px 10px'>• {html.escape(n)}</p>")
    spec = SPEC.get(h.keyword.ljust(6))
    if spec is not None and spec.comment:
        out.append(f"<p style='color:#777; margin-top:6px'>penhmain-layout.in: <code>{html.escape(h.keyword.ljust(6))} "
                   f"{html.escape(spec.comment)}</code></p>")
    return "".join(out)


def help_tooltip(keyword: str) -> str:
    """Two lines for a tooltip: the keyword and what it does."""
    h = keyword_help(keyword)
    if h is None:
        return keyword.strip()
    names = ", ".join(n for n, _ in h.values)
    return f"{h.keyword}{(' ' + names) if names else ''}\n{h.what}"


def section_html(section: InSection) -> str:
    """The keywords of a section with what each one does (the help panel, when a section is chosen)."""
    rows = [f"<p style='margin:0'><b style='font-size:110%'>{html.escape(section.title)}</b></p>",
            f"<p style='margin:4px 0'>{html.escape(section.what)}.</p><table cellspacing=0 cellpadding=1>"]
    for kw in section.keywords:
        h = HELP.get(kw)
        rows.append(f"<tr><td valign=top style='padding-right:8px'><b>{kw}</b></td>"
                    f"<td>{html.escape(h.what if h else '')}</td></tr>")
    rows.append("</table><p style='color:#777; margin-top:6px'>Click a line of the .in to see the help of its "
                "keyword.</p>")
    return "".join(rows)


# ---------------------------------------------------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Match:
    keyword: str | None  # a keyword, or None for a whole section
    section: InSection
    text: str  # what the list shows


# Everyday words that the help does not use, for the search («dose» finds GRIDX…).
_EXTRA_WORDS = {
    "SENERG": "energy monoenergetic", "SPOSIT": "position place where", "SCONE": "direction beam cone pencil "
    "isotropic aperture angle", "SRECTA": "direction beam window angle", "SKPAR": "particle electron photon positron "
    "proton alpha radioactive", "SRNUCL": "nuclide isotope decay radioactive", "SBOX": "extended volume box",
    "SBODY": "extended active body volume", "MFNAME": "material mat file", "GEOMFN": "geometry geo file",
    "GRIDX": "dose map grid voxel", "GRIDY": "dose map grid voxel", "GRIDZ": "dose map grid voxel depth",
    "GRIDR": "dose map radial cylinder sphere", "NSIMSH": "showers histories primaries number particles",
    "TIME": "time seconds duration", "DUMPP": "dump period report", "RSEED": "seeds random",
    "IMPDET": "detector spectrum fluence phase space psf", "ENDETC": "detector pulse height deposited energy",
    "ANGDET": "detector angle angular", "IFORCE": "forcing variance", "EABSB": "absorption cut", "DSMAX": "step",
    "LTRACK": "tracks showers visualisation",
}


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def search(query: str, limit: int = 12) -> list[Match]:
    """Keywords and sections whose name, help or everyday words contain all the words typed (a keyword typed whole,
    first)."""
    q = query.strip()
    if not q:
        return []
    words = _words(q)
    found: list[tuple[int, Match]] = []
    for sec in SECTIONS:
        hay = _words(sec.title + " " + sec.what + " " + sec.area)
        if words and words <= {w for h in hay for w in words if h.startswith(w)}:
            found.append((2, Match(None, sec, f"{sec.title} ({', '.join(sec.keywords)})")))
        for kw in sec.keywords:
            h = HELP.get(kw)
            what = h.what if h else ""
            label = f"{kw} — {what}"
            if kw.lower() == q.lower():
                found.append((0, Match(kw, sec, label)))
                continue
            names = " ".join(n for n, _ in (h.values if h else ()))
            hay = _words(f"{kw} {what} {names} {_EXTRA_WORDS.get(kw, '')}")
            prefix = kw.lower().startswith(q.lower())
            if prefix or (words and all(any(x.startswith(w) for x in hay) for w in words)):
                found.append((1 if prefix else 3, Match(kw, sec, label)))
    found.sort(key=lambda t: t[0])
    out, seen = [], set()
    for _, m in found:
        key = (m.keyword, m.section.key)
        if key not in seen:
            seen.add(key)
            out.append(m)
    return out[:limit]


__all__ = ["AREAS", "HELP", "InSection", "KeywordHelp", "Match", "SECTIONS", "SECTION_BY_KEY", "help_html",
           "help_tooltip", "keyword_help", "search", "section_html", "section_of"]
