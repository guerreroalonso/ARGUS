"""Diálogo «Ejecutar penhmain» (0.13.0, ADR-017): ejecutar el .in en su carpeta, con la ventana de resultados y la
cascada de partículas.

Dice qué se va a hacer antes de hacerlo: qué penhmain (el elegido se copia a la carpeta del .in) y cómo se ejecuta,
qué ficheros faltan o se copian, qué resultados pide el .in, cuántas partículas y cuánto tiempo, cuántas lluvias se
siguen para verlas en 3D (la cascada: las primeras, simuladas aparte con el mismo penhmain), qué pasa con los
resultados de una simulación anterior y (0.19.0, ADR-028) qué pasa con penhmain si se cierra ARGUS: pararlo o dejarlo
simulando en segundo plano. Al aceptar, lo hace (``penhan.run``) y lanza penhmain sin ventana
(``penhan.execution``); la ventana principal abre después la de resultados en su Terminal.

0.23.0 (ADR-036): which program simulates: the user's penhmain (copied to the folder, as before), PENHAN of ARGUS on the
processors (with how many processes) or PENHAN of ARGUS on the NVIDIA graphics card (fast or exact). PENHAN of ARGUS
runs from its own folder with its own database (nothing is copied for it).
"""

from __future__ import annotations

import html
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..core.numfmt import fmt_int, fmt_num
from ..penhan import bundle as bd
from ..penhan import cascade as cs
from ..penhan import execution as ex
from ..penhan import goals as gl
from ..penhan import machine
from ..penhan import programs as pg
from ..penhan import run as rn
from .screen_fit import fit_to_screen
from .settings import penhan_setup, run_engine, run_engine_chosen, run_gpu, run_jobs, save_run_choice

TERMINAL_KEY = "ejecutar/terminal"  # (hasta 0.18.0) Windows: «linux» (WSL) o «windows» (cmd)
ON_CLOSE_KEY = "ejecutar/al_cerrar"  # 0.19.0: «stop» o «keep», lo último que se eligió
FOLLOW_DUMPP = 60.0  # s: «Report every 60 s»
SLOW_REPORTS = 600.0  # s: with a longer DUMPP, the dialog suggests a shorter one (for the countdown)

OK_COLOR = "#1a7f37"
WARN_COLOR = "#9a6700"
BAD_COLOR = "#b42318"


def _span(text: str, color: str) -> str:
    return f"<span style='color:{color}'>{text}</span>"


def _names(names: list[str], limit: int = 0, escape: bool = True) -> str:
    """«a, b y c», o «a, b, c y 3 más» con ``limit``."""
    names = [html.escape(n) if escape else n for n in names]
    if limit and len(names) > limit:
        return ", ".join(names[:limit]) + f" and {len(names) - limit} more"
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


class _Copier(QObject):
    """Copia en otro hilo lo que penhmain necesita y está en otro sitio (ENDF de la base de datos…)."""

    done = Signal(object, str, bool)  # (ficheros copiados, error, cancelada)
    progress = Signal(int, int)

    def __init__(self, plan: rn.RunPlan, parent=None):
        super().__init__(parent)
        self.plan = plan
        self.cancel = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="argus-ejecutar", daemon=True).start()

    def _run(self) -> None:
        try:
            out = rn.copy_needed(self.plan, lambda a, b, _t: self._emit(self.progress, a, b), self.cancel.is_set)
        except rn.CopyCancelled:
            self._emit(self.done, None, "", True)
            return
        except Exception as exc:  # noqa: BLE001 - tiene que llegar a la ventana
            self._emit(self.done, None, f"{exc.strerror or exc}" if isinstance(exc, OSError) and exc.strerror
                       else str(exc), False)
            return
        self._emit(self.done, out, "", False)

    @staticmethod
    def _emit(signal, *args) -> None:
        try:
            signal.emit(*args)
        except RuntimeError:  # el diálogo ya no existe
            pass


class _WslCheck(QObject):
    """Pregunta a WSL en otro hilo si está y qué puede ejecutar (unos segundos la primera vez)."""

    done = Signal(object)

    def start(self) -> None:
        threading.Thread(target=self._run, name="argus-wsl", daemon=True).start()

    def _run(self) -> None:
        try:
            st = pg.wsl_status()
        except Exception as exc:  # noqa: BLE001 - tiene que llegar a la ventana
            st = pg.WslStatus(False, str(exc))
        try:
            self.done.emit(st)
        except RuntimeError:  # el diálogo ya no existe
            pass


class _GpuCheck(QObject):
    """0.23.0 (ADR-036): asks nvidia-smi in another thread which NVIDIA card there is (a moment, once per session)."""

    done = Signal(object)

    def start(self) -> None:
        threading.Thread(target=self._run, name="argus-gpu", daemon=True).start()

    def _run(self) -> None:
        try:
            st = bd.gpu_status()
        except Exception as exc:  # noqa: BLE001 - tiene que llegar a la ventana
            st = bd.GpuStatus(note=str(exc))
        try:
            self.done.emit(st)
        except RuntimeError:  # el diálogo ya no existe
            pass


GPU_CHOICES = (("fast", "Fast (single precision; recommended)"),
               ("exact", "Exact (double precision, as PENELOPE)"))
GPU_TIP = ("Both give results statistically equal to those of the processors (checked with χ² against long reference "
           "simulations), but not identical number by number. The fast one does most of the arithmetic in single "
           "precision, which consumer cards do quickly; the exact one is the faithful translation of PENELOPE/PENHAN.")


SHOWERS_TIP = ("How many of the first showers of the case (each primary particle with everything it creates) to view "
               f"in 3D, animated, in the results window: from 1 to {fmt_int(cs.MAX_SHOWERS)} (“none”, without "
               "them). ARGUS simulates them with the same penhmain alongside the simulation; with protons, alphas or "
               "neutrons they take longer.")


def results_summary(doc, geo) -> list[str]:
    """Lo que pide el .in, por objetivos («Dosis en 3D (caja de vóxeles): 51 × 51 × 101 vóxeles»…)."""
    from ..core.numfmt import plural
    from ..penhan import sections as sc

    out = []
    for g in gl.GOALS:
        if g.key == "trayectorias":
            continue  # (las lluvias para verlas en 3D son «Lluvias», en «Trabajo»: un solo número)
        try:
            st = gl.status(doc, g.key, geo)
        except (KeyError, ValueError):
            st = ""
        if st:
            out.append(f"{g.title}: {st}")
    try:
        ang = sc.angular_detectors(doc)
    except (KeyError, ValueError, TypeError):
        ang = []
    if ang:
        out.append(f"What leaves in a direction: {plural(len(ang), 'angular detector')} (ANGDET)")
    return out


