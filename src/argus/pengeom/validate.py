"""Comprobaciones adicionales: problemas que PENGEOM no detecta al leer.

GEOMIN acepta estas geometrías sin error, pero la simulación no hace lo que
el usuario espera. Todas se han comprobado con la sonda PENGEOM.
"""

from __future__ import annotations

import math

import numpy as np

from ..core.diagnostics import DiagnosticList
from ..core.numfmt import fmt_int, plural
from .compiler import NXG, CompiledGeometry

# Límites de penhmain (penhmain.f 2024).
PENHMAIN_MAXMAT = 10


def _where(geo: CompiledGeometry, kb: int) -> dict:
    b = geo.body(kb)
    el = b.element
    kw = {}
    if el is not None and b.document is not None:
        kw["file"] = b.document.path
        kw["line"] = el.first_line
    return kw


def _name(geo: CompiledGeometry, kb: int) -> str:
    b = geo.body(kb)
    lab = geo.balias(kb).strip()
    kind = "Module" if b.is_module else "Body"
    return f"{kind} {kb}" + (f" (“{lab}”)" if lab else "")


def table_overflows(geo: CompiledGeometry) -> dict[tuple, tuple[str, int, int, int]]:
    """Listas de GEOMIN que se desbordan sin aviso: {(identidad, qué): (qué, cuántas, máximo, número de cuerpo)}.

    GEOMIN guarda en KDGHT(KB, NXG) el número de hijas de un módulo (con él mismo
    y las repeticiones que añade por sus limitantes) y en KBODY(KB, NXG) el de
    cuerpos limitantes de un cuerpo, pero no comprueba que quepan (NXG = 250 en
    pengeom.f): al llegar a NXG, el último se escribe encima del contador, GEOMIN
    no da error y LOCATE deja partículas fuera de la geometría o en otro cuerpo
    (comprobado con la sonda). La envolvente automática reúne todos los elementos
    del nivel superior. La clave es la identidad del cuerpo (``identity.body_keys``):
    no cambia aunque cambie su número.
    """
    out = {}
    if not geo.ok:
        return out
    from .identity import body_keys

    keys = body_keys(geo)
    for b in geo.bodies:
        ident = keys[b.index - 1]
        if len(b.daughters) >= NXG:
            out[(ident, "hijas")] = ("hijas", len(b.daughters) - 1, NXG - 2, b.index)
        if len(b.limiting) >= NXG:
            out[(ident, "limitantes")] = ("limitantes", len(b.limiting), NXG - 1, b.index)
        if len(b.surfaces) >= NXG:
            # Solo pasa en el nivel superior: al leer, GEOMIN no deja pasar de 249 (2038/2043), pero después añade
            # la esfera de la envolvente a cada elemento sin madre sin comprobarlo.
            out[(ident, "superficies")] = ("superficies", len(b.surfaces) - 1, NXG - 2, b.index)
    return out


def _overflow_text(geo: CompiledGeometry, kb: int, what: str, n: int, most: int) -> str:
    who = "The enclosure (the top level of the geometry)" if geo.body(kb).origin == "enclosure" else \
        _name(geo, kb)
    if what == "hijas":
        fix = "Group elements into modules (Edit → “Wrap in a module…”) so that none exceeds that number."
        return (f"{who} has {fmt_int(n)} daughters and PENGEOM only accepts {most}; GEOMIN gives no error, but its "
                f"list of daughters (KDGHT, NXG = {NXG}) overflows and LOCATE leaves particles outside the geometry or "
                "in another body. "
                + fix)
    if what == "superficies":
        return (f"{who} gathers {fmt_int(n)} surfaces (its own and those of its daughters) and is not inside any "
                "module; GEOMIN adds the sphere of the enclosure to it without checking that it fits, and its list of "
                f"surfaces (KSURF, NXG = {NXG}) overflows. At the top level PENGEOM only accepts {most}, and with "
                "more, LOCATE leaves particles outside the geometry or in another body. Put it in a module (Edit → "
                "“Wrap in a module…”) or use fewer surfaces.")
    return (f"{who} is limited by {fmt_int(n)} bodies and PENGEOM only accepts {most}; GEOMIN gives no error, but its "
            f"list of limiting bodies (KBODY, NXG = {NXG}) overflows and the geometry is built wrongly.")


