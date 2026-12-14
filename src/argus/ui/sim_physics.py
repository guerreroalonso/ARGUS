"""Secciones del panel «Simulación» sobre la física: materiales, geometría, campos y reducción de varianza.

* Parámetros de simulación de cada material (MSIMPA, MSIMPH, MSIMPN), con los
  valores que usará penhmain de verdad (recorta algunos sin avisar).
* PARINP y parámetros locales por cuerpo (DSMAX, EABSB, EABSBH).
* Campos electromagnéticos (PFIELD, EFIELD, BFIELD).
* Reducción de varianza (IFORCE, IBRSPL, IXRSPL).
* Distribuciones de partículas emergentes (NBE, NBANGL).
"""

from __future__ import annotations

import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from ..core.numfmt import fmt_num, plural
from ..penhan import sections as sc
from ..penhan.simcheck import ICOL_NAMES, ICOL_OK
from .sim_outputs import Section
from .sim_widgets import BinsEdit, BodyListEditor, Column, compact_combo, hint, row
from .source_panel import EnergyEdit, NumberEdit, format_energy

MSIMPA_FIELDS = [("EABS1", "e−", "energy"), ("EABS2", "γ", "energy"), ("EABS3", "e+", "energy"),
                 ("C1", "C1", "real"), ("C2", "C2", "real"), ("WCC", "WCC", "energy"), ("WCR", "WCR", "energy")]
MSIMPH_FIELDS = [("EABSH1", "p", "energy"), ("EABSH2", "α", "energy"), ("EABSH3", "n", "energy"),
                 ("C1H", "C1", "real"), ("C2H", "C2", "real"), ("WCCH", "WCC", "energy")]
MSIMPN_FIELDS = [("FNABS", "FNABS", "real"), ("FORCEN", "FORCEN", "real")]
FIELD_HELP = {
    "EABS1": "Absorption energy of electrons: below it, electrons are no longer followed and deposit their "
             "energy locally.",
    "EABS2": "Absorption energy of photons.", "EABS3": "Absorption energy of positrons.",
    "C1": "Elastic-scattering parameter: average angular deflection between consecutive hard elastic events "
          "(0 to 0.2); larger values give a faster, less detailed simulation.",
    "C2": "Elastic-scattering parameter: maximum average fractional energy loss between consecutive hard elastic "
          "events (0 to 0.2).",
    "WCC": "Cutoff energy loss for hard inelastic collisions (eV).",
    "WCR": "Cutoff energy loss for hard bremsstrahlung emission (eV); negative: soft bremsstrahlung is not "
           "simulated.",
    "EABSH1": "Absorption energy of protons (minimum 100 keV).",
    "EABSH2": "Absorption energy of alphas (minimum 100 keV).",
    "EABSH3": "Absorption energy of neutrons (minimum 100 keV).",
    "C1H": "C1 for protons and alphas (0 to 0.2).", "C2H": "C2 for protons and alphas (0 to 0.2).",
    "WCCH": "WCC for protons and alphas (eV).",
    "FNABS": "Fraction of neutron energy absorbed locally.",
    "FORCEN": "Forcing factor for neutron elastic collisions.",
}


# ---------------------------------------------------------------------------
# Materiales
# ---------------------------------------------------------------------------

