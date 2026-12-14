"""The checklist of the “.in” tab: what a .in needs, step by step, and what is missing (PenGUIn's way of preparing a
simulation, said in words: the geometry, the materials, the source, the outputs, the job, the folder and the run).

``checklist`` is a pure function (the steps and their state); ``ChecklistBox`` shows them, each with the buttons that
do what is missing and a click that opens its section.
"""

from __future__ import annotations

import html
from dataclasses import dataclass, field

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget

from ...core.diagnostics import Severity
from ...core.numfmt import fmt_count, plural
from ...penhan import sections as sc

DONE, TODO, ERROR, OPTIONAL, WARNING = "done", "todo", "error", "optional", "warning"
MARK = {DONE: ("✔", "#1a7f37"), TODO: ("○", "#9a6700"), ERROR: ("✖", "#b42318"), OPTIONAL: ("○", "#6b7280"),
        WARNING: ("⚠", "#9a6700")}


@dataclass
class Step:
    key: str
    title: str
    state: str
    text: str
    section: str  # the section of the .in it is about (to open it)
    actions: list[tuple[str, str]] = field(default_factory=list)  # (label of the button, action)

    @property
    def pending(self) -> bool:
        return self.state in (TODO, ERROR)


def _same(a, b) -> bool:
    from ..case_tabs import same_file

    return same_file(a, b)


def _duration(seconds: float) -> str:
    if seconds >= 1e9 - 1:
        return "no time limit"
    for unit, f in (("weeks", 604800.0), ("days", 86400.0), ("h", 3600.0), ("min", 60.0)):
        if seconds >= f:
            return f"{seconds / f:.3g} {unit}"
    return f"{seconds:g} s"


