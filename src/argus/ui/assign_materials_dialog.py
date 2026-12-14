"""«Asignar materiales…» (0.16.0, ADR-020): a los materiales de un .in que ARGUS no ha identificado (el usuario trae
su geometría y su .in, y del comentario de la línea MFNAME no se sabe qué material es) se les elige uno de la lista
de PENELOPE o de los materiales personalizados, para que ARGUS pueda generar su .mat.

Cada fila tiene el campo que busca al escribir (el de «Añadir un material») y, si el nombre del fichero o la
descripción lo sugieren («agua.mat», «hueso_cort.mat»), viene ya propuesto: se ve, se cambia o se borra. Con
«Composición propia…» se escribe la de uno (el diálogo de siempre, que no cambia nada todavía). Todo lo asignado se
aplica al «Asignar», en un solo paso de deshacer; «Cancelar» no cambia nada (revisión de 0.16).

Desde 0.22.3, también «Mi .mat…»: un .mat que el usuario ya tiene (se copia a la carpeta del .in al «Asignar»; ver
:mod:`argus.ui.existing_mat`).
"""

from __future__ import annotations

import html
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core.numfmt import plural
from ..penhan import composition as cp
from ..penhan.library import Library
from ..penhan.material_names import ListEntry, best_guess, penelope_entries
from ..penhan.materials import MaterialRow, known_number, mat_filename_problem, match_material
from .add_material_dialog import MaterialChoice, library_entries
from .material_picker import MaterialPicker
from .screen_fit import fit_to_screen

OK_COLOR, GREY, WARN_COLOR, BAD_COLOR = "#1a7f37", "#666666", "#8a5a00", "#b42318"


@dataclass
class Assignment:
    number: int
    description: str  # lo que se escribe en el comentario de su línea MFNAME
    composition: cp.Composition | None  # la composición propia (un material personalizado) o None (lista)
    color: str | None = None
    fname: str | None = None  # otro fichero .mat (elegido en «Composición propia…»); None: el que tiene
    link: object | None = None  # un .mat que ya se tiene (argus.penhan.mat_link.MatLink, 0.22.3): se copia al asignar


