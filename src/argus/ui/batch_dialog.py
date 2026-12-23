"""Diálogos «Simulaciones en paralelo» y «Campaña de simulaciones» (menú Resultados).

ARGUS prepara las carpetas (cada una con lo que necesita penhmain), el .in de
cada ejecución y las órdenes para lanzarlas todas; desde 0.19.0 (ADR-028) también
las ejecuta, sin ventanas y unas cuantas a la vez (las demás esperan un procesador
libre), y las junta con penhmain-sum al acabar si lo encuentra; la ventana de
resultados las sigue y su Terminal enseña cada una. Nunca se sobrescribe ni se
borra nada.
"""

from __future__ import annotations

import html
import os
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..core.numfmt import fmt_count, plural
from ..pengeom.ct import human_size
from ..penhan import batch as bt
from ..penhan import execution as ex
from ..penhan import sections as sc
from .screen_fit import fit_to_screen

RUN_KEY = "lote/ejecutar"  # 0.19.0: ejecutarlas desde ARGUS al prepararlas («true»/«false»)

ENERGY_UNITS = {"eV": 1.0, "keV": 1e3, "MeV": 1e6}


class _Writer(QObject):
    progress = Signal(int, int, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, plan, jobs: int, parent=None):
        super().__init__(parent)
        self.plan = plan
        self.jobs = jobs
        self.cancel = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="argus-lote", daemon=True).start()

    @staticmethod
    def _emit(signal, *args) -> None:
        try:
            signal.emit(*args)
        except RuntimeError:
            pass

    def _run(self) -> None:
        try:
            w = bt.write_batch(self.plan, self.jobs, lambda a, b, t: self._emit(self.progress, a, b, t),
                               cancel=self.cancel.is_set)
        except Exception as exc:  # que llegue a la ventana
            self._emit(self.failed, f"{exc.strerror or exc}" if isinstance(exc, OSError) else f"{exc}")
            return
        self._emit(self.done, w)


