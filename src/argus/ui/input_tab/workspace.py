"""The “.in” tab of the main window (0.21.0, ADR-030): the penhmain input file in one place, to read it, change any part
of it or write it from scratch.

Three columns, as in “Complex geometries”:

* the text of the .in, numbered, with the keywords in color and the lines with problems marked; a click on a line opens
  its section and shows the help of its keyword; “Edit the text” writes in it directly (one undo step when applied).
  Below, the help of the keyword and the messages (what penhmain would say);
* the checklist of what the .in needs and the sections of the .in in the order in which penhmain reads them, each one
  folded with a summary (the whole .in at a glance) and with its forms when opened; a search box finds a keyword or a
  setting (“dose”, “seeds”, “SENERG”…);
* the geometry in 2D and 3D (the views of the window, brought here), with the source, the dose grid and the detectors.

PenGUIn's idea (the whole input of penhmain in one window, its six areas, the tables, “Check input”, copying the files
to the folder and running) with the forms of ARGUS, and always with the names and the order of the penhan manual.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QCompleter,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...core.diagnostics import Severity
from ...core.numfmt import plural
from ...penhan import keyword_help as kh
from ...penhan.inputfile import parse_in_text
from ..flow_layout import FlowLayout, keep_min_height_for_width
from ..panels import MessagesPanel
from .forms import SectionsPanel, source_summary
from .guide import ChecklistBox, checklist
from .text import InTextView

if TYPE_CHECKING:  # pragma: no cover
    from ..main_window import MainWindow

GEOMETRY_KEY = "intab/geometry"  # the geometry column, shown or not
CHECK_DELAY_MS = 450
ROLE_KEYWORD = Qt.ItemDataRole.UserRole + 1
ROLE_SECTION = Qt.ItemDataRole.UserRole + 2
ROLE_FIND = Qt.ItemDataRole.UserRole + 3

_EMPTY_HELP = ("<p><b>The .in tab</b></p><p>Click a line of the .in to see what its keyword does, or open a section on "
               "the right. “Edit the text” writes directly in the .in.</p>"
               "<p>To start a new one: File → “New .in…”.</p>")


class InputWorkspace(QWidget):
    """The .in, as text and as forms (see the module)."""

    def __init__(self, host: MainWindow):
        super().__init__(host)
        self.host = host
        self.settings = host.settings
        self.active = False
        self.editing = False
        self.ctrl = None
        self.session = None
        self._stale = True
        self._context_stale = True
        self._diags: list = []
        self._typed_diags: list = []
        self._help_key: tuple[str, str] | None = None
        self._checklist_auto = True
        self._diags_fresh = False
        self._edit_text_before = ""
        self._check_timer = QTimer(self)
        self._check_timer.setSingleShot(True)
        self._check_timer.setInterval(CHECK_DELAY_MS)
        self._check_timer.timeout.connect(self._check_typed)

        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(4)

        # -- the bar of the tab (PenGUIn's menu, with the actions of the window) --------------------------------------
        # (it goes on in another line in narrow windows: screens at 150 %)
        bar_widget = QWidget()
        bar = FlowLayout(bar_widget, spacing=4)
        for act in (host.act_new_in, host.act_open, host.act_save, host.act_save_as):
            bar.addWidget(self._tool(act))
        bar.addSpacing(10)
        self.btn_check = QPushButton("Check input")
        self.btn_check.setToolTip("Check the whole .in as penhmain will read it, with its geometry and the files of "
                                  "its folder, and show what is wrong")
        self.btn_check.clicked.connect(self.check_input)
        bar.addWidget(self.btn_check)
        for act in (host.act_prepare_sim, host.act_run, host.act_results_case):
            bar.addWidget(self._tool(act))
        bar.addStretch(1)
        self.geo_toggle = QCheckBox("Geometry")
        self.geo_toggle.setToolTip("Show the geometry (2D and 3D) in this tab, with the source, the dose grid and the "
                                   "detectors")
        self.geo_toggle.setChecked(str(self.settings.value(GEOMETRY_KEY, "true")).lower() == "true")
        self.geo_toggle.toggled.connect(self._on_geo_toggle)
        bar.addWidget(self.geo_toggle)
        keep_min_height_for_width(bar_widget)
        root.addWidget(bar_widget)

        # -- column 1: the text --------------------------------------------------------------------------------------
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(3)
        head = QHBoxLayout()
        self.file_label = QLabel()
        self.file_label.setTextFormat(Qt.TextFormat.RichText)
        head.addWidget(self.file_label, 1)
        self.btn_edit = QPushButton("Edit the text")
        self.btn_edit.setToolTip("Write directly in the .in, as in a text editor (it is checked while writing)")
        self.btn_edit.clicked.connect(self.begin_edit)
        self.btn_apply = QPushButton("Apply the text")
        self.btn_apply.setToolTip("What was written becomes the .in (one undo step)")
        self.btn_apply.clicked.connect(lambda: self.end_edit(apply=True))
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setToolTip("Forget what was written")
        self.btn_cancel.clicked.connect(lambda: self.end_edit(apply=False))
        for b in (self.btn_edit, self.btn_apply, self.btn_cancel):
            head.addWidget(b)
        ll.addLayout(head)
        self.text = InTextView()
        self.text.lineClicked.connect(self._on_line_clicked)
        self.text.cursorLineChanged.connect(self._on_cursor_line)
        self.text.textChanged.connect(self._on_text_changed)
        self.bottom = QTabWidget()
        self.bottom.setDocumentMode(True)
        self.help = QTextBrowser()
        self.help.setOpenExternalLinks(True)
        self.bottom.addTab(self.help, "Help")
        msg = QWidget()
        ml = QVBoxLayout(msg)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(2)
        self.check_label = QLabel()
        self.check_label.setWordWrap(True)
        self.check_label.setTextFormat(Qt.TextFormat.RichText)
        ml.addWidget(self.check_label)
        self.messages = MessagesPanel()
        self.messages.lineRequested.connect(self._goto_file_line)
        ml.addWidget(self.messages, 1)
        self.bottom.addTab(msg, "Messages")
        vsplit = QSplitter(Qt.Orientation.Vertical)
        vsplit.addWidget(self.text)
        vsplit.addWidget(self.bottom)
        vsplit.setStretchFactor(0, 3)
        vsplit.setStretchFactor(1, 1)
        vsplit.setSizes([520, 220])
        ll.addWidget(vsplit, 1)

        # -- column 2: the checklist and the sections ----------------------------------------------------------------
        mid = QWidget()
        mlay = QVBoxLayout(mid)
        mlay.setContentsMargins(0, 0, 0, 0)
        mlay.setSpacing(4)
        srow = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find a keyword or a setting: dose, energy, seeds, SENERG…")
        self.search.setClearButtonEnabled(True)
        self._find_model = self._search_model()
        self.completer = QCompleter(self._find_model, self)
        self.completer.setCompletionRole(ROLE_FIND)
        self.completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.completer.setMaxVisibleItems(12)
        self.search.setCompleter(self.completer)
        self.completer.activated[str].connect(self._on_found_text)
        self.search.returnPressed.connect(self._on_search_return)
        srow.addWidget(self.search, 1)
        b_open = QToolButton()
        b_open.setText("Open all")
        b_open.clicked.connect(lambda: self.forms.expand_all(True))
        b_fold = QToolButton()
        b_fold.setText("Fold all")
        b_fold.clicked.connect(lambda: self.forms.expand_all(False))
        srow.addWidget(b_open)
        srow.addWidget(b_fold)
        mlay.addLayout(srow)
        self.checklist = ChecklistBox()
        self.checklist.actionRequested.connect(self._on_action)
        self.checklist.sectionRequested.connect(self.open_section)
        mlay.addWidget(self.checklist)
        self.forms = SectionsPanel(host, self.settings)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)  # (a horizontal bar only if the column is narrower than the forms)
        self.scroll.setWidget(self.forms)
        mlay.addWidget(self.scroll, 1)
        self.empty = QLabel("No .in in this tab. File → “New .in…” starts one (with its geometry or without it), and "
                            "“Open…” opens one.")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.empty.setStyleSheet("color: #555; padding: 12px;")
        mlay.addWidget(self.empty)
        self._connect_forms()

        # -- column 3: the geometry (the views of the window, while the tab is shown) --------------------------------
        self.view_holder = QWidget()
        self.view_layout = QVBoxLayout(self.view_holder)
        self.view_layout.setContentsMargins(0, 0, 0, 0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(left)
        self.splitter.addWidget(mid)
        self.splitter.addWidget(self.view_holder)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 4)
        self.splitter.setStretchFactor(2, 3)
        self.splitter.setSizes([430, 560, 420])
        root.addWidget(self.splitter, 1)
        self.help.setHtml(_EMPTY_HELP)
        QApplication.instance().focusChanged.connect(self._on_focus)
        self._update_edit_buttons()

    # -- construction --------------------------------------------------------------------------------------------------
    @staticmethod
    def _tool(act) -> QToolButton:
        b = QToolButton()
        b.setDefaultAction(act)
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        b.setAutoRaise(True)
        return b

    def _connect_forms(self) -> None:
        h, f = self.host, self.forms
        f.highlightChanged.connect(h.set_highlight)
        f.bodySelected.connect(lambda kb: h.select_body(kb) if kb else None)
        f.editFailed.connect(lambda msg: h.statusBar().showMessage(f"Not changed: {msg}", 10000))
        f.sectionChosen.connect(self._on_section_chosen)
        src = f.source
        src.uncovered_fn = h.uncovered_bodies
        src.fit_fn = h.fit_source_box
        src.bodies_fn = h.set_source_bodies
        src.database_fn = h._penhan_database
        src.newInputRequested.connect(h.new_input)
        src.spectrumRequested.connect(h.edit_spectrum)
        m = f.materials
        m.database_fn = h._penhan_database
        m.penhan_fn = h._run_database
        m.newInputRequested.connect(h.new_input)
        m.writeTxtRequested.connect(h.write_materials_now)
        m.colorsChanged.connect(self._on_colors)
        m.visibilityChanged.connect(self._on_visibility)
        m.addMaterialRequested.connect(h.add_material_dialog)
        m.removeMaterialRequested.connect(h.remove_material)
        m.completeRequested.connect(h.complete_materials)
        m.compositionRequested.connect(h.edit_material_dialog)
        m.assignRequested.connect(h.assign_materials)
        m.libraryRequested.connect(h.material_library)
        m.existingRequested.connect(h.use_existing_mat)  # 0.22.3
        f.dose.showGridRequested.connect(h.show_dose_grid)
        f.dose.fitRequested.connect(h.fit_dose_grid)
        f.geometry_file.chooseRequested.connect(lambda: h.choose_input_geometry())
        f.geometry_file.newRequested.connect(h.new_geometry_for_input)
        f.geometry_file.nameEdited.connect(h.set_input_geomfn)

    def _on_colors(self, colors: dict) -> None:
        self.host._on_colors_changed(colors)
        self.host.materials.colors = dict(colors)
        self.host.materials.refresh()

    def _on_visibility(self, vis: dict) -> None:
        self.host.view3d.set_material_visibility(vis)
        self.host.materials.set_visibility(vis)

    @staticmethod
    def _search_model() -> QStandardItemModel:
        model = QStandardItemModel()
        for sec in kh.SECTIONS:
            it = QStandardItem(f"{sec.title} — {sec.what}")
            it.setData(None, ROLE_KEYWORD)
            it.setData(sec.key, ROLE_SECTION)
            it.setData(f"{sec.title} {sec.what} {sec.area} {' '.join(sec.keywords)}", ROLE_FIND)
            model.appendRow(it)
            for kw in sec.keywords:
                h = kh.HELP.get(kw)
                what = h.what if h else ""
                it = QStandardItem(f"{kw} — {what}")
                it.setData(kw, ROLE_KEYWORD)
                it.setData(sec.key, ROLE_SECTION)
                names = " ".join(n for n, _ in (h.values if h else ()))
                it.setData(f"{kw} {what} {names} {kh._EXTRA_WORDS.get(kw, '')} {sec.title}", ROLE_FIND)
                model.appendRow(it)
        return model

    # -- the tab -------------------------------------------------------------------------------------------------------
    def activate(self) -> None:
        self.active = True
        self._take_views()
        self.refresh()

    def deactivate(self) -> None:
        """The tab is left: what was written in the text is applied, and the views go back."""
        self.settle()
        self.host.set_highlight(set())
        self._give_views()
        self.active = False

    def _on_geo_toggle(self, on: bool) -> None:
        self.settings.setValue(GEOMETRY_KEY, "true" if on else "false")
        if self.active:
            if on:
                self._take_views()
            else:
                self._give_views()

    def _take_views(self) -> None:
        h = self.host
        if not self.geo_toggle.isChecked():
            self.view_holder.setVisible(False)
            return
        self.view_holder.setVisible(True)
        if h.splitter.parentWidget() is not self.view_holder:
            self.view_layout.addWidget(h.splitter)
            h.splitter.setOrientation(Qt.Orientation.Vertical)
            if h.view_mode == "split":
                h.splitter.setSizes([10000, 10000])
        QTimer.singleShot(0, h._refit_after_mode)

    def _give_views(self) -> None:
        h = self.host
        if h.splitter.parentWidget() is self.view_holder:
            h.view_tab.layout().addWidget(h.splitter)
            h.splitter.setOrientation(Qt.Orientation.Horizontal)
        self.view_holder.setVisible(False)

    # -- context and refresh -------------------------------------------------------------------------------------------
    def set_context(self, ctrl, session) -> None:
        if ctrl is not self.ctrl and self.editing:
            self._stop_editing()  # (``settle`` applied it before the case changed)
        if ctrl is not self.ctrl:
            self._checklist_auto = True  # (open for a new .in or one with errors; folded if not)
        self._diags_fresh = False  # (the messages of this case come after: ``set_diagnostics``)
        self.ctrl, self.session = ctrl, session
        self._context_stale = True
        self._stale = True
        if self.active:
            self.refresh()

    def on_input_changed(self) -> None:
        self._stale = True
        if self.active:
            self.refresh()

    def set_diagnostics(self, diags) -> None:
        self._diags = list(diags)
        self._diags_fresh = True
        if self.active:
            self._show_diagnostics()

    def refresh(self) -> None:
        ctrl = self.ctrl
        has = ctrl is not None
        self.empty.setVisible(not has)
        self.scroll.setVisible(has)
        self.checklist.setVisible(has)
        self.search.setEnabled(has)
        if self._context_stale:
            self._context_stale = False
            self.forms.set_context(ctrl, self.session)
        else:
            self.forms.refresh()
        self._stale = False
        if not self.editing:
            self.text.show_document(ctrl.doc if has else None, self._saved_lines())
        self._show_file_label()
        self._show_diagnostics()
        self._update_edit_buttons()

    def _saved_lines(self) -> list[str] | None:
        """The lines of the .in as they are saved (remembered each time it is seen without changes)."""
        ctrl = self.ctrl
        if ctrl is None:
            return None
        if not ctrl.dirty:
            ctrl._argus_saved_lines = list(ctrl.doc.display_lines())
        return getattr(ctrl, "_argus_saved_lines", None)

    def _show_file_label(self) -> None:
        ctrl = self.ctrl
        if ctrl is None:
            self.file_label.setText("<span style='color:#777'>No .in</span>")
            return
        where = str(ctrl.path) if ctrl.path is not None else "not saved yet"
        star = "*" if ctrl.dirty else ""
        self.file_label.setText(f"<b>{ctrl.name}{star}</b> <span style='color:#777'>· {where}</span>")
        self.file_label.setToolTip(where)

    def _show_diagnostics(self) -> None:
        ctrl = self.ctrl
        diags = self._typed_diags if self.editing else self._diags
        self.forms.set_diagnostics(self._diags)
        if ctrl is None:
            self.messages.set_messages([], [])
            self.text.set_problem_lines([], [])
            self.checklist.set_steps([])
            self.check_label.setText("")
            return
        doc = ctrl.doc
        mine = [d for d in diags if d.file is None or (doc.path is not None and str(d.file) == str(doc.path))]
        errors = [d.line for d in mine if d.severity == Severity.ERROR and d.line is not None]
        warnings = [d.line for d in mine if d.severity == Severity.WARNING and d.line is not None]
        self.text.set_problem_lines(errors, warnings)
        self.messages.set_messages(diags, [])
        n_err = sum(1 for d in diags if d.severity == Severity.ERROR)
        n_warn = sum(1 for d in diags if d.severity == Severity.WARNING)
        self.bottom.setTabText(1, f"Messages ({n_err + n_warn})" if n_err + n_warn else "Messages")
        self.check_label.setText(self._check_summary(diags))
        if not self.editing:
            self._update_checklist()

    def _check_summary(self, diags) -> str:
        doc = self.ctrl.doc if self.ctrl is not None else None
        if doc is None:
            return ""
        errors = [d for d in diags if d.severity == Severity.ERROR]
        warns = [d for d in diags if d.severity == Severity.WARNING]
        stop = next((d for d in errors if d.line is not None and d.code is not None), None)
        if stop is not None:
            head = (f"<span style='color:#b42318'>✖ penhmain would stop at line {stop.line + 1}: "
                    f"{stop.message}</span>")
        elif errors:
            head = f"<span style='color:#b42318'>✖ {plural(len(errors), 'error')}</span>"
        else:
            head = "<span style='color:#1a7f37'>✔ penhmain reads the whole .in</span>"
        if warns:
            head += f" · {plural(len(warns), 'warning')}"
        return head

    def _update_checklist(self) -> None:
        from ...penhan.materials import materials_table

        ctrl = self.ctrl
        if ctrl is None:
            self.checklist.set_steps([])
            return
        s = self.session
        geo = s.geo if s is not None and s.ok else None
        folder = ctrl.folder
        try:
            rows = materials_table(ctrl.doc, geo, folder, self.host._penhan_database(),
                                   penhan=self.host._run_database())
        except Exception:  # pragma: no cover - (a damaged .mat: the Materials section says why)
            rows = []
        unknown = list(getattr(self.forms.materials, "unknown", []) or [])
        steps = checklist(ctrl, s, rows, self._diags, source_text=source_summary(ctrl.doc), unknown=unknown)
        self.checklist.set_steps(steps)
        if self._checklist_auto and self._diags_fresh:
            self._checklist_auto = False
            self.checklist.set_open(ctrl.is_new or any(st.state == "error" for st in steps))

    # -- the text --------------------------------------------------------------------------------------------------
    def _section_key_for_line(self, line: int) -> str | None:
        doc = self.ctrl.doc if self.ctrl is not None else None
        if doc is None or not doc.lines:
            return None
        order = list(range(line, len(doc.lines))) + list(range(line - 1, -1, -1))
        for i in order:
            if not 0 <= i < len(doc.lines):
                continue
            kw = doc.lines[i].kw.strip()
            if kw:
                sec = kh.section_of(kw)
                if sec is None:
                    return None
                return "source" if sec.key == "psf" else sec.key
        return None

    def _section_lines(self, key: str) -> set[int]:
        doc = self.ctrl.doc if self.ctrl is not None else None
        if doc is None:
            return set()
        keys = {"source", "psf"} if key == "source" else {key}
        kws = {kw for k in keys for kw in kh.SECTION_BY_KEY[k].keywords}
        return {i for i, ln in enumerate(doc.lines) if ln.kw.strip() in kws}

    def _on_line_clicked(self, line: int) -> None:
        key = self._section_key_for_line(line)
        self.text.set_current_line(line)
        if key is not None:
            self.open_section(key, scroll_text=False)
        self._show_line_help(line)  # (after opening its section, which shows the help of the section)

    def _on_cursor_line(self, line: int) -> None:
        if self.editing:
            self._show_line_help(line)

    def _show_line_help(self, line: int) -> None:
        text = self.text.line_text(line)
        kw = text[:6]
        self._help_key = ("line", kw)
        self.help.setHtml(kh.help_html(kw, text if kw.strip() else None))
        self.bottom.setCurrentIndex(0)

    def goto_line(self, line: int) -> None:
        """Shows a line of the .in (and its section)."""
        self.text.ensure_visible(line, line)
        self._on_line_clicked(line)

    def _goto_file_line(self, path, line: int) -> None:
        doc = self.ctrl.doc if self.ctrl is not None else None
        if doc is None or line is None:
            return
        if path is not None and doc.path is not None and str(path) != str(doc.path):
            self.host.statusBar().showMessage(f"That line is in {Path(str(path)).name} (see the Geometry tab).", 6000)
            return
        self.goto_line(int(line))

    # -- the sections --------------------------------------------------------------------------------------------------
    def open_section(self, key: str, scroll_text: bool = True) -> None:
        if not key:
            return
        frame = self.forms.open_section(key)
        if frame is None:
            return
        self._scroll_to(frame)
        QTimer.singleShot(0, lambda: self._scroll_to(frame))  # (again, once its forms are laid out)
        self.text.set_section_lines(self._section_lines(key), scroll=scroll_text)

    def _scroll_to(self, frame) -> None:
        """The section at the top of its column (only vertically: the forms stay aligned to the left)."""
        try:
            y = frame.mapTo(self.forms, QPoint(0, 0)).y()
        except RuntimeError:  # pragma: no cover - (closed meanwhile)
            return
        self.scroll.verticalScrollBar().setValue(max(0, y - 4))
        self.scroll.horizontalScrollBar().setValue(0)

    def _on_section_chosen(self, key: str) -> None:
        self.text.set_section_lines(self._section_lines(key))
        self._show_section_help(key)

    def _show_section_help(self, key: str) -> None:
        if self._help_key == ("section", key):
            return
        self._help_key = ("section", key)
        sec = kh.SECTION_BY_KEY.get(key)
        if sec is not None:
            html_text = kh.section_html(sec)
            if key == "source":
                html_text += kh.section_html(kh.SECTION_BY_KEY["psf"])
            self.help.setHtml(html_text)

    def _on_focus(self, _old, now) -> None:
        if not self.active or now is None or not self.forms.isAncestorOf(now):
            return
        key = self.forms.entry_of(now)
        if key is not None:
            self.text.set_section_lines(self._section_lines(key), scroll=True)
            self._show_section_help(key)

    # -- search ----------------------------------------------------------------------------------------------------
    def _on_found_text(self, text: str) -> None:
        for row in range(self._find_model.rowCount()):
            it = self._find_model.item(row)
            if it.text() == text:
                self.find(it.data(ROLE_KEYWORD), it.data(ROLE_SECTION))
                break
        QTimer.singleShot(0, self.search.clear)

    def _on_search_return(self) -> None:
        found = kh.search(self.search.text())
        if found:
            m = found[0]
            self.find(m.keyword, m.section.key)
            QTimer.singleShot(0, self.search.clear)

    def find(self, keyword: str | None, section: str) -> None:
        """Opens the section of a keyword (or a section), marks its lines and shows its help."""
        key = "source" if section == "psf" else section
        self.open_section(key)
        if keyword:
            self._help_key = ("keyword", keyword)
            doc = self.ctrl.doc if self.ctrl is not None else None
            line = next((i for i, ln in enumerate(doc.lines) if ln.kw.strip() == keyword), None) if doc else None
            if line is not None:
                self.text.ensure_visible(line, line)
                self.text.set_current_line(line)
                self.help.setHtml(kh.help_html(keyword, self.text.line_text(line)))
            else:
                self.help.setHtml(kh.help_html(keyword)
                                  + "<p style='color:#777'>The .in has no line with this keyword.</p>")
            self.bottom.setCurrentIndex(0)

    # -- writing in the text -----------------------------------------------------------------------------------
    def _update_edit_buttons(self) -> None:
        has = self.ctrl is not None
        self.btn_edit.setVisible(not self.editing)
        self.btn_edit.setEnabled(has)
        self.btn_apply.setVisible(self.editing)
        self.btn_cancel.setVisible(self.editing)
        self.forms.setEnabled(not self.editing)
        self.checklist.setEnabled(not self.editing)

    def begin_edit(self) -> None:
        if self.ctrl is None or self.editing:
            return
        self.forms.flush_pending()
        doc = self.ctrl.doc
        self.text.show_document(doc)
        self.text.begin_edit(self.text.raw_lines(doc))
        self._edit_text_before = self.text.file_text()
        self.editing = True
        self.text.set_section_lines(set(), scroll=False)
        self.text.set_current_line(None)
        self.text.set_editing(True)
        self._typed_diags = list(self._diags)
        self._update_edit_buttons()
        self.text.setFocus()
        self.host.statusBar().showMessage("Writing in the .in: “Apply the text” makes it the .in (one undo step); "
                                          "the problems are marked while writing.", 8000)

    def _on_text_changed(self) -> None:
        if self.editing:
            self._check_timer.start()

    def _check_typed(self) -> None:
        """What penhmain would say of the text being written (without the geometry: that, when applied)."""
        if not self.editing or self.ctrl is None:
            return
        doc = parse_in_text(self.text.file_text(), self.ctrl.doc.path)
        self._typed_diags = list(doc.diagnostics)
        self._show_diagnostics()

    def end_edit(self, apply: bool = True) -> bool:
        """Ends “Edit the text”: with ``apply``, what was written becomes the .in (if it changed)."""
        if not self.editing:
            return True
        text = self.text.file_text()
        changed = text != self._edit_text_before
        self._stop_editing()
        if apply and changed and self.ctrl is not None:
            self.host.apply_input_text(text)
        else:
            self.refresh()
        return True

    def _stop_editing(self) -> None:
        self._check_timer.stop()
        self.editing = False
        self.text.set_editing(False)
        self._typed_diags = []
        self._update_edit_buttons()

    def settle(self) -> None:
        """Before saving, undoing, closing, leaving the tab…: what was written is applied and the forms' pending
        changes too."""
        if self.editing:
            self.end_edit(apply=True)
        self.forms.flush_pending()

    # -- actions of the checklist ------------------------------------------------------------------------------------
    def _on_action(self, action: str) -> None:
        h = self.host
        if action == "choose_geometry":
            h.choose_input_geometry()
        elif action == "new_geometry":
            h.new_geometry_for_input()
        elif action == "copy_geometry":
            if h.session is not None:
                h.choose_input_geometry(h.session.path)
        elif action == "assign_materials":
            h.assign_materials()
        elif action == "add_material":
            h.add_material_dialog()
        elif action == "complete_geometry":
            h.complete_input_for_geometry()
        elif action == "generate_mats":
            h.complete_materials()
        elif action == "existing_mats":  # 0.22.3
            h.use_existing_mats()
        elif action == "outputs":
            h.choose_outputs()
        elif action == "dumpp60":
            if self.ctrl is not None:
                from ...penhan import sections as sc

                self.ctrl.edit("Report every 60 s", lambda d: sc.set_value(d, "DUMPP", [60.0]))
        elif action == "save_as":
            h.save_input_as()
        elif action == "save":
            h.save_all()
        elif action == "open_folder":  # (PenGUIn's «Show_dir»)
            if self.ctrl is not None and self.ctrl.folder is not None:
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QDesktopServices

                QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.ctrl.folder)))
        elif action == "prepare":
            h.prepare_simulation_folder()
        elif action == "check":
            self.check_input()
        elif action == "run":
            h.run_simulation()
        elif action == "goto_error":
            self.goto_first_error()

    def goto_first_error(self) -> None:
        doc = self.ctrl.doc if self.ctrl is not None else None
        if doc is None:
            return
        d = next((d for d in self._diags if d.severity == Severity.ERROR and d.line is not None
                  and (d.file is None or (doc.path is not None and str(d.file) == str(doc.path)))), None)
        if d is not None:
            self.goto_line(d.line)
            self.text.set_section_lines(set(), scroll=False)

    def check_input(self) -> None:
        """“Check input”: everything is checked again (the .in, its geometry and the files of its folder) and the
        messages are shown."""
        self.settle()
        self.host._refresh_messages()
        if self.active:
            self._show_diagnostics()
        self.bottom.setCurrentIndex(1)
        self.checklist.set_open(True)
        n = sum(1 for d in self._diags if d.severity >= Severity.WARNING)
        self.host.statusBar().showMessage("Checked: " + ("nothing to say." if not n else
                                                         f"{plural(n, 'message')} (see “Messages”)."), 8000)


__all__ = ["InputWorkspace"]
