"""Palabras clave del fichero de entrada de penhmain 2025 (.in).

Tabla construida a partir de la subrutina PMRDR0 de penhmain.f, que es la que
lee el fichero: tipo de cada valor (entero, real, nombre de fichero...), si
la línea se puede repetir y la sección a la que pertenece. Los comentarios
canónicos son los de ``penhmain-layout.in`` (salvo ``EMPARC``, que en el
código es ``PFIELD``).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class KeywordSpec:
    keyword: str  # 6 caracteres, p. ej. 'SENERG'
    mode: str  # 'title', 'list', 'a20' (nombre en columnas 8-27), 'token', 'body'
    kinds: tuple[str, ...] = ()  # tipos de los valores ('int', 'real', 'str')
    names: tuple[str, ...] = ()  # nombres de los valores
    repeat: bool = False
    section: str = ""
    comment: str = ""  # comentario canónico (penhmain-layout.in)
    help: str = ""  # explanation for the user (wording of the penhan manual)
    defaults: tuple = ()  # valores iniciales de PENHMAIN_input (si una barra corta la lectura)

    @property
    def kw(self) -> str:
        return self.keyword.ljust(6)


def _k(keyword, mode, kinds=(), names=(), repeat=False, section="", comment="", help=""):
    d = DEFAULTS.get(keyword, ())
    if not d:
        d = tuple(0 if k == "int" else (0.0 if k == "real" else "") for k in kinds)
    return KeywordSpec(keyword.ljust(6), mode, tuple(kinds), tuple(names), repeat, section, comment, help, d)


# Valores iniciales del módulo PENHMAIN_input (penhmain.f 2025).
DEFAULTS: dict[str, tuple] = {
    "SKPAR": (1,), "IPSPLI": (1,), "WGTWIN": (0.5, 1.5), "EPMAX": (1.0e9, 1.0e9),
    "MSIMPA": (50.0, 50.0, 50.0, 0.05, 0.05, 500.0, 500.0),
    "MSIMPH": (1.0e5, 1.0e5, 1.0e5, 0.05, 0.05, 2.0e3), "MSIMPN": (1.0, 500.0),
    "DSMAX": (1.0e9,), "EABSB": (50.0, 50.0, 50.0), "EABSBH": (1.0e5, 1.0e5, 1.0e5),
    "PFIELD": (0.05, 0.05), "IFORCE": (1, 3, 1.0, 0.5, 1.5), "IBRSPL": (1,), "IXRSPL": (1,),
    "NBE": (0.0, 1.0e9, 100), "NBANGL": (90, 1), "IMPDET": (0.0, 0.0, 100, 0, 1),
    "IDAGEL": (0.0, 1.0e-6, 0), "ANGDET": (0.0, 90.0, 0.0, 360.0), "ADENER": (0.0, 0.0, 100),
    "ENDETC": (0.0, 0.0, 100), "DUMPP": (2.0e9,), "NSIMSH": (2.0e9,), "TIME": (2.0e9,),
    "RSEED": (1, 1),
}


SPECS: list[KeywordSpec] = [
    _k("TITLE", "title", section="Title", help="Title of the job (up to 65 characters)."),
    # Source definition
    _k("SKPAR", "list", ["int"], ["KPARP"], section="Source definition",
       comment="[Primary particles: 1=e-, 2=ph, 3=e+, 4=h, 5=a]",
       help="Type of primary particle: 0 radioactive source, 1 electrons, 2 photons, 3 positrons, 4 protons, "
            "5 alphas."),
    _k("SRNUCL", "token", ["str"], ["FNAME"], section="Source definition", comment="[NUCLEIDE data file]",
       help="Nucleide data file (.nuc) of the radioactive source (only with SKPAR 0)."),
    _k("SENERG", "list", ["real"], ["SE0"], section="Source definition",
       comment="[Initial energy (monoenergetic sources only)]",
       help="Initial energy (eV) of a monoenergetic source."),
    _k("SPECTR", "list", ["real", "real"], ["Ei", "Pi"], repeat=True, section="Source definition",
       comment="[E bin: lower end and probability]",
       help="Continuous energy spectrum: lower end of the energy bin (eV) and probability. The last line gives "
            "the upper end of the spectrum with P < 0."),
    _k("SLINES", "list", ["real", "real"], ["Ei", "Pi"], repeat=True, section="Source definition",
       comment="[Line energy and probability]", help="Discrete lines: line energy (eV) and probability."),
    _k("SGPOL", "list", ["real", "real", "real"], ["SP1", "SP2", "SP3"], section="Source definition",
       comment="[Stokes parameters for polarised photons]", help="Stokes parameters of polarized primary photons."),
    _k("SPOSIT", "list", ["real", "real", "real"], ["SX0", "SY0", "SZ0"], section="Source definition",
       comment="[Coordinates of the source]",
       help="Coordinates of the source (cm); the center of the source box with SBOX."),
    _k("SBOX", "list", ["real", "real", "real"], ["SSX", "SSY", "SSZ"], section="Source definition",
       comment="[Source box dimensions]", help="Source box dimensions (cm) of an extended source, centered at SPOSIT."),
    _k("SBODY", "body", [], [], repeat=True, section="Source definition",
       comment="[Active source body; one line for each body]",
       help="Active source body of an extended source (requires SBOX): only points inside these bodies are accepted."),
    _k("SCONE", "list", ["real", "real", "real"], ["THETA", "PHI", "ALPHA"], section="Source definition",
       comment="[Conical beam; angles in deg]",
       help="Conical beam: direction of the beam axis (θ, φ) and angular aperture α, in deg (α=0 pencil beam, "
            "α=180 isotropic)."),
    _k("SRECTA", "list", ["real", "real", "real", "real"], ["THETAL", "THETAU", "PHIL", "PHIU"],
       section="Source definition", comment="[Rectangular beam; angles in deg]",
       help="Rectangular beam: limiting polar and azimuthal angles (θ and φ intervals), in deg."),
    # Input phase-space files
    _k("IPSFN", "a20", ["str"], ["FNAME"], repeat=True, section="Input phase-space files",
       comment="[Input psf name, up to 20 characters]", help="Input phase-space file."),
    _k("IPSPLI", "list", ["int"], ["NSPLIT"], section="Input phase-space files", comment="[Splitting number]"),
    _k("WGTWIN", "list", ["real", "real"], ["WGMIN", "WGMAX"], section="Input phase-space files",
       comment="[Weight window, RR & spl of psf particles]"),
    _k("EPMAX", "list", ["real", "real"], ["EPMAX", "EHMAX"], section="Input phase-space files",
       comment="[Highest energies of particles in the psf's]"),
    # Material data and simulation parameters
    _k("MFNAME", "a20", ["str"], ["FNAME"], section="Material data and simulation parameters",
       comment="[Material file, up to 20 chars]",
       help="Material data file (.mat) of material number N (N = order of appearance)."),
    _k("MSIMPA", "list", ["real"] * 7, ["EABS1", "EABS2", "EABS3", "C1", "C2", "WCC", "WCR"],
       section="Material data and simulation parameters", comment="[EABS(1:3),C1,C2,WCC,WCR]"),
    _k("MSIMPH", "list", ["real"] * 6, ["EABSH1", "EABSH2", "EABSH3", "C1H", "C2H", "WCCH"],
       section="Material data and simulation parameters", comment="[EABSH(1:3),C1H,C2H,WCCH]"),
    _k("MSIMPN", "list", ["real", "real"], ["FNABS", "FORCEN"], section="Material data and simulation parameters",
       comment="[FNABS,FORCEN]"),
    # Geometry and local simulation parameters
    _k("GEOMFN", "a20", ["str"], ["FNAME"], section="Geometry and local simulation parameters",
       comment="[Geometry file, up to 20 chars]", help="PENGEOM geometry definition file."),
    _k("PARINP", "list", ["int", "real"], ["IP", "PARINP"], repeat=True,
       section="Geometry and local simulation parameters", comment="[Replacement parameter]",
       help="Replacement parameter: the value that replaces the parameters of the .geo with index IP."),
    _k("DSMAX", "body", ["real"], ["DSMAX"], repeat=True, section="Geometry and local simulation parameters",
       comment="[KB, maximum step length in body KB]"),
    _k("EABSB", "body", ["real"] * 3, ["EABSB1", "EABSB2", "EABSB3"], repeat=True,
       section="Geometry and local simulation parameters", comment="[KB, local absorption energies, EABSB]"),
    _k("EABSBH", "body", ["real"] * 3, ["EABSBH1", "EABSBH2", "EABSBH3"], repeat=True,
       section="Geometry and local simulation parameters", comment="[KB, local absorption energies, EABSBH]"),
    # Electromagnetic fields
    _k("PFIELD", "list", ["real", "real"], ["ULDE", "ULDV"], section="Electromagnetic fields",
       comment="[Precision delta parameters]"),
    _k("EFIELD", "body", ["real"] * 3, ["EX", "EY", "EZ"], repeat=True, section="Electromagnetic fields",
       comment="[KB, E field components, in V/cm]"),
    _k("BFIELD", "body", ["real"] * 3, ["BX", "BY", "BZ"], repeat=True, section="Electromagnetic fields",
       comment="[KB, B field components, in gauss]"),
    # Variance reduction
    _k("IFORCE", "body", ["int", "int", "real", "real", "real"], ["KP", "ICOL", "FORCER", "WLOW", "WHIG"],
       repeat=True, section="Variance reduction", comment="[KB,KP,ICOL,FORCER,WLOW,WHIG]"),
    _k("IBRSPL", "body", ["int"], ["IBRSPL"], repeat=True, section="Variance reduction",
       comment="[KB,splitting factor]"),
    _k("IXRSPL", "body", ["int"], ["IXRSPL"], repeat=True, section="Variance reduction",
       comment="[KB,splitting factor]"),
    # Emerging particles: energy and angular distributions
    _k("NBE", "list", ["real", "real", "int"], ["EL", "EU", "NBE"], section="Emerging particles",
       comment="[Energy window and no. of bins]"),
    _k("NBANGL", "list", ["int", "int"], ["NBTH", "NBPH"], section="Emerging particles",
       comment="[No. of bins for the angles THETA and PHI]"),
    # Impact detectors
    _k("IMPDET", "list", ["real", "real", "int", "int", "int"], ["EL", "EU", "NBE", "IPSF", "IDCUT"],
       section="Impact detectors", comment="[E-window, no. of bins, IPSF, IDCUT]"),
    _k("IDSPC", "a20", ["str"], ["FNAME"], section="Impact detectors",
       comment="[Spectrum file name, 20 chars]"),
    _k("IDPSF", "a20", ["str"], ["FNAME"], section="Impact detectors",
       comment="[Phase-space file name, 20 chars]"),
    _k("IDFLNC", "a20", ["str"], ["FNAME"], section="Impact detectors",
       comment="[Fluence spectrum file name, 20 chars]"),
    _k("IDAGEL", "list", ["real", "real", "int"], ["AGEL", "AGEU", "NAGE"], section="Impact detectors",
       comment="[Age interval and no. of bins]"),
    _k("IDAGEF", "a20", ["str"], ["FNAME"], section="Impact detectors",
       comment="[Age-distribution file name, 20 chars]"),
    _k("IDBODY", "body", [], [], repeat=True, section="Impact detectors", comment="[Active body]"),
    _k("IDKPAR", "list", ["int"], ["KP"], repeat=True, section="Impact detectors",
       comment="[Type of detected particles]"),
    # Angular detectors
    _k("ANGDET", "list", ["real"] * 4, ["THETA1", "THETA2", "PHI1", "PHI2"], section="Angular detectors",
       comment="[Angular window, angles in deg]"),
    _k("ADENER", "list", ["real", "real", "int"], ["EL", "EU", "NBE"], section="Angular detectors",
       comment="[Energy window and no. of bins]"),
    _k("ADKPAR", "list", ["int"], ["KP"], section="Angular detectors", comment="[Type of detected particles]"),
    _k("ADSPC", "a20", ["str"], ["FNAME"], section="Angular detectors", comment="[Spectrum file name, 20 chars]"),
    # Energy-deposition detectors
    _k("ENDETC", "list", ["real", "real", "int"], ["EL", "EU", "NBE"], section="Energy-deposition detectors",
       comment="[Energy window and no. of bins]"),
    _k("EDSPC", "a20", ["str"], ["FNAME"], section="Energy-deposition detectors",
       comment="[Spectrum file name, 20 chars]"),
    _k("EDBODY", "body", [], [], repeat=True, section="Energy-deposition detectors", comment="[Active body]"),
    # Absorbed dose distribution
    _k("GRIDX", "list", ["real", "real", "int"], ["XL", "XU", "NDBX"], section="Absorbed dose distribution",
       comment="[X coords of the box vertices, no. of bins]"),
    _k("GRIDY", "list", ["real", "real", "int"], ["YL", "YU", "NDBY"], section="Absorbed dose distribution",
       comment="[Y coords of the box vertices, no. of bins]"),
    _k("GRIDZ", "list", ["real", "real", "int"], ["ZL", "ZU", "NDBZ"], section="Absorbed dose distribution",
       comment="[Z coords of the box vertices, no. of bins]"),
    _k("GRIDR", "list", ["real", "int"], ["RU", "NDBR"], section="Absorbed dose distribution",
       comment="[Radius of the dose volume, no. of bins]"),
    # External process
    _k("EPROF", "a20", ["str"], ["FNAME"], section="External process", comment="[Cross section table, up to 20 chars]"),
    _k("EPROPM", "list", ["int", "int"], ["KP", "MAT"], section="External process",
       comment="[Activating particle, material]"),
    # Job properties
    _k("RESUME", "a20", ["str"], ["FNAME"], section="Job properties", comment="[Resume from this dump file, 20 chars]"),
    _k("DUMPTO", "a20", ["str"], ["FNAME"], section="Job properties", comment="[Generate this dump file, 20 chars]"),
    _k("DUMPP", "list", ["real"], ["DUMPP"], section="Job properties", comment="[Dumping period, in sec]"),
    _k("LTRACK", "list", ["int"], ["NSHOW"], section="Job properties",
       comment="[Generate shower files for visualisation]"),
    _k("NSIMSH", "list", ["real"], ["DSHN"], section="Job properties", comment="[Desired number of simulated showers]"),
    _k("TIME", "list", ["real"], ["TIMEA"], section="Job properties", comment="[Allotted simulation time, in sec]"),
    _k("RSEED", "list", ["int", "int"], ["ISEED1", "ISEED2"], repeat=True, section="Job properties",
       comment="[Seeds of the random-number generator]"),
]

SPEC: dict[str, KeywordSpec] = {s.kw: s for s in SPECS}
ORDER: dict[str, int] = {s.kw: i for i, s in enumerate(SPECS)}

# Palabras que el usuario suele copiar de penhmain-layout.in y que el código no reconoce.
KNOWN_TYPOS = {
    "EMPARC": "PFIELD",
}