def checklist(ctrl, session, rows, diags, *, source_text: str = "", unknown=()) -> list[Step]:
    """The steps of a .in (``rows``: ``materials_table`` of the case; ``diags``: all the messages of the case;
    ``unknown``: the materials whose composition ARGUS does not know, ``materials.unidentified``)."""
    if ctrl is None:
        return []
    doc = ctrl.doc
    model = doc.model
    steps: list[Step] = []
    in_errors = [d for d in diags if d.severity == Severity.ERROR
                 and (d.file is None or (doc.path is not None and str(d.file) == str(doc.path)))]

    # 1. The geometry.
    ln = doc.first("GEOMFN")
    geomfn = model.geomfn or (ln.text.strip() if ln is not None else "")
    acts = [("Choose a geometry file…", "choose_geometry"), ("New geometry…", "new_geometry")]
    if not geomfn:
        steps.append(Step("geometry", "Geometry (GEOMFN)", ERROR,
                          "The .in does not name its geometry yet: choose the .geo file of the simulation (or create "
                          "one).", "geometry", acts))
    elif session is not None and session.ok and session.path.name == geomfn and ctrl.folder is not None \
            and not _same(ctrl.folder / geomfn, session.path):
        steps.append(Step("geometry", "Geometry (GEOMFN)", ERROR,
                          f"{geomfn} is not in the folder of the .in ({ctrl.folder}): penhmain would not find it.",
                          "geometry", [("Copy it there", "copy_geometry")]))
    elif session is not None and session.ok and session.path.name == geomfn:
        g = session.geo
        steps.append(Step("geometry", "Geometry (GEOMFN)", DONE,
                          f"{geomfn}: {plural(g.nbodys, 'body or module', 'bodies and modules')}.", "geometry",
                          []))
    elif session is not None and session.path.name == geomfn:
        steps.append(Step("geometry", "Geometry (GEOMFN)", ERROR, f"{geomfn} has errors: see “Messages”.",
                          "geometry", [("Choose a geometry file…", "choose_geometry")]))
    else:
        folder = ctrl.folder
        where = "the folder of the .in" if folder is not None else "the folder where the .in will be saved"
        steps.append(Step("geometry", "Geometry (GEOMFN)", ERROR,
                          f"The .in names {geomfn}, but it is not open (it must be in {where}).", "geometry",
                          [("Choose a geometry file…", "choose_geometry")]))

    # 2. The materials.
    declared = [r for r in rows if r.declared]
    undeclared = [r for r in rows if not r.declared and r.used]
    missing = [r for r in declared if not r.exists and r.fname]
    broken = [r for r in declared if any(p.error for p in r.problems)]
    if not declared:
        text = ("No material yet (MFNAME): they are added when the geometry is chosen, one for each material of the "
                "geometry." if not geomfn else "No material (MFNAME): add one for each material of the geometry.")
        steps.append(Step("materials", "Materials (MFNAME)", ERROR, text, "materials",
                          [("＋ Material", "add_material")] if geomfn else []))
    elif undeclared:
        steps.append(Step("materials", "Materials (MFNAME)", ERROR,
                          "The geometry uses material " + ", ".join(str(r.number) for r in undeclared)
                          + ", which the .in does not declare (MFNAME).", "materials",
                          [("Add the missing materials", "complete_geometry")]))
    elif unknown:
        names = ", ".join(r.fname or f"material {r.number}" for r in unknown[:4]) + (" …" if len(unknown) > 4 else "")
        steps.append(Step("materials", "Materials (MFNAME)", TODO,
                          f"Say what {names} {'is' if len(unknown) == 1 else 'are'} made of (from the PENELOPE list "
                          "or a composition of your own), so that penhmat can generate the .mat files, or use the .mat "
                          "files you already have.", "materials",
                          [("Assign materials…", "assign_materials"), ("Use my .mat files…", "existing_mats")]))
    elif missing and ctrl.folder is not None:
        names = ", ".join(r.fname for r in missing[:4]) + (" …" if len(missing) > 4 else "")
        steps.append(Step("materials", "Materials (MFNAME)", TODO,
                          f"{plural(len(missing), '.mat file')} to generate with penhmat, or to take from the .mat "
                          f"files you already have: {names}.", "materials",
                          [("Generate .mat and ENDF files…", "generate_mats"), ("Use my .mat files…",
                                                                                "existing_mats")]))
    elif broken:
        steps.append(Step("materials", "Materials (MFNAME)", ERROR,
                          f"Problems with {', '.join(r.fname for r in broken[:3])}: see the Materials section.",
                          "materials", []))
    else:
        names = ", ".join(f"{r.number}: {r.fname}" for r in declared[:4]) + (" …" if len(declared) > 4 else "")
        state = DONE if ctrl.folder is not None else TODO
        text = names + ("." if ctrl.folder is not None else " (whether the .mat files exist is known when the .in is "
                                                             "saved).")
        steps.append(Step("materials", "Materials (MFNAME)", state, text, "materials", []))

    # 3. The source.
    src_errors = [d for d in in_errors if d.code is not None and 3002 <= d.code <= 3011
                  or (d.line is not None and 0 <= d.line < len(doc.lines) and doc.lines[d.line].kw.strip()
                      in {"SKPAR", "SRNUCL", "SENERG", "SPECTR", "SLINES", "SGPOL", "SPOSIT", "SBOX", "SBODY",
                          "SCONE", "SRECTA", "IPSFN", "IPSPLI", "WGTWIN", "EPMAX"})]
    if src_errors:
        steps.append(Step("source", "Source", ERROR, src_errors[0].message, "source", []))
    else:
        steps.append(Step("source", "Source", DONE if source_text else TODO, source_text or "Define the source.",
                          "source", []))

    # 4. What penhmain scores (optional).
    outs = []
    grid = sc.dose_grid(doc)
    if grid.kind != "none":
        outs.append(f"dose {sc.grid_text(grid)}")
    for name, n in (("impact detector", len(sc.impact_detectors(doc))), ("angular detector",
                                                                          len(sc.angular_detectors(doc))),
                    ("energy-deposition detector", len(sc.energy_detectors(doc)))):
        if n:
            outs.append(plural(n, name))
    if outs:
        steps.append(Step("outputs", "What penhmain scores", DONE, "; ".join(outs) + ".", "dose",
                          [("Choose the outputs…", "outputs")]))
    else:
        steps.append(Step("outputs", "What penhmain scores", OPTIONAL,
                          "Only the global results (energy deposited in each body, emerging particles): add a dose "
                          "grid or detectors if you need them.", "dose", [("Choose the outputs…", "outputs")]))

    # 5. The job.
    nsimsh = sc.value(doc, "NSIMSH")
    time = sc.value(doc, "TIME")
    dumpp = sc.value(doc, "DUMPP")
    n = float(nsimsh[0]) if nsimsh else 2e9
    t = float(time[0]) if time else 2e9
    # («Primary particles», as in the Job section and in penhmain-res.dat; «showers» are those viewed in 3D.)
    what = "decays" if model.source.radioactive and not model.source.from_psf else "primary particles"
    text = f"{fmt_count(n)} {what}, {_duration(t)}"
    if dumpp is None or float(dumpp[0]) > 600:
        steps.append(Step("job", "Job", WARNING, text + "; penhmain reports its progress "
                          + ("once a day" if dumpp is None else f"every {_duration(float(dumpp[0]))}")
                          + " (DUMPP): with 60 s the Terminal of ARGUS shows the time left sooner.", "job",
                          [("Report every 60 s", "dumpp60")]))
    else:
        steps.append(Step("job", "Job", DONE, text + f"; results every {_duration(max(30.0, float(dumpp[0])))}.",
                          "job", []))

    # 6. Saved, in the folder of the simulation.
    if ctrl.path is None or ctrl.is_new:
        steps.append(Step("save", "Folder of the simulation", TODO,
                          "Not saved yet: save the .in in the folder where penhmain will run (with its geometry and "
                          "its .mat files).", "title", [("Save as…", "save_as")]))
    elif ctrl.dirty:
        steps.append(Step("save", "Folder of the simulation", TODO, f"{ctrl.name} has changes that are not saved.",
                          "title", [("Save", "save")]))
    else:
        steps.append(Step("save", "Folder of the simulation", DONE, f"{ctrl.name} in {ctrl.folder}.", "title",
                          [("Open folder", "open_folder"), ("Prepare simulation folder…", "prepare")]))

    # 7. Check and run.
    if in_errors:
        d = in_errors[0]
        where = f"line {d.line + 1}: " if d.line is not None else ""
        steps.append(Step("run", "Check and run", ERROR, f"penhmain would stop — {where}{d.message}", "",
                          [("Go to the line", "goto_error"), ("Check input", "check")]))
    else:
        warns = [d for d in diags if d.severity == Severity.WARNING]
        extra = f" ({plural(len(warns), 'warning')}: see “Messages”)" if warns else ""
        steps.append(Step("run", "Check and run", DONE, "penhmain reads the whole .in" + extra + ".", "",
                          [("Check input", "check"), ("Run penhmain…", "run")]))
    return steps


