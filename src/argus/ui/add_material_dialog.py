"""Diálogo de un material: «Añadir un material» (una línea MFNAME más en el .in, sin tener que crear antes un cuerpo)
y «Composición del material N» (el mismo, para uno que ya está).

penhmain numera los materiales por el orden de sus líneas MFNAME: el nuevo es el siguiente número libre. El .mat se
genera con penhmat de una de sus dos maneras:

* **de la lista de PENELOPE** (opción 2 de penhmat): el campo del material despliega los 280 materiales de
  ``database/material-list.txt`` (con su nombre en español) y se acota al escribir (0.16.0); el elegido queda como
  «Agua líquida (PENELOPE 278)», y ese número es el que ARGUS le da a penhmat;
* **composición propia** (opción 1): fórmula química o elementos con su cantidad (átomos por molécula o fracción en
  masa), densidad y energía media de excitación (la regla de ARGUS, la que calcula PENELOPE u otro valor). Se guarda
  en el .in, en comentarios junto a su MFNAME (:mod:`argus.penhan.composition`) y, si se pide, en los materiales
  personalizados del usuario (:mod:`argus.penhan.library`), que el mismo campo ofrece después en cualquier caso.

El .mat lo genera después «Generar .mat y ENDF…» (panel Materiales) o «Ejecutar» (F9), con el penhmat del usuario; si
no está, materiales.txt dice qué contestar a penhmat.

**O un .mat que el usuario ya tiene** (0.22.3, Rafael: «mucha gente tiene su archivo de material de hace años y
simplemente quiere vincularlo»): «Usar uno que ya tengo» elige el fichero; al aceptar se copia a la carpeta del .in
(:mod:`argus.penhan.mat_link`, sin reemplazar nunca otro fichero) y su nombre y el del material, de su cabecera, van a
la línea MFNAME.
"""

from __future__ import annotations

import html
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ..penhan import composition as cp
from ..penhan.library import Library, LibraryMaterial, clean_name
from ..penhan.mat_link import MatLink, plan_link
from ..penhan.material_names import ListEntry, penelope_entries, penelope_label, personal_entry
from ..penhan.materials import (
    known_number,
    listed_number,
    mat_filename_problem,
    match_material,
    read_mat_header,
    suggest_mat_filename,
)
from .material_picker import CompositionEditor, MaterialPicker, recipe_text
from .panels import swatch
from .screen_fit import fit_to_screen

OK_COLOR, BAD_COLOR, WARN_COLOR, GREY = "#1a7f37", "#b42318", "#8a5a00", "#666666"
LIST, OWN = "lista", "propia"


def _span(text: str, color: str) -> str:
    return f"<span style='color:{color}'>{text}</span>"


def _radio_row(*buttons) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    for b in buttons:
        lay.addWidget(b)
    lay.addStretch(1)
    return w


def find_list_item(name: str, mlist: list[tuple[int, str]]) -> tuple[int, str] | None:
    """El material de la lista de PENELOPE de un nombre: «… (PENELOPE n)», el nombre de la lista o su nombre en
    español."""
    return match_material(name, mlist) if name else None


def library_entries(library: Library | None) -> list[ListEntry]:
    """Los materiales personalizados que se pueden elegir (los que tienen una composición que vale)."""
    if library is None:
        return []
    return [personal_entry(m.name, m.summary()) for m in library.items if m.problem is None]


@dataclass
class MaterialChoice:
    """Lo elegido en el diálogo de un material, para aplicarlo después al .in («Asignar materiales…» lo aplica con
    los demás, en un solo paso de deshacer)."""

    fname: str
    description: str
    color: str
    composition: cp.Composition | None  # la composición propia (None: de la lista de PENELOPE)
    saved_to_library: str | None = None
    link: MatLink | None = None  # un .mat que el usuario ya tiene (0.22.3): se copia a la carpeta al aplicarlo