def new_overflows(old: CompiledGeometry | None, new: CompiledGeometry) -> list[str]:
    """Desbordamientos que ``new`` tiene y ``old`` no (o que crecen): mensajes para rechazar una edición.

    Se reconocen por la identidad del cuerpo (al quitar una hija, el módulo
    cambia de número y el desbordamiento que ya tenía no es nuevo); si esa
    identidad no estaba antes (p. ej. se ha cambiado la etiqueta), por su
    número, pero solo entre los que ya no están.
    """
    before = table_overflows(old) if old is not None and old.ok else {}
    out = []
    after = table_overflows(new)
    if not after:
        return out
    from .identity import body_keys

    old_ids = set(body_keys(old)) if old is not None and old.ok else set()
    new_ids = set(body_keys(new))
    gone = {(v[3], v[0]): v for key, v in before.items() if key[0] not in new_ids}
    for key, (what, n, most, kb) in after.items():
        prev = before.get(key)
        if prev is None and key[0] not in old_ids:
            prev = gone.get((kb, what))
        if prev is None or n > prev[1]:
            out.append(_overflow_text(new, kb, what, n, most))
    return out


def _planes_of(q) -> list[tuple[np.ndarray, float]]:
    """Los planos de una superficie: uno si es un plano y dos si es un par de planos paralelos (x² − a² = 0 girado y
    desplazado), como (n, d) con n·x = d, n unitario y su primera componente apreciable positiva; ninguno si no."""
    q = np.asarray(q, dtype=float)
    m = np.array([[q[0], 0.5 * q[1], 0.5 * q[2]], [0.5 * q[1], q[3], 0.5 * q[4]], [0.5 * q[2], 0.5 * q[4], q[5]]])
    lin, c0 = q[6:9], float(q[9])
    scale = float(np.max(np.abs(q))) or 1.0

    def fixed(n, d):
        k = int(np.argmax(np.abs(n) > 1e-6))
        return (n, d) if n[k] > 0 else (-n, -d)

    if float(np.max(np.abs(m))) <= 1e-14 * scale:
        norm = float(np.linalg.norm(lin))
        return [fixed(lin / norm, -c0 / norm)] if norm > 0 else []
    w, v = np.linalg.eigh(m)
    big = np.abs(w) > 1e-9 * float(np.max(np.abs(w)))
    if int(big.sum()) != 1:
        return []
    lam = float(w[big][0])
    n = v[:, big][:, 0]
    mu = float(lin @ n)
    if float(np.linalg.norm(lin - mu * n)) > 1e-9 * scale:
        return []
    disc = mu * mu - 4.0 * lam * c0
    if disc <= 0:
        return []
    r = math.sqrt(disc)
    return [fixed(n, (-mu - r) / (2.0 * lam)), fixed(n, (-mu + r) / (2.0 * lam))]


def coincident_walls(geo: CompiledGeometry) -> list[tuple[str, int]]:
    """Módulos con una pared en el mismo sitio que una cara de una de sus hijas, pero escritas como superficies
    distintas: (mensaje, módulo).

    GEOMIN lo acepta y LOCATE lo ve bien, pero al transportar (STEP) una partícula que cruza las dos a la vez
    puede notar solo la de la hija y seguir en el material del módulo, fuera de él, hasta la siguiente superficie
    (comprobado con PENGEOM: hasta varios cm). Pasa con una hija pegada a la pared, o al envolver cuerpos sin
    margen. Las superficies iguales ya las junta GEOMIN; aquí se buscan planos de superficies distintas (un plano
    suelto y uno de un par de planos, o dos pares que comparten un plano).
    """
    out: list[tuple[str, int]] = []
    if not geo.ok:
        return out
    planes: dict[int, list] = {}

    def own_planes(b) -> list[tuple[np.ndarray, float, int]]:
        got = []
        for ks, f in zip(b.surfaces, b.flags):
            if f >= 3 or geo.surface(ks).origin == "enclosure":
                continue
            if ks not in planes:
                planes[ks] = _planes_of(geo.surface(ks).q)
            got.extend((n, d, ks) for n, d in planes[ks])
        return got

    seen: set[tuple] = set()
    for m in geo.bodies:
        if not m.is_module or m.origin in ("enclosure", "ct"):
            continue
        walls = own_planes(m)
        if not walls:
            continue
        wn = np.array([n for n, _d, _k in walls])
        wd = np.array([d for _n, d, _k in walls])
        for kd in m.daughters:
            if kd == m.index:
                continue
            for n, d, ks in own_planes(geo.body(kd)):
                same = (np.abs(wn @ n) > 1.0 - 1e-12) & (np.abs(wd - d) <= 1e-9 * max(1.0, abs(d)))
                for i in np.flatnonzero(same):
                    k_wall = walls[i][2]
                    if k_wall == ks:
                        continue
                    # Una vez por pareja de superficies (los clones repiten las mismas).
                    key = (geo.surface(k_wall).clone_of or k_wall, geo.surface(ks).clone_of or ks)
                    if key in seen:
                        continue
                    seen.add(key)
                    wall = geo.surface(k_wall).label.strip() or k_wall
                    face = geo.surface(ks).label.strip() or ks
                    out.append((f"A wall of {_name(geo, m.index)} (surface {wall}) is in the same place as a face of "
                                f"{_name(geo, kd)} (surface {face}), but they are different surfaces; PENGEOM gives no "
                                "error, but when transporting a particle that crosses both at once it may miss the "
                                "wall of the module and continue with its material outside it. Use the same surface in "
                                "both or separate the faces a little (1e-5 cm is enough).", m.index))
    return out


