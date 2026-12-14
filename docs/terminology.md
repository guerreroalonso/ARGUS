# ARGUS terminology and style guide

Since version 0.18.0 the interface of ARGUS is in English (ADR-027). The terms follow the manuals of the codes ARGUS
works with, so that what the user reads in ARGUS is what they read in the manuals:

* F. Salvat, *PENHAN: Monte Carlo simulation of the coupled transport of electrons, photons, nucleons, and alphas*
  (2025), section 6 "The penhmain program" (keywords of the .in file) and section 4 "The penhmat program";
* F. Salvat, *PENELOPE-2024: a code system for Monte Carlo simulation of electron and photon transport* (NEA);
* F. Salvat et al., the PENGEOM manual (geometry definition files);
* F. Salvat and R. Schwarz, *PenGUIn* manual (2025), for the organization of the input data.

This file is the reference for every text of the interface, messages, tooltips, generated scripts and reports.

## 1. Style

* **Sentence case** in every label, menu item, button, tab, title and heading: "Open geometry only…", "Prepare
  simulation folder…", "Impact detectors". Capitals only for proper nouns, acronyms, keywords and program names. The
  menu bar: File, Edit, View, Simulation, Results, Options, Help.
* **Names of programs and codes** as ARGUS has always written them: PENELOPE, PENGEOM, penhan, penhmain, penhmat,
  penhmain-sum, PenGeomJar, PenGUIn, gnuplot. Keywords of the .in and variables of the manuals in capitals and exactly
  as in the manual: SKPAR, KPARP, SENERG, SPECTR, NSIMSH, TIME, DUMPP, EABS(1:3), C1, C2, WCC, WCR, DSMAX, IDCUT…
* **Quotes**: “…” (typographic double quotes) for names of interface elements and quoted text: Simulation →
  “Run penhmain…”, the “Job properties” section. File names go without quotes (dump.dmp, penhmain-res.dat) unless the
  sentence is ambiguous. Never «…» (Spanish quotes).
* **"…"** (one character) at the end of menu items and buttons that open a dialog.
* **Numbers**: decimal point ("0.5 cm"); thousands with commas from four digits on ("2,259 voxels", "43,200 s"), as
  the manuals do; use `argus.core.numfmt` (`fmt_int`, `fmt_num`, `fmt_count`, `fmt_energy`, `plural`). Powers as in
  the .in ("2e9", "1.5e10"). A space between number and unit ("10 MeV", "1.19 g/cm³", "30 s"); percentages without a
  space ("2.8%").
* **Units**: eV, keV, MeV, GeV; cm, mm, µm; g/cm³; s, min, h, days, weeks; Gy and eV/g; gauss and V/cm (fields).
* **Plurals** with `plural(n, "shower")`: "1 shower", "2 showers" (irregular forms as third argument).
* **Messages** say what penhmain (or PENGEOM, penhmat) will do and what to do about it, in plain words, without
  "please" or exclamation marks: "RESUME: dump.dmp is incomplete; penhmain would stop (End of file)." Start with the
  keyword or the object when that helps to find it ("DUMPTO: …", "Body 3: …").
* Short labels for fields, full sentences for tooltips and messages.
* Particle names (KPAR 1–6, manual Table 2): electrons, photons, positrons, protons, alphas, neutrons.
* Interaction names (ICOL, manual Table 2): hinge, hard elastic collision, hard inelastic collision, bremsstrahlung
  emission, inner-shell impact ionization, annihilation, delta interaction; for photons Rayleigh scattering, Compton
  scattering, photoelectric absorption, electron-positron pair production; nuclear reaction (protons), nuclear
  absorption (alphas, neutrons).

## 2. Terms (Spanish terms used by ARGUS before 0.18.0 → English)

### Source definition (manual: "Source definition")

