"""Espectro de la fuente desde un fichero: elegir cómo darlo y vista previa de lo que se ha leído.

Al pasar de una energía única a un espectro, ARGUS pregunta si las energías se
escriben a mano o se leen de un fichero (``SpectrumStartDialog``). Lo leído se
enseña antes de usarlo (``SpectrumImportDialog``): qué es el fichero, cómo se
interpretan sus columnas (se puede cambiar) y el espectro que resultaría, con
lo que se ha hecho para llegar a él (intervalos vacíos, agrupados…). Después se
revisa en el editor del espectro y se aplica al .in.
"""

from __future__ import annotations

import html
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ..core.numfmt import plural
from ..penhan import spectrum_file as sf
from ..penhan.sections import analyze_spectrum
from .screen_fit import fit_to_screen
from .spectrum_plot import SpectrumPlot, energy_unit

FILE_FILTER = "Spectrum files (*.txt *.dat *.csv *.tsv *.spec *.in);;All files (*)"
SETTINGS_KEY = "fuente/espectros"
MUTED = "#666666"

FORMAT_HELP = """<p>ARGUS reads these spectrum files:</p>
<ul>
<li><b>The ARGUS format</b> (written by “Save…” in the spectrum editor): text with a header that says how to read
the numbers. Files saved by versions before 0.18.0, with a Spanish header, are read too.<pre>
# Source energy spectrum for penhmain (ARGUS)
# unit: MeV               eV, keV, MeV or GeV
# type: continuous        continuous (SPECTR) or lines (SLINES)
# energy: lower end       lower end of each bin, center or edges
# value: probability      probability, density (per unit energy) or counts
# E (MeV)  P
90      0.10
95      0.25
100     -1                (continuous: the last row is the upper end of the spectrum)</pre></li>
<li><b>Tables</b> from a spreadsheet or text, with or without titles: two columns (energy and value) or three with
both ends of each bin and its value (Emin, Emax, P). Decimal point or comma; tabs, “;”, commas or blanks. The unit
is taken from the titles (“E (keV)”, “Energy [MeV]”); a value per unit energy (“1/keV”, “keV^-1”) is taken as a
density, at the center of each bin.</li>
<li><b>SPECTR or SLINES lines</b> of another .in.</li>
<li><b>A penhmain spectrum</b> (impact detector, emerging particles, source…), for one particle: what reaches a
detector in one simulation can be the source of another.</li>
</ul>
<p>Before the spectrum is used, ARGUS shows how the file was understood, and that can be changed. penhmain accepts
at most 250 rows: if there are more, neighboring bins of low probability are merged.</p>"""