class AssignMaterialsDialog(QDialog):
    """Un campo por material sin identificar; «Asignar» devuelve lo elegido (:meth:`assignments`)."""

    def __init__(self, parent, rows: list[MaterialRow], mlist: list[tuple[int, str]],
                 library: Library | None = None, *, bodies: Callable[[MaterialRow], str] | None = None,
                 compose: Callable[[int, MaterialChoice | None, set[str]], MaterialChoice | None] | None = None,
                 existing: Callable[[int, set[str]], tuple | None] | None = None):
        super().__init__(parent)
        self.setWindowTitle("Assign materials")
        self.rows = list(rows)
        self._rows = {r.number: r for r in self.rows}
        self.mlist = mlist
        self.library = library if library is not None else Library()
        self.compose = compose
        self.existing = existing  # elige un .mat que ya se tiene: (MatLink, nombre del material) o None (0.22.3)
        self.entries: list[ListEntry] = library_entries(self.library) + penelope_entries(mlist)
        self.pickers: dict[int, MaterialPicker] = {}
        self.hints: dict[int, QLabel] = {}
        # Lo escrito con «Composición propia…» (o elegido en ese diálogo): se aplica al «Asignar», con lo demás.
        self.composed: dict[int, MaterialChoice] = {}
        self._proposed: dict[int, str] = {}  # lo propuesto por el nombre del fichero o la descripción
        lay = QVBoxLayout(self)
        n = len(self.rows)
        intro = QLabel(f"ARGUS does not know what {plural(n, 'material')} of this .in {'is' if n == 1 else 'are'} "
                       f"made of, so it cannot generate {'its .mat' if n == 1 else 'their .mat files'} with penhmat. "
                       "Choose each one in the PENELOPE list or in your custom materials (★): the field searches as "
                       "you type, in English or Spanish, and ▾ shows them all. If the file name suggests one, it is "
                       "already proposed: check it. If you already have its .mat file (made before, even years ago), "
                       "use “My .mat file…”: it is copied to the folder of the .in.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        if not self.mlist:
            warn = QLabel(f"<span style='color:{WARN_COLOR}'>The PENELOPE material list is not found "
                          "(database/material-list.txt; Options → “penhan programs (penhmat and penhmain)…”): only "
                          "your custom materials can be chosen.</span>")
            warn.setWordWrap(True)
            lay.addWidget(warn)
        elif getattr(self.mlist, "builtin", False):
            note = QLabel("The PENELOPE list is the one that comes with ARGUS: the one of your penhan was not found. "
                          "To generate the .mat files, its folder will be needed (Options → “penhan programs (penhmat "
                          "and penhmain)…”).")
            note.setWordWrap(True)
            note.setStyleSheet("color: #666;")
            lay.addWidget(note)
        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setColumnStretch(1, 1)
        grid.addWidget(self._head("Material of the .in"), 0, 0)
        grid.addWidget(self._head("Is…"), 0, 1)
        for i, r in enumerate(self.rows, start=1):
            who = bodies(r) if bodies is not None else ""
            left = QLabel(f"<b>Material {r.number}</b> · <tt>{html.escape(r.fname)}</tt>"
                          + (f"<br><span style='color:{GREY}'>{html.escape(r.description)}</span>"
                             if r.description else "")
                          + (f"<br><span style='color:{GREY}'>{html.escape(who)}</span>" if who else ""))
            left.setTextFormat(Qt.TextFormat.RichText)
            left.setWordWrap(True)
            left.setMinimumWidth(220)
            grid.addWidget(left, 2 * i - 1, 0, 2, 1, Qt.AlignmentFlag.AlignTop)
            picker = MaterialPicker()
            picker.set_entries(self.entries)
            picker.setPlaceholderText("Type to search or press ▾")
            grid.addWidget(picker, 2 * i - 1, 1)
            if compose is not None:
                b = QPushButton("Custom composition…")
                b.setAutoDefault(False)
                b.setToolTip("Enter its composition (formula or elements, density, mean excitation energy)")
                b.clicked.connect(lambda _c=False, r=r: self._compose(r))
                grid.addWidget(b, 2 * i - 1, 2)
            if existing is not None:
                b = QPushButton("My .mat file…")
                b.setAutoDefault(False)
                b.setToolTip("Use a .mat file you already have (PENELOPE 2018): it is copied to the folder of the .in "
                             "and its name goes to the MFNAME line")
                b.clicked.connect(lambda _c=False, r=r: self._use_existing(r))
                grid.addWidget(b, 2 * i - 1, 3)
            hint = QLabel()
            hint.setTextFormat(Qt.TextFormat.RichText)
            hint.setWordWrap(True)
            grid.addWidget(hint, 2 * i, 1, 1, 2)
            self.pickers[r.number] = picker
            self.hints[r.number] = hint
            # Solo si es la mejor sin empate («hueso.mat»: el compacto y el cortical están igual de cerca).
            proposal = best_guess([r.fname, r.description], self.entries)
            if proposal is not None:
                picker.setText(proposal.text)
                self._proposed[r.number] = proposal.text
            picker.textChanged.connect(lambda _t, n=r.number: self._update(n))
            self._update(r.number)
        grid.setRowStretch(2 * len(self.rows) + 1, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(grid_host)
        lay.addWidget(scroll, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Assign")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancel")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self._update_status()
        fit_to_screen(self, 860, min(140 + 80 * len(self.rows), 640))

    @staticmethod
    def _head(text: str) -> QLabel:
        lab = QLabel(f"<b>{html.escape(text)}</b>")
        lab.setTextFormat(Qt.TextFormat.RichText)
        return lab

    def entry_for(self, number: int) -> ListEntry | None:
        """El material elegido para el n.º ``number`` (None si lo escrito no es ninguno de las listas)."""
        picker = self.pickers.get(number)
        if picker is None or number in self.composed:
            return None
        text = picker.text().strip()
        return next((e for e in self.entries if e.text == text), None) if text else None

    def _file_problem(self, number: int) -> str | None:
        """Por qué no se le puede dar una composición propia con su fichero de ahora (penhmat la escribe en un .mat
        de la carpeta del .in, con un nombre que penhmain pueda leer)."""
        r = self._rows.get(number)
        return mat_filename_problem(r.fname) if r is not None else None

    def _update(self, number: int) -> None:
        hint = self.hints[number]
        c = self.composed.get(number)
        if c is not None and c.link is not None:
            hint.setText(f"<span style='color:{OK_COLOR}'>✔ Your .mat file: {html.escape(c.link.summary())} "
                         "(applied with “Assign”).</span>")
        elif c is not None:
            k = known_number(c.description, self.mlist)
            item = match_material(c.description, self.mlist) if k is None and c.composition is None else None
            if c.composition is not None:
                what = f"With its custom composition: {c.composition.summary()}"
            else:
                what = f"No. {k if k is not None else item[0]} of the PENELOPE list"
            r = self._rows.get(number)
            if r is not None and c.fname != r.fname:
                what += f"; file {c.fname}"
            hint.setText(f"<span style='color:{OK_COLOR}'>✔ {html.escape(what)} (applied with “Assign”).</span>")
        else:
            e = self.entry_for(number)
            text = self.pickers[number].text().strip()
            proposed = self._proposed.get(number)
            if e is None:
                hint.setText(f"<span style='color:{WARN_COLOR}'>It is not one of the list: choose it while typing "
                             "or with ▾ (or leave it empty to assign nothing).</span>" if text else
                             f"<span style='color:{GREY}'>Not assigned.</span>")
            elif e.personal and (problem := self._file_problem(number)) is not None:
                hint.setText(f"<span style='color:{BAD_COLOR}'>✖ {html.escape(problem)} A custom composition "
                             "needs a .mat in the folder of the .in: change the file name with “Custom "
                             "composition…” (or in the materials table). As it is, it will not be assigned.</span>")
            elif e.personal:
                m = self.library.find(e.key or e.text)
                why = " (proposed from its name: check it)" if text == proposed else ""
                hint.setText(f"<span style='color:{OK_COLOR}'>✔ Custom material: "
                             f"{html.escape(m.summary() if m else e.secondary)}{html.escape(why)}.</span>")
            else:
                why = " (proposed from its name: check it)" if text == proposed else ""
                hint.setText(f"<span style='color:{OK_COLOR}'>✔ No. {e.number} of the PENELOPE list"
                             f"{html.escape(why)}.</span>")
        if hasattr(self, "status"):
            self._update_status()

    def _update_status(self) -> None:
        n = len(self.assignments())
        rest = len(self.rows) - n
        self.status.setText(f"{n} of {len(self.rows)} will be assigned."
                            + (f" {plural(rest, 'material')} will stay unassigned." if rest else ""))

    def _identifies(self, c: MaterialChoice) -> bool:
        """¿Con lo elegido sabe ARGUS de qué está hecho? (composición propia, uno de la lista de PENELOPE o un .mat
        que ya se tiene)."""
        return c.link is not None or c.composition is not None or \
            known_number(c.description, self.mlist) is not None or match_material(c.description, self.mlist) is not None

    def _compose(self, r: MaterialRow) -> None:
        """«Composición propia…»: el diálogo del material (no cambia nada todavía; lo elegido se aplica al
        «Asignar»)."""
        if self.compose is None:
            return
        # Los ficheros que tendrán las demás filas con lo elegido en su «Composición propia…» (aún no están en el
        # .in): dos composiciones con el mismo .mat nuevo se pisarían al asignar (revisión de 0.16).
        pending = {c.fname for k, c in self.composed.items() if k != r.number and c.fname}
        c = self.compose(r.number, self.composed.get(r.number), pending)
        if c is None:
            return
        if not self._identifies(c):
            self.composed.pop(r.number, None)
            picker = self.pickers[r.number]
            picker.setEnabled(True)
            picker.setText("")  # lo de antes no se asigna: la fila queda sin asignar, como dice
            self._update(r.number)
            self.hints[r.number].setText(f"<span style='color:{WARN_COLOR}'>With that, ARGUS still does not know "
                                         "what it is made of (neither a custom composition nor one of the PENELOPE "
                                         "list): it is not assigned.</span>")
            return
        self.composed[r.number] = c
        picker = self.pickers[r.number]
        picker.setText(c.description)
        picker.setEnabled(False)
        self._update(r.number)

    def _use_existing(self, r: MaterialRow) -> None:
        """«Mi .mat…»: un .mat que el usuario ya tiene (no se copia ni cambia nada hasta «Asignar»)."""
        if self.existing is None:
            return
        pending = {c.fname for k, c in self.composed.items() if k != r.number and c.fname}
        got = self.existing(r.number, pending)
        if got is None:
            return
        link, description = got
        self.composed[r.number] = MaterialChoice(link.fname, description, "", None, None, link)
        picker = self.pickers[r.number]
        picker.setText(description)
        picker.setEnabled(False)
        self._update(r.number)

    def assignments(self) -> list[Assignment]:
        out = []
        for r in self.rows:
            c = self.composed.get(r.number)
            if c is not None:
                out.append(Assignment(r.number, c.description, c.composition, c.color or None, c.fname, c.link))
                continue
            e = self.entry_for(r.number)
            if e is None:
                continue
            if e.personal:
                m = self.library.find(e.key or e.text)
                if m is None or self._file_problem(r.number) is not None:
                    continue
                out.append(Assignment(r.number, m.name, m.composition, m.color))
            else:
                out.append(Assignment(r.number, e.text, None))
        return out


__all__ = ["AssignMaterialsDialog", "Assignment"]