| Before | Now |
|---|---|
| fuente | source |
| partícula primaria, partículas (NSIMSH) | primary particle(s); "Primary particles (NSIMSH)" |
| lluvia(s) | shower(s) (a primary particle and all its descendants) |
| desintegraciones (fuente radiactiva) | decays |
| fuente puntual / extensa | point source / extended source |
| caja de la fuente (SBOX) | source box |
| cuerpos activos de la fuente (SBODY) | active source bodies (active bodies) |
| haz cónico (SCONE) / rectangular (SRECTA) | conical beam / rectangular beam |
| haz fino, lápiz | pencil beam |
| isótropa | isotropic |
| energía única (SENERG) | monoenergetic source, initial energy |
| espectro continuo (SPECTR) | continuous (histogram) energy spectrum; "energy bin", "lower end", "upper end" |
| líneas (SLINES) | discrete lines; "line energy and probability" |
| fuente radiactiva (KPARP 0, SRNUCL) | radioactive source; radionuclide; nucleide data file (.nuc) |
| polarización (SGPOL) | polarization; Stokes parameters |

### Input phase-space files

| Before | Now |
|---|---|
| espacio de fases (fichero) | phase-space file (psf) |
| ficheros de espacio de fases de entrada (IPSFN) | input phase-space files |
| número de división (IPSPLI) | splitting number |
| ventana de pesos (WGTWIN) | weight window; Russian roulette and splitting |
| EPMAX/EHMAX | highest energies of particles in the psf's |

### Material data and simulation parameters

| Before | Now |
|---|---|
| fichero de material (.mat) | material data file (material file) |
| número de material | material number (label M) |
| parámetros de simulación | simulation parameters |
| energías de absorción (EABS) | absorption energies |
| C1, C2 | elastic-scattering parameters |
| WCC, WCR | cutoff energy losses for inelastic collisions and bremsstrahlung emission |
| hadrones (MSIMPH) | heavy particles (protons, alphas, neutrons) |
| FNABS, FORCEN (MSIMPN) | fraction of neutron energy absorbed locally; forcing factor for neutron elastic collisions |
| composición propia (penhmat opción 1) | custom composition (penhmat option 1) |
| lista de PENELOPE (opción 2) | PENELOPE material list (option 2) |
| materiales personalizados | custom materials |
| energía media de excitación | mean excitation energy (I) |
| datos ENDF, ficheros ENDF | ENDF files (nuclear data of proton-induced reactions) |

### Geometry and local simulation parameters

| Before | Now |
|---|---|
| fichero de geometría (.geo) | geometry definition file (geometry file) |
| parámetros PARINP | replacement parameters (PARINP) |
| longitud máxima de paso (DSMAX) | maximum step length |
| energías de absorción locales (EABSB, EABSBH) | local absorption energies |
| campos electromagnéticos (EFIELD, BFIELD, PFIELD) | electromagnetic fields; accuracy (delta) parameters |

### Variance reduction

| Before | Now |
|---|---|
| reducción de varianza | variance reduction |
| forzado de interacciones (IFORCE), factor de forzado | interaction forcing, forcing factor (FORCER) |
| división del bremsstrahlung (IBRSPL) | bremsstrahlung splitting, splitting factor |
| división de rayos X (IXRSPL) | x-ray splitting |

### Tallies and detectors

| Before | Now |
|---|---|
| partículas que salen de la geometría (NBE, NBANGL) | emerging particles; energy and angular distributions |
| hacia arriba / hacia abajo | upbound / downbound |
| detector de impacto (IMPDET) | impact detector |
| detector de energía depositada (ENDETC) | energy-deposition detector |
| detector angular (ANGDET) | outer angular detector (angular detector) |
| cuerpo activo (IDBODY, EDBODY) | active body |
| partículas detectadas (IDKPAR, ADKPAR) | detected particles (type of detected particles) |
| ventana de energía; intervalos, canales | energy window; bins (number of bins) |
| fluencia (IDCUT 2) | fluence (energy distribution of particle fluence) |
| distribución de edades (IDAGEL) | age distribution |
| espectro de energía depositada, altura de pulsos | deposited-energy spectrum (pulse-height spectrum) |
| distribución de dosis, matriz/rejilla de dosis | absorbed dose distribution; dose grid; dose box (rectangular), cylindrical and spherical (radial) dose maps |
| vóxel | voxel |
| proceso externo (EPROF, EPROPM) | external process (mapping an external process) |
| trayectorias (LTRACK) | particle tracks ("shower files for visualisation", the .trk files) |