class ParamEditor(QGroupBox):
    """Un parámetro de la campaña: qué se cambia y qué valores toma."""

    changed = Signal()

    def __init__(self, title: str, doc, optional: bool = False, parent=None):
        super().__init__(title, parent)
        self.doc = doc
        self.setCheckable(optional)
        if optional:
            self.setChecked(False)
        f = QFormLayout(self)
        self.kind = QComboBox()
        has_senerg = sc.value(doc, "SENERG") is not None
        items = [("energy", "Source energy (SENERG)"), ("pos_z", "Source position: z (SPOSIT)"),
                 ("pos_x", "Source position: x (SPOSIT)"), ("pos_y", "Source position: y (SPOSIT)"),
                 ("aperture", "Conical beam aperture: α (SCONE)"), ("parinp", "Replacement parameter (PARINP)"),
                 ("material", "Material file (MFNAME)"), ("keyword", "Another keyword of the .in")]
        for k, t in items:
            self.kind.addItem(t, k)
        if not has_senerg:
            i = self.kind.findData("energy")
            self.kind.model().item(i).setEnabled(False)
            self.kind.setItemData(i, "The source is not monoenergetic (SENERG): change its spectrum in the .in",
                                  Qt.ItemDataRole.ToolTipRole)
            self.kind.setCurrentIndex(self.kind.findData("pos_z"))
        self.kind.currentIndexChanged.connect(self._kind_changed)
        f.addRow("What changes:", self.kind)
        self.keyword = QLineEdit()
        self.keyword.setPlaceholderText("e.g. SBOX")
        self.keyword.setMaxLength(6)
        self.index = QSpinBox()
        self.index.setRange(1, 20)
        self.number = QSpinBox()
        self.number.setRange(1, 50)
        self.kw_row = QWidget()
        kl = QHBoxLayout(self.kw_row)
        kl.setContentsMargins(0, 0, 0, 0)
        kl.addWidget(QLabel("keyword"))
        kl.addWidget(self.keyword)
        kl.addWidget(QLabel("value no."))
        kl.addWidget(self.index)
        kl.addStretch(1)
        f.addRow(self.kw_row)
        self.num_label = QLabel("Number:")
        f.addRow(self.num_label, self.number)
        vrow = QHBoxLayout()
        self.values = QLineEdit()
        self.values.setToolTip("Values separated by spaces; “A:B:C” from A to B in steps of C; “A-B/N” N values "
                               "from A to B")
        vrow.addWidget(self.values, 1)
        self.unit = QComboBox()
        for u in ENERGY_UNITS:
            self.unit.addItem(u, u)
        self.unit.setCurrentIndex(2)
        vrow.addWidget(self.unit)
        self.unit_text = QLabel("")
        vrow.addWidget(self.unit_text)
        f.addRow("Values:", vrow)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color: #666;")
        f.addRow(self.info)
        for w in (self.values, self.keyword):
            w.textChanged.connect(lambda _t: self.changed.emit())
        for w in (self.index, self.number):
            w.valueChanged.connect(lambda _v: self._kind_changed(keep=True))
        self.unit.currentIndexChanged.connect(lambda _i: self.changed.emit())
        self.toggled.connect(lambda _on: self.changed.emit())
        self._kind_changed()

    def _kind_changed(self, *_args, keep: bool = False) -> None:
        k = self.kind.currentData()
        doc = self.doc
        self.kw_row.setVisible(k == "keyword")
        self.number.setVisible(k in ("parinp", "material"))
        self.num_label.setVisible(k in ("parinp", "material"))
        self.unit.setVisible(k == "energy")
        self.unit_text.setText({"pos_x": "cm", "pos_y": "cm", "pos_z": "cm", "aperture": "deg"}.get(k, ""))
        now = ""
        if k == "energy":
            v = sc.value(doc, "SENERG")
            now = f"now {v[0] / 1e6:g} MeV" if v else ""
            if not keep and v:
                self.values.setText(f"{v[0] / 1e6:g}")
        elif k in ("pos_x", "pos_y", "pos_z"):
            v = sc.value(doc, "SPOSIT") or [0.0, 0.0, 0.0]
            i = {"pos_x": 0, "pos_y": 1, "pos_z": 2}[k]
            now = f"now {v[i]:g} cm"
            if not keep:
                self.values.setText(f"{v[i]:g}")
        elif k == "aperture":
            v = sc.value(doc, "SCONE")
            now = f"now {v[2]:g}°" if v else "the source does not use SCONE"
        elif k == "parinp":
            pv = sc.parinp(doc)
            n = self.number.value()
            now = f"PARINP {n} is now {pv[n]:g}" if n in pv else f"the .in has no PARINP {n}"
        elif k == "material":
            mats = [m.fname for m in doc.model.materials]
            n = self.number.value()
            now = (f"material {n} is now {mats[n - 1]}; write the .mat files separated by spaces"
                   if 1 <= n <= len(mats) else f"the .in has {plural(len(mats), 'material')}")
        elif k == "keyword":
            kw = self.keyword.text().strip().upper()
            v = sc.value(doc, kw) if kw else None
            now = f"{kw}: {' '.join(f'{x:g}' if isinstance(x, float) else str(x) for x in v)}" if v else \
                ("" if not kw else f"the .in has no {kw}: penhmain's default value is used")
        self.info.setText(now)
        self.changed.emit()

    def param(self) -> bt.Param | None:
        """El parámetro (None si no está activo); ValueError si los valores no valen."""
        if self.isCheckable() and not self.isChecked():
            return None
        k = self.kind.currentData()
        text = self.values.text().strip()
        if not text:
            raise ValueError("Enter the values")
        if k == "material":
            vals = text.replace(",", " ").replace(";", " ").split()
            return bt.Param("material", vals, number=self.number.value())
        vals = bt.parse_values(text)
        if k == "energy":
            f = ENERGY_UNITS[self.unit.currentData()]
            p = bt.Param("keyword", [v * f for v in vals], keyword="SENERG", index=0, unit="eV")
            return p
        if k in ("pos_x", "pos_y", "pos_z"):
            return bt.Param("keyword", vals, keyword="SPOSIT", index={"pos_x": 0, "pos_y": 1, "pos_z": 2}[k],
                            unit="cm")
        if k == "aperture":
            return bt.Param("keyword", vals, keyword="SCONE", index=2, unit="deg")
        if k == "parinp":
            return bt.Param("parinp", vals, number=self.number.value())
        kw = self.keyword.text().strip().upper()
        if not kw:
            raise ValueError("Enter the keyword")
        return bt.Param("keyword", vals, keyword=kw, index=self.index.value() - 1)