class MaterialsSection(Section):
    title = "Materials: simulation parameters"
    keywords = {"MFNAME", "MSIMPA", "MSIMPH", "MSIMPN"}

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 4)
        top = QHBoxLayout()
        top.addWidget(QLabel("Material:"))
        self.mat = compact_combo(QComboBox(), 12)
        self.mat.currentIndexChanged.connect(lambda _i: self._fill())
        top.addWidget(self.mat, 1)
        lay.addLayout(top)
        self.edits: dict[str, NumberEdit] = {}
        self.groups = {}
        layout_rows = {
            "MSIMPA": [("Absorption:", ["EABS1", "EABS2", "EABS3"]), ("Elastic:", ["C1", "C2"]),
                       ("Cutoffs:", ["WCC", "WCR"])],
            "MSIMPH": [("Absorption:", ["EABSH1", "EABSH2", "EABSH3"]), ("Elastic:", ["C1H", "C2H"]),
                       ("Cutoff:", ["WCCH"])],
            "MSIMPN": [("Neutrons:", ["FNABS", "FORCEN"])],
        }
        for key, title, fields in (("MSIMPA", "Electrons, photons and positrons (MSIMPA)", MSIMPA_FIELDS),
                                   ("MSIMPH", "Protons, alphas and neutrons (MSIMPH)", MSIMPH_FIELDS),
                                   ("MSIMPN", "Neutrons (MSIMPN)", MSIMPN_FIELDS)):
            box = QGroupBox(title)
            form = QFormLayout(box)
            form.setContentsMargins(6, 4, 6, 4)
            kinds = {name: (label, kind) for name, label, kind in fields}
            for caption, names in layout_rows[key]:
                parts = []
                for name in names:
                    label, kind = kinds[name]
                    cls = EnergyEdit if kind == "energy" else NumberEdit
                    e = cls(width=76 if kind == "energy" else 52, tooltip=f"{name}: {FIELD_HELP[name]}")
                    e.valueEdited.connect(lambda v, key=key, name=name: self._on_value(key, name, v))
                    self.edits[name] = e
                    parts += [label, e]
                form.addRow(caption, row(*parts))
            status = hint("")
            status.setTextFormat(Qt.TextFormat.RichText)
            form.addRow(status)
            btn_default = QPushButton("Remove the line (default values)")
            btn_default.clicked.connect(lambda _c=False, key=key: self._remove_line(key))
            form.addRow(row(btn_default))
            self.groups[key] = (box, status, btn_default)
            lay.addWidget(box)
        btns = QHBoxLayout()
        self.btn_all = QPushButton("Apply these values to all materials")
        self.btn_all.clicked.connect(self._apply_all)
        btns.addWidget(self.btn_all)
        btns.addStretch(1)
        lay.addLayout(btns)
        self.note = hint("")
        self.note.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.note)

    def number(self) -> int:
        return int(self.mat.currentData() or 0)

    def refresh(self) -> None:
        doc = self.doc
        n = len(doc.find("MFNAME")) if doc is not None else 0
        cur = self.number() or 1
        self.mat.blockSignals(True)
        self.mat.clear()
        for m, ln in enumerate(doc.find("MFNAME") if doc is not None else [], start=1):
            self.mat.addItem(f"{m}: {ln.text.strip()}", m)
        if n:
            self.mat.setCurrentIndex(min(cur, n) - 1)
        self.mat.blockSignals(False)
        self._fill()

    def _fill(self) -> None:
        doc = self.doc
        n = self.number()
        has = doc is not None and n > 0
        for box, _, _ in self.groups.values():
            box.setEnabled(has)
        self.btn_all.setEnabled(has and self.mat.count() > 1)
        if not has:
            self.note.setText("The .in declares no materials (MFNAME lines).")
            return
        par = sc.material_params(doc, n)
        eff = sc.effective_material(doc, n)
        kparp = doc.model.source.kparp
        hadrons = kparp == 0 or kparp > 3
        for key, fields in (("MSIMPA", MSIMPA_FIELDS), ("MSIMPH", MSIMPH_FIELDS), ("MSIMPN", MSIMPN_FIELDS)):
            vals = par[key]
            defaults = sc.default(key)
            box, status, btn = self.groups[key]
            for i, (name, _, _) in enumerate(fields):
                e = self.edits[name]
                e.set_value(float(vals[i]) if vals is not None else None)
                d = defaults[i]
                e.setPlaceholderText(format_energy(d) if isinstance(e, EnergyEdit) else f"{d:g}")
            btn.setVisible(vals is not None)
            notes = []
            if vals is None:
                notes.append("No line: penhmain uses the default values (in gray).")
            changed = []
            for i, (name, _, kind) in enumerate(fields):
                given = float(vals[i]) if vals is not None else float(defaults[i])
                if name in eff and abs(eff[name] - given) > 1e-12 * max(abs(given), 1.0):
                    shown = format_energy(eff[name]) if kind == "energy" else f"{eff[name]:g}"
                    changed.append(f"{name} = {shown}")
            if changed:
                notes.append("<span style='color:#9a6700'>penhmain will use " + ", ".join(changed) + ".</span>")
            if key != "MSIMPA" and not hadrons:
                notes.append("Only used with protons, alphas or radioactive sources.")
            status.setText(" ".join(notes))
        src = doc.model.source
        emax = max((e for e, _ in (src.spectrum or src.lines)), default=src.energy) if not src.psf else None
        msg = []
        if emax and 1 <= kparp <= 3:
            e = eff[f"EABS{kparp}"]
            msg.append(f"Source energy: {format_energy(emax)}; absorption energy of the primary particles in this "
                       f"material: {format_energy(e)} ({100 * e / emax:.3g}%).")
        elif emax and kparp in (4, 5):
            e = eff[f"EABSH{kparp - 3}"]
            msg.append(f"Source energy: {format_energy(emax)}; absorption energy of the primary particles in this "
                       f"material: {format_energy(e)}. Secondary electrons are absorbed below "
                       f"{format_energy(eff['EABS1'])}.")
        self.note.setText(" ".join(html.escape(m) for m in msg))

    def _current_values(self, key: str) -> list:
        par = sc.material_params(self.doc, self.number())
        return list(par[key]) if par[key] is not None else list(sc.default(key))

    def _on_value(self, key: str, name: str, v: float) -> None:
        fields = {"MSIMPA": MSIMPA_FIELDS, "MSIMPH": MSIMPH_FIELDS, "MSIMPN": MSIMPN_FIELDS}[key]
        vals = self._current_values(key)
        i = [f[0] for f in fields].index(name)
        vals[i] = v
        n = self.number()
        self.edit(f"Material {n}: {name}", lambda doc: sc.set_material_param(doc, n, key, vals))

    def _remove_line(self, key: str) -> None:
        n = self.number()
        self.edit(f"Material {n}: remove {key}", lambda doc: sc.set_material_param(doc, n, key, None))

    def _apply_all(self) -> None:
        n = self.number()
        par = sc.material_params(self.doc, n)

        def fn(doc):
            for key in sc.MATERIAL_PARAMS:
                sc.set_all_material_params(doc, key, par[key])

        self.edit(f"Apply material {n} parameters to all materials", fn)

    def summary(self) -> str:
        doc = self.doc
        if doc is None:
            return ""
        n = len(doc.find("MFNAME"))
        if not n:
            return "no materials"
        eff = sc.effective_material(doc, 1)
        kp = doc.model.source.kparp
        if kp in (4, 5):
            txt = f"p {format_energy(eff['EABSH1'])}, e− {format_energy(eff['EABS1'])}"
        else:
            txt = f"e− {format_energy(eff['EABS1'])}, γ {format_energy(eff['EABS2'])}"
        return (f"{plural(n, 'material')} · absorption (mat. 1): {txt} · C1 {fmt_num(eff['C1'], 6)}, "
                f"C2 {fmt_num(eff['C2'], 6)}")