class MaterialDialog(QDialog):
    """Nombre, de dónde sale su composición (lista de PENELOPE o propia), fichero .mat y color de un material."""

    def __init__(self, parent, number: int, material_list: list[tuple[int, str]], folder: str | Path | None,
                 taken_files: set[str] | None = None, used_by: str = "", color: str = "#888888", *,
                 fname: str | None = None, description: str = "", recipe: cp.Composition | None = None,
                 edit: bool = False, library: Library | None = None, hadrons: bool | None = True,
                 existing: str | None = None, start_dir: str | None = None):
        super().__init__(parent)
        self.setWindowTitle(f"Composition of material {number}" if edit else "Add a material")
        self.number = number
        self.mlist = material_list
        self.folder = Path(folder) if folder else None
        self.taken = set(taken_files or ())
        self.edit = edit
        self.library = library if library is not None else Library()
        self._color = QColor(color)
        self._auto_file = not edit  # el nombre del fichero sigue al del material hasta que el usuario lo escribe
        self._orig = (fname, description, recipe)
        self._problem: str | None = None
        self.saved_to_library: str | None = None  # el nombre con que se ha guardado en los personalizados
        self.hadrons = hadrons  # si penhmain leerá los datos de hadrones (para los ENDF de un .mat que ya se tiene)
        self.start_dir = start_dir  # dónde se busca un .mat que ya se tiene
        self.link: MatLink | None = None  # el .mat que ya se tiene, elegido (0.22.3)
        self._link_key: tuple[str, str] | None = None  # (fichero, nombre pedido en la carpeta) de ``link``
        lay = QVBoxLayout(self)
        head = QLabel(f"<b>Material {number}</b> (penhmain numbers the materials in the order of their MFNAME lines "
                      "in the .in). Its .mat file can be generated with penhmat, from a material of the PENELOPE list "
                      "or from the composition you give it, or it can be a .mat file you already have.")
        head.setWordWrap(True)
        lay.addWidget(head)
        # 0.22.3: generarlo o usar uno que ya se tiene.
        self.rb_generate = QRadioButton("Generate it with penhmat")
        self.rb_existing = QRadioButton("Use a .mat file I already have")
        self.rb_generate.setToolTip("penhmat writes the .mat in the folder of the .in (“Generate .mat and ENDF…” or "
                                    "when running)")
        self.rb_existing.setToolTip("A material data file of PENELOPE 2018 made before (for example, years ago): it "
                                    "is copied to the folder of the .in, where penhmain looks for it")
        g0 = QButtonGroup(self)
        g0.addButton(self.rb_generate)
        g0.addButton(self.rb_existing)
        src_form = QFormLayout()
        src_form.addRow("Its .mat file:", _radio_row(self.rb_generate, self.rb_existing))
        lay.addLayout(src_form)
        self.existing_box = QGroupBox("A .mat file you already have")
        ev = QVBoxLayout(self.existing_box)
        er = QHBoxLayout()
        self.existing_path = QLineEdit()
        self.existing_path.setReadOnly(True)
        self.existing_path.setPlaceholderText("Choose the file (material data file of PENELOPE 2018)")
        self.btn_browse = QPushButton("Choose…")
        self.btn_browse.setAutoDefault(False)
        self.btn_browse.clicked.connect(self.choose_existing)
        er.addWidget(self.existing_path, 1)
        er.addWidget(self.btn_browse)
        ev.addLayout(er)
        self.existing_state = QLabel()
        self.existing_state.setWordWrap(True)
        self.existing_state.setTextFormat(Qt.TextFormat.RichText)
        ev.addWidget(self.existing_state)
        lay.addWidget(self.existing_box)
        if used_by:
            note = QLabel(f"The geometry already uses this number: {html.escape(used_by)}.")
            note.setWordWrap(True)
            note.setStyleSheet("color: #555;")
            lay.addWidget(note)
        form = QFormLayout()
        lay.addLayout(form)
        self.name = MaterialPicker()
        self.name.setPlaceholderText("Type to search (water, bone, PMMA, lead…) or press ▾ to see them all")
        self.name.picked.connect(self._on_picked)
        form.addRow("Material:", self.name)
        self._composition_form = form
        self.rb_list = QRadioButton("From the PENELOPE list")
        self.rb_own = QRadioButton("Custom composition")
        self.rb_list.setToolTip("penhmat, option 2: a material of database/material-list.txt, with its composition, "
                                "its density and its mean excitation energy")
        self.rb_own.setToolTip("penhmat, option 1: the chemical formula or the elements with their amounts, the "
                               "density and the mean excitation energy (also your custom materials)")
        g = QButtonGroup(self)
        g.addButton(self.rb_list)
        g.addButton(self.rb_own)
        form.addRow("Composition:", _radio_row(self.rb_list, self.rb_own))
        self.list_state = QLabel()
        self.list_state.setWordWrap(True)
        self.list_state.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.list_state)
        # Composición propia
        self.own_box = QGroupBox("Custom composition (penhmat, option 1)")
        ov = QVBoxLayout(self.own_box)
        self.comp_editor = CompositionEditor()
        ov.addWidget(self.comp_editor)
        lib_row = QHBoxLayout()
        self.save_lib = QCheckBox("Also save it in my custom materials")
        self.save_lib.setToolTip("With its name, to choose it later in any case (in the material field, with “★”) "
                                 "without typing it again; it can be edited or copied in “Custom materials…”")
        self.btn_library = QPushButton("Custom materials…")
        self.btn_library.setAutoDefault(False)
        self.btn_library.setToolTip("View, edit, copy, delete, export or import your custom materials")
        self.btn_library.clicked.connect(self.open_library)
        lib_row.addWidget(self.save_lib)
        lib_row.addStretch(1)
        lib_row.addWidget(self.btn_library)
        ov.addLayout(lib_row)
        lay.addWidget(self.own_box)
        # Los campos de la composición, también con sus nombres de siempre (los usan las pruebas y quien los llama).
        e = self.comp_editor
        self.formula, self.rb_atoms, self.rb_mass, self.table = e.formula, e.rb_atoms, e.rb_mass, e.table
        self.density, self.i_value, self.own_state = e.density, e.i_value, e.state
        self.rb_i_argus, self.rb_i_pen, self.rb_i_val = e.rb_i_argus, e.rb_i_pen, e.rb_i_val
        # Fichero y color
        form2 = QFormLayout()
        lay.addLayout(form2)
        self.file = QLineEdit()
        self.file.setMaxLength(20)
        self.file.setPlaceholderText("name.mat (up to 20 characters)")
        form2.addRow(".mat file:", self.file)
        self.btn_color = QPushButton()
        self.btn_color.setToolTip("Color of the material in the views (only in ARGUS)")
        self.btn_color.clicked.connect(self._pick_color)
        form2.addRow("Color:", self.btn_color)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.RichText)
        self.status.setMinimumWidth(420)
        lay.addWidget(self.status)
        self.btn_newfile = QPushButton("Use another file name (the existing file is left untouched)")
        self.btn_newfile.setAutoDefault(False)
        self.btn_newfile.clicked.connect(self.propose_new_file)
        self.btn_newfile.setVisible(False)
        lay.addWidget(self.btn_newfile, 0, Qt.AlignmentFlag.AlignLeft)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Save" if edit else "Add")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancel")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        # Valores iniciales
        self._fill_entries()
        self.name.setText(description)
        if recipe is not None:
            self.rb_own.setChecked(True)
            self.comp_editor.set_composition(recipe)
        else:
            self.rb_list.setChecked(True)
        self.file.setText(fname if fname else self._free_file(f"material{number}"))
        # Señales
        self.name.textChanged.connect(self._on_name)
        self.file.textEdited.connect(self._on_file_edited)
        self.file.textChanged.connect(lambda _t: self._update())
        self.rb_own.toggled.connect(lambda _on: self._on_mode())
        self.comp_editor.changed.connect(self._on_composition)
        self.save_lib.toggled.connect(lambda _on: self._update())
        self.rb_generate.setChecked(True)
        self.rb_existing.toggled.connect(lambda _on: self._on_source())
        self._paint_color()
        self._on_mode(user=False)
        if existing:
            self.rb_existing.setChecked(True)
            self.set_existing(existing)
        self._on_source(user=False)
        fit_to_screen(self, 700, self.sizeHint().height())

    # -- valores ------------------------------------------------------------------
    def fname(self) -> str:
        return self.file.text().strip()

    def description(self) -> str:
        return self.name.text().strip()

    def color(self) -> str:
        return self._color.name()

    def mode(self) -> str:
        return OWN if self.rb_own.isChecked() else LIST

    def uses_existing(self) -> bool:
        """¿Un .mat que el usuario ya tiene? (0.22.3)"""
        return self.rb_existing.isChecked()

    def list_item(self) -> tuple[int, str] | None:
        """El material de la lista de PENELOPE que corresponde al nombre (con «… (PENELOPE n)», el nombre de la lista
        o su nombre en español)."""
        return find_list_item(self.description(), self.mlist)

    def composition(self) -> cp.Composition | None:
        """La composición propia (None con la lista de PENELOPE, con un .mat que ya se tiene o si no vale todavía)."""
        if self.mode() != OWN or self.uses_existing():
            return None
        return self.comp_editor.composition()

    def _own(self) -> tuple[cp.Composition | None, str | None]:
        return self.comp_editor.parse()

    def material_changed(self) -> bool:
        """¿Cambia lo que hay que generar? (otra composición, o pasar de la lista a propia o al revés)."""
        _f, desc, recipe = self._orig
        if self.mode() == OWN:
            return self.composition() != recipe
        if recipe is not None:
            return True
        return find_list_item(self.description(), self.mlist) != find_list_item(desc or "", self.mlist)

    # -- interfaz -----------------------------------------------------------------------
    def _fill_entries(self) -> None:
        self.name.set_entries(library_entries(self.library) + penelope_entries(self.mlist))

    def _on_picked(self, entry: ListEntry) -> None:
        if entry.personal:
            m = self.library.find(entry.key or entry.text)
            if m is None:
                return
            self.rb_own.setChecked(True)
            self.comp_editor.set_composition(m.composition)
            if m.color:
                self._color = QColor(m.color)
                self._paint_color()
            self.save_lib.setChecked(False)  # ya está guardado
        else:
            self.rb_list.setChecked(True)
        self._suggest_file()
        self._update()

    def _on_mode(self, user: bool = True) -> None:
        own = self.mode() == OWN
        if user:
            self._name_for_mode(own)
        existing = self.uses_existing()
        self.own_box.setVisible(own and not existing)
        self.list_state.setVisible(not own and not existing)
        if own:
            self.name.setToolTip("Name of the material (saved in the .in and in the .mat). As you type, your custom "
                                 "materials (★) and those of the PENELOPE list are offered")
        elif self.mlist:
            self.name.setToolTip("Type to search the PENELOPE material list (in English or Spanish) or press ▾ to see "
                                 "them all")
        else:
            self.name.setToolTip("Name of the material (the PENELOPE list is not found)")
        self._suggest_file()
        self._update()

    def _name_for_mode(self, own: bool) -> None:
        """Al pasar a «Composición propia», el nombre deja de decir que es de la lista («Agua líquida (PENELOPE 278)»
        → «Agua líquida»: con otra composición ya no es el n.º 278, y así tampoco se guarda en los personalizados con
        el nombre de uno de la lista); al volver a la lista, si el nombre es el de uno de ella, lleva su número, y si
        es el que tenía (un nombre propio, «Agua del maniquí (PENELOPE 278)»), vuelve a ser el de antes."""
        text = self.description()
        if own and listed_number(text) is not None:
            self._label_before = (clean_name(text), text)
            self.name.setText(clean_name(text))
        elif not own and text and listed_number(text) is None:
            before = getattr(self, "_label_before", None)
            if before is not None and before[0] == text:
                self.name.setText(before[1])
                return
            item = self.list_item()
            if item is not None:
                self.name.setText(penelope_label(item))

    def _on_name(self, _text: str) -> None:
        self._suggest_file()
        self._update()

    def _on_composition(self) -> None:
        self._suggest_file()  # con la composición ya se sabe si el .mat que hay en la carpeta es este
        self._update()

    def _suggest_file(self) -> None:
        if not self._auto_file:
            return
        text = self.description()
        if not text:
            return
        item = self.list_item() if self.mode() == LIST else None
        base = text
        if item is not None:
            base = text.split(" (PENELOPE")[0] if "(PENELOPE" in text else item[1]
        self.file.blockSignals(True)
        self.file.setText(self._free_file(base))
        self.file.blockSignals(False)

    def _free_file(self, base: str) -> str:
        """El fichero que se propone: el primero de «base.mat», «base2.mat»… que no es el de otro material del .in
        ni un .mat de otro material que ya está en la carpeta (de otro .in, de antes…); si el que está es este mismo
        material, se aprovecha. Sin distinguir mayúsculas (en Windows son el mismo fichero). Si aún no se sabe qué
        material es (un nombre que no es de la lista, una composición a medias), los que están no se proponen: no se
        sabe si son este (sin la lista de PENELOPE, con un nombre propio, sí: los .mat los genera el usuario)."""
        skip = set(self.taken)
        listing: dict[str, Path] = {}
        compare = self._can_compare()
        if self.folder is not None and (compare or self.mode() == OWN or self.mlist):
            try:
                listing = {p.name.lower(): p for p in self.folder.iterdir() if p.is_file()}
            except OSError:
                listing = {}
        cand = suggest_mat_filename(base, skip)
        for _ in range(200):
            have = listing.get(cand.lower())
            if have is None:
                return cand
            if compare and self._mismatch(have) is None:
                return have.name  # ya está y es este material: no hace falta generarlo
            skip.add(cand)
            cand = suggest_mat_filename(base, skip)
        return cand

    def _can_compare(self) -> bool:
        """¿Se sabe ya qué material es, para compararlo con un .mat que ya está? (con la lista, el número; con
        composición propia, una composición completa)."""
        if self.mode() == OWN:
            return self.composition() is not None
        return self.list_item() is not None

    def _mismatch(self, path: Path) -> str | None:
        """Por qué el .mat que ya está en ``path`` no es el material elegido (None si lo es). Solo con
        :meth:`_can_compare`."""
        if self.mode() == OWN:
            comp = self.composition()
            if comp is None:
                return None
            mc = cp.read_mat_composition(path)
            if mc is None:
                return "it is not a PENELOPE material data file: penhmain could not read it"
            diffs = comp.differences(mc)
            return f"it has a different composition ({', '.join(diffs)}): penhmain would use it" if diffs else None
        item = self.list_item()
        if item is None:
            return None
        head = read_mat_header(path)
        if head is None:
            return "it is not a PENELOPE material data file: penhmain could not read it"
        if head.penelope_id == item[0]:
            return None
        what = (f"it is No. {head.penelope_id} of the PENELOPE list ({head.name})" if head.penelope_id
                else f"it is another material ({head.name}, with a custom composition)")
        return f"{what}: penhmain would use it"

    @staticmethod
    def _file_what(path: Path) -> str:
        """Qué es un .mat que ya está, por su cabecera: «el n.º 82 de la lista de PENELOPE (LEAD)»…"""
        head = read_mat_header(path)
        if head is None:
            return "it is not a PENELOPE material data file"
        if head.penelope_id:
            return f"it is No. {head.penelope_id} of the PENELOPE list: {head.name}"
        return f"it is a material with a custom composition: {head.name}"

    def _on_file_edited(self, _text: str) -> None:
        self._auto_file = False  # el usuario lo ha escrito: no se cambia solo

    # -- un .mat que ya se tiene (0.22.3) -------------------------------------------------------------------------
    def _on_source(self, user: bool = True) -> None:
        existing = self.uses_existing()
        self.existing_box.setVisible(existing)
        label = self._composition_form.labelForField(self.rb_list.parentWidget())
        for w in (self.rb_list.parentWidget(), label):
            if w is not None:
                w.setVisible(not existing)
        self.own_box.setVisible(self.mode() == OWN and not existing)
        self.list_state.setVisible(self.mode() != OWN and not existing)
        self.btn_newfile.setVisible(False)
        if existing and user and self.link is None:
            QTimer.singleShot(0, self._choose_if_shown)  # lo primero es elegir el fichero
        if not existing and user and self.link is not None and self.fname() in ("", self.link.fname):
            self._auto_file = not self.edit  # de vuelta a generarlo: el nombre del fichero sigue al del material
            if self._auto_file:
                self._suggest_file()
            elif not self.fname():
                self.file.setText(self._orig[0] or "")
        self._update()

    def _choose_if_shown(self) -> None:
        """El selector del fichero al pasar a «Usar uno que ya tengo», solo con el diálogo a la vista (si se ha cerrado
        o todavía no se ve, no se abre un selector suelto)."""
        try:
            shown = self.isVisible()
        except RuntimeError:  # el diálogo ya no existe
            return
        if shown and self.uses_existing() and self.link is None:
            self.choose_existing()

    def choose_existing(self) -> None:
        """«Elegir…»: el .mat que ya se tiene."""
        start = self.start_dir or (str(self.folder) if self.folder else "")
        path, _ = QFileDialog.getOpenFileName(self, f"A .mat file you already have for material {self.number}", start,
                                              "PENELOPE material files (*.mat *.MAT);;All files (*)")
        if path:
            self.set_existing(path)

    def set_existing(self, path: str) -> None:
        """Toma ``path`` como el .mat del material: su nombre en la carpeta y el del material, de su cabecera."""
        self.start_dir = str(Path(path).parent)
        self.existing_path.setText(path)
        self.link = self._plan(path)
        self._link_key = (path, "")
        if self.link.ok:
            self.file.blockSignals(True)
            self.file.setText(self.link.fname)
            self.file.blockSignals(False)
            self._auto_file = False
            self._link_key = (path, self.link.fname)
        if self.link.ok and self.link.description:
            self.name.blockSignals(True)  # (el nombre del material es el de su cabecera; se puede cambiar)
            self.name.setText(self.link.description)
            self.name.blockSignals(False)
        self._update()

    def _plan(self, path: str, fname: str | None = None) -> MatLink:
        if self.folder is None:
            link = MatLink(Path(path), Path("."))
            link.error = ("The .in has not been saved yet: save it first, so that the .mat file can be copied to its "
                          "folder (penhmain looks for it there).")
            return link
        return plan_link(path, self.folder, self.taken, hadrons=self.hadrons, fname=fname, mlist=self.mlist)

    def _existing_state(self) -> str | None:
        """El texto de lo que se hará con el .mat elegido; devuelve el problema (None si se puede usar)."""
        if self.link is None:
            self.existing_state.setText(_span("Choose the .mat file.", GREY))
            return "choose the .mat file you already have"
        # El nombre en la carpeta, si el usuario lo ha cambiado (vacío: el que propone ARGUS).
        src, want = self.existing_path.text(), self.fname()
        if self._link_key is not None and (src, want) != self._link_key and want != self.link.fname:
            self.link = self._plan(src, want or None)
            self._link_key = (src, want)
        lk = self.link
        if lk.error:
            self.existing_state.setText(_span(f"✖ {html.escape(lk.error)}", BAD_COLOR))
            return lk.error
        parts = [_span(f"✔ {html.escape(lk.summary())}", OK_COLOR)]
        parts += [_span(f"⚠ {html.escape(w)}", WARN_COLOR) for w in lk.warnings]
        parts += [html.escape(n) for n in lk.notes]
        self.existing_state.setText("<br>".join(parts))
        return None

    def _pick_color(self) -> None:
        c = QColorDialog.getColor(self._color, self, f"Color of material {self.number}")
        if c.isValid():
            self._color = c
            self._paint_color()

    def _paint_color(self) -> None:
        self.btn_color.setIcon(swatch(self._color.name(), 16))
        self.btn_color.setText(self._color.name())

    def open_library(self) -> None:
        """«Materiales personalizados…»: el gestor; al volver, el campo ofrece los de ahora."""
        from .material_library_dialog import LibraryDialog

        dlg = LibraryDialog(self, self.library, current=self.composition(), current_name=self.description(),
                            current_color=self.color())
        try:
            dlg.exec()
        finally:
            dlg.deleteLater()
        self._fill_entries()
        self._update()

    def _update(self) -> None:
        if self.uses_existing():
            self._update_existing()
            return
        name = self.fname()
        problem = mat_filename_problem(name)
        if problem is None and name.lower() in {t.lower() for t in self.taken}:
            problem = f"{name} is already the file of another material."
        own_error = self.comp_editor.refresh() if self.mode() == OWN else None
        item = self.list_item()
        # De dónde sale la composición.
        if self.mode() == LIST:
            if item is not None:
                builtin = (" The list is the one that comes with ARGUS (the one of your penhan was not found): to "
                           "generate it, the penhan folder is needed (Options → “penhan programs (penhmat and "
                           "penhmain)…”)."
                           if getattr(self.mlist, "builtin", False) else "")
                self.list_state.setText(_span(html.escape(
                    f"✔ No. {item[0]} of the PENELOPE list: {item[1]}. penhmat generates it with its composition, "
                    f"density and mean excitation energy (option 2, with that number).{builtin}"), OK_COLOR))
            elif not self.mlist:
                self.list_state.setText(_span(html.escape(
                    "The PENELOPE material list is not found (database/material-list.txt; Options → “penhan programs "
                    "(penhmat and penhmain)…”). Without it, ARGUS does not know the number of this "
                    "material."), WARN_COLOR))
            elif self.description():
                self.list_state.setText(_span(html.escape(
                    "It is not in the PENELOPE list with that name: choose it in the list (▾, or while typing) or use "
                    "“Custom composition”. Otherwise ARGUS will not be able to generate it."), WARN_COLOR))
            else:
                self.list_state.setText(html.escape("Type to search the PENELOPE list (in English or "
                                                    "Spanish: “water”, “bone”, “PMMA”, “lead”…) or press ▾ to "
                                                    "see all 280."))
        else:
            self.list_state.setText("")
        lib_problem = None
        if self.mode() == OWN and self.save_lib.isChecked() and not self.description():
            lib_problem = "enter the name of the material to save it in your custom materials"
        self._problem = problem or (f"composition: {own_error}" if own_error else None) or lib_problem
        # El fichero.
        exists = self.folder is not None and not problem and (self.folder / name).is_file()
        other_needed = False
        if problem is not None:
            msg = _span(f"✖ {html.escape(problem)}", BAD_COLOR)
        elif exists:
            msg = _span(f"✔ {html.escape(name)} is in the folder of the .in.", OK_COLOR)
            if self._can_compare():
                why = self._mismatch(self.folder / name)
                if why:
                    other_needed = True
                    msg = _span(html.escape(f"⚠ {name} is already in the folder and {why}. Choose another file "
                                            "name to generate the new one (ARGUS does not replace "
                                            "files)."), WARN_COLOR)
            elif self.edit and self.material_changed():
                other_needed = True
                msg = _span(html.escape(f"⚠ {name} is already in the folder, with the previous material: penhmain "
                                        "would use that file. Choose another file name to generate the new one "
                                        "(ARGUS does not replace files)."), WARN_COLOR)
            elif not (self.edit and name.lower() == (self._orig[0] or "").strip().lower()):
                # Aún no se sabe qué material es: se dice qué es el que está (penhmain usaría ese).
                other_needed = True
                msg = _span(html.escape(f"⚠ {name} is already in the folder ({self._file_what(self.folder / name)}) "
                                        "and ARGUS does not know yet whether it is this material: penhmain would use "
                                        "that file. Choose the material in the list or complete its composition, or "
                                        "choose another file name."), WARN_COLOR)
        else:
            msg = _span(f"{html.escape(name)} is not in the folder of the .in: “Generate .mat and ENDF…” (or “Run "
                        "penhmain…”) generates it with your penhmat. If you already have it, choose “Use a .mat file "
                        "I already have” above.", WARN_COLOR)
        if problem is None and not name.lower().endswith(".mat"):
            msg += " (Material data files usually end in .mat.)"
        if own_error and problem is None:
            msg = _span("✖ The custom composition is incomplete.", BAD_COLOR) + "<br>" + msg
        elif lib_problem and problem is None:
            msg = _span(f"✖ {html.escape(lib_problem[:1].upper() + lib_problem[1:])}.", BAD_COLOR) + "<br>" + msg
        self.status.setText(msg)
        self.btn_newfile.setVisible(other_needed)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self._problem is None)
        QTimer.singleShot(0, self._grow)

    def _update_existing(self) -> None:
        """«Usar uno que ya tengo»: lo que se hará con el fichero elegido (0.22.3)."""
        self._problem = self._existing_state()
        self.status.setText("")
        self.btn_newfile.setVisible(False)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self._problem is None)
        QTimer.singleShot(0, self._grow)

    def _grow(self) -> None:
        """Crece si lo que enseña ya no cabe (la tabla de elementos, textos de dos líneas…); no encoge mientras se
        escribe."""
        lay = self.layout()
        if lay is None:
            return
        lay.activate()
        need = lay.heightForWidth(self.width()) if lay.hasHeightForWidth() else lay.sizeHint().height()
        need = max(need, lay.minimumSize().height())
        if need > self.height():
            screen = self.screen()
            top = screen.availableGeometry().height() if screen is not None else need
            self.resize(self.width(), min(need, int(top * 0.95)))

    def propose_new_file(self) -> None:
        """Otro nombre de fichero (el siguiente libre: «pmma2.mat»), para generar el material nuevo sin tocar el que
        hay."""
        stem = self.fname().rsplit(".", 1)[0] or f"material{self.number}"
        taken = set(self.taken)
        if self.folder is not None:
            try:
                taken |= {p.name for p in self.folder.iterdir()}
            except OSError:
                pass
        self.file.setText(suggest_mat_filename(stem, taken))
        self._auto_file = False

    # -- guardar en los materiales personalizados ---------------------------------------------------------------------
    def _save_to_library(self) -> bool:
        """Guarda la composición propia en los materiales personalizados (si se ha pedido). False si el usuario
        cancela (el diálogo sigue abierto)."""
        comp = self.composition()
        if self.mode() != OWN or not self.save_lib.isChecked() or comp is None:
            return True
        name = self.description()
        have = self.library.find(name)
        replace = None
        if have is not None and have.composition == comp:
            if have.color != self.color():
                replace = have.name  # la misma composición: se guarda el color de ahora
                name = have.name
            else:
                self.saved_to_library = have.name
                return True
        elif have is not None:
            other = self.library.free_name(name)
            answer = self.ask_library_conflict(have, other)
            if answer == "replace":
                replace = have.name
            elif answer == "other":
                name = other
            else:
                return False
        try:
            m = self.library.put(LibraryMaterial(name, comp, self.color()), replace=replace)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Custom materials", f"The material could not be saved in your custom "
                                f"materials: {exc}")
            return True  # el material del .in se añade igual
        self.saved_to_library = m.name
        return True

    def ask_library_conflict(self, have: LibraryMaterial, other: str) -> str | None:
        """Ya hay un material personalizado con ese nombre y otra composición: «replace» (sustituirlo), «other»
        (guardar este con el nombre ``other``) o None (cancelar: el diálogo sigue abierto)."""
        box = QMessageBox(QMessageBox.Icon.Question, "Custom materials",
                          f"You already have a custom material “{have.name}” with a different composition "
                          f"({have.summary()}).",
                          parent=self)
        b_replace = box.addButton("Replace it", QMessageBox.ButtonRole.AcceptRole)
        b_other = box.addButton(f"Save this one as “{other}”", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_other)
        box.exec()
        clicked = box.clickedButton()
        box.deleteLater()
        return "replace" if clicked is b_replace else "other" if clicked is b_other else None

    def accept(self) -> None:
        self._update()
        if self._problem is None and self._save_to_library():
            super().accept()

    def choice(self) -> MaterialChoice:
        """Lo elegido (después de «Añadir» o «Guardar»)."""
        if self.uses_existing() and self.link is not None and self.link.ok:
            return MaterialChoice(self.link.fname, self.description() or self.link.description, self.color(), None,
                                  None, self.link)
        return MaterialChoice(self.fname(), self.description(), self.color(), self.composition(),
                              self.saved_to_library)


