"""Diálogo «Resultados que pedir a penhmain» (0.13.0): cada resultado con su casilla y, al marcarlo, su editor.

Por objetivos del investigador (la dosis, lo que entra en un cuerpo, la energía depositada, lo que sale…): marcar
uno lo pide en el .in con valores razonables y enseña debajo su editor (la matriz de vóxeles con su tamaño, las
ventanas de energía y los intervalos de los detectores, los cuerpos…), el mismo que en el panel «Simulación»;
desmarcarlo quita del .in sus líneas. Cada cambio es un paso de deshacer del .in y se ve enseguida en el corte y en
3D (la matriz de dosis se mueve y se estira allí con el ratón). No es modal: se puede dejar abierto mientras se
mira la geometría.
"""

from __future__ import annotations

import html
from dataclasses import dataclass

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core.numfmt import fmt_int, plural
from ..penhan import goals as gl
from ..penhan import sections as sc
from .deferred import DeferredEdits
from .screen_fit import fit_to_screen
from .sim_outputs import AngularSection, DoseSection, EnergySection, ImpactSection, Section
from .sim_physics import EmergingSection
from .sim_widgets import NameEdit, row
from .source_panel import NumberEdit

OK_COLOR = "#1a7f37"
WARN_COLOR = "#9a6700"
BAD_COLOR = "#b42318"


def matter_bounds(session):
    """Caja de lo que tiene material (sin el vacío de alrededor), como «Ajustar a la geometría» del panel
    «Simulación»; si no se puede saber, la de la escena."""
    import numpy as np

    from ..render.raytrace import RayTracer
    from ..render.scene3d import matter_bounds as traced

    lo, hi = session.bounds
    try:
        tracer = RayTracer(session.geo)
        vb = traced(tracer, lo, hi, tracer.default_visibility())
    except Exception:  # noqa: BLE001 - sin trazador: la caja de la escena
        vb = None
    if vb is None:
        return lo, hi
    vlo, vhi = (np.asarray(v, dtype=float) for v in vb)
    return (vlo, vhi) if np.all(np.isfinite(vlo)) and np.all(np.isfinite(vhi)) else (lo, hi)


# ---------------------------------------------------------------------------------------------------------------------
# Editores pequeños (lo que no tiene sección propia en el panel)
# ---------------------------------------------------------------------------------------------------------------------

class FollowSection(Section):
    """Cada cuánto escribe penhmain los resultados y el volcado (DUMPP, DUMPTO)."""

    title = "Follow the simulation"
    keywords = {"DUMPTO", "DUMPP "}

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 4)
        self.every = NumberEdit(minimum=0.0, width=80, allow_empty=True,
                                tooltip="DUMPP: dumping period; penhmain writes the results and the dump file "
                                        "every DUMPP seconds (from 30 s to one day; 0 or empty: do not follow "
                                        "the simulation)")
        # 0 o vacío: como desmarcar la tarjeta (duodécima revisión: vacío era «no es un número» y 0 dejaba DUMPTO).
        self.every.valueEdited.connect(lambda v: self.edit("Dumping period", lambda d: sc.set_value(
            d, "DUMPP", [v])) if v else self._unfollow())
        self.every.cleared.connect(self._unfollow)
        self.dump = NameEdit("dump.dmp")
        self.dump.nameEdited.connect(lambda t: self.edit("Dump file",
                                                         lambda d: sc.set_text(d, "DUMPTO", t)))
        lay.addWidget(row("Every", self.every, "s, dump file", self.dump))

    def _unfollow(self) -> None:
        self.edit("Remove: Follow the simulation while it runs", gl.unfollow)

    def refresh(self) -> None:
        doc = self.doc
        if doc is None:
            return
        v = sc.value(doc, "DUMPP")
        self.every.set_value(float(v[0]) if v else None)
        self.dump.set_name(sc.text(doc, "DUMPTO") or "")


# ---------------------------------------------------------------------------------------------------------------------
# Los resultados que se pueden pedir
# ---------------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Card:
    key: str
    title: str
    files: str
    body: bool = False  # para pedirlo hay que elegir un cuerpo
    always: bool = False  # penhmain siempre lo escribe (solo se ajusta)