# ---------------------------------------------------------------------------
# Geometría: PARINP y parámetros locales
# ---------------------------------------------------------------------------

class GeometrySection(Section):
    title = "Geometry: PARINP and local parameters"
    keywords = {"GEOMFN", "PARINP", "DSMAX ", "EABSB ", "EABSBH"}
    bodySelected = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 4)
        self.parinp_box = QGroupBox("Replacement parameters (PARINP)")
        pl = QVBoxLayout(self.parinp_box)
        self.parinp_grid = QGridLayout()
        pl.addLayout(self.parinp_grid)
        self.parinp_hint = hint("")
        pl.addWidget(self.parinp_hint)
        lay.addWidget(self.parinp_box)
        self.editors = {}
        for key, title, cols, text in (
                ("DSMAX", "Maximum step length of charged particles (DSMAX)",
                 [Column("DSMAX (cm)", "real", 1.0e-1, "Maximum step length in the body (cm); penhmain recommends "
                         "about one tenth of its thickness", minimum=0.0, width=96)],
                 "It only matters in thin bodies. A value smaller than 1e-7 cm means “no limit”."),
                ("EABSB", "Local absorption energies (EABSB)",
                 [Column("e−", "energy", 1.0e4, width=92), Column("γ", "energy", 1.0e3, width=92),
                  Column("e+", "energy", 1.0e4, width=92)],
                 "They replace those of the material only if they are larger (to save simulation time in "
                 "regions of no interest)."),
                ("EABSBH", "Local absorption energies of heavy particles (EABSBH)",
                 [Column("p", "energy", 1.0e6, width=92), Column("α", "energy", 1.0e6, width=92),
                  Column("n", "energy", 1.0e6, width=92)],
                 "Same as EABSB, for protons, alphas and neutrons.")):
            box = QGroupBox(title)
            bl = QVBoxLayout(box)
            ed = BodyListEditor(key, cols, max_rows=sc.MAX_BODY_LIST[key])
            ed.changed.connect(lambda entries, key=key: self.edit(f"{key} lines",
                                                                  lambda doc: sc.set_body_list(doc, key, entries)))
            ed.bodySelected.connect(self.bodySelected)
            bl.addWidget(ed)
            bl.addWidget(hint(text))
            self.editors[key] = ed
            lay.addWidget(box)

    def refresh(self) -> None:
        doc = self.doc
        for key, ed in self.editors.items():
            ed.set_entries(sc.body_list(doc, key) if doc is not None else [], self.geo)
        self._fill_parinp()

    def _fill_parinp(self) -> None:
        from ..pengeom.parinp import parinp_uses

        while self.parinp_grid.count():
            w = self.parinp_grid.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        doc = self.doc
        values = sc.parinp(doc) if doc is not None else {}
        uses = parinp_uses(self.geo.document) if self.geo is not None else {}
        idx = sorted(set(values) | set(uses))
        if not idx:
            self.parinp_hint.setText("The geometry has no replacement parameters (numbers marked with an index "
                                     "in the .geo).")
            return
        for r, i in enumerate(idx):
            self.parinp_grid.addWidget(QLabel(f"PARINP({i})"), r, 0)
            e = NumberEdit(width=90)
            e.set_value(values.get(i))
            if i in uses:
                e.setPlaceholderText(f"missing (.geo: {uses[i].value:g})")
            e.valueEdited.connect(lambda v, i=i: self._on_parinp(i, v))
            self.parinp_grid.addWidget(e, r, 1)
            who = ", ".join(uses[i].names) if i in uses else "not used by the geometry"
            lab = QLabel(who)
            lab.setStyleSheet("color: #666;")
            self.parinp_grid.addWidget(lab, r, 2)
        self.parinp_hint.setText("Each PARINP(i) replaces the numbers of the .geo marked with index i. Changing "
                                 "them recalculates the geometry.")

    def _on_parinp(self, i: int, v: float) -> None:
        values = sc.parinp(self.doc)
        values[i] = v
        self.edit(f"PARINP({i})", lambda doc: sc.set_parinp(doc, values))

    def summary(self) -> str:
        doc = self.doc
        if doc is None:
            return ""
        parts = [doc.model.geomfn or "no GEOMFN"]
        if sc.parinp(doc):
            parts.append(f"{len(sc.parinp(doc))} PARINP")
        for key in ("DSMAX", "EABSB", "EABSBH"):
            n = len(doc.find(key))
            if n:
                parts.append(f"{n} {key}")
        return " · ".join(parts)