AddMaterialDialog = MaterialDialog  # el nombre de antes (0.10–0.13)


def describe_origin(row, mlist: list[tuple[int, str]]) -> str:
    """De dónde sale la composición de un material (para las ayudas del panel Materiales)."""
    if getattr(row, "recipe", None) is not None:
        return f"Custom composition (penhmat, option 1): {row.recipe.summary()}."
    if getattr(row, "recipe_error", None):
        return f"Its composition in the .in cannot be read: {row.recipe_error}."
    if getattr(row, "tissue", None) is not None:
        return f"CT tissue “{row.tissue.name}”: composition from the import."
    item = find_list_item(row.description, mlist) if row.description else None
    if item is not None:
        return f"PENELOPE list: No. {item[0]} ({item[1]}; penhmat, option 2)."
    k = known_number(row.description, mlist)
    if k is not None:  # sin la lista de PENELOPE: el número está en el nombre
        return f"PENELOPE list: No. {k} (penhmat, option 2)."
    if (k := listed_number(row.description)) is not None:
        return (f"No. {k} is not in your PENELOPE list (database/material-list.txt): ARGUS does not know its "
                "composition. Assign it a material of the list or one of your custom materials (“Assign "
                f"materials…” or context menu → “Composition of material {row.number}…”).")
    return ("ARGUS does not know its composition: assign it a material of the PENELOPE list or one of your "
            f"custom materials (“Assign materials…” or context menu → “Composition of material {row.number}…”).")


__all__ = ["AddMaterialDialog", "MaterialChoice", "MaterialDialog", "describe_origin", "find_list_item",
           "library_entries", "recipe_text"]