class SpectrumStartDialog(QDialog):
    """Al pasar de una energía única a un espectro: ¿escribirlo a mano o leerlo de un fichero?"""

    MANUAL, FILE = "manual", "file"

    def __init__(self, parent=None, energy_text: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Source spectrum")
        self.choice: str | None = None
        lay = QVBoxLayout(self)
        now = f" ({html.escape(energy_text)})" if energy_text else ""
        intro = QLabel(f"The source now has a single energy{now}. How do you want to enter the spectrum?")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.btn_manual = QPushButton("Enter the energies by hand…")
        self.btn_manual.setToolTip("A table of energies and probabilities, with the plot of what penhmain will sample "
                                   "(it can also be pasted from a spreadsheet)")
        self.btn_file = QPushButton("From a spectrum file…")
        self.btn_file.setToolTip("The ARGUS format, a table of two or three columns, SPECTR/SLINES lines of another "
                                 ".in or a penhmain spectrum")
        for b, ch in ((self.btn_manual, self.MANUAL), (self.btn_file, self.FILE)):
            b.setMinimumHeight(34)
            b.clicked.connect(lambda _c=False, ch=ch: self._pick(ch))
            lay.addWidget(b)
        note = QLabel("Files: the ARGUS format, tables of two or three columns (spreadsheet or text), SPECTR/SLINES "
                      "lines of another .in or a spectrum written by penhmain.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {MUTED};")
        lay.addWidget(note)
        row = QHBoxLayout()
        help_btn = QPushButton("File format…")
        help_btn.setFlat(True)
        help_btn.clicked.connect(lambda: show_format_help(self))
        row.addWidget(help_btn)
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        lay.addLayout(row)
        for lab in (intro, note):  # el alto de un texto partido en líneas sale de un ancho fijo
            lab.setMinimumWidth(440)
        self.adjustSize()

    def _pick(self, choice: str) -> None:
        self.choice = choice
        self.accept()


def show_format_help(parent) -> None:
    box = QMessageBox(parent)
    box.setWindowTitle("Spectrum files")
    box.setTextFormat(Qt.TextFormat.RichText)
    box.setText(FORMAT_HELP)
    box.exec()


class SpectrumImportDialog(QDialog):
    """Lo leído de un fichero de espectro, cómo se entiende (se puede cambiar) y el espectro que da."""

    def __init__(self, parent, data: sf.SpectrumData, particle: int | None = None):
        super().__init__(parent)
        self.data = data
        self.particle = particle
        self.setWindowTitle("Spectrum from a file")
        fit_to_screen(self, 820, 560)
        self._converted: sf.Converted | None = None
        lay = QVBoxLayout(self)
        rows = data.nrows
        head = QLabel(f"<b>{html.escape(data.name)}</b> · {html.escape(data.what)} · {plural(rows, 'row')}")
        head.setWordWrap(True)
        lay.addWidget(head)
        opt = sf.default_options(data, particle)
        form = QFormLayout()
        self.series = QComboBox()
        self.unit = QComboBox()
        self.rb_cont = QRadioButton("continuous (SPECTR)")
        self.rb_lines = QRadioButton("discrete lines (SLINES)")
        self.kind = QButtonGroup(self)
        self.kind.addButton(self.rb_cont, 0)
        self.kind.addButton(self.rb_lines, 1)
        self.position = QComboBox()
        self.value = QComboBox()
        if data.from_penhmain:
            w = np.diff(data.edges)
            for name, _p, y in data.series:
                tot = float(np.nansum(np.clip(y, 0, None) * w))
                self.series.addItem(name + ("" if tot > 0 else " (empty)"), self.series.count())
            self.series.setCurrentIndex(opt.series)
            self.series.currentIndexChanged.connect(self._refresh)
            form.addRow("Particle:", self.series)
            unit = html.escape(data.value_unit or "per eV")
            info = QLabel(f"Density per unit energy ({unit}) in each penhmain bin: the probability of each bin is the "
                          "density times its width.")
            info.setWordWrap(True)
            info.setStyleSheet(f"color: {MUTED};")
            form.addRow(info)
        else:
            for name in sf.UNITS:
                self.unit.addItem(name, name)
            self.unit.setCurrentIndex(max(self.unit.findData(opt.unit), 0))
            self.unit.currentIndexChanged.connect(self._refresh)
            form.addRow("Energies in:", self.unit)
            kind_row = QWidget()
            kr = QHBoxLayout(kind_row)
            kr.setContentsMargins(0, 0, 0, 0)
            kr.addWidget(self.rb_cont)
            kr.addWidget(self.rb_lines)
            kr.addStretch(1)
            (self.rb_lines if opt.kind == "lines" else self.rb_cont).setChecked(True)
            self.kind.idClicked.connect(lambda _i: self._refresh())
            form.addRow("Type:", kind_row)
            for key, name in sf.POSITION_NAMES.items():
                self.position.addItem(name, key)
            if data.ncols < 3:
                self.position.model().item(self.position.findData("edges")).setEnabled(False)
            self.position.setCurrentIndex(max(self.position.findData(opt.position), 0))
            self.position.currentIndexChanged.connect(self._refresh)
            form.addRow("Column 1 is:", self.position)
            for key, name in sf.VALUE_NAMES.items():
                self.value.addItem(name, key)
            self.value.setCurrentIndex(max(self.value.findData(opt.value), 0))
            self.value.currentIndexChanged.connect(self._refresh)
            self.value_label = QLabel("Column 2 is:")
            form.addRow(self.value_label, self.value)
        lay.addLayout(form)
        self.plot = SpectrumPlot()
        lay.addWidget(self.plot, 1)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.TextFormat.RichText)
        self.info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.info)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Use this spectrum")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancel")
        help_btn = self.buttons.addButton("File format…", QDialogButtonBox.ButtonRole.HelpRole)
        help_btn.clicked.connect(lambda: show_format_help(self))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self._refresh()

    def options(self) -> sf.ImportOptions:
        opt = sf.default_options(self.data, self.particle)
        if self.data.from_penhmain:
            opt.series = int(self.series.currentData() or 0)
            return opt
        opt.unit = self.unit.currentData()
        opt.kind = "lines" if self.rb_lines.isChecked() else "continuous"
        opt.position = self.position.currentData()
        opt.value = self.value.currentData()
        return opt

    def result(self) -> sf.Converted | None:
        return self._converted if self._converted is not None and self._converted.error is None else None

    def _refresh(self, *_args) -> None:
        opt = self.options()
        if not self.data.from_penhmain:
            lines = opt.kind == "lines"
            self.position.setEnabled(not lines)
            self.value_label.setText("Column 3 is:" if opt.position == "edges" and not lines else
                                     "Column 2 is:")
        conv = sf.convert(self.data, opt)
        self._converted = conv
        parts = []
        if conv.error is None and conv.rows:
            info = analyze_spectrum(conv.rows, conv.lines)
            self.plot.set_info(info)
            f, unit = energy_unit(max(abs(info.emax), 1.0))
            nb = len(info.bins)
            what = plural(nb, "line") if conv.lines else plural(nb, "bin")
            parts.append(f"<b>{what}</b> from {info.emin / f:.6g} to {info.emax / f:.6g} {unit} · "
                         f"mean energy {info.mean / f:.5g} {unit} · "
                         f"{plural(len(conv.rows), 'SLINES row' if conv.lines else 'SPECTR row')}")
            for e in info.errors:
                parts.append(f"<span style='color:#b42318'>✖ {html.escape(e)}</span>")
            for pr in info.problems:
                parts.append(f"<span style='color:#9a6700'>⚠ {html.escape(pr)}</span>")
        else:
            self.plot.set_info(None)
            why = html.escape(conv.error or "This gives no spectrum.")
            parts.append(f"<span style='color:#b42318'>✖ {why}</span>")
        for n in conv.notes:
            parts.append(f"<span style='color:{MUTED}'>{html.escape(n)}</span>")
        if conv.particle is not None and self.particle not in (None, 0) and conv.particle != self.particle:
            have = sf.PARTICLE_NAMES.get(conv.particle, "another particle")
            want = sf.PARTICLE_NAMES.get(self.particle, "another particle")
            parts.append(f"<span style='color:#9a6700'>⚠ This is a spectrum of {have} and the source emits {want}: "
                         "change the particle in the “Source” panel if needed (SKPAR).</span>")
        self.info.setText("<br>".join(parts))
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(conv.error is None and bool(conv.rows))


def ask_spectrum_file(parent, settings=None, particle: int | None = None, exec_fn=None) -> sf.Converted | None:
    """Elegir un fichero de espectro, leerlo y enseñar la vista previa: el espectro elegido o None."""
    start = str(settings.value(SETTINGS_KEY, "") or "") if settings is not None else ""
    path, _ = QFileDialog.getOpenFileName(parent, "Source spectrum from a file", start, FILE_FILTER)
    if not path:
        return None
    if settings is not None:
        settings.setValue(SETTINGS_KEY, str(Path(path).parent))
    try:
        data = sf.read_spectrum_file(path)
    except (OSError, ValueError) as exc:
        QMessageBox.warning(parent, "ARGUS", f"Cannot read a spectrum from {Path(path).name}:\n\n{exc}")
        return None
    dlg = SpectrumImportDialog(parent, data, particle)
    ok = exec_fn(dlg) if exec_fn is not None else dlg.exec() == QDialog.DialogCode.Accepted
    return dlg.result() if ok else None


__all__ = ["FORMAT_HELP", "SpectrumImportDialog", "SpectrumStartDialog", "ask_spectrum_file", "show_format_help"]
