"""Panel «Materiales»: número, fichero .mat, nombre, color y estado de cada material.

El nombre del fichero es el de la línea ``MFNAME`` correspondiente del .in y
el nombre descriptivo se guarda como comentario de esa línea (penhmain no lo
lee). Los colores son solo de la vista y se recuerdan por geometría.

De dónde sale la composición de cada material (lo que usa «Generar .mat y
ENDF…»): la lista de PENELOPE (el nombre elegido de la lista lleva su número,
«… (PENELOPE 278)»), una composición propia (menú contextual →
«Composición…») o un TAC importado. La ayuda emergente del nombre lo dice.

O un .mat que el usuario ya tiene (0.22.3): al elegir en la tabla un material
cuyo .mat falta, la línea de debajo ofrece generarlo con penhmat o usar uno
que ya se tiene (también en el menú contextual); ver ``argus.ui.existing_mat``.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QColorDialog,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.numfmt import plural
from ..penhan.material_names import penelope_entries
from ..penhan.materials import (
    builtin_material_list,
    find_material_list,
    mat_filename_problem,
    material_list_or_builtin,
    material_recipe,
    materials_table,
    set_material,
    set_recipe,
    unidentified,
)
from ..render.colors import VOID_COLOR, material_color
from ..render.scene3d import HIDDEN, OPAQUE, TRANSLUCENT, VISIBILITY_NAMES
from .deferred import DeferredEdits
from .flow_layout import FlowLayout, keep_min_height_for_width
from .panels import body_title, swatch

COL_N, COL_FILE, COL_NAME, COL_VIS = range(4)
VIS_CYCLE = {OPAQUE: TRANSLUCENT, TRANSLUCENT: HIDDEN, HIDDEN: OPAQUE}
VIS_GLYPH = {OPAQUE: "●", TRANSLUCENT: "◐", HIDDEN: "○"}
ROLE_NUMBER = Qt.ItemDataRole.UserRole + 3
ADD_ROW = -1  # ROLE_NUMBER de la fila «＋ Añadir un material…»
STATE_COLORS = {"existe": "#1a7f37", "lo genera PENHAN": "#1a7f37", "falta": "#b42318", "sin línea MFNAME": "#b42318",
                "con problemas": "#b42318"}


class _NameDelegate(QStyledItemDelegate):
    """Editor del nombre: el campo que busca en la lista de PENELOPE (en español o en inglés) y en los materiales
    personalizados al escribir, con ▾ para verlos todos (0.16.0)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.entries = []  # ListEntry de la lista de PENELOPE y de los materiales personalizados

    def createEditor(self, parent, option, index):
        from .material_picker import MaterialPicker

        ed = MaterialPicker(parent)
        ed.set_entries(self.entries)
        ed.setAutoFillBackground(True)
        ed.setFocusProxy(ed.edit)
        ed.picked.connect(lambda _e, ed=ed: self.commitData.emit(ed))
        # El foco lo tiene su campo de texto (no el editor): al salir de él (o con Intro) se confirma, como con un
        # QLineEdit (Guardar lo hace quitándole el foco).
        ed.edit.editingFinished.connect(lambda ed=ed: self._finish(ed))
        return ed

    def _finish(self, ed) -> None:
        if ed.completer.popup().isVisible():
            return
        self.commitData.emit(ed)
        self.closeEditor.emit(ed, QStyledItemDelegate.EndEditHint.NoHint)

    def setEditorData(self, editor, index) -> None:
        if hasattr(editor, "edit"):
            editor.setText(index.data(Qt.ItemDataRole.EditRole) or "")
            editor.edit.selectAll()
        else:
            super().setEditorData(editor, index)

    def setModelData(self, editor, model, index) -> None:
        if hasattr(editor, "edit"):
            model.setData(index, editor.text(), Qt.ItemDataRole.EditRole)
        else:
            super().setModelData(editor, model, index)


