"""File → «New .in…» (0.21.0, ADR-030): the start of a new penhmain input file. Only what decides the rest is asked
here (its geometry and its primary particles); everything else is in the “.in” tab, with a checklist of what is
missing."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ...core.numfmt import fmt_energy
from ...penhan.source_edit import NUCLIDE_MAX
from ..source_panel import EnergyEdit, parse_energy

PARTICLES = ((1, "Electrons"), (2, "Photons"), (3, "Positrons"), (4, "Protons"), (5, "Alphas"),
             (0, "Radioactive source (a nuclide)"))
KPARP_KEY = "new_in/kparp"
ENERGY_KEY = "new_in/energy"
NUCLIDE_KEY = "new_in/nuclide"
GEO_FILTER = "PENGEOM geometry files (*.geo *.GEO);;All files (*)"


class NewInputDialog(QDialog):
    def __init__(self, parent, here: Path | None, current: Path | None, settings, nuclides=()):
        """``nuclides``: the .nuc files of the penhan database (``source_edit.nuclide_files``), to choose the nuclide
        of a radioactive source from them (without them, its name is typed)."""
        super().__init__(parent)
        self.setWindowTitle("New .in (penhmain input file)")
        self.settings = settings
        lay = QVBoxLayout(self)
        intro = QLabel("A new penhmain input file. Choose its geometry and its primary particles: the “.in” tab then "
                       "shows all its sections, in the order in which penhmain reads them, with a checklist of what "
                       "it still needs.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        top = QFormLayout()
        self.title_edit = QLineEdit()
        self.title_edit.setMaxLength(65)
        self.title_edit.setPlaceholderText("ARGUS case for the geometry (up to 65 characters)")
        top.addRow("Title (TITLE):", self.title_edit)
        lay.addLayout(top)

        g = QGroupBox("Geometry (GEOMFN)")
        gl = QVBoxLayout(g)
        self.group = QButtonGroup(self)
        self.rb_this = QRadioButton(f"The geometry of this tab: {here.name}" if here is not None else "")
        self.rb_file = QRadioButton("A geometry file (.geo):")
        self.rb_new = QRadioButton("A new geometry (it is created now)")
        self.rb_later = QRadioButton("None yet: I will choose it in the “.in” tab")
        for rb in (self.rb_this, self.rb_file, self.rb_new, self.rb_later):
            self.group.addButton(rb)
        if here is not None:
            gl.addWidget(self.rb_this)
        self.path = QLineEdit(str(current) if current is not None and here is None else "")
        self.path.setPlaceholderText("the .geo file")
        self.path.textEdited.connect(lambda _t: self.rb_file.setChecked(True))
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.rb_file)
        rl.addWidget(self.path, 1)
        rl.addWidget(browse)
        gl.addWidget(row)
        gl.addWidget(self.rb_new)
        gl.addWidget(self.rb_later)
        (self.rb_this if here is not None else self.rb_file if current is not None else self.rb_later).setChecked(True)
        lay.addWidget(g)

        s = QGroupBox("Source")
        sl = QFormLayout(s)
        self.particle = QComboBox()
        for k, name in PARTICLES:
            self.particle.addItem(name, k)
        try:
            kparp = int(settings.value(KPARP_KEY, 4))
        except (TypeError, ValueError):
            kparp = 4
        self.particle.setCurrentIndex(max(0, self.particle.findData(kparp)))
        self.particle.currentIndexChanged.connect(self._on_particle)
        sl.addRow("Primary particles (SKPAR):", self.particle)
        self.energy_edit = EnergyEdit(minimum=50.0, width=110)
        try:
            e = float(settings.value(ENERGY_KEY, 100e6))
        except (TypeError, ValueError):
            e = 100e6
        self.energy_edit.set_value(e)
        sl.addRow("Energy (SENERG):", self.energy_edit)
        # A radioactive source: its nuclide file (0.22.0; until 0.21.0 the .in was created with SKPAR 0 and no SRNUCL
        # line, which penhmain does not read: IRETRN 3003).
        self.nuclide_edit = QComboBox()
        self.nuclide_edit.setEditable(True)
        self.nuclide_edit.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.nuclide_edit.addItems(list(nuclides))
        self.nuclide_edit.setCurrentIndex(-1)
        last = str(settings.value(NUCLIDE_KEY, "") or "")
        self.nuclide_edit.setEditText(last)
        self.nuclide_edit.lineEdit().setPlaceholderText("Co-60.nuc")
        self.nuclide_edit.lineEdit().setMaxLength(NUCLIDE_MAX)
        self.nuclide_edit.setToolTip("SRNUCL: the decay data file of the nuclide (PenNuc format, NUCLEIDE database), "
                                     "as it will be named in the folder of the .in"
                                     + (f". The list has the {len(nuclides)} files of the penhan database "
                                        "(nucleide-files): ARGUS copies the chosen one to the folder of the "
                                        "simulation." if nuclides else "."))
        sl.addRow("Nuclide file (SRNUCL):", self.nuclide_edit)
        self.source_form = sl
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: #666;")
        sl.addRow(self.note)
        lay.addWidget(s)
        tail = QLabel("The source starts in front of the geometry, along +z; each material of the geometry gets its "
                      "MFNAME line. All of it can be changed in the “.in” tab.")
        tail.setWordWrap(True)
        tail.setStyleSheet("color: #666;")
        lay.addWidget(tail)
        self.error = QLabel()
        self.error.setStyleSheet("color: #b42318;")
        self.error.setWordWrap(True)
        lay.addWidget(self.error)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Create")
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._on_particle()
        self.resize(560, self.sizeHint().height())

    def _browse(self) -> None:
        start = self.path.text() or str(self.settings.value("last_dir", str(Path.home())))
        path, _ = QFileDialog.getOpenFileName(self, "Geometry of the new .in", start, GEO_FILTER)
        if path:
            self.path.setText(path)
            self.rb_file.setChecked(True)

    def _on_particle(self, *args) -> None:
        radioactive = self.kparp() == 0
        self.energy_edit.setEnabled(not radioactive)
        self.source_form.setRowVisible(self.energy_edit, not radioactive)
        self.source_form.setRowVisible(self.nuclide_edit, radioactive)
        self.note.setText("Each decay emits its particles in all directions, with the energies of the nuclide: there "
                          "is no energy or beam direction to give. pdrelax.p11 and pdatconf.p14 (penhan database) "
                          "must be in the folder too: “Prepare simulation folder…” and “Run” copy them."
                          if radioactive else "")
        self.note.setVisible(radioactive)

    # -- the answer ------------------------------------------------------------------------------------------------
    def choice(self) -> str:
        """'this', 'file', 'new' or 'later'."""
        if self.rb_this.isChecked():
            return "this"
        if self.rb_file.isChecked():
            return "file"
        return "new" if self.rb_new.isChecked() else "later"

    def geometry_path(self) -> Path:
        return Path(self.path.text().strip())

    def kparp(self) -> int:
        return int(self.particle.currentData())

    def energy(self) -> float:
        try:
            return float(parse_energy(self.energy_edit.text()))
        except ValueError:
            return float(self.energy_edit.value() or 100e6)

    def nuclide(self) -> str | None:
        """The .nuc file of the radioactive source (None for the other sources, or if none was written: the .in then
        names a placeholder file, to be changed in the Source section)."""
        if self.kparp() != 0:
            return None
        return self.nuclide_edit.currentText().strip() or None

    def title_text(self) -> str | None:
        return self.title_edit.text().strip() or None

    def _accept(self) -> None:
        if self.choice() == "file" and not self.geometry_path().is_file():
            self.error.setText("Choose an existing .geo file (Browse…), or another option.")
            return
        if self.kparp() != 0:
            try:
                e = parse_energy(self.energy_edit.text())
            except ValueError as exc:
                self.error.setText(f"The energy cannot be read: {exc}.")
                return
            if not e >= 50.0:  # (below 50 eV penhmain would take 1 GeV)
                self.error.setText("The energy must be at least 50 eV (penhmain would use 1 GeV for a lower one).")
                return
            self.settings.setValue(ENERGY_KEY, float(e))
        else:
            name = self.nuclide() or ""
            why = _nuclide_problem(name)
            if why:
                self.error.setText(why)
                return
            if name:
                self.settings.setValue(NUCLIDE_KEY, name)
        self.settings.setValue(KPARP_KEY, self.kparp())
        self.accept()

    def summary(self) -> str:
        """«100 MeV protons» (for the messages)."""
        name = dict(PARTICLES)[self.kparp()].lower()
        return name if self.kparp() == 0 else f"{fmt_energy(self.energy(), 4)} {name}"


def _nuclide_problem(name: str) -> str:
    """Why penhmain could not open a nuclide file with that name ('' if it can; an empty name is not a problem here:
    the .in then gets a placeholder name, to be changed in the Source section)."""
    from ...penhan.simfolder import in_name_problem

    if not name:
        return ""
    if "'" in name or "/" in name or "\\" in name:
        return ("The name of the nuclide file cannot have apostrophes or folders: penhmain opens it in the folder of "
                "the .in.")
    why = in_name_problem(name, NUCLIDE_MAX)
    return f"The nuclide file cannot be named in the .in (SRNUCL): {why}." if why else ""