CARDS = [
    Card("dosis", "Absorbed dose: voxel grid",
         "3d-dose-map.dat, depth-dose.dat and the profiles (box GRIDX, GRIDY, GRIDZ); 2d-dose-map.dat "
         "(cylinder GRIDZ and GRIDR) or radial-dose.dat (sphere GRIDR). Shown in the slice and in 3D, where it "
         "can be moved and stretched with the mouse."),
    Card("impacto", "What enters a body: spectrum, fluence and phase-space file",
         "spc-impdet-##.dat (energy of what enters), fln-impdet-##.dat (fluence, IDCUT = 2) and psf-impdet.dat "
         "(phase-space file, IPSF = 1, in only one detector): impact detectors IMPDET with their bodies.",
         body=True),
    Card("deposito", "Energy deposited in a body (pulse height)",
         "spc-enddet-##.dat: the energy that each shower deposits in the body, like a real detector (ENDETC, EDBODY).",
         body=True),
    Card("angular", "What leaves in a direction (angular detectors)",
         "spc-angdet-##.dat: spectrum of what leaves the geometry within a (θ, φ) window (ANGDET, ADENER)."),
    Card("salen", "What leaves the geometry: energies and angles",
         "energy-up.dat, energy-down.dat and polar-angle-*.dat (NBE, NBANGL): penhmain always writes them; angle.dat "
         "(θ and φ), only with more than one φ bin.",
         always=True),
    Card("seguir", "Follow the simulation while it runs",
         "All the results and a dump file every DUMPP seconds: ARGUS shows them as they are written and, if the "
         "simulation is interrupted, it can be resumed (RESUME; not with an impact detector that writes a phase-space "
         "file, IPSF 1)."),
]  # (las lluvias para verlas en 3D se eligen al ejecutar: «Lluvias», de 1 a 1000)
CARDS_BY_KEY = {c.key: c for c in CARDS}


def resume_note(doc, folder) -> str:
    """Con RESUME y un volcado que penhmain va a seguir, lo que se elige aquí no cuenta: penhmain toma del volcado las
    rejillas, los intervalos y los detectores de los resultados (HENANR, IMDETR, ANDETR, ENDETR y DOSER). Se dice, y
    qué no coincide (lo mismo que los mensajes: ``resume.resume_outcome``)."""
    from ..penhan import resume as rs

    out = rs.resume_outcome(doc, folder)
    if out is None or not out.follows:
        return ""  # penhmain empieza de cero (o se detiene: lo dice el panel de mensajes)
    name = html.escape(out.shown)
    lead = (f"Resuming the simulation of {name} (RESUME)" if out.action == rs.CONTINUE else
            f"The simulation of {name} is already finished (RESUME): penhmain will not simulate any further and")
    text = (f"{lead}: penhmain continues with the outputs requested then, with their grids, bins and detectors, "
            "not with the ones here. For changes to the outputs to count (those of “Follow the simulation while "
            "it runs” do count), remove RESUME (“Simulation” panel, “Job properties” section) and start from scratch."
            if out.action == rs.CONTINUE else
            f"{lead} will rewrite the outputs requested then, with their grids, bins and detectors; "
            "what you choose here does not count. For it to count, remove RESUME (“Simulation” panel, “Job properties” "
            "section) and start from scratch.")
    if out.tallies:
        text += " Differences: " + html.escape("; ".join(out.tallies)) + "."
    return f"<span style='color:{WARN_COLOR}'>{text}</span>"


def present(doc, key: str) -> str:
    """Lo que el .in ya pide de ese resultado («» si nada)."""
    if key == "dosis":
        g = sc.dose_grid(doc)
        if g.kind == "none":
            return ""
        if g.kind == "invalid":
            return "GRID lines that penhmain does not accept"
        n = sc.dose_grid_cells(g)
        if g.kind == "cylinder":  # anillos × capas en z: celdas, no anillos
            return f"cylinder, {fmt_int(g.r[1])} × {fmt_int(g.z[2])} = {plural(n, 'cell')}"
        what, cell = {"box": ("box", "voxel"), "sphere": ("sphere", "shell")}[g.kind]
        return f"{what}, {plural(n, cell)}"
    if key == "impacto":
        dets = sc.impact_detectors(doc)
        return plural(len(dets), "detector") if dets else ""
    if key == "deposito":
        dets = sc.energy_detectors(doc)
        return plural(len(dets), "detector") if dets else ""
    if key == "angular":
        dets = sc.angular_detectors(doc)
        return plural(len(dets), "detector") if dets else ""
    if key == "salen":
        return "always"
    if key == "seguir":
        return gl.status(doc, "seguir")
    raise KeyError(key)