class ChecklistBox(QFrame):
    """The steps, folded to one line when everything is done."""

    actionRequested = Signal(str)  # the action of a button
    sectionRequested = Signal(str)  # a step was clicked: its section

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setObjectName("checklist")
        self.setStyleSheet("#checklist { background: #f6f8fb; border: 1px solid #d5dbe3; border-radius: 4px; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 6)
        lay.setSpacing(2)
        head = QHBoxLayout()
        self.toggle = QToolButton()
        self.toggle.setCheckable(True)
        self.toggle.setChecked(True)
        self.toggle.setAutoRaise(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        f = self.toggle.font()
        f.setBold(True)
        self.toggle.setFont(f)
        self.toggle.toggled.connect(self._on_toggle)
        head.addWidget(self.toggle)
        head.addStretch(1)
        lay.addLayout(head)
        self.body = QWidget()
        self.rows = QVBoxLayout(self.body)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(3)
        lay.addWidget(self.body)
        self.steps: list[Step] = []
        self.buttons: dict[str, QPushButton] = {}
        self._on_toggle(True)

    def _on_toggle(self, on: bool) -> None:
        self.toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self.body.setVisible(on)

    def set_open(self, on: bool) -> None:
        self.toggle.setChecked(on)

    def set_steps(self, steps: list[Step]) -> None:
        sig = [(s.key, s.state, s.text, tuple(s.actions)) for s in steps]
        if sig == getattr(self, "_sig", None):
            return  # (nothing changed: no flicker)
        self._sig = sig
        self.steps = steps
        while self.rows.count():
            item = self.rows.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()  # (deleteLater waits for the event loop: meanwhile it would still be drawn)
                w.setParent(None)
                w.deleteLater()
        self.buttons = {}
        pending = [s for s in steps if s.pending]
        if not steps:
            self.toggle.setText("Checklist")
        elif pending:
            self.toggle.setText(f"Checklist · {plural(len(pending), 'thing')} to do")
        else:
            self.toggle.setText("Checklist · ready to run ✔")
        for i, s in enumerate(steps, start=1):
            self.rows.addWidget(self._row(i, s))

    def _row(self, i: int, s: Step) -> QWidget:
        w = QWidget()
        rl = QHBoxLayout(w)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        mark, color = MARK[s.state]
        lab = QLabel(f"<span style='color:{color}; font-weight:bold'>{mark}</span> <b>{i}. {html.escape(s.title)}"
                     f"</b> — {html.escape(s.text)}")
        lab.setWordWrap(True)
        lab.setTextFormat(Qt.TextFormat.RichText)
        if s.section:
            lab.setCursor(Qt.CursorShape.PointingHandCursor)
            lab.setToolTip("Open its section")
            lab.mousePressEvent = lambda e, key=s.section: self.sectionRequested.emit(key)
        rl.addWidget(lab, 1)
        for label, action in s.actions:
            b = QPushButton(label)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, a=action: self.actionRequested.emit(a))
            rl.addWidget(b, 0, Qt.AlignmentFlag.AlignTop)
            self.buttons[action] = b
        return w
