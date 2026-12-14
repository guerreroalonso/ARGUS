"""The forms of the “.in” tab: every section of the .in in the order in which penhmain reads it, each one folded with a
summary of what it says, so that the whole .in is seen at a glance and any part of it can be opened and changed.

The forms are those of the panels of the Geometry tab (new instances: “Source”, “Materials” and the sections of
“Simulation”), plus the title and the geometry file (GEOMFN), which only this tab edits. Every change is a step of the
undo of the window, written where and how penhmain reads it (``penhan.sections``).
"""

from __future__ import annotations

import html
from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...core.diagnostics import Severity
from ...core.numfmt import fmt_energy, plural
from ...penhan import keyword_help as kh
from ...penhan import source_edit as se
from ..case_tabs import same_file
from ..deferred import DeferredEdits
from ..materials_panel import MaterialsPanel
from ..sim_outputs import (
    AngularSection,
    DoseSection,
    EnergySection,
    ExternalSection,
    ImpactSection,
    JobSection,
    Section,
)
from ..sim_panel import SECTION_CODES
from ..sim_physics import EmergingSection, FieldsSection, GeometrySection, MaterialsSection, VarianceSection
from ..sim_widgets import CollapsibleSection, hint
from ..source_panel import SOURCE_CODES, SOURCE_KEYWORDS, SourcePanel

PARTICLE = {0: "radioactive source", 1: "electrons", 2: "photons", 3: "positrons", 4: "protons", 5: "alphas"}


# ---------------------------------------------------------------------------------------------------------------------
# Title and geometry file
# ---------------------------------------------------------------------------------------------------------------------

class TitleSection(Section):
    title = "Title"
    keywords = {"TITLE "}

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 4)
        row = QHBoxLayout()
        row.addWidget(QLabel("Title (TITLE):"))
        self.edit_title = QLineEdit()
        self.edit_title.setMaxLength(65)
        self.edit_title.setPlaceholderText("Title of the job, up to 65 characters")
        self.edit_title.editingFinished.connect(self._commit)
        self.edit_title.textChanged.connect(self._count)
        row.addWidget(self.edit_title, 1)
        self.count = QLabel("0/65")
        self.count.setStyleSheet("color: #777;")
        row.addWidget(self.count)
        lay.addLayout(row)
        lay.addWidget(hint("penhmain writes the title in its dump files and checks it when it resumes (RESUME): "
                           "change it when the problem changes."))

    def refresh(self) -> None:
        ln = self.doc.first("TITLE") if self.doc is not None else None
        text = ln.text.rstrip() if ln is not None else ""
        if not (self.edit_title.hasFocus() and self.edit_title.isModified()):
            self.edit_title.setText(text)
            self.edit_title.setModified(False)

    def _count(self, text: str) -> None:
        self.count.setText(f"{len(text)}/65")

    def _commit(self) -> None:
        if not self.edit_title.isModified():
            return
        self.edit_title.setModified(False)
        text = self.edit_title.text().rstrip()
        self.edit("Title", lambda d: d.set("TITLE", text=text))

    def summary(self) -> str:
        ln = self.doc.first("TITLE") if self.doc is not None else None
        return ln.text.strip() if ln is not None and ln.text.strip() else "no title"