def validate(geo: CompiledGeometry) -> DiagnosticList:
    diags = DiagnosticList()
    if not geo.ok:
        return diags
    # 0. Listas de GEOMIN que se desbordan sin aviso (NXG).
    for (_ident, _what), (what, n, most, kb) in table_overflows(geo).items():
        where = _where(geo, kb) if geo.body(kb).origin != "enclosure" else {}
        diags.error(_overflow_text(geo, kb, what, n, most), **where)
    # 1. Cuerpos limitantes que no son hijas del módulo de la hija que limitan.
    for m in geo.bodies:
        if not m.is_module:
            continue
        own = set(m.daughters)
        seen = set()
        for kb in m.daughters:
            if kb == m.index or kb in seen:
                continue
            seen.add(kb)
            d = geo.body(kb)
            if d.is_module:
                continue
            for lb in d.limiting:
                if lb not in own:
                    diags.warning(
                        f"{_name(geo, lb)} is a limiting body of {_name(geo, kb)}, but it is not declared as a "
                        f"daughter of {_name(geo, m.index)}. PENGEOM gives no error, but LOCATE does not find it: a "
                        f"point inside it is assigned to {_name(geo, kb)} (and its material), while particles entering "
                        f"from outside do see it. Add “BODY    ({geo.balias(lb) or lb:>4})” to the module.",
                        **_where(geo, m.index))
    # 2. Demasiados materiales para penhmain.
    if geo.nmat > PENHMAIN_MAXMAT:
        diags.warning(f"The geometry uses materials up to number {geo.nmat}; penhmain accepts at most "
                      f"{PENHMAIN_MAXMAT} (MAXMAT).")
    # 3. Cuerpos con material que no están limitados por ninguna superficie propia (la esfera que GEOMIN añade a
    # los del nivel superior no cuenta: sin superficies suyas, uno de ellos se queda con todo el espacio).
    for b in geo.bodies:
        if b.origin != "user" or b.is_module:
            continue
        if not any(f < 3 and geo.surface(ks).origin != "enclosure" for ks, f in zip(b.surfaces, b.flags)):
            diags.warning(f"{_name(geo, b.index)} has no limiting surfaces of its own.",
                          **_where(geo, b.index))
    # 3b. Paredes de un módulo en el mismo sitio que una cara de una hija, pero con otra superficie.
    for msg, kb in coincident_walls(geo):
        diags.warning(msg, **_where(geo, kb))
    # 4. Caja CT (vóxeles).
    _validate_ct(geo, diags)
    return diags


def _validate_ct(geo: CompiledGeometry, diags: DiagnosticList) -> None:
    ct = getattr(geo, "ct", None)
    if ct is None or geo.ct_body is None:
        # Sin CT también: un MATERIAL(9999) hace que GEOMIN active el modo CT sin caja CT.
        marked = [b.index for b in geo.bodies if b.material == 9999]
        for msg in ct_placement_errors(geo):
            diags.error(msg, **(_where(geo, marked[0]) if marked else {}))
        return
    from .ct import NDD

    where = _where(geo, geo.ct_body)
    nx, ny, nz = ct.shape
    if nz > NDD:
        diags.error(f"The CT has {nz} slices (NZ) and penhmain accepts at most {NDD}; it would stop at the start "
                    "(CTDOSE0, IRETRN 3148). Import it again with thicker voxels in z.", code=3148, **where)
    checks = ct.__dict__.get("_argus_checks")
    if checks is None:  # una vez por CT (sus matrices no cambian)
        checks = (int(ct.material.min()) < 0, int(((ct.material > 0) & ~(ct.density > 0)).sum()))
        ct.__dict__["_argus_checks"] = checks
    if checks[0]:
        diags.error("The CT has voxels with a negative material.", **where)
    if checks[1]:
        diags.error(f"The CT has {plural(checks[1], 'voxel')} with a material and zero or negative density.", **where)
    for msg in ct_placement_errors(geo):
        diags.error(msg, **where)