class MaterialsPanel(QWidget):
    colorsChanged = Signal(object)  # {número de material: "#rrggbb"}
    visibilityChanged = Signal(object)  # {número de material: OPAQUE, TRANSLUCENT o HIDDEN} (vista 3D)
    newInputRequested = Signal()
    writeTxtRequested = Signal()
    addMaterialRequested = Signal()
    removeMaterialRequested = Signal(int)  # quitar el último material declarado
    completeRequested = Signal()  # generar con penhmat los .mat que faltan y copiar los ENDF (ADR-013)
    compositionRequested = Signal(int)  # «Composición del material N…»: de la lista de PENELOPE o propia
    assignRequested = Signal()  # «Asignar materiales…»: los que ARGUS no ha identificado (0.16.0)
    libraryRequested = Signal()  # «Materiales personalizados…» (0.16.0)
    # «Usar un .mat que ya tienes» (0.22.3): para el material N; 0, para uno nuevo; −1, para todos los que faltan.
    existingRequested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ctrl = None
        self.session = None
        self.colors: dict[int, str] = {}
        self.default_colors: dict[int, str] = {}  # los que no son de la paleta (trozos de un tejido partido)
        self.visibility: dict[int, int] = {}
        self._updating = False
        self._deferred = DeferredEdits()
        # La lista de PENELOPE para el desplegable: la de la base de datos o, si no se encuentra, la que trae ARGUS.
        self._mlist: list[tuple[int, str]] = builtin_material_list()
        self._mlist_path = None
        self.unknown: list = []  # materiales que ARGUS no sabe de qué están hechos (para «Asignar materiales…»)
        self._rows_by_n: dict = {}  # número -> MaterialRow de la tabla (para la línea del material elegido)
        self._info_parts: list[str] = []
        self._missing_line: str | None = None
        self._missing_short = ""
        self._help_line: str | None = None  # (0.22.3)
        self.library = None  # los materiales personalizados del usuario (argus.penhan.library.Library)
        self.penhan_fn = None  # 0.23.2: () -> the database that PENHAN of ARGUS reads, if it runs the case
        self.database_fn = None  # () -> carpeta database de penhan del usuario (Opciones → Programas de penhan)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["M", ".mat file", "Material", "3D"])
        self.table.horizontalHeaderItem(COL_VIS).setToolTip(
            "How the material looks in the 3D view: opaque, translucent or hidden (click to change)")
        self.table.verticalHeader().setVisible(False)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                   | QAbstractItemView.EditTrigger.EditKeyPressed
                                   | QAbstractItemView.EditTrigger.SelectedClicked)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(COL_N, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(COL_FILE, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(COL_VIS, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(COL_FILE, 112)
        self.delegate = _NameDelegate(self.table)
        self.table.setItemDelegateForColumn(COL_NAME, self.delegate)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.itemSelectionChanged.connect(self._update_info)
        self.table.cellDoubleClicked.connect(self._on_double_click)
        self.table.cellClicked.connect(self._on_click)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_menu)
        lay.addWidget(self.table, 1)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.TextFormat.RichText)
        self.info.setStyleSheet("color: #555;")
        self.info.linkActivated.connect(self._on_link)
        lay.addWidget(self.info)
        row = FlowLayout()  # los botones siguen en otra línea si no caben (pantallas al 125 o 150 %)
        self.btn_txt = QPushButton("Write materials.txt")
        self.btn_txt.setToolTip("The .mat files the .in needs and which of them are missing (it is also written when "
                                "the .in is saved).")
        self.btn_txt.clicked.connect(self.writeTxtRequested)
        self.btn_new = QPushButton("Create .in")
        self.btn_new.clicked.connect(self.newInputRequested)
        self.btn_colors = QPushButton("Default colors")
        self.btn_colors.clicked.connect(self._reset_colors)
        self.btn_add = QPushButton("＋ Material")
        self.btn_add.setToolTip("Add a material (one more MFNAME line in the .in) without having to create a body "
                                "first")
        self.btn_add.clicked.connect(self.addMaterialRequested)
        self.btn_gen = QPushButton("Generate .mat and ENDF…")
        self.btn_gen.setToolTip("Generate the missing .mat files with your penhmat (tissues of a CT and materials of "
                                "the PENELOPE list) and copy the ENDF files they need to the folder of the .in; no "
                                "file is replaced")
        self.btn_gen.clicked.connect(self.completeRequested)
        row.addWidget(self.btn_add)
        row.addWidget(self.btn_gen)
        row.addWidget(self.btn_txt)
        row.addWidget(self.btn_new)
        row.addStretch(1)
        row.addWidget(self.btn_colors)
        lay.addLayout(row)
        keep_min_height_for_width(self)
        self.set_context(None, None, {})

    # -- contexto ---------------------------------------------------------------------
    def set_context(self, ctrl, session, colors: dict[int, str] | None = None, keep_visibility: bool = False,
                    defaults: dict[int, str] | None = None) -> None:
        if session is not self.session and not keep_visibility:
            self.visibility = ct_air_hidden(session)
        self.ctrl = ctrl
        self.session = session
        if colors is not None:
            self.colors = dict(colors)
        if defaults is not None:
            self.default_colors = dict(defaults)
        self._load_material_list()
        self.refresh()

    @property
    def geo(self):
        s = self.session
        return s.geo if s is not None and s.ok else None

    def _folder(self):
        if self.ctrl is not None and self.ctrl.folder is not None:
            return self.ctrl.folder
        return self.session.path.parent if self.session is not None else None

    def _load_material_list(self) -> None:
        path = None
        db = self.database_fn() if self.database_fn is not None else None
        if db is not None and (Path(db) / "material-list.txt").is_file():
            path = Path(db) / "material-list.txt"
        path = path or find_material_list(self._folder())
        if path != self._mlist_path:
            self._mlist_path = path
            self._mlist = material_list_or_builtin(path)
        self.reload_library()

    def reload_library(self) -> None:
        """Lo que ofrece el nombre al editarlo: los materiales personalizados (★) y los de la lista de PENELOPE."""
        from ..penhan.library import Library
        from .add_material_dialog import library_entries

        self.library = Library()
        self.delegate.entries = library_entries(self.library) + penelope_entries(self._mlist)

    # -- tabla ------------------------------------------------------------------------------
    def refresh(self) -> None:
        self._updating = True
        try:
            self._refresh()
        finally:
            self._updating = False

    def _refresh(self) -> None:
        geo = self.geo
        doc = self.ctrl.doc if self.ctrl is not None else None
        rows = materials_table(doc, geo, self._folder(),
                               self.database_fn() if self.database_fn is not None else None,
                               penhan=self.penhan_fn() if self.penhan_fn is not None else None)
        editable = self.ctrl is not None
        void_bodies = []
        if geo is not None:
            void_bodies = [b.index for b in geo.bodies if b.material == 0 and b.origin != "enclosure"
                           and not b.is_module]
        self.table.setRowCount(0)
        if void_bodies:
            self._add_row(0, "—", "Void (MATERIAL 0)", "—", VOID_COLOR, False,
                          f"Bodies without material: {self._bodies(void_bodies)}")
        for r in rows:
            color = self.colors.get(r.number) or material_color(r.number)
            tip = []
            if r.bodies:
                tip.append(f"Bodies with this material: {self._bodies(r.bodies)}")
            elif geo is not None:
                tip.append("No body of the geometry uses this material.")
            if r.header is not None:
                dens = f", {r.header.density:.4g} g/cm³" if r.header.density else ""
                tip.append(f"{r.fname}: {r.header.name}{dens} ({r.header.version})")
            if r.nuclear is not None and r.nuclear.nisot is not None:
                tip.append(f"Isotopes with ENDF data: {r.nuclear.nisot}" if r.nuclear.uses_endf else
                           "Absorbing nuclear reactions, no ENDF data (NISOT < 0)" if r.nuclear.nisot < 0
                           else "No nuclear reactions (NISOT = 0)")
            if r.declared:
                from .add_material_dialog import describe_origin

                tip.append(describe_origin(r, self._mlist))
            for prob in r.problems:
                tip.append(("✖ " if prob.error else "⚠ ") + prob.message
                           + (f" [IRETRN {prob.code}]" if prob.code else ""))
            state = r.status
            if r.declared and not r.used and geo is not None:
                state += " · sin uso"
            placeholder = r.display_name if not r.description else ""
            note = "read from the .mat file"
            if not r.description and r.recipe is not None:
                placeholder, note = r.recipe.formula(), "its custom composition"
            self._add_row(r.number, r.fname or "—", r.description, state, color, editable, "\n".join(tip),
                          placeholder=placeholder, placeholder_note=note)
        if geo is not None or self.ctrl is not None:
            self._add_new_row()
        # Resumen.
        self.unknown = unidentified(rows, self._mlist) if self.ctrl is not None else []
        missing = [r for r in rows if r.missing]
        undeclared = [r for r in rows if not r.declared]
        broken = [r for r in rows if r.problems]
        parts = []
        if self.ctrl is None:
            parts.append("To name the materials, a .in is needed: the .mat file name is the one in its MFNAME "
                         "line.")
        else:
            if missing:
                one = len(missing) == 1
                head = f"<span style='color:#b42318'>{plural(len(missing), '.mat file')} missing from the folder</span>"
                self._missing_short = head + "."  # (con el material elegido, su línea ya ofrece las dos cosas)
                parts.append(head + f": <a href='generar'>generate {'it' if one else 'them'} with penhmat</a> or, if "
                             f"you already have {'it' if one else 'them'}, <a href='usar'>use your .mat "
                             f"{'file' if one else 'files'}</a>.")
            elif rows and not broken:
                parts.append("<span style='color:#1a7f37'>All the .mat files are in the folder.</span>")
            if broken:
                names = ", ".join(r.fname for r in broken)
                parts.append(f"<span style='color:#b42318'>With problems: {names}</span> (details in the tooltips "
                             "and in the Messages panel).")
            if self.unknown:
                nums = ", ".join(f"{r.number} ({r.fname})" for r in self.unknown[:4]) + (
                    " …" if len(self.unknown) > 4 else "")
                one = len(self.unknown) == 1
                parts.append(f"<span style='color:#b42318'>ARGUS does not know what material{'' if one else 's'} "
                             f"{html.escape(nums)} {'is' if one else 'are'} made of, so it cannot generate "
                             f"{'its .mat' if one else 'their .mat files'}.</span> "
                             "<a href='asignar'>Assign materials…</a>")
            if undeclared:
                nums = ", ".join(str(r.number) for r in undeclared)
                one = len(undeclared) == 1
                parts.append(f"<span style='color:#b42318'>The geometry uses material{'' if one else 's'} {nums} "
                             f"and the .in has no MFNAME line for {'it' if one else 'them'} (IRETRN 3054): enter "
                             f"{'its file' if one else 'their files'} in the table.</span>")
            # 0.22.3: más corto (la tabla se veía con dos filas); lo demás, en el menú contextual. Con un material
            # elegido no se enseña (su línea ya dice qué hacer con él).
            self._help_line = ("<span style='color:#777'>Double-click to change a file, a name or a color; right-click "
                               "for more (composition, your .mat files, <a href='biblioteca'>custom "
                               "materials</a>).</span>")
            parts.append(self._help_line)
        notice, self._notice = getattr(self, "_notice", None), None
        if notice:
            parts.insert(0, f"<span style='color:#b42318'>✖ {html.escape(notice)}</span>")
        self._rows_by_n = {r.number: r for r in rows}
        self._info_parts = parts
        self._missing_line = next((p for p in parts if "missing from the folder" in p), None)
        self._update_info()
        self.btn_txt.setVisible(self.ctrl is not None)
        self.btn_gen.setVisible(self.ctrl is not None)
        wanted = bool(missing) or any(r.stale or r.missing_endf for r in rows)
        self.btn_gen.setEnabled(wanted)
        self.btn_gen.setStyleSheet("font-weight: bold;" if wanted else "")
        self.btn_new.setVisible(self.ctrl is None and geo is not None)
        self.btn_add.setVisible(geo is not None or self.ctrl is not None)
        self.btn_colors.setEnabled(self.colors != self.default_colors)

    def selected_number(self) -> int | None:
        """El material de la fila elegida en la tabla (None si no hay ninguna o es la de «Añadir»)."""
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() is not None else []
        if not rows:
            return None
        it = self.table.item(rows[0].row(), COL_N)
        n = it.data(ROLE_NUMBER) if it is not None else None
        return int(n) if n is not None and int(n) > 0 else None

    def selection_text(self) -> str:
        """La línea del material elegido (0.22.3): si su .mat falta, generarlo con penhmat o usar uno que ya se
        tiene; si está, usar otro."""
        n = self.selected_number()
        r = self._rows_by_n.get(n) if n is not None else None
        if r is None or not r.declared or self.ctrl is None:
            return ""
        who = f"<b>Material {n}</b> · <tt>{html.escape(r.fname or '—')}</tt>"
        if r.on_demand is not None:  # 0.23.2
            return (f"{who}: PENHAN 2026 generates it by itself (No. {r.on_demand[0]} of the PENELOPE list); or "
                    f"<a href='usar:{n}'>use a .mat file you already have</a>.")
        if not r.exists:
            return (f"{who} is not in the folder of the .in: <a href='generar'>generate it with penhmat</a> or "
                    f"<a href='usar:{n}'>use a .mat file you already have</a>.")
        if r.problems and any(p.error for p in r.problems) or r.stale:
            return (f"{who} is in the folder, but with problems (see its tooltip): <a href='usar:{n}'>use another "
                    ".mat file you have</a>.")
        return f"<span style='color:#666'>{who} is in the folder. <a href='usar:{n}'>Use another .mat file</a>.</span>"

    def _update_info(self) -> None:
        line = self.selection_text()
        parts = list(self._info_parts)
        if line and "is not in the folder" in line and self._missing_line in parts:
            parts[parts.index(self._missing_line)] = self._missing_short  # (sin repetir los dos enlaces)
        if line and self._help_line in parts:
            parts.remove(self._help_line)
        self.info.setText("<br>".join(([line] if line else []) + parts))

    def _bodies(self, kbs: list[int]) -> str:
        geo = self.geo
        if geo is None:
            return ", ".join(map(str, kbs))
        names = [body_title(geo, kb) for kb in kbs[:8]]
        return ", ".join(names) + (f" and {len(kbs) - 8} more" if len(kbs) > 8 else "")

    def _add_row(self, number: int, fname: str, name: str, state: str, color: str, editable: bool,
                 tip: str, placeholder: str = "", placeholder_note: str = "read from the .mat file") -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        it_n = QTableWidgetItem(swatch(color, 14), str(number))
        it_n.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        it_n.setToolTip("Double-click to change the color in the view" if number > 0 else tip)
        it_f = QTableWidgetItem(fname)
        it_name = QTableWidgetItem(name or placeholder)
        if not name and placeholder:
            it_name.setForeground(QBrush(QColor("#888")))
            it_name.setToolTip("\n".join(x for x in (f"{placeholder} ({placeholder_note})", tip) if x))
        # Estado: el nombre del fichero en rojo si falta, y el detalle en la ayuda emergente.
        key = state.split(" ·")[0]
        if number > 0 and key in STATE_COLORS:
            it_f.setForeground(QBrush(QColor(STATE_COLORS[key])))
            if key not in ("existe", "lo genera PENHAN"):
                f = it_f.font()
                f.setBold(True)
                it_f.setFont(f)
        state_text = {"existe": "The file is in the folder.",
                      "lo genera PENHAN": "Not a file: PENHAN 2026 (that of ARGUS) generates it by itself.",
                      "falta": "The file is missing from the folder: generate it with penhmat.",
                      "sin línea MFNAME": "The .in has no MFNAME line for this material (IRETRN 3054).",
                      "con problemas": "The file is in the folder, but penhmain could not use it:"}
        tip_f = state_text.get(key, "")
        if "sin uso" in state:
            tip_f += " No body uses it."
        for it in (it_n, it_f, it_name):
            it.setData(ROLE_NUMBER, number)
        it_f.setToolTip("\n".join(x for x in (tip_f.strip(), tip) if x))
        if not it_name.toolTip():
            it_name.setToolTip("\n".join(x for x in (name or placeholder, tip) if x))
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        for it in (it_f, it_name):
            it.setFlags(flags | (Qt.ItemFlag.ItemIsEditable if editable and number > 0 else Qt.ItemFlag.NoItemFlags))
        self.table.setItem(row, COL_N, it_n)
        self.table.setItem(row, COL_FILE, it_f)
        self.table.setItem(row, COL_NAME, it_name)
        it_v = QTableWidgetItem()
        it_v.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        it_v.setData(ROLE_NUMBER, number)
        if number > 0:
            v = self.visibility.get(number, OPAQUE)
            it_v.setText(f"{VIS_GLYPH[v]} {VISIBILITY_NAMES[v]}")
            it_v.setToolTip("3D view: click to switch to " + VISIBILITY_NAMES[VIS_CYCLE[v]])
            if v != OPAQUE:
                it_v.setForeground(QBrush(QColor("#8a5a00")))
        else:
            it_v.setText("—")
            it_v.setToolTip("Bodies without material are not drawn in 3D.")
        self.table.setItem(row, COL_VIS, it_v)

    def _add_new_row(self) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        it = QTableWidgetItem("＋ Add a material…")
        it.setFlags(Qt.ItemFlag.ItemIsEnabled)
        it.setData(ROLE_NUMBER, ADD_ROW)
        it.setForeground(QBrush(QColor("#2f6db3")))
        f = it.font()
        f.setItalic(True)
        it.setFont(f)
        it.setToolTip("Click to declare a new material in the .in (no need to create a body first)")
        self.table.setItem(row, 0, it)
        self.table.setSpan(row, 0, 1, self.table.columnCount())

    def _on_link(self, href: str) -> None:
        if href == "asignar":
            self.assignRequested.emit()
        elif href == "biblioteca":
            self.libraryRequested.emit()
        elif href == "generar":
            self.completeRequested.emit()
        elif href == "usar":
            self.existingRequested.emit(-1)
        elif href.startswith("usar:"):
            self.existingRequested.emit(int(href.split(":", 1)[1]))

    def declared_count(self) -> int:
        return len(self.ctrl.doc.find("MFNAME")) if self.ctrl is not None else 0

    def _on_menu(self, pos) -> None:
        menu = self.build_menu(pos)
        try:
            menu.exec(self.table.viewport().mapToGlobal(pos))
        finally:
            menu.deleteLater()

    def build_menu(self, pos) -> QMenu:
        """El menú contextual de la tabla en ``pos`` (coordenadas de su área visible)."""
        item = self.table.itemAt(pos)
        n = item.data(ROLE_NUMBER) if item is not None else None
        menu = QMenu(self)
        a = menu.addAction("Add a material…")
        a.triggered.connect(self.addMaterialRequested)
        a = menu.addAction("Add a material from a .mat file you have…")
        a.setToolTip("Declare one more material with a .mat file you already have (it is copied to the folder of the "
                     ".in)")
        a.triggered.connect(lambda: self.existingRequested.emit(0))
        geo = self.geo
        last = self.declared_count()
        if n and 0 < n <= last and self.ctrl is not None:
            a = menu.addAction(f"Use a .mat file you already have for material {n}…")
            a.setToolTip("A material data file made before (PENELOPE 2018): it is copied to the folder of the .in")
            a.triggered.connect(lambda: self.existingRequested.emit(n))
            a = menu.addAction(f"Composition of material {n}…")
            a.setToolTip("From the PENELOPE list or custom (formula or elements, density and mean excitation "
                         "energy)")
            a.triggered.connect(lambda: self.compositionRequested.emit(n))
        if self.unknown and self.ctrl is not None:
            a = menu.addAction("Assign materials…")
            a.setToolTip("For the materials ARGUS cannot identify, choose one from the PENELOPE list or from your "
                         "custom materials (to generate their .mat files)")
            a.triggered.connect(self.assignRequested)
        a = menu.addAction("Custom materials…")
        a.setToolTip("Your materials with a custom composition, to use them in any case")
        a.triggered.connect(self.libraryRequested)
        if n and n > 0 and self.ctrl is not None:
            if n == last and last > 1 and (geo is None or n not in geo.used_materials()):
                a = menu.addAction(f"Remove material {n}")
                a.setToolTip("Remove its MFNAME line (and its parameters) from the .in")
                a.triggered.connect(lambda: self.removeMaterialRequested.emit(n))
            else:
                a = menu.addAction(f"Remove material {n}")
                a.setEnabled(False)
                why = ("a body or the CT uses it" if geo is not None and n in geo.used_materials() else
                       "only the last one can be removed; the others would change number" if n != last else
                       "penhmain needs at least one material")
                a.setToolTip(f"Not possible: {why}.")
                a.setText(f"Remove material {n} (not possible: {why})")
        return menu

    # -- ediciones ----------------------------------------------------------------------------
    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating or self.ctrl is None:
            return
        n = item.data(ROLE_NUMBER)
        if not n:
            return
        text = item.text().strip()
        if item.column() == COL_FILE:
            if text in ("", "—"):
                QTimer.singleShot(0, self.refresh)
                return
            problem = mat_filename_problem(text)
            if problem:
                # Se muestra en el próximo refresco (que vuelve a poner el nombre de antes en la tabla): si
                # se escribía aquí directamente, ese refresco lo borraba sin que se llegase a ver.
                self._notice = f"The file of material {n} has not been changed: {problem}"
                QTimer.singleShot(0, self.refresh)
                return
            self._defer_edit(f".mat file of material {n}", lambda d: set_material(d, n, fname=text))
        elif item.column() == COL_NAME:
            listed = re.search(r"\(PENELOPE\s+\d+\)", text) is not None
            mine = self.library.find(text) if self.library is not None and not listed else None
            if mine is not None and mine.problem is None and text == mine.name:
                # Uno de sus materiales personalizados: con su composición (un material, un origen).
                def fn(d, n=n, m=mine):
                    set_material(d, n, description=m.name)
                    set_recipe(d, n, m.composition)

                self._defer_edit(f"Material {n}: {mine.name}", fn)
                if mine.color:
                    self.colors[n] = mine.color
                    self.colorsChanged.emit(dict(self.colors))
                return
            if listed and material_recipe(self.ctrl.doc, n) is not None:
                # Elegido de la lista de PENELOPE: deja de tener la composición propia (un material, un origen).
                def fn(d, n=n, text=text):
                    set_material(d, n, description=text)
                    set_recipe(d, n, None)

                self._defer_edit(f"Material {n} from the PENELOPE list", fn)
            else:
                self._defer_edit(f"Name of material {n}", lambda d: set_material(d, n, description=text))

    def _defer_edit(self, text: str, fn) -> None:
        ctrl = self.ctrl

        def run():
            if self.ctrl is ctrl and ctrl is not None:
                try:
                    ctrl.edit(text, fn)
                except ValueError as exc:  # no cabe en las columnas que lee penhmain: el .in no cambia
                    self._notice = str(exc)
                    self.refresh()

        self._deferred.defer(run)  # fuera de la señal de la tabla (la edición la rehace)

    def flush_pending(self) -> None:
        """Aplica ya las ediciones pendientes (antes de guardar, cerrar, abrir o deshacer)."""
        self._deferred.flush()

    def set_visibility(self, visibility: dict[int, int]) -> None:
        """Estado de cada material en 3D (desde la vista 3D, p. ej. su menú contextual)."""
        vis = {int(k): int(v) for k, v in visibility.items() if int(v) != OPAQUE}
        if vis != self.visibility:
            self.visibility = vis
            self.refresh()

    def _on_click(self, row: int, col: int) -> None:
        first = self.table.item(row, 0)
        if first is not None and first.data(ROLE_NUMBER) == ADD_ROW:
            self.addMaterialRequested.emit()
            return
        if col != COL_VIS:
            return
        n = self.table.item(row, COL_VIS).data(ROLE_NUMBER)
        if not n:
            return
        new = VIS_CYCLE[self.visibility.get(n, OPAQUE)]
        if new == OPAQUE:
            self.visibility.pop(n, None)
        else:
            self.visibility[n] = new
        self.refresh()
        self.visibilityChanged.emit(dict(self.visibility))

    def _on_double_click(self, row: int, col: int) -> None:
        if col != COL_N:
            return
        n = self.table.item(row, COL_N).data(ROLE_NUMBER)
        if not n or n < 0:
            return
        current = QColor(self.colors.get(n) or material_color(n))
        c = QColorDialog.getColor(current, self, f"Color of material {n}")
        if c.isValid():
            self.colors[n] = c.name()
            self.refresh()
            self.colorsChanged.emit(dict(self.colors))

    def _reset_colors(self) -> None:
        self.colors = dict(self.default_colors)
        self.refresh()
        self.colorsChanged.emit(dict(self.colors))


def ct_air_hidden(session) -> dict[int, int]:
    """Visibilidad inicial en 3D: el aire de un CT (materiales solo de vóxeles, casi sin densidad) oculto.

    Si no, la vista 3D mostraría la caja del CT llena de aire en vez del paciente.
    """
    geo = getattr(session, "geo", None) if session is not None else None
    ct = getattr(geo, "ct", None) if geo is not None and getattr(geo, "ok", False) else None
    if ct is None:
        return {}
    from ..penhan.materials import ct_tissues
    from ..render.scene3d import HIDDEN

    used = {b.material for b in geo.bodies if b.origin != "ct"}
    tissues = ct_tissues(geo)  # de la ficha del .ct (si la importó ARGUS)
    out: dict[int, int] = {}
    for m in ct.materials():
        if m in used:
            continue
        t = tissues.get(m)
        if t is not None:  # el primer tejido (desde −∞ HU) y casi sin densidad: el aire de la calibración
            if t.hu_min == float("-inf") and t.density < 0.01:
                out[m] = HIDDEN
            continue
        # Sin ficha: por la densidad media. El aire real tiene ruido (−980 HU ± 30, hasta −950 en la curva de
        # Schneider): su media anda por 0,01-0,02 g/cm³; la del pulmón, por encima de 0,2.
        sel = ct.density[ct.material == m]
        if sel.size and float(sel.mean()) < 0.06:
            out[m] = HIDDEN
    return out