class GeometryFileBox(QWidget):
    """GEOMFN: the geometry of the .in, with what ARGUS knows of it, and the buttons to choose or create it."""

    chooseRequested = Signal()
    newRequested = Signal()
    nameEdited = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 4)
        row = QHBoxLayout()
        row.addWidget(QLabel("Geometry file (GEOMFN):"))
        self.name = QLineEdit()
        self.name.setPlaceholderText("none yet")
        self.name.setToolTip(kh.help_tooltip("GEOMFN"))
        self.name.editingFinished.connect(self._commit)
        row.addWidget(self.name, 1)
        self.btn_choose = QPushButton("Choose…")
        self.btn_choose.setToolTip("Choose the .geo file of the simulation: the .in names it (GEOMFN) and ARGUS shows "
                                   "it, with a material for each material of the geometry")
        self.btn_choose.clicked.connect(self.chooseRequested)
        row.addWidget(self.btn_choose)
        self.btn_new = QPushButton("New geometry…")
        self.btn_new.setToolTip("Create a new geometry for this .in")
        self.btn_new.clicked.connect(self.newRequested)
        row.addWidget(self.btn_new)
        lay.addLayout(row)
        self.state = QLabel()
        self.state.setWordWrap(True)
        self.state.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.state)
        self._shown = ""  # the name in the .in (what the field goes back to)

    def show_state(self, geomfn: str, session, in_folder) -> None:
        self._shown = geomfn
        if not (self.name.hasFocus() and self.name.isModified()):
            self.name.setText(geomfn)
            self.name.setModified(False)
        if not geomfn:
            text = "<span style='color:#b42318'>✖ The .in does not name a geometry yet: choose its .geo file.</span>"
        elif session is not None and session.ok and session.path.name == geomfn and in_folder is not None \
                and not same_file(in_folder / geomfn, session.path):
            text = (f"<span style='color:#b42318'>✖ {html.escape(geomfn)} is not in the folder of the .in "
                    f"({html.escape(str(in_folder))}): penhmain would not find it (“Choose…” copies it there).</span>")
        elif session is not None and session.ok and session.path.name == geomfn:
            g = session.geo
            text = (f"<span style='color:#1a7f37'>✔</span> {html.escape(geomfn)}: "
                    f"{plural(g.nbodys, 'body or module', 'bodies and modules')}, materials "
                    f"{', '.join(map(str, g.materials())) or '—'}.")
        elif session is not None and session.path.name == geomfn:
            text = f"<span style='color:#b42318'>✖ {html.escape(geomfn)} has errors (see “Messages”).</span>"
        elif in_folder is not None and not (in_folder / geomfn).is_file():
            text = (f"<span style='color:#b42318'>✖ {html.escape(geomfn)} is not in the folder of the .in "
                    f"({html.escape(str(in_folder))}): penhmain would not find it.</span>")
        else:
            text = f"{html.escape(geomfn)} (not open)."
        self.state.setText(text)

    def restore(self) -> None:
        """The field back to the name the .in has (what was typed was not accepted)."""
        self.name.setText(self._shown)
        self.name.setModified(False)

    def _commit(self) -> None:
        if self.name.isModified():
            self.name.setModified(False)
            text = self.name.text().strip()
            if not text:
                # A .in cannot go without its geometry: the name it has comes back (until 0.21.0 the field stayed
                # empty while the .in kept its GEOMFN line).
                self.restore()
                return
            self.nameEdited.emit(text)


def source_summary(doc) -> str:
    """«100 MeV protons · pencil beam along +z · from (0, 0, −5) cm»."""
    if doc is None or not (doc.model.ok or doc.model.source_read):
        return ""
    src = doc.model.source
    if src.from_psf:
        return f"phase-space files: {', '.join(src.psf)}"
    if src.radioactive:
        what = f"radioactive source ({src.nuclide or 'no nuclide file'})"
    else:
        if src.spectrum:
            energy = f"spectrum up to {fmt_energy(max(e for e, _ in src.spectrum), 4)}"
        elif src.lines:
            energy = f"{plural(len(src.lines), 'line')} up to {fmt_energy(max(e for e, _ in src.lines), 4)}"
        else:
            energy = fmt_energy(src.energy, 4) if src.energy > 0 else "no energy"
        what = f"{energy} {PARTICLE.get(src.kparp, '?')}"
    kind, info = se.emission_kind(src)
    if kind == "pencil":
        beam = f"pencil beam (θ {info['theta']:g}°, φ {info['phi']:g}°)"
        if abs(info["theta"]) < 1e-9:
            beam = "pencil beam along +z"
    elif kind == "isotropic":
        beam = "isotropic"
    elif kind == "cone":
        beam = f"cone of {info['alpha']:g}°"
    else:
        beam = "rectangular beam"
    pos = ", ".join(f"{v:g}" for v in src.position)
    where = f"box {' × '.join(f'{v:g}' for v in src.box)} cm at ({pos})" if src.extended else f"from ({pos}) cm"
    return f"{what} · {beam} · {where}"


