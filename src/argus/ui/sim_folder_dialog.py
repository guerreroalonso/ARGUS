"""Diálogo «Preparar la carpeta de simulación»: copia todo lo que necesita penhmain para el .in abierto."""

from __future__ import annotations

import html
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.numfmt import plural
from ..pengeom.ct import human_size
from ..penhan import simfolder as sf
from .screen_fit import fit_to_screen

COLORS = {"copy": "#2a7", "copied": "#2a7", "same": "#888", "conflict": "#d80", "missing": "#d33", "outside": "#d33",
          "failed": "#d33", "absolute": "#27a", "blank": "#d33", "winpath": "#d33"}


class _Copier(QObject):
    progress = Signal(int, int, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, plan, parent=None):
        super().__init__(parent)
        self.plan = plan
        self.cancel = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="argus-sim", daemon=True).start()

    @staticmethod
    def _emit(signal, *args) -> None:
        try:
            signal.emit(*args)
        except RuntimeError:  # el diálogo (y este objeto) ya se han borrado: no hay a quién avisar
            pass

    def _run(self) -> None:
        try:
            out = sf.execute(self.plan, lambda a, b, t: self._emit(self.progress, a, b, t), cancel=self.cancel.is_set)
        except Exception as exc:  # cualquier fallo tiene que llegar a la ventana
            self._emit(self.failed,
                       f"{exc.strerror or exc}" if isinstance(exc, OSError) else f"{type(exc).__name__}: {exc}")
            return
        self._emit(self.done, out)