def add(doc, key: str, *, geo=None, bounds=None, kb: int | None = None) -> str:
    """Lo pide en el .in con valores razonables. Devuelve qué se ha hecho."""
    if key == "dosis":
        return gl.apply(doc, "dosis-caja", geo=geo, bounds=bounds)
    if key == "impacto":
        return gl.apply(doc, "espectro", geo=geo, kb=kb)
    if key == "deposito":
        return gl.apply(doc, "deposito", geo=geo, kb=kb)
    if key == "angular":
        dets = sc.angular_detectors(doc)
        dets.append(sc.AngularDetector(0.0, 90.0, 0.0, 360.0))
        sc.set_angular_detectors(doc, dets)
        return f"angular detector {len(dets)} (θ from 0 to 90°: the upbound particles)"
    if key == "seguir":
        return gl.apply(doc, key)
    raise KeyError(key)


def remove(doc, key: str) -> None:
    """Quita del .in las líneas de ese resultado."""
    if key == "dosis":
        sc.set_dose_grid(doc, sc.DoseGrid())
    elif key == "impacto":
        sc.set_impact_detectors(doc, [])
    elif key == "deposito":
        sc.set_energy_detectors(doc, [])
    elif key == "angular":
        sc.set_angular_detectors(doc, [])
    elif key == "seguir":
        gl.unfollow(doc)
    else:
        raise KeyError(key)


EDITORS = {"dosis": DoseSection, "impacto": ImpactSection, "deposito": EnergySection, "angular": AngularSection,
           "salen": EmergingSection, "seguir": FollowSection}


class _CardWidget(QFrame):
    toggled = Signal(str, bool)

    def __init__(self, card: Card, bodies: list[tuple[int, str]], parent=None):
        super().__init__(parent)
        self.card = card
        self.setFrameShape(QFrame.Shape.StyledPanel)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(3)
        head = QHBoxLayout()
        self.check = QCheckBox(card.title)
        self.check.setStyleSheet("QCheckBox { font-weight: 600; }")
        if card.always:
            self.check.setChecked(True)
            self.check.setEnabled(False)
        self.check.toggled.connect(lambda on: self.toggled.emit(card.key, on))
        head.addWidget(self.check)
        head.addStretch(1)
        self.state = QLabel("")
        self.state.setTextFormat(Qt.TextFormat.RichText)
        head.addWidget(self.state)
        lay.addLayout(head)
        files = QLabel(html.escape(card.files))
        files.setWordWrap(True)
        files.setStyleSheet("color: #666;")
        lay.addWidget(files)
        self.body_row = None
        if card.body:
            self.body = QComboBox()
            for kb, text in bodies:
                self.body.addItem(text, kb)
            if not bodies:
                self.body.addItem("(no bodies with material)", None)
            self.body.setEnabled(bool(bodies))
            self.body_row = row("With the body:", self.body, "(checking it adds a detector with this body)")
            lay.addWidget(self.body_row)
        self.editor: Section = EDITORS[card.key]()
        lay.addWidget(self.editor)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.RichText)
        self.message.setVisible(False)
        lay.addWidget(self.message)

    def show_message(self, text: str, ok: bool = True) -> None:
        self.message.setText(f"<span style='color:{OK_COLOR if ok else BAD_COLOR}'>{html.escape(text)}</span>")
        self.message.setVisible(bool(text))
        self.message_ok = ok

    message_ok = True
    was_on: bool | None = None  # lo que estaba marcado (un mensaje verde de marcarla no vale si se desmarca sola)