### Job properties

| Before | Now |
|---|---|
| trabajo | job properties |
| volcado; volcar | dump file (dump); write a dump file |
| periodo de volcado (DUMPP) | dumping period |
| reanudar (RESUME) | resume (the simulation saved in the dump file) |
| tiempo máximo (TIME) | allotted simulation time (allotted time) |
| semillas (RSEED) | seeds of the random-number generator (seeds) |
| par precalculado de RAND0 | pre-calculated seed pair (RAND0) |

### PENGEOM

| Before | Now |
|---|---|
| superficie; forma reducida / implícita | surface; reduced form / implicit form |
| cuádrica | quadric surface |
| cuerpo; módulo; clon; INCLUDE | body; module; clone (cloned module); included file |
| superficies limitantes; cuerpos limitantes | limiting surfaces; limiting bodies |
| puntero de lado | side pointer |
| etiqueta | user label (label) |
| madre, hijas | mother, daughters |
| envolvente; módulo raíz | enclosure; root module |
| ángulos de Euler; desplazamiento; factores de escala | Euler angles; translation (shift); scale factors |
| vacío (MATERIAL 0) | void |
| solapes; asoma | overlaps; sticks out |
| caja CT (CTBOX), vóxeles del TAC | CT box, CT voxels (voxelized geometry) |
| informe de la geometría | geometry report (geometry.rep) |

### ARGUS

| Before | Now |
|---|---|
| cascada (de partículas); visor de la cascada | showers; the shower viewer ("Showers (3D)") |
| lluvias que se siguen en 3D | showers to view in 3D |
| tandas, ejecuciones de la cascada | runs (of the shower simulation) |
| cortes (para saber la lluvia de cada trayectoria) | cut runs |
| escalonadas / estela / en vuelo | staggered / trail / in flight |
| ejecutar; ejecución | run; run |
| carpeta de simulación | simulation folder |
| simulaciones en paralelo; campaña; variante; réplica | parallel simulations (parallel runs); campaign; variant; replica |
| combinar (penhmain-sum) | combine |
| seguir la simulación | follow the simulation |
| resultados; resultados que pide el .in | results; outputs requested by the .in |
| TAC; serie; tejido; recorte; calibración | CT; series; tissue; crop; calibration (HU-to-density curve) |
| ficha del TAC (.ct.json) | CT info file (.ct.json) |
| mensajes; error; aviso; información | messages; error; warning; information |
| deshacer / rehacer | undo / redo |
| (0.19.0) la terminal; el tiempo que queda; parar penhmain; seguir simulando en segundo plano | the Terminal; time left; Stop penhmain; keep simulating in the background |
| (0.19.0) esperando un procesador libre | waiting for a free processor |
| (0.20.0) pestaña; caso; sesión; volver a abrir | tab; case; session; reopen |
| (0.21.0) lista de comprobación; ayuda de la palabra clave; escribir en el texto | checklist; help of the keyword; edit the text |
| (0.22.0) volumen que emite; nucleido (fichero .nuc); polarización (parámetros de Stokes); ficha de una trayectoria | emitting volume; nuclide file (.nuc); polarization (Stokes parameters); the card of a track |

## 3. Names of the interface

These names are fixed: messages that send the user somewhere must use them exactly.

* **Menus**: File, Edit, View, Simulation, Results, Options, Help.
* **File**: Open…, Open geometry only…, New geometry…, Import a CT (DICOM)…, Prepare simulation folder…,
  New .in… (0.21.0; it was “New .in for this geometry”), Save (it saves the .in and the geometry), Save .in as…, Save
  geometry (.geo), Save geometry as…, Reload, New tab, Close tab, Recent files, Exit.