# ---------------------------------------------------------------------------
# Campos electromagnéticos
# ---------------------------------------------------------------------------

class FieldsSection(Section):
    title = "Electromagnetic fields"
    keywords = {"PFIELD", "EFIELD", "BFIELD"}
    bodySelected = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 4)
        f = QFormLayout()
        self.ulde = NumberEdit(minimum=0.0, width=70, tooltip="ULDE: maximum relative change of the energy "
                                                              "in a step (accuracy parameter)")
        self.uldv = NumberEdit(minimum=0.0, width=70, tooltip="ULDV: maximum relative change of the velocity "
                                                              "in a step (accuracy parameter)")
        self.ulde.valueEdited.connect(lambda v: self._on_pfield())
        self.uldv.valueEdited.connect(lambda v: self._on_pfield())
        f.addRow("Accuracy:", row("ULDE", self.ulde, "ULDV", self.uldv, "(PFIELD)"))
        lay.addLayout(f)
        self.editors = {}
        for key, title, unit in (("EFIELD", "Electric field (V/cm)", "V/cm"), ("BFIELD", "Magnetic field (gauss)",
                                                                                 "G")):
            box = QGroupBox(title)
            bl = QVBoxLayout(box)
            ed = BodyListEditor(key, [Column(f"{c} ({unit})", "real", 0.0, width=86) for c in ("x", "y", "z")],
                                max_rows=sc.MAX_BODY_LIST[key])
            ed.changed.connect(lambda entries, key=key: self.edit(f"{key} lines",
                                                                  lambda doc: sc.set_body_list(doc, key, entries)))
            ed.bodySelected.connect(self.bodySelected)
            bl.addWidget(ed)
            self.editors[key] = ed
            lay.addWidget(box)
        lay.addWidget(hint("The field is uniform inside each body. Particles in void regions are not transported "
                           "with the field: fill those regions with a very low density material. A body with a field "
                           "does not allow interaction forcing or splitting."))

    def refresh(self) -> None:
        doc = self.doc
        v = sc.value(doc, "PFIELD") if doc is not None else None
        self.ulde.set_value(v[0] if v else None)
        self.uldv.set_value(v[1] if v else None)
        self.ulde.setPlaceholderText("0.05")
        self.uldv.setPlaceholderText("0.05")
        for key, ed in self.editors.items():
            ed.set_entries(sc.body_list(doc, key) if doc is not None else [], self.geo)

    def _on_pfield(self) -> None:
        a = self.ulde.value() if self.ulde.value() is not None else 0.05
        b = self.uldv.value() if self.uldv.value() is not None else 0.05
        self.edit("Field accuracy", lambda doc: sc.set_value(doc, "PFIELD", [a, b]))

    def summary(self) -> str:
        doc = self.doc
        if doc is None:
            return ""
        ne, nb = len(doc.find("EFIELD")), len(doc.find("BFIELD"))
        if not ne and not nb:
            return "no fields"
        parts = (f"E in {plural(ne, 'body')}" if ne else "", f"B in {plural(nb, 'body')}" if nb else "")
        return ", ".join(t for t in parts if t)


