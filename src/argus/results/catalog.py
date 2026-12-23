"""Qué es cada fichero de resultados de penhmain.

Los ficheros se reconocen por su **contenido** (las líneas de comentario que
escribe penhmain), no por su nombre: así se reconocen también los que el usuario
ha renombrado para guardarlos («E100_depth-dose.dat»). El nombre solo decide lo
que el contenido no dice: el tipo de partícula de un .trk y el número de
detector si falta en la cabecera.

Cada tipo (:class:`Kind`) dice de qué familia es, qué contiene, qué palabras
clave del .in lo producen y cómo se muestra.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from .data import PARTICLE_FILE_WORDS, PARTICLE_KEYS
from .formats import read_head

FAMILIES: list[tuple[str, str]] = [
    ("resumen", "Summary"),
    ("dosis", "Dose"),
    ("tac", "Dose in the CT"),
    ("detectores", "Detectors"),
    ("emergentes", "Emerging particles"),
    ("fuente", "Source"),
    ("proceso", "External process (EPROF)"),
    ("trayectorias", "Particle tracks"),
    ("espacio", "Phase-space file"),
    ("materiales", "Materials"),
    ("registro", "Logs and reports"),
]
FAMILY_TITLES = dict(FAMILIES)


@dataclass(frozen=True)
class Kind:
    id: str
    family: str
    title: str
    default_name: str  # nombre que le da penhmain («##» = número de detector)
    shows: str  # 'summary', 'curves', 'grid', 'tracks', 'psf', 'text', 'materials', 'meta'
    keywords: tuple[str, ...] = ()  # palabras clave del .in que lo producen
    description: str = ""
    hidden: bool = False  # datos auxiliares que no se muestran solos (gnu-dose.dat)


def _k(id, family, title, name, shows, keywords=(), description="", hidden=False) -> Kind:
    return Kind(id, family, title, name, shows, tuple(keywords), description, hidden)


KINDS: dict[str, Kind] = {k.id: k for k in [
    _k("res", "resumen", "Simulation summary", "penhmain-res.dat", "summary", (),
       "Simulated showers, time and speed; upbound, downbound and absorbed fractions; secondary particles; energy "
       "and charge deposited in each body; summary of the detectors and efficiency."),
    # Dosis (GRIDX/GRIDY/GRIDZ/GRIDR).
    _k("depth-dose", "dosis", "Depth-dose distribution", "depth-dose.dat", "curves", ("GRIDZ",),
       "Energy deposited per unit mass thickness, integrated over X and Y within the dose grid (eV·cm²/g per "
       "primary particle). With a cylindrical dose map (GRIDR), penhmain integrates it up to 101 times the radial "
       "step (RU/NBR), beyond RU if NBR < 101."),
    _k("x-dose", "dosis", "Dose along the X axis", "x-dose.dat", "curves", ("GRIDX", "GRIDY", "GRIDZ"),
       "Dose in the voxels on the central X axis of the dose box (mean of the central voxels)."),
    _k("y-dose", "dosis", "Dose along the Y axis", "y-dose.dat", "curves", ("GRIDX", "GRIDY", "GRIDZ"),
       "Dose in the voxels on the central Y axis of the dose box."),
    _k("z-dose", "dosis", "Dose along the Z axis", "z-dose.dat", "curves", ("GRIDZ",),
       "Dose on the central Z axis (in a cylindrical dose map, in the first ring)."),
    _k("3d-dose-map", "dosis", "3D dose map", "3d-dose-map.dat", "grid", ("GRIDX", "GRIDY", "GRIDZ"),
       "Dose and deposited energy in each voxel of the dose box."),
    _k("2d-dose-map", "dosis", "Dose map with cylindrical symmetry", "2d-dose-map.dat", "grid", ("GRIDZ", "GRIDR"),
       "Dose and deposited energy in each ring (R, Z) of the dose cylinder around the Z axis."),
    _k("radial-dose", "dosis", "Radial dose (spherical symmetry)", "radial-dose.dat", "grid", ("GRIDR",),
       "Dose in spherical shells around the origin, and energy per unit radius."),
    _k("gnu-dose", "dosis", "Dose grid (for gnuplot)", "gnu-dose.dat", "meta", ("GRIDX", "GRIDY", "GRIDZ"),
       hidden=True),
    # TAC.
    _k("ct-3d-dose", "tac", "Dose in the CT voxels", "ct-3d-dose.dat", "grid", ("GEOMFN",),
       "Mean dose in each CT voxel (in the CT's own reference frame)."),
    _k("ct-ddose", "tac", "Depth-dose distribution in the CT", "ct-ddose.dat", "curves", ("GEOMFN",),
       "Depth dose along the Z axis of the CT (eV·cm²/g); its uncertainty is underestimated."),
    _k("ct-dvh", "tac", "Dose-volume histogram of the CT", "ct-dvh.dat", "curves", ("GEOMFN",),
       "Differential and cumulative dose-volume histograms of the whole CT."),
    _k("ct-x-dose", "tac", "Dose along the X axis of the CT", "ct-x-dose.dat", "curves", ("GEOMFN",)),
    _k("ct-y-dose", "tac", "Dose along the Y axis of the CT", "ct-y-dose.dat", "curves", ("GEOMFN",)),
    _k("ct-z-dose", "tac", "Dose along the Z axis of the CT", "ct-z-dose.dat", "curves", ("GEOMFN",)),
    _k("gnu-ct-dose", "tac", "CT size (for gnuplot)", "gnu-ct-dose.dat", "meta", ("GEOMFN",), hidden=True),
    # Detectores.
    _k("spc-impdet", "detectores", "Impact-detector spectrum", "spc-impdet-##.dat", "curves",
       ("IMPDET", "IDSPC"), "Energy spectrum of the particles that enter the detector, total and by type of "
       "particle (1/(eV·particle))."),
    _k("fln-impdet", "detectores", "Impact-detector fluence", "fln-impdet-##.dat", "curves",
       ("IMPDET", "IDFLNC"), "Energy distribution of the particle fluence integrated over the volume of the "
       "detector (cm/(eV·particle)); only with IDCUT 2."),
    _k("age-impdet", "detectores", "Impact-detector age distribution", "age-impdet-##.dat", "curves",
       ("IDAGEL", "IDAGEF"), "Distribution of the time elapsed since the start of the shower (1/s)."),
    _k("spc-angdet", "detectores", "Angular-detector spectrum", "spc-angdet-##.dat", "curves",
       ("ANGDET", "ADSPC"), "Spectrum of the particles that emerge within the angular window (1/(eV·sr·particle))."),
    _k("spc-enddet", "detectores", "Deposited-energy spectrum", "spc-enddet-##.dat", "curves",
       ("ENDETC", "EDSPC"), "Distribution of the energy deposited in the detector per shower (1/(eV·particle))."),
    _k("psf", "espacio", "Phase-space file", "psf-impdet.dat", "psf", ("IMPDET", "IDPSF"),
       "State of each particle that enters the detector: type, energy, position, direction and weight."),
    # Partículas que salen.
    _k("energy-up", "emergentes", "Energy distribution of upbound particles", "energy-up.dat", "curves",
       ("NBE",), "Energy distribution of the particles that emerge with W > 0, by type (1/(eV·particle))."),
    _k("energy-down", "emergentes", "Energy distribution of downbound particles", "energy-down.dat", "curves",
       ("NBE",), "Energy distribution of the particles that emerge with W < 0, by type (1/(eV·particle))."),
    _k("angle", "emergentes", "Angular distribution (θ, φ) of emerging particles", "angle.dat", "curves",
       ("NBANGL",), "Angular distribution by type of particle (1/(sr·particle)); only if there is more than one φ "
       "bin."),
    _k("polar-angle", "emergentes", "Polar-angle distribution of emerging particles", "polar-angle-*.dat", "curves",
       ("NBANGL",), "Distribution in polar angle (1/sr) and mean energy in each bin."),
    # Fuente.
    _k("psource", "fuente", "Source spectrum", "psource.dat", "curves", ("SPECTR", "SLINES"),
       "Spectrum defined in the .in and limits of the sampled spectrum (3 sigma)."),
    _k("usource", "fuente", "Particles emitted by the radioactive source", "usource.dat", "curves", ("SRNUCL",),
       "Spectra of the particles that the radionuclide emits, per decay."),
    # EPROF.
    _k("p3d-depth", "proceso", "External process versus depth", "P3D-depth.dat", "curves", ("EPROF",)),
    _k("p3d-map", "proceso", "3D map of the external process", "P3D-map.dat", "grid", ("EPROF", "GRIDX")),
    _k("p3d-x", "proceso", "External process along the X axis", "P3D-x.dat", "curves", ("EPROF",)),
    _k("p3d-y", "proceso", "External process along the Y axis", "P3D-y.dat", "curves", ("EPROF",)),
    _k("p3d-z", "proceso", "External process along the Z axis", "P3D-z.dat", "curves", ("EPROF",)),
    _k("p3d-map-cyl", "proceso", "Cylindrical map of the external process", "P3D-map-cyl.dat", "grid",
       ("EPROF", "GRIDR")),
    _k("p3d-sphere", "proceso", "Radial distribution of the external process", "P3D-sphere.dat", "grid",
       ("EPROF", "GRIDR")),
    _k("pmap-input", "proceso", "Interpolated EPROF table", "PMAP-input.dat", "text", ("EPROF",)),
    # Trayectorias.
    _k("trk", "trayectorias", "Particle tracks", "*.trk", "tracks", ("LTRACK",),
       "Points (x, y, z, E) of the tracks of the first showers, one file per type of particle."),
    # Materiales.
    _k("material", "materiales", "Material data", "material.dat", "materials", ("MFNAME",),
       "Stopping powers, ranges, mean free paths and attenuation coefficients calculated by PENELOPE "
       "(with a single material)."),
    _k("energy-equivalence", "materiales", "Energy equivalences of light products",
       "energy-equivalence-*.dat", "curves", (),
       "Energy of a proton (or alpha) with the same range as a light product."),
    # Registro.
    _k("log", "registro", "penhmain log", "penhmain.dat", "text", (),
       "What penhmain has read and the messages during the simulation; if it has stopped, it says why."),
    _k("run-log", "registro", "Screen output", "run.log", "text", (),
       "What penhmain writes on the screen: the showers simulated at each dump and “*** END ***” at the end."),
    _k("geometry-rep", "registro", "Geometry report", "geometry.rep", "text", ("GEOMFN",)),
    _k("pennuc", "registro", "Nucleide data (PENNUC)", "pennuc.dat", "text", ("SRNUCL",)),
]}

# Extensiones que nunca son resultados (se saltan sin leerlas).
NOT_RESULTS = {".mat", ".endf", ".geo", ".in", ".ct", ".nuc", ".p08", ".p11", ".p14", ".p18", ".p23", ".pen", ".gnu",
               ".pdf", ".png", ".jpg", ".svg", ".bak", ".exe", ".x", ".o", ".obj", ".mod", ".f", ".f90", ".for",
               ".py", ".sh", ".bat", ".ps1", ".json", ".zip", ".gz", ".tar", ".7z", ".dmp", ".mcs", ".tab", ".xlsx",
               ".csv", ".dll", ".so", ".dylib", ".dcm", ".ini", ".tex", ".docx"}
CANDIDATE_EXT = {".dat", ".trk", ".txt", ".log", ".rep", ".out", ""}
MAX_TEXT_SIZE = 50 * 1024 * 1024  # un .log o .txt enorme no es de penhmain


@dataclass(frozen=True)
class Identified:
    kind: str
    detector: int | None = None
    particle: int | None = None
    variant: str = ""  # 'fluence'/'probability' (EPROF), 'lines'/'histogram' (psource)…

    @property
    def info(self) -> Kind:
        return KINDS[self.kind]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower())


def _detector_number(head: str, name: str) -> int | None:
    m = re.search(r"detector\s*(?:#|no\.)\s*(\d+)", head, re.I)
    if m:
        return int(m.group(1))
    m = re.search(r"-(\d{1,2})\.dat$", name)
    return int(m.group(1)) if m else None


def _particle_from_name(name: str) -> int | None:
    low = name.lower()
    for word, kp in PARTICLE_FILE_WORDS.items():
        if word in low:
            return kp
    return None


def identify_text(head: str, name: str = "") -> Identified | None:
    """Tipo de un fichero a partir de su principio (``head``) y de su nombre."""
    h = _norm(head[:6000])
    low = name.lower()
    if "program penhmain. results." in h:
        return Identified("res")
    if "program penhmain. input data and run-time messages" in h:
        return Identified("log")
    if "results from ctdose." in h:
        if "3d dose distribution" in h:
            return Identified("ct-3d-dose")
        if "depth-dose distribution" in h:
            return Identified("ct-ddose")
        if "dose-volume histograms" in h:
            return Identified("ct-dvh")
        for ax in "xyz":
            if f"central {ax} axis" in h:
                return Identified(f"ct-{ax}-dose")
        return None
    penhmain = re.search(r"results from pen(?:h)?main", h) is not None  # penhmain-sum escribe a veces «PENMAIN»
    if "results from sp3d." in h or (penhmain and "map cylinder" in h and "dose-map cylinder" not in h):
        variant = "fluence" if "fluence" in h and "probability density" not in h else "probability"
        if "map cylinder" in h:
            return Identified("p3d-map-cyl", variant=variant)
        if "map sphere" in h:
            return Identified("p3d-sphere", variant=variant)
        if "map box" in h:
            return Identified("p3d-map", variant=variant)
        if "depth distribution" in h:
            return Identified("p3d-depth", variant=variant)
        for ax in "xyz":
            if f"central {ax} axis" in h:
                return Identified(f"p3d-{ax}", variant=variant)
        return None
    if penhmain:
        if "phase-space file of detector" in h:
            return Identified("psf", detector=_detector_number(head, low))
        if "output from impact detector" in h:
            det = _detector_number(head, low)
            if "fluences integrated over the volume" in h:
                return Identified("fln-impdet", detector=det)
            if "age distribution" in h:
                return Identified("age-impdet", detector=det)
            return Identified("spc-impdet", detector=det)
        if "output from angular detector" in h:
            return Identified("spc-angdet", detector=_detector_number(head, low))
        if "output from energy-deposition detector" in h:
            return Identified("spc-enddet", detector=_detector_number(head, low))
        if "depth-dose distribution" in h:
            return Identified("depth-dose")
        if "3d dose distribution" in h:
            return Identified("3d-dose-map")
        if "dose-map cylinder" in h:
            return Identified("2d-dose-map")
        if "dose-map sphere" in h:
            return Identified("radial-dose")
        for ax in "xyz":
            if f"dose distribution along the central {ax} axis" in h:
                return Identified(f"{ax}-dose")
        if "energy distributions of upbound particles" in h:
            return Identified("energy-up")
        if "energy distributions of downbound particles" in h:
            return Identified("energy-down")
        if "angular distributions of emerging particles" in h:
            return Identified("angle")
        m = re.search(r"angular distribution of emerging (electrons|photons|positrons|protons|alpha particles|"
                      r"neutrons)", h)
        if m:
            kp = {"electrons": 1, "photons": 2, "positrons": 3, "protons": 4, "alpha particles": 5,
                  "neutrons": 6}[m.group(1)]
            return Identified("polar-angle", particle=kp)
        if "kparp=0, subroutine source" in h:
            return Identified("usource")
        if "source energy spectrum" in h:
            return Identified("psource", variant="lines" if "discrete lines" in h else "histogram")
        return None
    if re.match(r"\s*#\s*x/cm\s+y/cm\s+z/cm\s+e/ev", head, re.I):
        return Identified("trk", particle=_particle_from_name(low))
    if "energy of a proton having the same range" in h or "energy of an alpha having the same range" in h:
        return Identified("energy-equivalence", particle=4 if "of a proton" in h else 5)
    if re.search(r"penelope\s+\(version", h) and ("material" in h):
        return Identified("material")
    if re.match(r"\s*xl=", h) and "dz=" in h:
        return Identified("gnu-dose")
    if re.match(r"\s*xm=", h) and "dz=" in h:
        return Identified("gnu-ct-dose")
    if "verification of the pmap interpolation" in h:
        return Identified("pmap-input")
    if "radioisotope number" in h and "parent nuclide" in h:
        return Identified("pennuc")
    if "reading the dump file" in h and ("number of independent runs" in h or "number of simulated showers" in h):
        return Identified("run-log", variant="sum")
    # 0.23.2: that of a run of PENHAN 2026.5 with several processes («-j N») was not recognized: the results window did
    # not know that it was simulating, that it had been stopped or why it had failed.
    if ("no. of simulated showers" in h or "the simulation is started" in h or "initialising pengeom" in h
            or "initialising penelope" in h or re.search(r"parallel job with\s+\d+\s+processes", h)) \
            and len(head) < 200000:
        return Identified("run-log")
    if low.endswith(".rep") and "0000000000" in head and "surface" in h:
        return Identified("geometry-rep")
    return None


def identify(path: str | os.PathLike) -> Identified | None:
    """Tipo de un fichero de resultados (None si no lo es)."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext in NOT_RESULTS or (ext not in CANDIDATE_EXT and not ext.startswith(".dat")):
        return None
    try:
        size = p.stat().st_size
    except OSError:
        return None
    if size == 0 or (ext in (".log", ".txt", ".out", "") and size > MAX_TEXT_SIZE):
        return None
    head = read_head(p)
    if "\x00" in head[:2048]:
        return None  # binario
    return identify_text(head, p.name)


def particle_from_polar_name(name: str) -> int | None:
    m = re.search(r"polar-angle-([a-z]+)\.dat$", name.lower())
    return PARTICLE_KEYS.get(m.group(1)) if m else None


__all__ = ["CANDIDATE_EXT", "FAMILIES", "FAMILY_TITLES", "Identified", "KINDS", "Kind", "NOT_RESULTS", "identify",
           "identify_text", "particle_from_polar_name"]