class BatchDialog(QDialog):
    """Prepara simulaciones en paralelo (``mode='paralelo'``) o una campaña (``mode='campana'``)."""

    openResults = Signal(object)  # carpeta preparada, para seguirla en la ventana de resultados
    runBatch = Signal(object)  # ex.BatchExecution: las ejecuciones lanzadas desde ARGUS (0.19.0)

    def __init__(self, parent, in_path: Path, doc, settings, mode: str = "paralelo"):
        super().__init__(parent)
        self.mode = mode
        self.in_path = Path(in_path)
        self.doc = doc
        self.settings = settings
        self.plan: bt.BatchPlan | None = None
        self._writer: _Writer | None = None
        self._closing = False
        self.written: bt.Written | None = None
        campaign = mode == "campana"
        self.setWindowTitle("ARGUS · " + ("Simulation campaign" if campaign else "Parallel simulations"))
        lay = QVBoxLayout(self)
        name = html.escape(self.in_path.name)
        if campaign:
            text = (f"Variants of <b>{name}</b> changing one or two parameters, each in its own folder (and, if "
                    "you want, with several parallel runs). ARGUS prepares the folders and the scripts to launch "
                    "them; then it compares the variants and plots a measurement against the parameter.")
        else:
            text = (f"The same <b>{name}</b> in several folders with independent seeds (like penhan's MultiRuns), "
                    "to use several processors. ARGUS prepares the folders and the scripts to launch them; while "
                    "they run, the results window combines them (like penhmain-sum).")
        intro = QLabel(text)
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(intro)
        form = QFormLayout()
        lay.addLayout(form)
        cpu = os.cpu_count() or 4
        nsim = sc.value(doc, "NSIMSH")
        nsim = float(nsim[0]) if nsim else float(sc.default("NSIMSH")[0])  # sin NSIMSH, las de penhmain (2e9)
        if campaign:
            self.p1 = ParamEditor("Parameter", doc)
            self.p2 = ParamEditor("Second parameter (optional)", doc, optional=True)
            lay.insertWidget(1, self.p1)
            lay.insertWidget(2, self.p2)
            self.p1.changed.connect(self._preview)
            self.p2.changed.connect(self._preview)
            self.replicas = QSpinBox()
            self.replicas.setRange(1, 64)
            self.replicas.setValue(1)
            self.replicas.setToolTip("Parallel runs of each variant (with different seeds)")
            self.replicas.valueChanged.connect(self._preview)
            form.addRow("Runs per variant:", self.replicas)
            self.showers = QDoubleSpinBox()
            self.showers.setDecimals(0)
            self.showers.setRange(1, 1e15)
            self.showers.setValue(nsim)
            # (Era «Lluvias por variante»: es NSIMSH, como «Partículas» en «Trabajo»; «Lluvias» es solo el número de
            # las que se ven en 3D, al ejecutar.)
            self.showers.setToolTip("NSIMSH of each variant: primary particles to simulate (each one with its "
                                    "shower), shared among its runs")
            form.addRow("Primary particles per variant:", self.showers)
            self.same_seeds = QCheckBox("Same seeds in all variants (differences with less noise)")
            self.same_seeds.toggled.connect(self._preview)
            form.addRow(self.same_seeds)
        else:
            self.nruns = QSpinBox()
            self.nruns.setRange(2, 1000)
            self.nruns.setValue(max(2, min(cpu - 1 if cpu > 2 else cpu, 16)))
            self.nruns.valueChanged.connect(self._preview)
            form.addRow("Runs:", self.nruns)
            srow = QHBoxLayout()
            self.shower_mode = QComboBox()
            self.shower_mode.addItem("split among all runs", "total")
            self.shower_mode.addItem("each run simulates", "each")
            self.shower_mode.currentIndexChanged.connect(self._preview)
            srow.addWidget(self.shower_mode)
            self.showers = QDoubleSpinBox()
            self.showers.setDecimals(0)
            self.showers.setRange(1, 1e15)
            self.showers.setValue(nsim)
            self.showers.valueChanged.connect(self._preview)
            srow.addWidget(self.showers)
            srow.addWidget(QLabel("primary particles (NSIMSH)"))
            srow.addStretch(1)
            form.addRow("Primary particles:", srow)
        self.seed = QSpinBox()
        self.seed.setRange(1, bt.MAX_SEED_PAIR)
        self.seed.setToolTip("The runs use penhmain's pre-calculated seed pairs (RSEED -n 0) starting from this "
                             "one")
        self.seed.valueChanged.connect(self._preview)
        form.addRow("First seed pair:", self.seed)
        self.dumpp = QSpinBox()
        self.dumpp.setRange(30, 86400)
        self.dumpp.setValue(60)
        self.dumpp.setSuffix(" s")
        self.dumpp.setToolTip("DUMPP: how often penhmain writes the results and the dump file (to follow the runs and "
                              "to be able to resume them)")
        form.addRow("Results every:", self.dumpp)
        self.jobs = QSpinBox()
        self.jobs.setRange(1, 1024)
        self.jobs.setValue(max(1, cpu - 1 if cpu > 2 else cpu))
        self.jobs.setToolTip("How many runs simulate at a time (the others wait for a free processor): when ARGUS "
                             "runs them, and in launch.bat and launch.sh")
        form.addRow("At a time:", self.jobs)
        # 0.19.0: ARGUS las ejecuta (sin ventanas; su salida, en el Terminal de la ventana de resultados).
        from .run_dialog import ON_CLOSE_KEY

        self.run_now = QCheckBox("Run them in ARGUS when they are prepared (without windows: their output and the "
                                 "time left, in the Terminal of the results window)")
        # 0.23.2: without a penhmain of their own, that of PENHAN of ARGUS (each run gets a copy, a single process, and
        # the files of the database that it reads): the runs in parallel and the campaigns could only be prepared,
        # not run, although ARGUS comes with a penhmain.
        from ..penhan.bundle import find_bundle

        own_exe = str(settings.value("sim/penhmain", "") or "").strip()
        b = find_bundle()
        self.bundle = b if b is not None and b.ok else None
        if not own_exe and self.bundle is not None:
            own_exe = str(self.bundle.penhmain)
        has_exe = bool(own_exe)
        self.run_now.setChecked(has_exe and str(settings.value(RUN_KEY, "true")) != "false")
        self.run_now.toggled.connect(self._run_now_toggled)
        form.addRow(self.run_now)
        self.close_row = QWidget()
        cr = QHBoxLayout(self.close_row)
        cr.setContentsMargins(0, 0, 0, 0)
        cr.addWidget(QLabel("When ARGUS is closed:"))
        from PySide6.QtWidgets import QButtonGroup, QRadioButton

        self.rb_stop = QRadioButton("Stop them")
        self.rb_keep = QRadioButton("Keep simulating in the background")
        self.rb_stop.setToolTip("penhmain stops in all the runs when ARGUS is closed")
        self.rb_keep.setToolTip("They keep running without windows when ARGUS is closed; ARGUS shows them again when "
                                "it is opened")
        g = QButtonGroup(self)
        g.addButton(self.rb_stop)
        g.addButton(self.rb_keep)
        pref = str(settings.value(ON_CLOSE_KEY, "") or "")
        if pref in ex.ON_CLOSE:
            (self.rb_stop if pref == ex.ON_CLOSE_STOP else self.rb_keep).setChecked(True)
        for b in (self.rb_stop, self.rb_keep):
            b.toggled.connect(self._preview)
            cr.addWidget(b)
        cr.addStretch(1)
        form.addRow(self.close_row)
        self.batch: ex.BatchExecution | None = None
        self.dest = self._path_row(form, "Folder:", str(bt.default_batch_folder(self.in_path, mode)), "dir")
        self.exe = self._path_row(form, "penhmain:", own_exe, "file")
        if self.bundle is not None:
            self.exe.setToolTip(f"Your penhmain, or that of {self.bundle.label}: {self.bundle.penhmain}")
        db = str(settings.value("sim/database", "") or "").strip()
        if not db and self.bundle is not None:
            db = str(self.bundle.database)
        self.database = self._path_row(form, "penhan database:", db, "dir")
        for edit in (self.dest, self.exe, self.database):  # otra carpeta (también tras preparar una), otro penhmain…
            edit.textChanged.connect(self._preview)
        self.preview = QListWidget()
        self.preview.setMaximumHeight(140)
        lay.addWidget(self.preview)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.RichText)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        lay.addWidget(self.progress)
        bb = QDialogButtonBox()
        self.go = bb.addButton("Prepare", QDialogButtonBox.ButtonRole.AcceptRole)
        self.go.clicked.connect(self.prepare)
        self.follow = bb.addButton("Follow them in Results", QDialogButtonBox.ButtonRole.ActionRole)
        self.follow.setVisible(False)
        self.follow.clicked.connect(lambda: self.openResults.emit(self.plan.dest))
        self.open_btn = bb.addButton("Open the folder", QDialogButtonBox.ButtonRole.ActionRole)
        self.open_btn.setVisible(False)
        self.open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.plan.dest))))
        self.close_btn = bb.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        self.close_btn.clicked.connect(self.reject)
        lay.addWidget(bb)
        fit_to_screen(self, 760, 760 if campaign else 600)
        self._run_now_toggled(self.run_now.isChecked())

    def _run_now_toggled(self, on: bool) -> None:
        self.close_row.setVisible(on)
        if self.written is None:
            self.go.setText("Prepare and run" if on else "Prepare")
        self._preview()

    def _on_close(self) -> str | None:
        if self.rb_stop.isChecked():
            return ex.ON_CLOSE_STOP
        if self.rb_keep.isChecked():
            return ex.ON_CLOSE_KEEP
        return None

    def _path_row(self, form, label: str, value: str, kind: str) -> QLineEdit:
        row = QHBoxLayout()
        edit = QLineEdit(value)
        b = QPushButton("Browse…")

        def browse():
            start = str(self._path(edit) or self.in_path.parent)
            d = QFileDialog.getExistingDirectory(self, label, start) if kind == "dir" else \
                QFileDialog.getOpenFileName(self, label, start)[0]
            if d:
                edit.setText(d)

        b.clicked.connect(browse)
        row.addWidget(edit, 1)
        row.addWidget(b)
        w = QWidget()
        row.setContentsMargins(0, 0, 0, 0)
        w.setLayout(row)
        form.addRow(label, w)
        return edit

    def _path(self, edit: QLineEdit) -> Path | None:
        text = edit.text().strip().strip('"')
        if not text:
            return None
        p = Path(text).expanduser()
        return p if p.is_absolute() else self.in_path.parent / p

    # -- el plan -------------------------------------------------------------------------------------------------
    def build(self) -> bt.BatchPlan:
        dest = self._path(self.dest)
        if dest is None:
            raise ValueError("Choose the folder")
        try:
            used = dest.exists() and (not dest.is_dir() or any(dest.iterdir()))
        except OSError as exc:
            raise ValueError(f"Cannot use {dest}: {exc.strerror or exc}") from exc
        if used:
            raise ValueError(f"{dest.name} already exists and is not an empty folder: choose another one (nothing "
                             "is ever overwritten)")
        if self.mode == "campana":
            params = [p for p in (self.p1.param(), self.p2.param()) if p is not None]
            return bt.make_campaign(self.doc, self.in_path, dest, params, replicas=self.replicas.value(),
                                    showers=self.showers.value(), same_seeds=self.same_seeds.isChecked(),
                                    first_seed=self.seed.value(), dumpp=float(self.dumpp.value()))
        each = self.shower_mode.currentData() == "each"
        return bt.make_parallel(self.doc, self.in_path, dest, self.nruns.value(),
                                total_showers=None if each else self.showers.value(),
                                each_showers=self.showers.value() if each else None, first_seed=self.seed.value(),
                                dumpp=float(self.dumpp.value()))

    def _preview(self, *_args) -> None:
        if self._writer is not None:
            return
        self.preview.clear()
        try:
            plan = self.build()
        except ValueError as exc:
            self.status.setText(f"<span style='color:#b42318'>{html.escape(str(exc))}</span>")
            self.go.setEnabled(False)
            return
        for v in plan.variants:
            for r in v.runs:
                self.preview.addItem(f"{r.folder}   ·   RSEED -{r.seed} 0" + (f"   ·   {v.label}" if v.label else ""))
        n = len(plan.runs)
        per = (f"{fmt_count(plan.showers)} primary particles each" if plan.showers else
               "each with the primary particles of the .in")
        text = f"{plural(n, 'run')} ({per})"
        if self.mode == "campana":
            text = f"{plural(len(plan.variants), 'variant')}, " + text
        warn = []
        exe = self._path(self.exe)
        if exe is None:
            warn.append("No penhmain: it will have to be copied into each folder before launching the runs.")
        elif not exe.is_file():
            warn.append(f"Cannot find {exe}: the folders would be prepared without penhmain.")
        db = self._path(self.database)
        if db is not None and not db.is_dir():
            warn.append(f"Cannot find the folder {db}.")
        if self.run_now.isChecked() and (exe is None or not exe.is_file()):
            warn.append("To run them, ARGUS needs penhmain: choose it above.")
        if self.run_now.isChecked() and self._on_close() is None:
            warn.append("Choose what happens to the runs when ARGUS is closed.")
        self.status.setText(html.escape(text + ".") + "".join(
            f"<br><span style='color:#9a6700'>{html.escape(w)}</span>" for w in warn))
        self.go.setEnabled(not (self.run_now.isChecked() and (self._on_close() is None or exe is None
                                                               or not exe.is_file())))

    def prepare(self) -> None:
        if self._writer is not None:
            return
        try:
            plan = self.build()
            # Lo que penhmain no aceptaría de alguna variante (un PARINP fuera de rango, SPECTR con SENERG…): no se
            # prepara nada.
            exe = self._path(self.exe)
            from .settings import cttrack_fixed, penhan_setup

            bt.plan_files(plan, database=self._path(self.database), penhmain=exe if exe and exe.is_file() else None,
                          endf_dir=penhan_setup(self.settings).endf)
            ours = self.bundle is not None and exe is not None and self.bundle.owns(exe)
            errors = bt.check_variants(plan, penhan=self.bundle.database if ours else None,
                                       cttrack_fixed=not ours and cttrack_fixed(self.settings)) \
                + (self._long_names(plan) if ours else [])
            if errors:
                self.status.setText("<span style='color:#b42318'>penhmain would not accept these runs:<br>"
                                    + "<br>".join(html.escape(e) for e in errors[:8])
                                    + (" …" if len(errors) > 8 else "") + "</span>")
                return
        except (ValueError, OSError) as exc:
            self.status.setText(f"<span style='color:#b42318'>{html.escape(str(exc))}</span>")
            return
        self.plan = plan
        exe, db = self._path(self.exe), self._path(self.database)
        # Las de «Programas de penhan»: solo si existen. 0.23.2: those of PENHAN of ARGUS are not the user's.
        if exe is not None and exe.is_file() and not (self.bundle is not None and self.bundle.owns(exe)):
            self.settings.setValue("sim/penhmain", str(exe))
        if db is not None and db.is_dir() and not (self.bundle is not None and db == self.bundle.database):
            self.settings.setValue("sim/database", str(db))
        self.go.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, len(plan.runs))
        self.status.setText(html.escape(f"Preparing {len(plan.runs)} folders "
                                        f"({human_size(plan.copy_bytes)} to copy)…"))
        w = _Writer(plan, self.jobs.value(), self)
        self._writer = w
        w.progress.connect(lambda a, _b, _t: self.progress.setValue(a))
        w.done.connect(self._done)
        w.failed.connect(self._failed)
        w.start()

    def _long_names(self, plan: bt.BatchPlan) -> list[str]:
        """0.23.2: PENHAN 2026.5 stops with a file name of more than 20 characters (IRETRN 3199)."""
        from ..penhan.inputfile import long_names, parse_in_text

        return [f"“{name}” has more than 20 characters and PENHAN 2026 would stop"
                for r in plan.runs[:1] for _ln, name in long_names(parse_in_text(r.in_text))]

    def busy(self) -> bool:
        return self._writer is not None

    def reject(self) -> None:
        if self._writer is not None:
            self._writer.cancel.set()
            self._closing = True
            self.close_btn.setEnabled(False)
            return
        super().reject()

    def _done(self, w: bt.Written) -> None:
        self._writer = None
        self.written = w
        self.progress.setVisible(False)
        plan = self.plan
        msgs = []
        ran = None
        if not w.cancelled and self.run_now.isChecked():
            ran = self._run(plan, w)
        if w.cancelled:
            msgs.append("Cancelled: what had already been copied stays in the folder.")
        elif isinstance(ran, ex.BatchExecution):
            n = len(ran.runs)
            msgs.append(f"{plural(n, 'folder')} prepared in {html.escape(str(plan.dest))} and running in ARGUS, "
                        f"{min(ran.record.jobs, n)} at a time: follow them in the Terminal of the results window.")
            if any(len(v.runs) > 1 for v in plan.variants):
                msgs.append("When they all end well, ARGUS combines them with penhmain-sum in “sum”." if
                            self._sum_found else "The results window combines them (like penhmain-sum); to "
                            "combine them with penhmain-sum, combine.bat or combine.sh.")
        else:
            if isinstance(ran, str):
                msgs.append(f"<span style='color:#b42318'>They were prepared but could not be run: "
                            f"{html.escape(ran)}</span>")
            exe = plan.exe_system
            how = ("on Windows, double-click <b>launch.bat</b>" if exe == "windows" else
                   "on Windows, double-click <b>launch.bat</b> (it uses WSL); on Linux or macOS, <b>sh launch.sh</b>"
                   if plan.with_wsl else "<b>sh launch.sh</b> (Linux, macOS or WSL) or <b>launch.bat</b> (Windows)")
            one = len(plan.runs) == 1
            msgs.append(f"{plural(len(plan.runs), 'folder')} prepared in {html.escape(str(plan.dest))}. To launch "
                        f"{'it' if one else 'them'}: {how}. ARGUS does not launch {'it' if one else 'them'}: when "
                        f"{'it starts' if one else 'they start'}, use “Follow them in Results”.")
            if plan.exe_system is None:
                msgs.append("<span style='color:#9a6700'>No penhmain: copy it into each folder, or choose it above and "
                            "prepare again in another folder.</span>")
            if any(len(v.runs) > 1 for v in plan.variants):
                msgs.append("To combine the runs with penhmain-sum (not needed to view them in ARGUS): on Windows, "
                            "<b>combine.bat</b> with the path of penhmain-sum (or drag it onto the file); on Linux, "
                            "macOS or WSL, <b>sh combine.sh</b> /path/to/penhmain-sum.")
        probs = plan.problems
        if probs:
            msgs.append("<span style='color:#b42318'>Missing files: " + html.escape("; ".join(probs[:5]))
                        + (" …" if len(probs) > 5 else "") + "</span>")
        if w.failed:
            msgs.append("<span style='color:#b42318'>Could not write: " + html.escape("; ".join(w.failed[:5]))
                        + "</span>")
        msgs += [html.escape(n) for n in plan.notes]
        self.status.setText("<br>".join(msgs))
        self.follow.setVisible(not w.cancelled)
        self.open_btn.setVisible(True)
        self.close_btn.setText("Close")
        self.close_btn.setEnabled(True)
        if self._closing:
            super().reject()
        elif isinstance(ran, ex.BatchExecution):
            self.runBatch.emit(ran)

    _sum_found = False

    def _penhmain_sum(self, how: str) -> str | None:
        """A penhmain-sum next to penhmain (or in the penhan folder), as the script of the runs sees it."""
        from ..penhan import programs as pg
        from .settings import penhan_setup

        exe = self._path(self.exe)
        setup = penhan_setup(self.settings)
        folders = [p.parent for p in (exe, setup.penhmain, setup.penhmat) if p is not None]
        if setup.database is not None:  # (…/penhan/database: los programas, en …/penhan/programs)
            folders += [setup.database.parent / "programs", setup.database.parent]
        folders = list(dict.fromkeys(folders))
        found = pg.find_program(folders, "penhmain-sum")
        found += [p for p in pg.find_program(folders, "penhmain_sum") if p not in found]
        if not found:
            return None
        p = found[0]
        info = pg.exe_info(p)
        if how == "wsl":
            if info.system not in ("linux", "script"):
                return None
            return pg.wsl_path(p)
        if pg.HOST == "windows" or info.system == "windows":
            return None  # (con un penhmain de Windows las junta combine.bat)
        return str(p)

    def _run(self, plan: bt.BatchPlan, w: bt.Written):
        """Runs the prepared runs from ARGUS: the BatchExecution, or why they could not be run."""
        from ..penhan import programs as pg
        from .run_dialog import ON_CLOSE_KEY

        if w.failed or plan.problems:
            return "some files are missing (see below)"
        on_close = self._on_close()
        if on_close is None:
            return "choose what happens to them when ARGUS is closed"
        if plan.exe_system is None:
            return "there is no penhmain"
        how = "wsl" if pg.HOST == "windows" and plan.with_wsl else "native"
        try:
            combine = self._penhmain_sum(how) if any(len(v.runs) > 1 for v in plan.variants) else None
        except OSError:
            combine = None
        self._sum_found = combine is not None
        try:
            b = ex.start_batch(plan.dest, [r.folder for r in plan.runs], plan.in_name, plan.exe_name, how,
                               jobs=self.jobs.value(), on_close=on_close, combine_with=combine)
        except (OSError, ValueError) as exc:
            return str(exc)
        self.settings.setValue(ON_CLOSE_KEY, on_close)
        self.settings.setValue(RUN_KEY, "true")
        self.batch = b
        return b

    def _failed(self, msg: str) -> None:
        self._writer = None
        self.progress.setVisible(False)
        self.close_btn.setEnabled(True)
        self.status.setText(f"<span style='color:#b42318'>Could not prepare: {html.escape(msg)}</span>")
        self.go.setEnabled(True)
        if self._closing:
            super().reject()


__all__ = ["BatchDialog", "ParamEditor"]