# ---------------------------------------------------------------------------
# Reducción de varianza
# ---------------------------------------------------------------------------

SHORT = {1: "e−", 2: "γ", 3: "e+", 4: "p", 5: "α"}
FORCE_CHOICES = [((kp, icol), f"{SHORT[kp]} · {ICOL_NAMES[kp][icol]}")
                 for kp in range(1, 6) for icol in ICOL_OK[kp]]


class VarianceSection(Section):
    title = "Variance reduction"
    keywords = {"IFORCE", "IBRSPL", "IXRSPL"}
    bodySelected = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 4)
        box = QGroupBox("Interaction forcing (IFORCE)")
        bl = QVBoxLayout(box)
        self.iforce = BodyListEditor("IFORCE", [
            Column("Interaction", "choice", (1, 4), "Particle (KPAR) and forced interaction (ICOL)",
                   choices=FORCE_CHOICES, width=140, nvals=2),
            Column("FORCER", "real", 10.0, "Forcing factor (> 1). Negative, −N: N interactions per particle of "
                   "maximum energy (or a mean free path of N cm for photons)", width=64),
            Column("WLOW", "real", 0.1, "Lower limit of the weight window (forcing applies only to particles "
                   "with weights between WLOW and WHIG)", minimum=0.0, width=46),
            Column("WHIG", "real", 2.0, "Upper limit of the weight window (forcing applies only to particles "
                   "with weights between WLOW and WHIG)", minimum=0.0, width=46)],
            allow_material=True, max_rows=sc.MAX_BODY_LIST["IFORCE"])
        self.iforce.changed.connect(self._on_iforce)
        self.iforce.bodySelected.connect(self.bodySelected)
        bl.addWidget(self.iforce)
        bl.addWidget(hint("The simulation produces FORCER times more interactions of that type, with corrected "
                          "weights. Use it with care: check with short runs that it improves the efficiency."))
        lay.addWidget(box)
        self.split = {}
        for key, title, text in (("IBRSPL", "Bremsstrahlung splitting (IBRSPL)",
                                  "In penhmain it only acts in bodies with interaction forcing of charged particles "
                                  "(otherwise penhmain stops: IRETRN 3068)."),
                                 ("IXRSPL", "Characteristic x-ray splitting (IXRSPL)",
                                  "Each second-generation x ray is split into IXRSPL x rays with "
                                  "isotropic directions.")):
            b = QGroupBox(title)
            v = QVBoxLayout(b)
            ed = BodyListEditor(key, [Column("Factor", "int", 2, "Number of copies (≥ 1)", minimum=1.0, width=70)],
                                allow_material=True, max_rows=sc.MAX_BODY_LIST[key])
            ed.changed.connect(lambda e, key=key: self.edit(f"{key} lines",
                                                            lambda doc: sc.set_body_list(doc, key, e)))
            ed.bodySelected.connect(self.bodySelected)
            v.addWidget(ed)
            v.addWidget(hint(text))
            self.split[key] = ed
            lay.addWidget(b)
        lay.addWidget(hint("With interaction forcing or splitting, energy-deposition detectors cannot be used."))

    def _on_iforce(self, entries) -> None:
        for e in entries:
            e.values[0], e.values[1] = int(e.values[0]), int(e.values[1])
        self.edit("Interaction forcing", lambda doc: sc.set_body_list(doc, "IFORCE", entries))

    def refresh(self) -> None:
        doc = self.doc
        self.iforce.set_entries(sc.body_list(doc, "IFORCE") if doc is not None else [], self.geo)
        for key, ed in self.split.items():
            ed.set_entries(sc.body_list(doc, key) if doc is not None else [], self.geo)

    def summary(self) -> str:
        doc = self.doc
        if doc is None:
            return ""
        parts = [f"{len(doc.find(k))} {k}" for k in ("IFORCE", "IBRSPL", "IXRSPL") if doc.find(k)]
        return " · ".join(parts) if parts else "none"