class SimFolderDialog(QDialog):
    def __init__(self, parent, in_path: Path, doc, settings, geo=None):
        super().__init__(parent)
        self.setWindowTitle("Prepare simulation folder")
        self.in_path = Path(in_path)
        self.doc = doc
        self.geo = geo  # para los tejidos de un TAC (su ficha): «Generar los .mat que faltan»
        self.settings = settings
        self.plan: sf.SimPlan | None = None
        self._copier: _Copier | None = None
        self._closing = False
        self.copied: list[Path] | None = None
        lay = QVBoxLayout(self)
        name = html.escape(self.in_path.name)
        intro = QLabel(f"Everything penhmain needs for <b>{name}</b> is copied to a folder: the .in itself, the "
                       "geometry file with its INCLUDE files and its .ct, the .mat files, the ENDF files they list "
                       "(with protons or alphas), the files of a radioactive source or of input phase-space files, "
                       "and the executable. Nothing is ever overwritten or deleted.")
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(intro)
        self.hint = QLabel("")  # cómo se lanza penhmain (según sea de Windows, Linux o macOS)
        self.hint.setWordWrap(True)
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        lay.addWidget(self.hint)
        form = QFormLayout()
        lay.addLayout(form)
        self.dest = self._path_row(form, "Destination folder:", str(sf.default_destination(self.in_path)), "dir",
                                   "Destination folder")
        saved_db = str(settings.value("sim/database", "") or "")
        db = saved_db if saved_db and Path(saved_db).is_dir() else str(sf.find_database(self.in_path.parent) or "")
        self.database = self._path_row(form, "penhan database:", db, "dir",
                                       "penhan database folder (ENDF_data, nucleide-files, pdfiles)")
        self.extra = self._path_row(form, "More .mat files in (optional):", settings.value("sim/mat_dir", ""), "dir",
                                    "Folder to search for the .mat files that are not next to the .in")
        self.exe = self._path_row(form, "penhmain executable:", settings.value("sim/penhmain", ""), "file",
                                  "penhmain executable (penhmain.x or penhmain.exe)")
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["File", "What it is", "Status", "From"])
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        lay.addWidget(self.table, 1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        lay.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        lay.addWidget(self.progress)
        self.buttons = QDialogButtonBox()
        self.gen = self.buttons.addButton("Generate the missing .mat files…", QDialogButtonBox.ButtonRole.ActionRole)
        self.gen.setToolTip("Generates the missing .mat files next to the .in with your penhmat (CT tissues and "
                            "materials of the PENELOPE material list); then they are copied here with their ENDF files")
        self.gen.setVisible(False)
        self.gen.clicked.connect(self.generate_materials)
        self.go = self.buttons.addButton("Prepare", QDialogButtonBox.ButtonRole.AcceptRole)
        self.open_btn = self.buttons.addButton("Open the folder", QDialogButtonBox.ButtonRole.ActionRole)
        self.open_btn.setVisible(False)
        self.close_btn = self.buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        self.go.clicked.connect(self.prepare)
        self.open_btn.clicked.connect(self.open_folder)
        self.close_btn.clicked.connect(self.reject)
        lay.addWidget(self.buttons)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.refresh)
        fit_to_screen(self, 980, 600)
        self.refresh()

    def _path_row(self, form, label: str, value: str, kind: str, title: str) -> QLineEdit:
        row = QHBoxLayout()
        edit = QLineEdit(str(value or ""))
        edit.textChanged.connect(lambda _t: self._timer.start())
        b = QPushButton("Browse…")

        def browse():
            start = str(self._path(edit) or self.in_path.parent)
            if kind == "dir":
                d = QFileDialog.getExistingDirectory(self, title, start)
            else:
                d, _ = QFileDialog.getOpenFileName(self, title, start)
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
        """Ruta de un campo; una relativa es relativa a la carpeta del .in (no a la de ARGUS)."""
        text = edit.text().strip().strip('"')
        if not text:
            return None
        p = Path(text).expanduser()
        return p if p.is_absolute() else self.in_path.parent / p

    def refresh(self) -> None:
        if self._copier is not None:
            return
        self._timer.stop()
        dest = self._path(self.dest)
        if dest is None:
            self.plan = None
            self.table.setRowCount(0)
            self.status.setText("Choose the destination folder.")
            self.go.setEnabled(False)
            return
        extra = self._path(self.extra)
        try:
            from .settings import penhan_setup

            self.plan = sf.plan_folder(self.in_path, self.doc, dest, database=self._path(self.database),
                                       extra_dirs=[extra] if extra else [], penhmain=self._path(self.exe),
                                       endf_dir=penhan_setup(self.settings).endf)
        except OSError as exc:
            self.plan = None
            self.table.setRowCount(0)
            self.status.setText(f"Cannot prepare the list of files: {exc}")
            self.go.setEnabled(False)
            return
        self._fill()

    def generate_materials(self) -> None:
        """Los .mat que faltan, con penhmat, en la carpeta del .in (de allí se copian aquí)."""
        from .penhan_dialogs import CompleteMaterialsDialog

        if self._copier is not None:
            return
        dlg = CompleteMaterialsDialog(self, self.doc, self.geo, self.in_path.parent, self.settings, copy_endf=False,
                                      in_name=self.in_path.name)
        try:
            dlg.exec()
        finally:
            dlg.deleteLater()
        self.refresh()

    def _update_hint(self) -> None:
        from ..penhan.programs import exe_info, run_hint

        exe = self._path(self.exe)
        info = exe_info(exe) if exe is not None and exe.is_file() else None
        dest = self._path(self.dest)
        self.hint.setText("Then, in the simulation folder, run penhmain with the .in as input, "
                          + run_hint(info, self.in_path.name, dest) + ".")

    def _fill(self) -> None:
        plan = self.plan
        self._update_hint()
        missing_mats = [i for i in plan.missing if i.kind == "mat"]
        self.gen.setVisible(bool(missing_mats))
        t = self.table
        t.setRowCount(len(plan.items))
        for i, it in enumerate(plan.items):
            state = it.status_text + ("" if it.required or it.status != "missing" else " (optional)")
            if it.note:
                state += f" — {it.note}"
            vals = [it.name, it.kind_text, state, str(it.source.parent) if it.source is not None else ""]
            for j, v in enumerate(vals):
                item = QTableWidgetItem(v)
                if j == 2:
                    item.setForeground(QColor(COLORS.get(it.status, "#888")))
                t.setItem(i, j, item)
        t.resizeColumnsToContents()
        msg = [f"{plural(len(plan.to_copy), 'file')} to copy ({human_size(plan.copy_bytes)})."]
        if plan.missing:
            msg.append(f"{len(plan.missing)} missing: "
                       + ", ".join(i.name for i in plan.missing[:6])
                       + (" …" if len(plan.missing) > 6 else "")
                       + f". You can prepare the folder anyway and add {'it' if len(plan.missing) == 1 else 'them'} "
                       "later" + (" (the .mat files: “Generate the missing .mat files…”)." if missing_mats else "."))
        if plan.outside:
            one = len(plan.outside) == 1
            msg.append(f"{plural(len(plan.outside), 'file')} with a path that goes up a folder: "
                       f"{'it is' if one else 'they are'} not copied, and penhmain would not find "
                       f"{'it' if one else 'them'} from the new folder (" + ", ".join(i.name for i in plan.outside[:3])
                       + f"). Give {'it' if one else 'them'} a name without a folder in the .in.")
        for it in plan.blank:  # penhmain buscaría el nombre con el blanco delante: no se copia, hay que corregir el .in
            msg.append(it.lead_problem[:1].upper() + it.lead_problem[1:] + ".")
        if plan.conflicts:
            one = len(plan.conflicts) == 1
            msg.append(f"{plural(len(plan.conflicts), 'file')} will not be copied: the folder already has "
                       f"{'another file' if one else 'other files'} with {'that name' if one else 'those names'}.")
        if not self.exe.text().strip():
            msg.append("No penhmain executable: choose it so that it is copied too.")
        msg += plan.notes
        self.status.setText(" ".join(msg))
        self.go.setEnabled(bool(plan.to_copy))

    def prepare(self) -> None:
        if self._copier is not None:
            return
        self.refresh()  # con lo que haya en los campos ahora (el temporizador puede no haber saltado)
        if self.plan is None or not self.plan.to_copy:
            return
        # Las rutas que se usan, para la próxima vez; las claves son las de «Programas de penhan», así que una vacía o
        # que no existe ahora (una unidad sin conectar) no sustituye a la que había.
        for key, edit, ok in (("sim/database", self.database, Path.is_dir), ("sim/mat_dir", self.extra, Path.is_dir),
                              ("sim/penhmain", self.exe, Path.is_file)):
            text = edit.text().strip().strip('"')
            if text and ok(Path(text).expanduser()):
                self.settings.setValue(key, text)
        self.go.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, len(self.plan.to_copy))
        self.progress.setValue(0)
        c = _Copier(self.plan, self)
        self._copier = c
        c.progress.connect(lambda a, b, _t: self.progress.setValue(a))
        c.done.connect(self._done)
        c.failed.connect(self._failed)
        c.start()

    def busy(self) -> bool:
        return self._copier is not None

    def reject(self) -> None:
        """Cancelar/cerrar: si está copiando, para (se borra la copia a medias) y cierra al terminar."""
        if self._copier is not None:
            self._copier.cancel.set()
            self._closing = True
            self.close_btn.setEnabled(False)
            self.status.setText("Cancelling: copying stops and the partial copy is deleted…")
            return
        super().reject()

    def _done(self, out) -> None:
        self._copier = None
        self.copied = out
        self.progress.setVisible(False)
        self._fill()
        self.status.setText(sf.summary(self.plan).replace("\n", " · "))
        retry = bool(self.plan.failed or self.plan.cancelled)  # se puede volver a intentar lo que falta
        self.go.setVisible(retry)
        self.go.setEnabled(retry)
        self.open_btn.setVisible(True)
        self.close_btn.setText("Close")
        self.close_btn.setEnabled(True)
        if self._closing:
            super().reject()

    def _failed(self, msg: str) -> None:
        self._copier = None
        self.progress.setVisible(False)
        self.close_btn.setEnabled(True)
        self.status.setText(f"Could not copy: {msg}")
        self.go.setEnabled(True)
        if self._closing:
            super().reject()

    def open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.plan.dest)))


__all__ = ["SimFolderDialog"]