def _ct_faces_moved(geo: CompiledGeometry) -> bool:
    """¿Están las caras compiladas de la caja CT donde no las pone su propia transformación?

    Así las pondría un módulo girado o desplazado que la contiene (también
    con PARINP): PENGEOM mueve las caras pero no el sistema de los vóxeles
    (SHPRD usa solo la transformación del CTBOX).
    """
    import numpy as np

    from .quadric import rotshf

    b = geo.body(geo.ct_body)
    xm, ym, zm = geo.ct.size
    base = [(0.0,) * 6 + (1.0, 0.0, 0.0, 0.0), (0.0,) * 6 + (-1.0, 0.0, 0.0, xm),
            (0.0,) * 6 + (0.0, 1.0, 0.0, 0.0), (0.0,) * 6 + (0.0, -1.0, 0.0, ym),
            (0.0,) * 6 + (0.0, 0.0, 1.0, 0.0), (0.0,) * 6 + (0.0, 0.0, -1.0, zm)]
    t = tuple(geo.ct_transform or (0.0,) * 6)
    ct_surfaces = [ks for ks in b.surfaces if geo.surface(ks).origin == "ct"][:6]
    if len(ct_surfaces) != 6:
        return False
    for q0, ks in zip(base, ct_surfaces):
        exp = np.asarray(rotshf(*t, q0), dtype=float)
        got = np.asarray(geo.surface(ks).q, dtype=float)
        if float(np.max(np.abs(exp - got))) > 1e-9 * max(1.0, float(np.max(np.abs(exp)))):
            return True
    return False


def _transformed_ancestor(geo: CompiledGeometry, kb: int) -> int | None:
    """El primer módulo que contiene a ``kb`` y lo gira o lo desplaza (con los PARINP de la geometría)."""
    import numpy as np

    from .edit import module_transform
    from .model import ModuleElement

    k = geo.body(kb).mother
    while k:
        m = geo.body(k)
        if m.is_module and isinstance(m.element, ModuleElement):
            r, d = module_transform(m.element, getattr(geo, "parinp", None) or None)
            if not (np.allclose(r, np.eye(3), atol=1e-12) and np.allclose(d, 0.0, atol=1e-12)):
                return k
        k = m.mother
    return None


def ct_placement_errors(geo: CompiledGeometry) -> list[str]:
    """Lo que PENGEOM no comprueba y dejaría mal el CT: caras de la caja movidas y otras cajas con MATERIAL(9999)."""
    out: list[str] = []
    if not geo.ok:
        return out
    kb = getattr(geo, "ct_body", None)
    if getattr(geo, "ct", None) is not None and kb and _ct_faces_moved(geo):
        k = _transformed_ancestor(geo, kb)
        inside = (f"inside {_name(geo, k)}, which has a rotation or translation" if k else
                  "inside a rotated or shifted module")
        out.append(f"The CT box is {inside}; PENGEOM would move the faces of the box but not the voxels (penhmain "
                   "would stop with “CTLOCATE: The particle is outside the CT box”, IRETRN 2113). The CT must be in "
                   "its final position.")
    others = [b.index for b in geo.bodies if b.material == 9999 and b.index != kb]
    modules = [k for k in others if geo.body(k).is_module] if not kb else []
    if modules:  # GEOMIN (pengeom.f) pone LCT=.TRUE. con un MODULE de material 9999, haya o no CTBOX
        names = ", ".join(_name(geo, k) for k in modules[:3])
        out.append(f"{names}: MATERIAL(9999) is the mark of the CT box and the geometry has none (CTBOX). GEOMIN "
                   "switches on the CT mode (LCT) anyway, and penhmain would prepare a CT box that does not exist and "
                   "use 9999 as a material. Give it its real material.")
    others = [k for k in others if k not in modules]
    if others:
        names = ", ".join(_name(geo, k) for k in others[:3])
        out.append(f"{names}: MATERIAL(9999) is the mark of the CT box and this is not the CT box (a clone or a copy "
                   "of the CT box?). penhmain would treat it as a material that does not exist.")
    return out


def new_ct_errors(old: CompiledGeometry | None, new: CompiledGeometry) -> list[str]:
    """Errores de colocación del CT que ``new`` tiene y ``old`` no: para rechazar una edición."""
    before = set(ct_placement_errors(old)) if old is not None else set()
    return [m for m in ct_placement_errors(new) if m not in before]