class OutputsDialog(QDialog):
    """Qué resultados pide el .in, con su editor al lado (no modal)."""

    showGridRequested = Signal()  # «Ver en el corte» de la matriz de dosis
    fitGridRequested = Signal()  # «Ajustar a la geometría»

    def __init__(self, parent, ctrl, session=None, bounds=None, undo_action=None):
        """``bounds``: la caja de lo que tiene material (la de la vista 3D), para la matriz de dosis; sin ella, la de
        la escena (que incluye el vacío de alrededor). ``undo_action``: el «Deshacer» de la ventana principal (por
        defecto, el de ``parent``), que deshace a la vez el .geo y el .in que lo sigue y conserva «Rehacer»."""
        super().__init__(parent)
        self.undo_action = undo_action if undo_action is not None else getattr(parent, "act_undo", None)
        self.setWindowTitle("ARGUS · Outputs to request from penhmain")
        self.ctrl = None
        self.session = None
        self.geo = None
        self.bounds = None
        self._deferred = DeferredEdits()
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(0)
        self._refresh_timer.timeout.connect(self.refresh)
        lay = QVBoxLayout(self)
        intro = QLabel("Check what you want penhmain to calculate: it is requested in the .in with reasonable values, "
                       "and its editor appears below to adjust it (the voxel grid and its size, the energy windows, "
                       "the bins, the bodies…). Unchecking it removes it from the .in. Every change can be undone.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.inner = QWidget()
        self.cards_layout = QVBoxLayout(self.inner)
        self.cards_layout.setSpacing(6)
        self.area.setWidget(self.inner)
        lay.addWidget(self.area, 1)
        self.cards: dict[str, _CardWidget] = {}
        bb = QDialogButtonBox()
        self.btn_undo = bb.addButton("Undo", QDialogButtonBox.ButtonRole.ResetRole)
        self.btn_undo.setToolTip("Undoes the last change, like Ctrl+Z in the main window")
        self.btn_undo.clicked.connect(self._undo)
        close = bb.addButton("Close", QDialogButtonBox.ButtonRole.RejectRole)
        close.clicked.connect(self.reject)
        for b in (self.btn_undo, close):
            b.setAutoDefault(False)  # Intro en un campo confirma el campo; no pulsa «Deshacer»
        lay.addWidget(bb)
        if self.undo_action is not None:
            self.undo_action.changed.connect(self._update_undo)
        self.error_note = QLabel("")
        self.error_note.setWordWrap(True)
        self.error_note.setTextFormat(Qt.TextFormat.RichText)
        self.error_note.setVisible(False)
        lay.insertWidget(1, self.error_note)
        self.resume_note = QLabel("")  # con RESUME, penhmain sigue con las rejillas y los intervalos del volcado
        self.resume_note.setWordWrap(True)
        self.resume_note.setTextFormat(Qt.TextFormat.RichText)
        self.resume_note.setVisible(False)
        lay.insertWidget(2, self.resume_note)
        fit_to_screen(self, 820, 820)
        self.set_context(ctrl, session, bounds)

    # -- contexto ------------------------------------------------------------------------------------------------
    def set_context(self, ctrl, session=None, bounds=None) -> None:
        """Otro .in (o la misma con otra geometría): se rehacen las tarjetas."""
        if self.ctrl is not None and self.ctrl is not ctrl:
            try:
                self.ctrl.changed.disconnect(self._doc_changed)
            except (RuntimeError, TypeError):
                pass
        new_ctrl = ctrl is not self.ctrl
        self.ctrl = ctrl
        self.session = session
        self.geo = session.geo if session is not None and session.ok else None
        if bounds is not None:
            self.bounds = bounds
        else:
            self.bounds = matter_bounds(session) if self.geo is not None else None
        if ctrl is not None and new_ctrl:
            ctrl.changed.connect(self._doc_changed)
        self._build_cards()
        self.refresh()

    def _build_cards(self) -> None:
        while self.cards_layout.count():
            it = self.cards_layout.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        self.cards = {}
        bodies = gl.detector_bodies(self.geo)
        for card in CARDS:
            w = _CardWidget(card, bodies)
            w.toggled.connect(self._on_toggle)
            w.editor.apply.connect(lambda text, fn, key=card.key: self._apply(text, fn, key))
            if isinstance(w.editor, DoseSection):
                w.editor.showGridRequested.connect(self.showGridRequested)
                w.editor.fitRequested.connect(self.fitGridRequested)
            self.cards_layout.addWidget(w)
            self.cards[card.key] = w
        self.cards_layout.addStretch(1)
        for b in self.inner.findChildren(QPushButton):
            b.setAutoDefault(False)

    def _doc_changed(self) -> None:
        self._refresh_timer.start()

    def refresh(self) -> None:
        ctrl = self.ctrl
        if ctrl is None:
            return
        doc = ctrl.doc
        ok = doc.model.ok
        folder = ctrl.folder
        self.error_note.setVisible(not ok)
        if not ok:
            self.error_note.setText(f"<span style='color:{BAD_COLOR}'>The .in has reading errors (listed in the "
                                    "“Messages” panel): correct them to choose the outputs here.</span>")
        note = resume_note(doc, folder) if ok else ""
        self.resume_note.setText(note)
        self.resume_note.setVisible(bool(note))
        for key, w in self.cards.items():
            card = w.card
            st = present(doc, key) if ok else ""
            w.check.blockSignals(True)
            w.check.setChecked(bool(st) or card.always)
            w.check.setEnabled(ok and not card.always)
            w.check.blockSignals(False)
            if key == "dosis" and not st and self.bounds is None:
                w.state.setText("<span style='color:#666'>the geometry is needed</span>")
                w.check.setEnabled(False)
            else:
                w.state.setText(f"<span style='color:{OK_COLOR}'>{html.escape(st)}</span>" if st and not card.always
                                else "")
            on = bool(st) or card.always
            if w.was_on is not None and on != w.was_on and w.message_ok:
                w.show_message("")  # «resultados cada 60 s» de cuando se marcó, y ahora no lo está (o al revés)
            w.was_on = on
            w.editor.setVisible(on and ok)
            if w.body_row is not None:
                w.body_row.setVisible(not st and ok)
            if on and ok:
                w.editor.set_context(doc, self.geo, folder)
        self._update_undo()

    def _update_undo(self) -> None:
        try:
            if self.undo_action is not None:
                self.btn_undo.setEnabled(self.undo_action.isEnabled())
            elif self.ctrl is not None:
                self.btn_undo.setEnabled(self.ctrl.stack.canUndo())
        except RuntimeError:  # la ventana ya no existe
            pass

    # -- cambios -------------------------------------------------------------------------------------------------
    def _edit(self, text: str, fn, card: str | None = None) -> bool:
        ctrl = self.ctrl
        if ctrl is None:
            return False
        try:
            ctrl.edit(text, fn)
        except ValueError as exc:
            if card in self.cards:
                self.cards[card].show_message(str(exc), ok=False)
            self.refresh()
            return False
        self._refresh_timer.stop()
        self.refresh()
        return True

    def _apply(self, text: str, fn, card: str | None = None) -> None:
        """Un cambio de un editor (fuera de la señal del widget que lo pide). Si no se puede escribir, se dice en su
        tarjeta, como en el panel «Simulación» (antes se descartaba sin decir nada)."""
        self._deferred.defer(lambda: self._edit(text, fn, card))

    def _on_toggle(self, key: str, on: bool) -> None:
        card = CARDS_BY_KEY[key]
        w = self.cards[key]
        if on:
            kb = w.body.currentData() if card.body else None
            if card.body and kb is None:
                w.check.blockSignals(True)
                w.check.setChecked(False)
                w.check.blockSignals(False)
                w.show_message("There are no bodies with material that can be detectors.", ok=False)
                return
            done: list[str] = []
            self._deferred.defer(lambda: self._edit(f"Request: {card.title}", lambda doc: done.append(add(
                doc, key, geo=self.geo, bounds=self.bounds, kb=kb)), key) and w.show_message(done[0] if done else ""))
        else:
            self._deferred.defer(lambda: self._edit(f"Remove: {card.title}", lambda doc: remove(doc, key), key)
                                 and w.show_message(""))

    def flush_pending(self) -> None:
        self._deferred.flush()

    def _undo(self) -> None:
        """El deshacer de la ventana principal (si no, el del .in)."""
        self.flush_pending()
        if self.undo_action is not None:
            if self.undo_action.isEnabled():
                self.undo_action.trigger()
        elif self.ctrl is not None and self.ctrl.stack.canUndo():
            self.ctrl.stack.undo()
        self._refresh_timer.stop()
        self.refresh()

    # -- compatibilidad con la versión anterior (pruebas y el diálogo «Ejecutar») -----------------------------
    @property
    def checks(self) -> dict[str, QCheckBox]:
        return {k: w.check for k, w in self.cards.items()}


__all__ = ["CARDS", "Card", "FollowSection", "OutputsDialog", "add", "matter_bounds", "present",
           "remove"]