* **Tabs** (0.20.0): the tabs of the cases in the main window (an empty one: “No case”) and of the simulations in the
  simulation window (an empty one: “No simulation”); “*” not saved, “●” penhmain running. When ARGUS is opened:
  “Reopen the files of the last session?”, Reopen them, No.
* **Edit**: Undo, Redo, Add a body…, Add a detector…, Add a detector cell…, Delete the selected body or module…,
  Duplicate…, Wrap in a module…, Find overlaps in the geometry.
* **View**: Fit view, Zoom to the CT, 2D slice plane in the 3D view, Complex geometries (PenGeomJar format), 3D view
  without GPU (CPU ray tracing), Go to the source, Plane X/Y/Z, Color by material, Color by body, Boundaries,
  Source, Dose grid.
* **Simulation**: Run penhmain…, Terminal of the simulation, Simulations launched from ARGUS, Choose the outputs
  requested by the .in…, Generate missing .mat and ENDF files…, View showers (3D).
* **Results**: Show the results of this case, Open the results of a folder…, Parallel simulations…, Simulation
  campaign….
* **Options**: My penhmain has CTTRACK fixed (DEE = EORIG − E), penhan programs (penhmat and penhmain)…, Custom
  materials….
* **Help**: About ARGUS, ARGUS icon.
* **Central tabs**: Geometry, Complex geometries (PenGeomJar), .in (penhmain input) (0.21.0; View → “.in (penhmain
  input)”, F7).
* **The .in tab** (0.21.0): Edit the text, Apply the text, Cancel, Help, Messages, Find a keyword or a setting, Open
  all, Fold all, Checklist (Geometry (GEOMFN), Materials (MFNAME), Source, What penhmain scores, Job, Folder of the
  simulation, Check and run), Check input, Geometry; the sections with the names of penhmain-layout.in; Title (TITLE),
  Geometry file (GEOMFN), Choose…, New geometry…. **New .in dialog**: “New .in (penhmain input file)”, The geometry of
  this tab, A geometry file (.geo), A new geometry, None yet, Primary particles (SKPAR), Energy (SENERG), Nuclide file
  (SRNUCL) (0.22.0, with “Radioactive source”), Title (TITLE), Create. In the checklist (0.22.0): Open folder; the job
  is said in “primary particles” (“decays” with a radioactive source), never in “showers”.
* **Panels**: Materials, Source, Simulation, Properties, Edit, .geo text, .in text, Messages.
* **Simulation panel sections** (in the order of the .in): Materials: simulation parameters; Geometry: PARINP and
  local parameters; Electromagnetic fields; Variance reduction; Emerging particles; Impact detectors; Angular
  detectors; Energy-deposition detectors; Absorbed dose distribution; External process; Job properties.
* **Source panel**: Particle and energy, Position and volume (Point, Extended (SBOX box)), Emission, Input phase-space
  files (IPSFN). Since 0.22.0: Polarization (P1, P2, P3: SGPOL), “Emitting volume: ≈ … cm³, … % of the box”, “The
  whole box emits”, Only checked.
* **Shower viewer** (0.22.0): the card of a track (“Photon · shower 13 · generation 1”, Energy, Path, “Daughter of an
  electron”, Last point); with the right button: Show only shower N, Fit this track, Show all N showers, Fit tracks.
* **Dialogs**: Run penhmain, Prepare simulation folder, Import a CT (DICOM), penhan programs, Generate .mat and ENDF
  files, Custom materials, Assign materials, Source spectrum, Add a body, Add a detector, Add a detector cell,
  Duplicate, Wrap in a module, Attach a module, Add a surface, New geometry, ARGUS · Outputs to request from penhmain,
  ARGUS · Results, ARGUS · Gamma index.
* **"Choose the outputs…" cards**: Absorbed dose: voxel grid; What enters a body: spectrum, fluence and phase-space
  file; Energy deposited in a body (pulse height); What leaves in a direction (angular detectors); What leaves the
  geometry: energies and angles; Follow the simulation while it runs.
