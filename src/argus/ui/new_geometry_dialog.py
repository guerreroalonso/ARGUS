"""Diálogo «Nueva geometría»: un .geo desde cero, vacío o con un primer cuerpo o módulo."""

from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..pengeom.edit import EditError, Primitive
from ..pengeom.newgeo import DEFAULT_TITLE
from ..penhan.quickscan import looks_like_input
from .primitive_form import PrimitiveForm

GEO_FILTER = "PENGEOM geometry files (*.geo);;All files (*)"
MAX_GEOMFN = 20


class NewGeometryDialog(QDialog):
    def __init__(self, parent, path: Path, start: str = "body"):
        super().__init__(parent)
        self.setWindowTitle("New geometry")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        lay.addLayout(form)
        self.title_edit = QLineEdit(DEFAULT_TITLE)
        self.title_edit.setToolTip("First line of the .geo (PENGEOM does not read it; it is for you)")
        form.addRow("Title:", self.title_edit)
        row = QHBoxLayout()
        self._base = Path(path).parent  # carpeta de los nombres relativos
        self.path_edit = QLineEdit(str(path))
        self.path_edit.textChanged.connect(lambda _t: self._check())
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        row.addWidget(self.path_edit, 1)
        row.addWidget(browse)
        w = QWidget()
        row.setContentsMargins(0, 0, 0, 0)
        w.setLayout(row)
        form.addRow("File:", w)
        self.start = QComboBox()
        self.start.addItem("A body", "body")
        self.start.addItem("A module (to put bodies inside)", "module")
        self.start.addItem("Nothing (empty geometry)", "empty")
        self.start.setCurrentIndex(max(0, self.start.findData(start)))
        self.start.currentIndexChanged.connect(lambda _i: self._on_start())
        form.addRow("Start with:", self.start)
        self.shape = PrimitiveForm()
        self.shape.set_primitive(Primitive("box", center=(0.0, 0.0, 15.0), sides=(30.0, 30.0, 30.0), radius=15.0,
                                           height=30.0))
        self.shape.changed.connect(self._check)
        form.addRow(self.shape)
        self.material = QSpinBox()
        self.material.setRange(0, 9998)  # 9999 es la marca de la caja CT
        self.material.setValue(1)
        self.material.setToolTip("Material number (0 = void); the material file of each number is chosen in the .in")
        form.addRow("Material:", self.material)
        self.name = QLineEdit()
        self.name.setPlaceholderText("optional (e.g. water phantom)")
        form.addRow("Name:", self.name)
        self.make_in = QCheckBox("Also create a .in for this geometry (source, materials…)")
        self.make_in.setChecked(True)
        self.make_in.toggled.connect(lambda _on: self._check())
        lay.addWidget(self.make_in)
        note = QLabel("PENGEOM works in centimeters. The geometry is saved when it is created; then bodies and modules "
                      "are added with a right-click in the slice or in the 3D view.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #555;")
        lay.addWidget(note)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.status)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Create")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancel")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self._on_start()

    def _browse(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "New geometry", self.path_edit.text(), GEO_FILTER)
        if path:
            if not Path(path).suffix:
                path += ".geo"
            self.path_edit.setText(path)

    def _on_start(self) -> None:
        empty = self.start.currentData() == "empty"
        self.shape.setVisible(not empty)
        self.material.setEnabled(not empty)
        self.name.setEnabled(not empty)
        self._check()

    # -- resultado -----------------------------------------------------------------
    def path(self) -> Path:
        """Ruta elegida; un nombre sin carpeta va en la carpeta propuesta (no en la de ARGUS)."""
        p = Path(self.path_edit.text().strip().strip('"')).expanduser()
        if not p.is_absolute():
            p = self._base / p
        return p if p.suffix else p.with_suffix(".geo")

    def title(self) -> str:
        return self.title_edit.text().strip() or DEFAULT_TITLE

    def primitive(self) -> Primitive | None:
        return None if self.start.currentData() == "empty" else self.shape.primitive()

    def is_module(self) -> bool:
        return self.start.currentData() == "module"

    def material_number(self) -> int:
        return int(self.material.value())

    def body_name(self) -> str:
        return self.name.text().strip()

    def create_input(self) -> bool:
        return self.make_in.isChecked()

    def _check(self) -> bool:
        msgs = []
        ok = True
        text = self.path_edit.text().strip()
        if not text:
            ok = False
            msgs.append("✖ Choose where to save the geometry.")
        else:
            p = self.path()
            if not p.parent.is_dir():
                ok = False
                msgs.append(f"✖ The folder {html.escape(str(p.parent))} does not exist.")
            from ..penhan.simfolder import in_name_problem

            why = in_name_problem(p.name, MAX_GEOMFN)  # GEOMFN es A20 y el .in va en Latin-1
            if why and self.make_in.isChecked():
                ok = False  # el .in nuevo no la encontraría
                # ``why`` starts with "penhmain" or a quoted name: no capital letter (program names keep their case).
                msgs.append(f"✖ {html.escape(why)}. The .in (GEOMFN) would not find it: use a name of {MAX_GEOMFN} "
                            "characters or fewer, without accented letters (or do not create the .in).")
            elif why:
                msgs.append(f"⚠ {html.escape(why)}. Use another name if you are going to simulate it (without "
                            f"accented letters and with {MAX_GEOMFN} characters or fewer).")
            if p.suffix.lower() == ".in" or looks_like_input(p):
                ok = False
                msgs.append("✖ That file is (or is named like) a penhmain input file (.in): the "
                            "geometry goes in a .geo.")
            elif p.exists():
                msgs.append("⚠ It already exists: it will be replaced (the previous version is kept in .bak).")
        if self.start.currentData() != "empty":
            try:
                self.shape.primitive()
            except (EditError, ValueError) as exc:
                ok = False
                msgs.append("✖ " + html.escape(str(exc)))
        color = "#1a7f37" if ok and not msgs else ("#8a5a00" if ok else "#b42318")
        self.status.setText(f"<span style='color:{color}'>" + "<br>".join(msgs) + "</span>")
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(ok)
        return ok

    def accept(self) -> None:
        if self._check():
            super().accept()