class RunDialog(QDialog):
    """Ejecutar penhmain con el .in abierto en su carpeta."""

    def __init__(self, parent, ctrl, session, settings, *, save=None, outputs_bounds=None, runs=None):
        """``ctrl``: el .in (InputController); ``save()``: guarda lo cambiado (True si se ha guardado);
        ``outputs_bounds``: la caja de lo que tiene material (para la matriz de dosis de «Elegir resultados»);
        ``runs``: las ejecuciones que sigue ARGUS (``ui.runs.RunManager``)."""
        super().__init__(parent)
        self.runs = runs
        self.setWindowTitle("Run penhmain")
        self.ctrl = ctrl
        self.session = session
        self.settings = settings
        self.save = save
        self.outputs_bounds = outputs_bounds
        self.in_path = Path(ctrl.path)
        self.plan: rn.RunPlan | None = None
        self._folder_exe: rn.ExeChoice | None = None  # en un conflicto, el penhmain que ya está en la carpeta
        self.cascade_exe: Path | None = None  # el penhmain que se ha ejecutado (para la cascada)
        self._closing = False  # se ha pedido cerrar mientras se copiaba
        self.handle: ex.Execution | None = None  # al ejecutar: penhmain, sin ventana
        self.stash: Path | None = None  # dónde se guardaron los resultados anteriores
        self.cascade_n: int | None = None  # lluvias de la cascada que hay que simular (al ejecutar)
        self._copier: _Copier | None = None
        self._errors: list = []
        self._jobs_fixed = False  # 0.23.0: the processes were set once to those of the dumps that RESUME continues
        lay = QVBoxLayout(self)
        intro = QLabel(f"penhmain runs with <b>{html.escape(self.in_path.name)}</b> in its folder, "
                       f"<tt>{html.escape(str(self.in_path.parent))}</tt>, without a window: its screen output "
                       "appears in the <b>Terminal</b> of the results window as it runs, with the time left. Your "
                       "penhmain and anything missing are copied there first; PENHAN of ARGUS runs from its own "
                       "folder, with its own database.")
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(intro)
        area = QScrollArea()
        area.setWidgetResizable(True)
        inner = QWidget()
        body = QVBoxLayout(inner)
        area.setWidget(inner)
        lay.addWidget(area, 1)
        # penhmain: 0.23.0 (ADR-036), the user's own, or PENHAN of ARGUS on the processors or on the graphics card.
        box = QGroupBox("penhmain")
        bl = QVBoxLayout(box)
        self.bundle = bd.find_bundle()
        label = self.bundle.label if self.bundle is not None else "PENHAN of ARGUS"
        # 0.23.1 (ADR-037): what ARGUS found out about this computer (when it was installed, or later if something
        # changed): its processors, its NVIDIA card and whether PENHAN ran on them.
        self.machine = machine.load_profile() if self.bundle is not None else None
        self.machine_state = QLabel("")
        self.machine_state.setWordWrap(True)
        self.machine_state.setTextFormat(Qt.TextFormat.RichText)
        self.machine_state.setStyleSheet("color: #555;")
        if self.machine is not None:
            self.machine_state.setText("This computer — " + "<br>".join(html.escape(t) for t in self.machine.lines()))
            self.machine_state.setToolTip(f"Examined on {self.machine.when}; ARGUS does it again by itself when "
                                          "PENHAN, the processors, the cards or their driver change.")
            bl.addWidget(self.machine_state)
        # The first time, ARGUS chooses for this computer and this case (the processors when the case cannot run on
        # the card); once the user chooses, their choice is kept.
        self._auto_engine = not run_engine_chosen(settings)
        self.rb_own = QRadioButton("Your penhmain")
        self.rb_cpu = QRadioButton(f"{label}, on the processors (CPU)")
        self.rb_gpu = QRadioButton(f"{label}, on the NVIDIA graphics card (GPU)")
        g = QButtonGroup(self)
        for b in (self.rb_own, self.rb_cpu, self.rb_gpu):
            g.addButton(b)
        bl.addWidget(self.rb_own)
        self.own_box = QWidget()
        ol = QVBoxLayout(self.own_box)
        ol.setContentsMargins(22, 0, 0, 0)
        row = QHBoxLayout()
        setup = penhan_setup(settings)
        self.exe = QLineEdit(str(setup.penhmain) if setup.penhmain else "")
        self.exe.setPlaceholderText("the one in the folder of the .in (or choose one: penhmain.x, penhmain.exe…)")
        self.exe.textChanged.connect(lambda _t: self._timer.start())
        b = QPushButton("Browse…")
        b.setAutoDefault(False)  # Intro ejecuta (el botón «Ejecutar»); no abre «Examinar…»
        b.clicked.connect(self._browse_exe)
        row.addWidget(self.exe, 1)
        row.addWidget(b)
        ol.addLayout(row)
        self.conflict = QWidget()
        cl = QVBoxLayout(self.conflict)
        cl.setContentsMargins(12, 0, 0, 0)
        self.use_folder = QRadioButton("Use the one already in the folder")
        self.replace = QRadioButton("Replace it with the chosen one (the current one is saved with “.bak”)")
        self.use_folder.setChecked(True)
        self.use_folder.toggled.connect(lambda _on: self._exe_choice_changed())
        g = QButtonGroup(self)
        g.addButton(self.use_folder)
        g.addButton(self.replace)
        cl.addWidget(self.use_folder)
        cl.addWidget(self.replace)
        ol.addWidget(self.conflict)
        bl.addWidget(self.own_box)
        # PENHAN of ARGUS on the processors: how many processes (PENHAN's «-j N»; one processor is left free).
        bl.addWidget(self.rb_cpu)
        self.cpu_box = QWidget()
        pl = QHBoxLayout(self.cpu_box)
        pl.setContentsMargins(22, 0, 0, 0)
        pl.addWidget(QLabel("Processes:"))
        self.jobs = QSpinBox()
        self.jobs.setRange(1, max(bd.max_jobs(), 1))
        self.jobs.setValue(min(run_jobs(settings, default=bd.max_jobs()), self.jobs.maximum()))
        self.jobs.setToolTip("Each process simulates part of the showers at the speed of a single one; at the end "
                             "penhmain adds up their results (penhmain -j N). With 1, a single process, as the "
                             "original penhmain.")
        self.jobs.valueChanged.connect(lambda _v: self._timer.start())
        pl.addWidget(self.jobs)
        n = bd.processors()
        self.jobs_text = QLabel(f"of {fmt_int(n)} {'processor' if n == 1 else 'processors'}"
                                + (f" ({fmt_int(bd.RESERVE)} is left for the rest of the computer)" if n > 1 else ""))
        self.jobs_text.setStyleSheet("color: #666;")
        pl.addWidget(self.jobs_text, 1)
        bl.addWidget(self.cpu_box)
        # PENHAN of ARGUS on the graphics card: fast or exact, and which card (nvidia-smi, in another thread).
        bl.addWidget(self.rb_gpu)
        self.gpu_box = QWidget()
        gl_ = QVBoxLayout(self.gpu_box)
        gl_.setContentsMargins(22, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel("Version:"))
        self.gpu_kind = QComboBox()
        for key, text in GPU_CHOICES:
            self.gpu_kind.addItem(text, key)
        self.gpu_kind.setCurrentIndex(max(self.gpu_kind.findData(run_gpu(settings)), 0))
        self.gpu_kind.setToolTip(GPU_TIP)
        self.gpu_kind.currentIndexChanged.connect(lambda _i: self._timer.start())
        row.addWidget(self.gpu_kind)
        row.addStretch(1)
        gl_.addLayout(row)
        self.gpu_state = QLabel("")
        self.gpu_state.setWordWrap(True)
        self.gpu_state.setTextFormat(Qt.TextFormat.RichText)
        gl_.addWidget(self.gpu_state)
        bl.addWidget(self.gpu_box)
        self._gpu_check: _GpuCheck | None = None
        self._gpu_result: bd.GpuStatus | None = None
        self.exe_state = QLabel("")
        self.exe_state.setWordWrap(True)
        self.exe_state.setTextFormat(Qt.TextFormat.RichText)
        bl.addWidget(self.exe_state)
        self._set_engine(run_engine(settings, self.bundle))
        for b in (self.rb_own, self.rb_cpu, self.rb_gpu):
            b.toggled.connect(self._engine_toggled)
        # Cómo se ejecuta (0.19.0: sin ventana; un penhmain de Linux en Windows, con WSL).
        self.term_state = QLabel("")
        self.term_state.setWordWrap(True)
        self.term_state.setTextFormat(Qt.TextFormat.RichText)
        bl.addWidget(self.term_state)
        self._wsl_check: _WslCheck | None = None
        self._wsl_result: pg.WslStatus | None = None  # lo que ha dicho WSL (por si no quedó en su caché)
        body.addWidget(box)
        # Qué pasa con penhmain si se cierra ARGUS mientras simula (Rafael, 30-10-2026: que lo pregunte antes).
        box = QGroupBox("When ARGUS is closed while penhmain is running")
        bl = QVBoxLayout(box)
        self.rb_stop = QRadioButton("Stop penhmain")
        self.rb_keep = QRadioButton("Keep simulating in the background")
        g = QButtonGroup(self)
        g.addButton(self.rb_stop)
        g.addButton(self.rb_keep)
        # 0.23.0: PENHAN of ARGUS is asked to end in order (penhmain.stop) before it is stopped.
        stop_note = QLabel("The simulation stops when you close ARGUS; what penhmain wrote at its last dump stays "
                           "(PENHAN of ARGUS first ends in order, writing its results).")
        keep_note = QLabel("penhmain keeps running without a window. When you open ARGUS again, it shows it again: "
                           "its output, the time left and its results.")
        for b, note in ((self.rb_stop, stop_note), (self.rb_keep, keep_note)):
            note.setWordWrap(True)
            note.setStyleSheet("color: #666; margin-left: 22px;")
            bl.addWidget(b)
            bl.addWidget(note)
        pref = str(self.settings.value(ON_CLOSE_KEY, "") or "")
        if pref in ex.ON_CLOSE:
            (self.rb_stop if pref == ex.ON_CLOSE_STOP else self.rb_keep).setChecked(True)
        self.rb_stop.toggled.connect(lambda _on: self._update_go())
        self.rb_keep.toggled.connect(lambda _on: self._update_go())
        self.close_box = box
        body.addWidget(box)
        # Ficheros
        box = QGroupBox("Files read by penhmain")
        bl = QVBoxLayout(box)
        self.files_state = QLabel("")
        self.files_state.setWordWrap(True)
        self.files_state.setTextFormat(Qt.TextFormat.RichText)
        bl.addWidget(self.files_state)
        self.gen = QPushButton("Generate the missing .mat files…")
        self.gen.setAutoDefault(False)
        self.gen.setToolTip("With your penhmat, in the folder of the .in (and the ENDF files they need are copied)")
        self.gen.clicked.connect(self.generate_materials)
        bl.addWidget(self.gen, 0, Qt.AlignmentFlag.AlignLeft)
        body.addWidget(box)
        # Resultados que pide
        box = QGroupBox("Outputs requested by the .in")
        bl = QVBoxLayout(box)
        self.results = QLabel("")
        self.results.setWordWrap(True)
        self.results.setTextFormat(Qt.TextFormat.RichText)
        bl.addWidget(self.results)
        self.choose = QPushButton("Choose outputs…")
        self.choose.setAutoDefault(False)
        self.choose.setToolTip("Absorbed dose with its voxel grid, spectra and fluence in a body, phase-space file, "
                               "angular distributions…")
        self.choose.clicked.connect(self._choose_outputs)
        bl.addWidget(self.choose, 0, Qt.AlignmentFlag.AlignLeft)
        body.addWidget(box)
        # Trabajo (partículas, tiempo, semillas, volcado…): la misma sección que en el panel «Simulación», con las
        # lluvias que se siguen para verlas en 3D (la cascada) debajo del tiempo.
        from .cascade_ui import default_showers, with_run
        from .sim_outputs import JobSection
        from .sim_widgets import row as form_row

        box = QGroupBox("Job properties")
        bl = QVBoxLayout(box)
        self.job = JobSection()
        self.job.apply.connect(self._apply)
        self.showers = QSpinBox()
        self.showers.setRange(0, cs.MAX_SHOWERS)
        self.showers.setSingleStep(100)
        self.showers.setSpecialValueText("none")
        self.showers.setValue(default_showers(settings) if with_run(settings) else 0)
        self.showers.setToolTip(SHOWERS_TIP)
        self.showers_text = QLabel()
        self.showers_text.setStyleSheet("color: #666;")
        self.showers.valueChanged.connect(lambda _v: self._showers_text())
        self.job.form.insertRow(2, "Showers:", form_row(self.showers, self.showers_text))
        bl.addWidget(self.job)
        self._showers_text()
        # Para la cuenta atrás: penhmain dice cuántas lleva cada vez que vuelca (DUMPP); sin DUMPP, una vez al día.
        self.follow_row = QWidget()
        fr = QHBoxLayout(self.follow_row)
        fr.setContentsMargins(0, 0, 0, 0)
        self.follow_text = QLabel("")
        self.follow_text.setWordWrap(True)
        self.follow_text.setStyleSheet("color: #9a6700;")
        fr.addWidget(self.follow_text, 1)
        self.follow_btn = QPushButton(f"Report every {fmt_num(FOLLOW_DUMPP)} s")
        self.follow_btn.setAutoDefault(False)
        self.follow_btn.setToolTip(f"Sets DUMPP to {fmt_num(FOLLOW_DUMPP)} s: penhmain writes its results and how "
                                   "many primary particles it has simulated every minute (writing them takes a "
                                   "moment)")
        self.follow_btn.clicked.connect(self._report_often)
        fr.addWidget(self.follow_btn, 0, Qt.AlignmentFlag.AlignTop)
        bl.addWidget(self.follow_row)
        body.addWidget(box)
        # Resultados anteriores y otra simulación en marcha
        self.prev_box = QGroupBox("Results of a previous simulation in the folder")
        bl = QVBoxLayout(self.prev_box)
        self.prev_state = QLabel("")
        self.prev_state.setWordWrap(True)
        bl.addWidget(self.prev_state)
        self.keep_prev = QRadioButton("Keep them in a “previous-…” subfolder (recommended)")
        self.overwrite = QRadioButton("Let penhmain overwrite them")
        self.keep_prev.setChecked(True)
        g = QButtonGroup(self)
        g.addButton(self.keep_prev)
        g.addButton(self.overwrite)
        bl.addWidget(self.keep_prev)
        bl.addWidget(self.overwrite)
        body.addWidget(self.prev_box)
        self.running = QLabel("")
        self.running.setWordWrap(True)
        self.running.setTextFormat(Qt.TextFormat.RichText)
        body.addWidget(self.running)
        self.run_anyway = QCheckBox("Run anyway")
        body.addWidget(self.run_anyway)
        body.addStretch(1)
        # Errores, estado y botones
        self.errors = QLabel("")
        self.errors.setWordWrap(True)
        self.errors.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.errors)
        self.force = QCheckBox("Run even if ARGUS sees errors (penhmain would stop reading the .in)")
        lay.addWidget(self.force)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        lay.addWidget(self.progress)
        bb = QDialogButtonBox()
        self.go = bb.addButton("Run", QDialogButtonBox.ButtonRole.AcceptRole)
        self.go.clicked.connect(self.run)
        self.cancel_btn = bb.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        self.cancel_btn.setAutoDefault(False)
        self.cancel_btn.clicked.connect(self.reject)
        lay.addWidget(bb)
        self.go.setDefault(True)  # ya dentro del diálogo (antes, Qt no lo tomaba por el botón por defecto)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self.refresh)
        ctrl.changed.connect(self._doc_changed)
        self.run_anyway.toggled.connect(lambda _on: self._update_go())
        self.force.toggled.connect(lambda _on: self._update_go())
        fit_to_screen(self, 820, 760)
        self.refresh()

    # -- estado -------------------------------------------------------------------------------------------------
    def _exe_path(self) -> Path | None:
        text = self.exe.text().strip().strip('"')
        if not text:
            return None
        p = Path(text).expanduser()
        return p if p.is_absolute() else self.in_path.parent / p

    # -- 0.23.0 (ADR-036): which program simulates ---------------------------------------------------------------
    def _engine(self) -> str:
        if self.rb_cpu.isChecked():
            return bd.ENGINE_CPU
        if self.rb_gpu.isChecked():
            return bd.ENGINE_GPU
        return bd.ENGINE_OWN

    def _gpu_variant(self) -> str:
        return str(self.gpu_kind.currentData() or bd.GPU_FAST)

    def _set_engine(self, engine: str) -> None:
        """Selects ``engine`` (the user's own penhmain when PENHAN of ARGUS is not installed or cannot do it)."""
        b = self.bundle
        no_gpu = b is None or all(b.gpu_problem(v) for v in bd.GPU_VARIANTS)
        if b is None:
            why = "PENHAN of ARGUS is not installed with this ARGUS"
            for rb in (self.rb_cpu, self.rb_gpu):
                rb.setEnabled(False)
                rb.setToolTip(why)
        elif no_gpu:
            self.rb_gpu.setEnabled(False)
            self.rb_gpu.setToolTip(f"{b.label} has no GPU programs: {b.gpu_problem(bd.GPU_FAST)}")
        if b is None or engine not in bd.ENGINES:
            engine = bd.ENGINE_OWN
        elif engine == bd.ENGINE_GPU and no_gpu:
            engine = bd.ENGINE_CPU  # 0.23.1: PENHAN of ARGUS on the processors (it was the user's own penhmain)
        {bd.ENGINE_OWN: self.rb_own, bd.ENGINE_CPU: self.rb_cpu, bd.ENGINE_GPU: self.rb_gpu}[engine].setChecked(True)
        self._engine_widgets()
        if b is not None and not no_gpu:
            self._check_gpu()  # (to say which card there is before choosing it)

    def _engine_widgets(self) -> None:
        engine = self._engine()
        self.own_box.setEnabled(engine == bd.ENGINE_OWN)
        self.cpu_box.setEnabled(engine == bd.ENGINE_CPU)
        self.gpu_box.setEnabled(engine == bd.ENGINE_GPU)
        self.gpu_box.setVisible(self.rb_gpu.isEnabled())
        self.cpu_box.setVisible(self.rb_cpu.isEnabled())

    def _engine_toggled(self, on: bool) -> None:
        if not on:  # (the other button of the group says it with on=True)
            return
        self._auto_engine = False
        self._engine_widgets()
        self.refresh()

    def _auto_cpu(self) -> None:
        """0.23.1: the card was chosen for this computer, but this case cannot run on it: the processors, with all
        their processes (on the card's fallback penhmain would use only one)."""
        if self._auto_engine and self._engine() == bd.ENGINE_GPU and self.rb_cpu.isEnabled():
            self._auto_engine = False
            self.rb_cpu.setChecked(True)

    def _check_gpu(self) -> None:
        if bd.gpu_cached() is not None or self._gpu_result is not None or self._gpu_check is not None:
            return
        self._gpu_check = _GpuCheck(self)
        self._gpu_check.done.connect(self._gpu_known)
        self._gpu_check.start()

    def _gpu_known(self, st) -> None:
        self._gpu_check = None
        self._gpu_result = st
        self._fill_gpu()

    def _gpu_info(self) -> bd.GpuStatus | None:
        return bd.gpu_cached() or self._gpu_result

    def _fill_gpu(self) -> None:
        """Which NVIDIA card PENHAN would use and whether this case can run on it (if not, penhmain simulates it on
        the processors, with one process: it says so in its output)."""
        if not self.rb_gpu.isEnabled():
            self.gpu_state.setText("")
            return
        st = self._gpu_info()
        parts = []
        if st is None:
            parts.append(_span("Looking for the NVIDIA graphics card…", WARN_COLOR))
        elif st.ok:
            parts.append("Card: " + html.escape(st.text()) + ".")
        else:
            parts.append(_span("No graphics card that PENHAN can use (" + html.escape(st.text()) + "): penhmain "
                               "would simulate on the processors, with one process.", WARN_COLOR))
        plan = self.plan
        blockers = plan.gpu_blockers if plan is not None and plan.engine == bd.ENGINE_GPU else []
        if blockers:
            parts.append(_span("This case cannot run on the graphics card yet (" + html.escape("; ".join(blockers))
                               + "): penhmain would simulate it on the processors, with one process (choose “on "
                               "the processors” to use several).", WARN_COLOR))
        elif self._engine() == bd.ENGINE_GPU:
            parts.append("penhmain says how many showers it has simulated when it ends, not while the card "
                         "simulates; the time limit (TIME) is kept.")
        self.gpu_state.setText(" ".join(parts))

    def _own_database(self) -> Path | None:
        """The penhan database for the user's own penhmain (from which the ENDF and .nuc files are copied): theirs or,
        if they have not chosen one, that of PENHAN of ARGUS."""
        db = penhan_setup(self.settings).database
        if db is None and self.bundle is not None and self.bundle.ok:
            db = self.bundle.database
        return db

    def _database(self) -> Path | None:
        """The database of the program that will run (the one ARGUS checks the case against)."""
        if self._engine() != bd.ENGINE_OWN and self.bundle is not None:
            return self.bundle.database
        return self._own_database()

    def _browse_exe(self) -> None:
        start = str(self._exe_path() or self.in_path.parent)
        path, _ = QFileDialog.getOpenFileName(self, "penhmain executable", start)
        if path:
            self.exe.setText(path)

    def _doc_changed(self) -> None:
        if self._copier is None:
            self._timer.start()

    def _apply(self, text: str, fn) -> None:
        try:
            self.ctrl.edit(text, fn)
        except ValueError as exc:
            QMessageBox.warning(self, "ARGUS", str(exc))

    def refresh(self) -> None:
        if self._copier is not None:
            return
        self._timer.stop()
        doc = self.ctrl.doc
        setup = penhan_setup(self.settings)
        geo = self.session.geo if self.session is not None and self.session.ok else None
        # Sin esperar a WSL en la interfaz (la primera vez tarda lo que tarde en arrancar, hasta 90 s): se le pregunta
        # en otro hilo y, mientras, un penhmain de Linux queda «comprobando…» (0.16.3).
        kw = {"launch_fn": self._launch_while_checking}
        if self.runs is not None:
            kw["running"] = lambda folder: ex.running_text(folder, find=self.runs.get)
        engine = self._engine()
        try:
            self.plan = rn.plan_run(self.in_path, doc, penhmain=self._exe_path(), database=self._own_database(),
                                    endf_dir=setup.endf, engine=engine, bundle=self.bundle,
                                    jobs=int(self.jobs.value()), gpu=self._gpu_variant(), geo=geo, **kw)
        except OSError as exc:
            self.plan = None
            self.status.setText(f"Cannot prepare the run: {exc}")
            self.go.setEnabled(False)
            return
        plan = self.plan
        if self._auto_engine and engine == bd.ENGINE_GPU and plan.gpu_blockers and self.rb_cpu.isEnabled():
            self._auto_cpu()  # 0.23.1: chosen for this computer, but this case cannot run on the card
            return
        # RESUME of a run with «-j N»: penhmain continues from the dump files of its N processes only with N processes
        # (0.23.0). The first time, the processes are set to those.
        n = plan.parallel_resume
        if (engine == bd.ENGINE_CPU and n > 1 and not self._jobs_fixed and n != self.jobs.value()
                and n <= self.jobs.maximum()):
            self._jobs_fixed = True
            self.jobs.blockSignals(True)
            self.jobs.setValue(n)
            self.jobs.blockSignals(False)
            self.refresh()
            return
        self._folder_exe = (rn.use_folder_exe(plan.exe, self._launch_while_checking)
                            if plan.exe.status == "conflict" else None)
        self.job.set_context(doc, geo, self.in_path.parent)
        self._fill_exe(plan)
        self._fill_gpu()
        self._fill_terminal()
        self._fill_follow(doc)
        self._fill_files(plan)
        lines = results_summary(doc, geo)
        self.results.setText("<br>".join(html.escape(t) for t in lines) if lines else _span(
            "Only the summary (penhmain-res.dat) and the distributions of emerging particles: the .in "
            "requests nothing else.",
            WARN_COLOR))
        self._fill_previous(plan)
        self._fill_errors()
        self._update_go()

    def _launch_while_checking(self, info: pg.ExeInfo) -> pg.Launch:
        """Cómo se ejecutará ``info``, sin esperar a WSL en el hilo de la interfaz: si hace falta y aún no se sabe si
        funciona, se le pregunta en otro hilo y, mientras, ``pg.WSL_CHECKING`` (al saberlo, ``_wsl_known``)."""
        if not pg.needs_wsl(info, pg.HOST):
            return pg.launch_for(info, host=pg.HOST)
        known = rn.pg_wsl_cached() or self._wsl_result
        if known is None:
            self._check_wsl()
            return pg.WSL_CHECKING
        return pg.launch_for(info, host=pg.HOST, wsl=lambda: known)

    def _check_wsl(self) -> None:
        """Pregunta a WSL en otro hilo (una sola vez a la vez)."""
        if self._wsl_check is None:
            self._wsl_check = _WslCheck(self)
            self._wsl_check.done.connect(self._wsl_known)
            self._wsl_check.start()

    def _fill_exe(self, plan: rn.RunPlan) -> None:
        exe = plan.exe
        name = html.escape(exe.target.name if exe.target is not None else (exe.chosen.name if exe.chosen else ""))
        how = ""
        if exe.launch is not None and exe.launch.ok:
            how = f" ({html.escape(exe.launch.note)})"
        if exe.status == "nobundle":
            text = _span(html.escape(exe.problem[:1].upper() + exe.problem[1:]) + ".", BAD_COLOR)
        elif exe.status == "bundled":
            where = html.escape(str(exe.target.parent)) if exe.target is not None else ""
            text = f"Runs <b>{name}</b> of {html.escape(self.bundle.label if self.bundle else 'ARGUS')}"
            text += f", from <tt>{where}</tt>" if where else ""
            if plan.engine == bd.ENGINE_CPU:
                text += (f", with {fmt_int(plan.jobs)} processes (each one in penhmain-par/w001…; at the end "
                         "penhmain adds up their results)" if plan.jobs > 1 else ", with one process")
            else:
                text += (", on the graphics card (" + ("exact" if self._gpu_variant() == bd.GPU_EXACT else "fast")
                         + " version; its working files go to penhmain-gpu)")
            text += (". It is not copied to the folder of the .in, and it reads the ENDF and .nuc files from its "
                     "database.")
        elif exe.status == "none":
            text = _span("No penhmain chosen: there is none in the folder of the .in or in “penhan programs”.",
                         BAD_COLOR)
        elif exe.status == "missing":
            text = _span(f"Cannot find {html.escape(str(exe.chosen))}.", BAD_COLOR)
        elif exe.status == "inside":
            text = f"Runs <b>{name}</b>, which is already in the folder{how}."
            if exe.from_folder:
                text = f"Runs <b>{name}</b>, the one in the folder of the .in{how}."
        elif exe.status == "same":
            text = f"<b>{name}</b> is already in the folder (an identical file){how}."
        elif exe.status == "copy":
            text = f"<b>{name}</b> is copied to the folder of the .in{how}."
            if exe.libs:
                text += " With its libraries: " + ", ".join(html.escape(p.name) for p in exe.libs) + "."
        else:  # conflict
            text = _span(f"The folder already has another <b>{name}</b>, different from the chosen one:", WARN_COLOR)
            fe = self._folder_exe
            for label, choice in (("the one in the folder", fe), ("the chosen one", exe)):
                if choice is not None and choice.launch is not None:
                    note = choice.launch.note if choice.launch.ok else choice.problem
                    text += "<br>· " + (html.escape(f"{label}: {note}") if choice.launch.ok else
                                        _span(html.escape(f"{label}: {note}"),
                                              WARN_COLOR if choice.launch.pending else BAD_COLOR))
        if exe.launch is not None and not exe.launch.ok and exe.status not in ("none", "missing", "conflict",
                                                                                "nobundle"):
            text += "<br>" + _span(html.escape(exe.problem[:1].upper() + exe.problem[1:] + "…" if exe.launch.pending
                                               else exe.problem), WARN_COLOR if exe.launch.pending else BAD_COLOR)
        self.exe_state.setText(text)
        self.conflict.setVisible(exe.status == "conflict")

    # -- cómo se ejecuta ----------------------------------------------------------------------------------------
    def _exe_choice_changed(self) -> None:
        self._fill_terminal()
        self._update_go()

    def _fill_terminal(self) -> None:
        """Cómo se ejecuta penhmain (0.19.0): sin ventana, con su salida en el Terminal de la ventana de resultados; un
        penhmain de Linux en Windows, con WSL (mientras se le pregunta, «comprobando…»)."""
        run_exe = self._exe_to_run()
        launch = run_exe.launch if run_exe is not None else None
        where = ("Without a window: its screen output goes to penhmain.out and appears in the <b>Terminal</b> of the "
                 "results window, with the time left and “Stop penhmain”.")
        if launch is not None and launch.how == "wsl":
            known = rn.pg_wsl_cached() or self._wsl_result
            distro = f" ({html.escape(known.note)})" if known is not None and known.ok and known.note else ""
            where = f"penhmain is a Linux program: it runs with WSL{distro}. " + where
        elif launch is not None and launch.pending:
            where = _span("Checking WSL (Linux on Windows)…", WARN_COLOR) + " " + where
        self.term_state.setText(where)

    def _wsl_known(self, st) -> None:
        """WSL ha contestado (en otro hilo): el plan otra vez, ya con lo que dice (el penhmain de Linux…)."""
        self._wsl_check = None
        self._wsl_result = st
        self.refresh()

    def _on_close(self) -> str | None:
        """Qué pasa con penhmain si se cierra ARGUS: ex.ON_CLOSE_STOP, ex.ON_CLOSE_KEEP o None (sin elegir)."""
        if self.rb_stop.isChecked():
            return ex.ON_CLOSE_STOP
        if self.rb_keep.isChecked():
            return ex.ON_CLOSE_KEEP
        return None

    def _fill_follow(self, doc) -> None:
        """Si penhmain va a decir pocas veces cuántas lleva (DUMPP largo o sin DUMPP), se propone uno corto."""
        from ..penhan import sections as sc

        v = sc.value(doc, "DUMPP")
        try:
            dumpp = float(v[0]) if v else None
        except (TypeError, ValueError):
            dumpp = None
        period = ex.report_period(dumpp)
        if period is not None and period <= SLOW_REPORTS:
            self.follow_row.setVisible(False)
            return
        if period is None:
            when = "only when it finishes (DUMPP ≥ 1e10)"
        elif dumpp is None:
            when = "once a day (the .in has no DUMPP)"
        else:
            from ..results.folder import _fmt_period

            when = f"every {_fmt_period(period)} (DUMPP)"
        self.follow_text.setText(f"penhmain reports how many primary particles it has simulated {when}: until then "
                                 "the Terminal only knows what is left of the allotted time (TIME).")
        self.follow_row.setVisible(True)

    def _report_often(self) -> None:
        from ..penhan import sections as sc

        self._apply("Dumping period", lambda d: sc.set_value(d, "DUMPP", [FOLLOW_DUMPP]))
        self.refresh()

    def _fill_files(self, plan: rn.RunPlan) -> None:
        parts = []
        n_ok = sum(1 for it in plan.files.items if it.status in ("same", "absolute", "up")
                   and it.kind not in ("exe", "dll", "txt", "ctjson"))  # lo que lee penhmain (no materiales.txt…)
        parts.append(f"{n_ok} already in the folder.")
        db = [it for it in plan.files.items if it.status == "database"]  # 0.23.0: PENHAN of ARGUS reads them there
        made = [it for it in db if it.kind == "mat"]  # 0.23.2: «MFNAME @191»
        if made:
            parts.append("PENHAN of ARGUS generates " + _names([it.name for it in made], 6) + " with its penhmat (the "
                         "first time; then it keeps it).")
            db = [it for it in db if it.kind != "mat"]
        if db:
            parts.append(f"{len(db)} read from the database of PENHAN of ARGUS: "
                         + _names([Path(it.name).name for it in db], 6) + ".")
        copy = plan.to_copy
        if copy:
            parts.append(f"{len(copy)} to be copied: "
                         + _names([it.name for it in copy], 6) + ".")
        mats = plan.missing_mats
        if mats:
            parts.append(_span(f"{len(mats)} .mat missing: "
                               + _names([it.name for it in mats]) + ".", BAD_COLOR))
        others = [it for it in plan.missing if it.kind != "mat"]
        if others:
            parts.append(_span("Missing: "
                               + _names([it.name for it in others]) + ".", BAD_COLOR))
        # Nombres que penhmain no encontraría (un blanco delante, una ruta de Windows o tildes para un penhmain de
        # Linux): hay que cambiarlos en el .in.
        for p in plan.name_problems(self._exe_to_run() or plan.exe):
            parts.append(_span(html.escape(p[:1].upper() + p[1:] + "."), BAD_COLOR))
        if plan.resume and plan.resume_done:
            parts.append(_span(f"RESUME: the simulation saved in {html.escape(plan.resume)} is already finished ("
                               + html.escape(plan.resume_done) + "): penhmain will simulate no more showers and "
                               "will write the results again with the simulation time at 0.", WARN_COLOR))
        elif plan.resume:
            text = f"RESUME: penhmain continues the simulation saved in {html.escape(plan.resume)}"
            if plan.resume_diffs:  # con las rejillas y los intervalos del volcado (DOSER, IMDETR…)
                text += (", with the grids, bins and detectors it had then, not those of the .in ("
                         + html.escape("; ".join(plan.resume_diffs)) + ")")
            parts.append(_span(text + ".", WARN_COLOR))
        elif plan.resume_error:
            # Lo mismo que dicen los errores de abajo (duodécima revisión: decía «empieza desde cero»).
            parts.append(_span(f"RESUME: {html.escape(plan.resume_error)}.", BAD_COLOR))
        elif plan.resume_missing:
            parts.append(f"RESUME: {html.escape(plan.resume_missing)} "
                         f"{html.escape(plan.resume_note or 'does not exist')}: penhmain starts from scratch.")
        parts += [html.escape(n) for n in plan.notes]
        self.files_state.setText(" ".join(parts))
        # Con ENDF que faltan, el mismo diálogo («Generar .mat y ENDF…») dice dónde se buscan y deja elegir su carpeta
        # (revisión de 0.16: «Ejecutar» no se podía usar y no decía cómo arreglarlo).
        endf = [it for it in others if it.kind == "endf"]
        self.gen.setVisible(bool(mats or endf))
        if mats:
            self.gen.setText("Generate the missing .mat files…")
            self.gen.setToolTip("With your penhmat, in the folder of the .in (and the ENDF files they need are copied)")
        else:
            self.gen.setText("Find the missing ENDF files…")
            self.gen.setToolTip("Opens “Generate .mat and ENDF files”: where ARGUS looks for the ENDF files, and "
                                "“ENDF folder…” to choose yours")

    def _fill_previous(self, plan: rn.RunPlan) -> None:
        prev = plan.previous
        self.prev_box.setVisible(bool(prev))
        if prev:
            stamps = []
            for p in prev:
                try:
                    stamps.append(p.stat().st_mtime)
                except OSError:
                    pass
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(max(stamps))) if stamps else ""
            self.prev_state.setText(f"{len(prev)} {'file' if len(prev) == 1 else 'files'}"
                                    + (f" from {when}" if when else "") + ": "
                                    + _names([rn.relative_name(plan.folder, p) for p in prev], 5, escape=False) + ".")
        self.running.setVisible(bool(plan.running))
        self.run_anyway.setVisible(bool(plan.running))
        if plan.running:
            self.running.setText(_span("penhmain seems to be simulating in this folder already ("
                                       + html.escape(plan.running.rstrip(". ")) + "): the two simulations "
                                       "would write the same files.", BAD_COLOR))

    def _diagnostics(self) -> list:
        from ..penhan.validate import solved_by_copy, validate_case
        from .settings import cttrack_fixed

        doc = self.ctrl.doc
        geo = self.session.geo if self.session is not None and self.session.ok else None
        out = [d for d in doc.diagnostics if d.severity == 2]
        try:
            out += [d for d in validate_case(doc, geo, self.in_path.parent,
                                             cttrack_fixed=cttrack_fixed(self.settings),
                                             database=self._database(),
                                             penhan=self.bundle.database if self._engine() != bd.ENGINE_OWN
                                             and self.bundle is not None else None) if d.severity == 2]
        except (OSError, ValueError):
            pass
        if self.session is not None and not self.session.ok:
            out += [d for d in self.session.diagnostics if d.severity == 2]
        # Los .mat que faltan se generan aquí y los ENDF que faltan se copian al ejecutar: no cuentan como error. Lo
        # mismo el .nuc de una fuente radiactiva que se copiará (0.22.0: el de la base de datos de penhan, o el de
        # otra carpeta, no dejaba ejecutar sin marcar «aunque ARGUS vea errores»).
        mats = {it.name.lower() for it in self.plan.missing_mats} if self.plan is not None else set()
        copied = {Path(it.name).name.lower() for it in self.plan.to_copy} if self.plan is not None else set()
        nucs = {Path(it.name).name.lower() for it in self.plan.to_copy if it.kind == "nuc"} \
            if self.plan is not None else set()
        # 0.23.0: what PENHAN of ARGUS reads from its database (ENDF, .nuc) is not missing either.
        if self.plan is not None:
            db = [it for it in self.plan.files.items if it.status == "database"]
            copied |= {Path(it.name).name.lower() for it in db}
            nucs |= {Path(it.name).name.lower() for it in db if it.kind == "nuc"}

        bundled = self._engine() != bd.ENGINE_OWN
        # 0.23.2: a run with several processes does not read the dump file of the folder of the case (RESUME): what
        # its own dump files say is in the plan (``RunPlan.parallel_error``).
        resume = doc.first("RESUME") if bundled and self.plan is not None and rn.processes(self.plan, doc) > 1 else None

        def solved(d) -> bool:
            text = d.message.lower()
            if resume is not None and text.startswith("resume:"):
                return True
            if mats and any(m in text for m in mats):
                return True
            return solved_by_copy(text, d.code, copied, nucs)

        return [d for d in out if not solved(d)]

    def _fill_errors(self) -> None:
        errs = self._diagnostics()
        self._errors = errs
        if errs:
            items = "".join(f"<li>{html.escape(str(d))}</li>" for d in errs[:6])
            more = f"<li>… and {len(errs) - 6} more (Messages panel)</li>" if len(errs) > 6 else ""
            self.errors.setText(_span("penhmain would stop with this .in:", BAD_COLOR) + f"<ul>{items}{more}</ul>")
        else:
            self.errors.setText("")
        self.errors.setVisible(bool(errs))
        self.force.setVisible(bool(errs))

    def _exe_to_run(self) -> rn.ExeChoice | None:
        """El penhmain que se ejecutará según lo elegido (en un conflicto, el de la carpeta o el elegido)."""
        plan = self.plan
        if plan is None:
            return None
        if plan.exe.status == "conflict" and self.use_folder.isChecked() and self._folder_exe is not None:
            return self._folder_exe
        return plan.exe

    def problems(self) -> list[str]:
        """Lo que impide ejecutar ahora."""
        plan = self.plan
        if plan is None:
            return ["the run could not be prepared"]
        plan.shell = None  # (0.19.0: sin terminal que elegir; un penhmain de Linux en Windows va con WSL)
        run_exe = self._exe_to_run()
        out = plan.problems_with(run_exe)  # en un conflicto, lo del que se usará (el de la carpeta o el elegido)
        if self._on_close() is None:
            out.append("choose what happens to penhmain when ARGUS is closed")
        if self.ctrl.changed_on_disk():
            out.append("the .in has changed on disk (another program) and penhmain would read that one: reload it "
                       "(File → Reload, F5) and check it")
        if plan.missing_mats:
            out.append(".mat files are missing: generate them with “Generate the missing .mat files…”")
        if plan.running and not self.run_anyway.isChecked():
            out.append("penhmain seems to be simulating in this folder already")
        if self._errors and not self.force.isChecked():
            out.append("the .in has errors")
        return out

    def _update_go(self) -> None:
        probs = self.problems()
        self.go.setEnabled(not probs)
        self.status.setText("Cannot run: " + "; ".join(probs) + "." if probs else "")

    # -- acciones ------------------------------------------------------------------------------------------------
    def generate_materials(self) -> None:
        from .penhan_dialogs import CompleteMaterialsDialog

        geo = self.session.geo if self.session is not None and self.session.ok else None
        dlg = CompleteMaterialsDialog(self, self.ctrl.doc, geo, self.in_path.parent, self.settings,
                                      in_name=self.in_path.name, copy_endf=self._engine() == bd.ENGINE_OWN)
        try:
            dlg.exec()
        finally:
            dlg.deleteLater()
        self.refresh()

    def _showers_text(self) -> None:
        """Lo de al lado de «Lluvias»: solo cuántas, sin tandas ni carpetas, que eran detalles de cómo las simula ARGUS
        (Rafael, 18-10-2026: «que solo tenga que poner el número de lluvias máxima, que como máximo puede ser
        1000»)."""
        n = int(self.showers.value())
        self.showers_text.setText(f"to view them in 3D (at most {fmt_int(cs.MAX_SHOWERS)})" if n > 0
                                  else "no showers are simulated to view in 3D")

    def _choose_outputs(self) -> None:
        """«Elegir resultados…»: el mismo diálogo que en la ventana, aquí modal (este lo es)."""
        from .outputs_dialog import OutputsDialog

        main = self.parent()
        dlg = OutputsDialog(self, self.ctrl, self.session if self.session is not None and self.session.ok else None,
                            bounds=self.outputs_bounds, undo_action=getattr(main, "act_undo", None))
        for sig, name in ((dlg.showGridRequested, "show_dose_grid"), (dlg.fitGridRequested, "fit_dose_grid")):
            fn = getattr(main, name, None)
            if fn is not None:
                sig.connect(fn)
        try:
            dlg.exec()
            dlg.flush_pending()
        finally:
            dlg.deleteLater()
        self.refresh()

    def run(self) -> None:
        """Copia lo que falta, pone penhmain en la carpeta, guarda los resultados anteriores y lo lanza sin ventana."""
        if self._copier is not None:
            return
        # penhmain lee lo guardado: el .in y también la geometría, que «Deshacer» de «Elegir resultados…» (el de la
        # ventana) puede haber cambiado con este diálogo abierto (décima revisión). Sin cambios, save() no hace nada.
        if self.save is not None:
            if not self.save():
                self.status.setText("The changes (to the .in or the geometry) were not saved: penhmain is not run.")
                return
        self.refresh()
        if self.problems():
            self._update_go()
            return
        plan = self.plan
        if plan.to_copy:
            self.go.setEnabled(False)
            self.progress.setVisible(True)
            self.progress.setRange(0, len(plan.to_copy))
            self.progress.setValue(0)
            self.status.setText("Copying what penhmain needs to the folder of the .in…")
            c = _Copier(plan, self)
            self._copier = c
            c.progress.connect(lambda a, _b: self.progress.setValue(a))
            c.done.connect(self._copied)
            c.start()
            return
        self._launch()

    def _copied(self, out, err: str, cancelled: bool = False) -> None:
        self._copier = None
        self.progress.setVisible(False)
        if self._closing:
            # Se pulsó «Cancelar» (o se cerró) mientras se copiaba: no se ejecuta, aunque la copia hubiera llegado al
            # final antes de pararla (lo copiado se queda en la carpeta).
            super().reject()
            return
        if cancelled:
            self.status.setText("Copying cancelled: penhmain has not been run (what was copied stays in the folder).")
            self.go.setEnabled(True)
            return
        if err:
            self.status.setText(f"penhmain has not been run: {err}.")
            QMessageBox.warning(self, "ARGUS", f"penhmain has not been run: {err}.")
            self.go.setEnabled(True)
            return
        self._launch()

    def _launch(self) -> None:
        plan = self.plan
        try:
            exe = plan.exe
            run_exe = self._exe_to_run() or exe
            if not run_exe.runnable:  # antes de tocar nada
                raise ValueError(run_exe.problem or "penhmain cannot be run")
            if exe.status == "conflict":
                if self.replace.isChecked():
                    rn.install_exe(exe, replace=True)
                else:
                    plan.exe = run_exe
            elif exe.status == "copy":
                rn.install_exe(exe)
            if plan.previous and self.keep_prev.isChecked():
                self.stash = rn.stash_outputs(plan.folder, plan.previous)
            on_close = self._on_close() or ex.ON_CLOSE_STOP
            self.handle = ex.start(plan, on_close=on_close)
            self.settings.setValue(ON_CLOSE_KEY, on_close)
            save_run_choice(self._engine(), int(self.jobs.value()), self._gpu_variant(), self.settings)
            self.cascade_exe = plan.exe.target
        except (OSError, ValueError) as exc:
            self.status.setText(f"Could not run penhmain: {exc}")
            QMessageBox.warning(self, "ARGUS", f"Could not run penhmain: {exc}")
            self.go.setEnabled(True)
            return
        from .cascade_ui import set_default_showers, set_with_run

        n = int(self.showers.value())
        set_with_run(n > 0, self.settings)
        if n > 0:
            self.cascade_n = n
            set_default_showers(n, self.settings)
        self.accept()

    def reject(self) -> None:
        if self._copier is not None:
            self._copier.cancel.set()
            self._closing = True  # al acabar de cancelar, se cierra
            self.status.setText("Cancelling the copy…")
            return
        super().reject()


__all__ = ["RunDialog", "results_summary"]