# ---------------------------------------------------------------------------
# Partículas emergentes
# ---------------------------------------------------------------------------

class EmergingSection(Section):
    title = "Emerging particles"
    keywords = {"NBE   ", "NBANGL"}

    def __init__(self, parent=None):
        super().__init__(parent)
        f = QFormLayout(self)
        f.setContentsMargins(4, 2, 4, 4)
        self.el = EnergyEdit(minimum=0.0, width=96)
        self.eu = EnergyEdit(minimum=0.0, width=96)
        self.el.valueEdited.connect(lambda v: self._on_nbe())
        self.eu.valueEdited.connect(lambda v: self._on_nbe())
        f.addRow("Energy:", row(self.el, "to", self.eu))
        self.nbe = BinsEdit()
        self.nbe.valueEdited.connect(lambda n: self._on_nbe())
        f.addRow("Bins:", self.nbe)
        self.nth = BinsEdit(maximum=900)
        self.nth.valueEdited.connect(lambda n: self._on_angles())
        f.addRow("θ:", self.nth)
        self.nph = QSpinBox()
        self.nph.setRange(1, 180)
        self.nph.setKeyboardTracking(False)
        self.nph.valueChanged.connect(lambda n: self._on_angles())
        f.addRow("φ:", row(self.nph, "bins (1 = azimuthal average)"))
        f.addRow(hint("Energy and angular distributions of the particles that leave the system (NBE and NBANGL). "
                      "With EU = 0, the upper limit is the maximum energy of the source."))

    def refresh(self) -> None:
        doc = self.doc
        if doc is None:
            return
        v = sc.value(doc, "NBE") or list(sc.default("NBE"))
        self.el.set_value(float(v[0]))
        self.eu.set_value(float(v[1]) if float(v[1]) >= 50.0 else None)
        self.eu.setPlaceholderText("E max")
        self.nbe.set_value(int(v[2]))
        a = sc.value(doc, "NBANGL") or list(sc.default("NBANGL"))
        self.nth.set_value(int(a[0]))
        self.nph.blockSignals(True)
        self.nph.setValue(max(1, int(a[1])))
        self.nph.blockSignals(False)

    def _on_nbe(self) -> None:
        a, b = self.el.value(), self.eu.value()
        if a is None:
            return
        b = 0.0 if b is None else b
        n = self.nbe.value()
        self.edit("Energy distribution of emerging particles", lambda doc: sc.set_value(doc, "NBE", [a, b, n]))

    def _on_angles(self) -> None:
        n1, n2 = self.nth.value(), self.nph.value()
        self.edit("Angular distribution of emerging particles", lambda doc: sc.set_value(doc, "NBANGL", [n1, n2]))

    def summary(self) -> str:
        doc = self.doc
        if doc is None:
            return ""
        v = sc.value(doc, "NBE") or list(sc.default("NBE"))
        a = sc.value(doc, "NBANGL") or list(sc.default("NBANGL"))
        hi = format_energy(float(v[1])) if float(v[1]) >= 50 else "E max"
        return f"{abs(int(v[2]))} bins up to {hi} · θ {abs(int(a[0]))}, φ {int(a[1])}"