* **Results window**: tabs Measurements, Compare, Spectrum, Units; actions Open folder…, Add folder to compare…,
  Refresh, Follow the simulation, Export figure…, Export data (CSV)…, View on the geometry; the node **Terminal**
  (0.19.0): Elapsed, Time left, Stop penhmain, Stop all, Open folder, “When ARGUS is closed: Stop penhmain / Keep
  simulating in the background”. When ARGUS is opened (0.22.1), in the status bar: “penhmain finished / stopped
  (see its Terminal) / ended with an error (see its Terminal) while ARGUS was closed: …”.
* **Run penhmain dialog** (0.19.0): “When ARGUS is closed while penhmain is running”: Stop penhmain, Keep simulating
  in the background; “Report every 60 s”. **Parallel simulations / campaign**: “Run them in ARGUS when they are
  prepared”, “When ARGUS is closed: Stop them / Keep simulating in the background”, “Prepare and run”.
* **Shower viewer**: Simulate showers, the first / only shower, Play, All, Logarithmic time, Staggered, Trail,
  In flight, Simulate…, Image…, Animation….
* **Complex geometries tab**: the PenGeomJar names stay as they are (File Viewer, Edition Tabs, Surface, Surface
  (implicit), Body, Module, Clone, Include, CT, Delete, Modify, New, Add, Duplicate, Cancel, Relabel, Manual edit,
  End manual edit, Update the File Viewer).

## 4. Never translated

* Keywords of the .in and .geo files, their comments in the layout file (penhmain-layout.in) and anything ARGUS
  writes into a .in or .geo that penhmain or PENGEOM read.
* Messages of penhmain, PENGEOM and penhmat quoted from their output ("End of file", "IRETRN = 3112", "Inconsistent
  dump file format").
* Names of files fixed by penhmain (penhmain-res.dat, dump.dmp, psf-impdet.dat, geometry.rep…).
* Internal identifiers: QSettings keys, keys and kinds of the JSON files ARGUS writes, states compared in the code.

## 5. Files and folders that ARGUS writes in the user's folders

New names since 0.18.0; the old ones are still read and never deleted.

| Now | Before 0.18.0 |
|---|---|
| materials.txt (materials_ARGUS.txt if another program wrote materials.txt) | materiales.txt |
| argus-run.sh, .bat, .command; argus-run.log | argus-ejecutar.* ; argus-ejecutar.log |
| previous-YYYY-MM-DD_HH-MM-SS (results of a previous run) with argus-previous.txt | anterior-… with argus-anterior.txt |
| showers, showers-2… (shower simulations) with argus-showers.json | cascada, cascada-2… with argus-cascada.json |
| argus-cuts.json (cut runs of a shower run); argus-launcher.out in each run folder; temporary folders argus-cut-… | argus-cortes.json; argus-lanzador.out; argus-corte-… |
| launch.sh, launch.ps1, launch.bat (parallel runs) | lanzar.* |
| combine.sh, combine.ps1, combine.bat; folder sum (sum-failed-… if penhmain-sum fails) | combinar.* ; suma |
| argus-parallel.json, argus-campaign.json | argus-paralelo.json, argus-campana.json |
| custom_materials.json (user data folder) | materiales_personalizados.json |
| argus_errors.log (temporary folder) | argus_errores.log |
| argus_check.txt (report of --check; --comprobar still works) | argus_comprobacion.txt |
| (0.19.0) argus-run.json, argus-penhmain.sh, argus-pid, argus-rc in the folder where penhmain runs (its record, the script that runs it without a window, its process and how it ended); argus-parallel.sh and argus-combine.out in a batch folder | (new) |

Release packages (packaging/construir.py): ARGUS-<version>-Windows-installer.exe, ARGUS-<version>-macOS-AppleSilicon.dmg,
ARGUS-<version>-macOS-Intel.dmg and ARGUS-<version>-Linux-x86_64.tar.gz (or .7z); inside them the readme is README.txt
(made from packaging/LEEME.txt, whose name the release workflow uses) and the Linux menu script is install.sh (from
packaging/linux/instalar.sh). Files of the repository keep their names.