# ---------------------------------------------------------------------------------------------------------------------
# All the sections
# ---------------------------------------------------------------------------------------------------------------------

def section_diagnostics(diags, doc, keywords: set[str], codes: set[int]) -> list:
    """The messages of the .in about one section: by their IRETRN code or by the keyword of their line."""
    if doc is None:
        return []
    kws = {k.strip() for k in keywords}
    out = []
    for d in diags:
        if d.file is not None and (doc.path is None or str(d.file) != str(doc.path)):
            continue  # (those of the geometry, or of a .in that is not saved)
        ln = doc.lines[d.line] if d.line is not None and 0 <= d.line < len(doc.lines) else None
        if (d.code is not None and d.code in codes) or (ln is not None and ln.kw.strip() in kws):
            out.append(d)
    return out


class _Entry:
    """A section of the tab: its frame, the forms in it and how to refresh them."""

    def __init__(self, key: str, frame: CollapsibleSection, sections: list, keywords: set[str], codes: set[int],
                 summary: Callable[[], str]):
        self.key = key
        self.frame = frame
        self.sections = sections  # the Section widgets in it (they follow ``ok``)
        self.keywords = keywords
        self.codes = codes
        self.summary = summary


class SectionsPanel(QWidget):
    """The sections of the .in, folded with their summary (see the module)."""

    sectionChosen = Signal(str)  # a section was opened or its form got the focus (its key)
    highlightChanged = Signal(object)  # bodies to highlight in the views
    bodySelected = Signal(int)
    editFailed = Signal(str)

    def __init__(self, host, settings, parent=None):
        super().__init__(parent)
        self.host = host
        self.settings = settings
        self.ctrl = None
        self.session = None
        self._diags: list = []
        self._deferred = DeferredEdits()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        self.entries: list[_Entry] = []
        self.by_key: dict[str, _Entry] = {}

        # The forms of the panels of the Geometry tab, new instances.
        self.title = TitleSection()
        self.source = SourcePanel()
        source_content = self.source.takeWidget()
        self.materials = MaterialsPanel()
        self.mat_params = MaterialsSection()
        self.geometry_file = GeometryFileBox()
        self.geometry = GeometrySection()
        self.fields = FieldsSection()
        self.variance = VarianceSection()
        self.emerging = EmergingSection()
        self.impact = ImpactSection()
        self.angular = AngularSection()
        self.energy = EnergySection()
        self.dose = DoseSection()
        self.external = ExternalSection()
        self.job = JobSection()

        def box(*widgets) -> QWidget:
            w = QWidget()
            bl = QVBoxLayout(w)
            bl.setContentsMargins(0, 0, 0, 0)
            bl.setSpacing(4)
            for x in widgets:
                bl.addWidget(x)
            return w

        def codes(*sections) -> set[int]:
            out: set[int] = set()
            for s in sections:
                out |= SECTION_CODES.get(type(s).__name__, set())
            return out

        spec = [
            ("title", self.title, [self.title], self.title.summary),
            ("source", source_content, [], lambda: source_summary(self._doc())),
            ("materials", box(self.materials, self.mat_params), [self.mat_params], self.mat_params.summary),
            ("geometry", box(self.geometry_file, self.geometry), [self.geometry], self.geometry.summary),
            ("fields", self.fields, [self.fields], self.fields.summary),
            ("variance", self.variance, [self.variance], self.variance.summary),
            ("emerging", self.emerging, [self.emerging], self.emerging.summary),
            ("impact", self.impact, [self.impact], self.impact.summary),
            ("angular", self.angular, [self.angular], self.angular.summary),
            ("energy", self.energy, [self.energy], self.energy.summary),
            ("dose", self.dose, [self.dose], self.dose.summary),
            ("external", self.external, [self.external], self.external.summary),
            ("job", self.job, [self.job], self.job.summary),
        ]
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.RichText)
        self.status.setVisible(False)
        lay.addWidget(self.status)  # (above the sections: after the last one it was out of sight)
        for key, content, sections, summary in spec:
            if key == "source":
                sec = kh.SECTION_BY_KEY["source"]
                title = "Source definition and input phase-space files"
                keywords = set(SOURCE_KEYWORDS)
                cds = set(SOURCE_CODES)
            else:
                sec = kh.SECTION_BY_KEY[key]
                title = sec.title
                keywords = {k.ljust(6) for k in sec.keywords}
                cds = codes(*sections)
            setting = f"intab/expanded/{key}"
            expanded = str(settings.value(setting, "true" if key == "title" else "false")).lower() == "true"
            frame = CollapsibleSection(title, content, expanded)
            frame.button.setToolTip(", ".join(k.strip() for k in sorted(keywords, key=lambda k: kh_order(k))))
            frame.toggled.connect(lambda on, key=key, setting=setting: self._on_toggle(key, setting, on))
            for s in sections:
                s.apply.connect(self._apply)
                s.highlight.connect(self.highlightChanged)
                if hasattr(s, "bodySelected"):
                    s.bodySelected.connect(self.bodySelected)
            entry = _Entry(key, frame, sections, keywords, cds, summary)
            self.entries.append(entry)
            self.by_key[key] = entry
            lay.addWidget(frame)
        lay.addStretch(1)
        self.title.highlight.connect(self.highlightChanged)

    # -- context -------------------------------------------------------------------------------------------------------
    def _doc(self):
        return self.ctrl.doc if self.ctrl is not None else None

    @property
    def geo(self):
        s = self.session
        return s.geo if s is not None and s.ok else None

    def folder(self):
        if self.ctrl is not None and self.ctrl.folder is not None:
            return self.ctrl.folder
        return self.session.path.parent if self.session is not None else None

    def set_context(self, ctrl, session) -> None:
        self.ctrl = ctrl
        self.session = session
        self.source.set_context(ctrl, session)
        self._materials_context()
        self.refresh(source=False)

    def _materials_context(self) -> None:
        h = self.host
        self.materials.visibility = dict(h.materials.visibility)
        self.materials.set_context(self.ctrl, self.session, h.material_colors, keep_visibility=True,
                                   defaults=h._default_colors(self.session))

    def refresh(self, source: bool = True) -> None:
        doc = self._doc()
        has = doc is not None
        ok = has and doc.model.ok
        folder = self.folder()
        if source:
            self.source.refresh()
            self.materials.refresh()
        for e in self.entries:
            e.frame.setVisible(has)
            for s in e.sections:
                if s is self.title:
                    s.set_context(doc, self.geo, folder)
                else:
                    # A form that needs the whole .in read is shown (and enabled) only when penhmain reads it. Only
                    # the form: the head of its section still folds and unfolds, and what does not depend on that
                    # (the geometry file, with “Choose…” and “New geometry…”, and the table of materials, with
                    # “＋ Material”) stays usable. Until 0.21.0 the whole section was disabled, so a .in started from
                    # scratch could not get its geometry from the Geometry section, which said to choose it there.
                    s.set_context(doc if ok else None, self.geo, folder)
                    s.setEnabled(ok)
            e.frame.set_summary(e.summary() if has else "")
        self.geometry_file.show_state((doc.model.geomfn or self._geomfn_line(doc)) if has else "", self.session,
                                      self.ctrl.folder if self.ctrl is not None else None)
        self.status.setText(self._unread_text(doc) if has and not ok else "")
        self.status.setVisible(has and not ok)
        self._update_status()

    @staticmethod
    def _unread_text(doc) -> str:
        """Why the forms of some sections are empty: what stops penhmain, and where. A .in that only lacks its
        geometry or its materials (one just started) is not wrong, it is unfinished: it says what to do next."""
        first = next((d for d in doc.diagnostics if d.severity == Severity.ERROR), None)
        unfinished = first is not None and first.code == 3013 and not doc.find("MFNAME")
        if unfinished and doc.first("GEOMFN") is None:
            return ("<span style='color:#9a6700'>○ This .in has no geometry or materials yet: choose its geometry "
                    "(step 1 of the checklist, or the Geometry section) and ARGUS adds a material for each material of "
                    "the geometry. The other sections can be filled in then; the title and the source, already.</span>")
        if unfinished:
            return ("<span style='color:#9a6700'>○ This .in has no materials yet (MFNAME): add them in the Materials "
                    "section. The sections after it can be filled in then.</span>")
        where = f" at line {first.line + 1}" if first is not None and first.line is not None else ""
        why = f": {html.escape(first.message)}" if first is not None else ""
        return (f"<span style='color:#b42318'>✖ penhmain stops{where}{why} The sections it does not reach are shown "
                "when that is fixed, here or with “Edit the text”.</span>")

    @staticmethod
    def _geomfn_line(doc) -> str:
        ln = doc.first("GEOMFN") if doc is not None else None
        return ln.text.strip() if ln is not None else ""

    def set_diagnostics(self, diags) -> None:
        self._diags = list(diags)
        self.source.set_diagnostics(diags)
        self._update_status()

    def _update_status(self) -> None:
        doc = self._doc()
        for e in self.entries:
            mine = section_diagnostics(self._diags, doc, e.keywords, e.codes)
            worst = max((d.severity for d in mine), default=None)
            if worst is None:
                e.frame.set_status(None)
            elif worst < Severity.WARNING:
                e.frame.set_status(Severity.INFO, "\n".join(d.message for d in mine))
            else:
                e.frame.set_status(worst, "\n".join(("✖ " if d.severity == Severity.ERROR else "⚠ ") + d.message
                                                    for d in mine if d.severity >= Severity.WARNING))

    def problems(self, key: str) -> list:
        e = self.by_key[key]
        return section_diagnostics(self._diags, self._doc(), e.keywords, e.codes)

    # -- changes -------------------------------------------------------------------------------------------------------
    def _apply(self, text: str, fn) -> None:
        ctrl = self.ctrl
        if ctrl is None:
            return

        def run():
            # (Also if the window shows another .in by now: while the tab is not shown, its forms keep the .in they
            # had, which may have been closed. Found by the random-action test of the thirteenth review.)
            if self.ctrl is not ctrl or getattr(self.host, "input", ctrl) is not ctrl:
                return
            try:
                ctrl.edit(text, fn)
            except ValueError as exc:
                self.refresh()
                self.status.setText(f"<span style='color:#b42318'>✖ {html.escape(str(exc))}</span>")
                self.status.setVisible(True)
                self.editFailed.emit(str(exc))

        self._deferred.defer(run)

    def flush_pending(self) -> None:
        self._deferred.flush()
        self.source.flush_pending()
        self.materials.flush_pending()

    # -- sections ------------------------------------------------------------------------------------------------------
    def _on_toggle(self, key: str, setting: str, on: bool) -> None:
        self.settings.setValue(setting, "true" if on else "false")
        if on:
            self.sectionChosen.emit(key)

    def open_section(self, key: str) -> CollapsibleSection | None:
        e = self.by_key.get(key)
        if e is None:
            return None
        if not e.frame.is_expanded():
            e.frame.set_expanded(True)
        return e.frame

    def expand_all(self, on: bool) -> None:
        for e in self.entries:
            e.frame.set_expanded(on)

    def entry_of(self, widget) -> str | None:
        """The section that contains ``widget`` (for the help when a field gets the focus)."""
        w = widget
        while w is not None:
            for e in self.entries:
                if w is e.frame:
                    return e.key
            w = w.parentWidget()
        return None


def kh_order(keyword: str) -> int:
    from ...penhan.keywords import ORDER

    return ORDER.get(keyword.ljust(6), 999)
