"""Usar los .mat que el usuario ya tiene en vez de generarlos (0.22.3).

Rafael (2026-12-13): «cuando seleccionas el material, que te diga si generarlo o abrirlo de uno ya existente, en el
recuadro de abajo a la izquierda y en el resto de sitios que sea necesario: mucha gente tiene su archivo de material
de hace años y simplemente quiere vincularlo con el de la simulación».

Dónde se ofrece: el panel Materiales (al elegir un material cuyo .mat falta, su línea bajo la tabla: «generarlo con
penhmat» o «usar un .mat que ya tienes»; y el menú contextual), el diálogo de un material («Usar uno que ya tengo»),
«Asignar materiales…» («.mat que ya tengo…» en cada fila) y la lista de pasos de la pestaña «.in». Lo que se hace con
cada fichero lo decide :mod:`argus.penhan.mat_link`: se copia a la carpeta del .in (sin reemplazar nunca otro fichero)
y su nombre va a la línea MFNAME, con el del material de su cabecera.

Varios a la vez (:func:`use_existing`): los ficheros se emparejan con los materiales por su nombre («aire.mat» con el
material cuyo MFNAME es aire.mat), después por su número de la lista de PENELOPE y, si queda uno de cada, entre sí; lo
que no se sabe se pregunta.
"""

from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from ..core.numfmt import plural
from ..penhan.mat_link import MatLink, apply_link, plan_link
from ..penhan.materials import (
    MaterialRow,
    hadron_data_needed,
    known_number,
    listed_number,
    match_material,
    materials_table,
    read_mat_header,
    set_material,
    set_recipe,
)

SETTINGS_KEY = "materials/existing_dir"  # la última carpeta de la que se tomó un .mat
FILTER = "PENELOPE material files (*.mat *.MAT);;All files (*)"


def start_dir(host) -> str:
    v = host.settings.value(SETTINGS_KEY) if getattr(host, "settings", None) is not None else None
    if v and Path(str(v)).is_dir():
        return str(v)
    folder = in_folder(host)
    return str(folder) if folder is not None else ""


def remember_dir(host, path: str | Path) -> None:
    if getattr(host, "settings", None) is not None:
        host.settings.setValue(SETTINGS_KEY, str(Path(path).parent))


def in_folder(host) -> Path | None:
    """La carpeta del .in (o, sin guardar todavía, la de su geometría): donde penhmain busca los .mat."""
    if host.input is None:
        return None
    s = host.session
    folder = host.input.folder or (s.path.parent if s is not None and getattr(s, "path", None) is not None else None)
    return Path(folder) if folder is not None else None


def hadrons_of(host) -> bool | None:
    return hadron_data_needed(host.input.doc, host._penhan_database()) if host.input is not None else True


def material_number(row: MaterialRow, mlist) -> int | None:
    """El número de la lista de PENELOPE del material de una fila (por el nombre que dice el .in)."""
    k = known_number(row.description, mlist)
    if k is not None:
        return k
    item = match_material(row.description, mlist) if row.description else None
    return item[0] if item is not None else None


def pair_files(files: list[Path], targets: list[MaterialRow], mlist) -> tuple[dict[int, Path], list[Path]]:
    """Empareja ficheros con materiales: por el nombre del fichero (el de su línea MFNAME), por el número de la lista
    de PENELOPE (el de la cabecera del fichero y el del nombre del material) y, si queda uno de cada, entre sí.
    Devuelve {material: fichero} y los ficheros que quedan sin material."""
    pairs: dict[int, Path] = {}
    left = list(files)
    free = [r for r in targets]

    def take(f: Path, r: MaterialRow) -> None:
        pairs[r.number] = f
        left.remove(f)
        free.remove(r)

    for f in list(left):
        r = next((r for r in free if r.fname and r.fname.lower() == f.name.lower()), None)
        if r is not None:
            take(f, r)
    for f in list(left):
        h = read_mat_header(f)
        if h is None or not h.penelope_id:
            continue
        same = [r for r in free if material_number(r, mlist) == h.penelope_id]
        if len(same) == 1:
            take(f, same[0])
    if len(left) == 1 and len(free) == 1:
        take(left[0], free[0])
    return pairs, left


def description_for(row: MaterialRow | None, link: MatLink) -> str:
    """El nombre del material tras usar ``link``: el que tenía, si es el mismo material de la lista de PENELOPE
    («Agua líquida (PENELOPE 278)» con un .mat del n.º 278); si no, el de la cabecera del fichero."""
    if row is not None and row.description and link.header is not None and link.header.penelope_id and \
            listed_number(row.description) == link.header.penelope_id:
        return row.description
    return link.description


def apply_links(host, links: list[MatLink]) -> bool:
    """Copia a la carpeta del .in los ficheros de ``links``; si alguno no se puede, lo dice y devuelve False (los
    que ya se han copiado se quedan: no reemplazan nada)."""
    for lk in links:
        try:
            apply_link(lk)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(host, "ARGUS", f"{lk.source.name} could not be copied to the folder of the .in: "
                                f"{exc}.\n\nThe .in has not been changed.")
            return False
    return True


def choose_for(host, number: int, pending: set[str] | frozenset = frozenset()) -> tuple[MatLink, str] | None:
    """Pide un .mat que ya se tiene para el material ``number`` (para «Asignar materiales…»): (lo que se hará, el
    nombre del material), sin copiar ni cambiar nada todavía; None si se cancela o no vale (ya se ha dicho)."""
    folder = in_folder(host)
    if folder is None:
        QMessageBox.information(host, "ARGUS", "Save the .in first: the .mat file is copied to its folder.")
        return None
    mf = host.input.doc.find("MFNAME")
    path, _ = QFileDialog.getOpenFileName(host, f"A .mat file you already have for material {number}",
                                          start_dir(host), FILTER)
    if not path:
        return None
    remember_dir(host, path)
    taken = {ln.text.strip() for i, ln in enumerate(mf, start=1) if ln.text and i != number} | set(pending)
    link = plan_link(path, folder, taken, hadrons=hadrons_of(host), mlist=host.materials._mlist)
    if not link.ok:
        QMessageBox.warning(host, "ARGUS", link.error or "This file cannot be used.")
        return None
    rows = {r.number: r for r in materials_table(host.input.doc, None, folder)}
    return link, description_for(rows.get(number), link)


def use_existing(host, numbers: list[int] | None = None) -> bool:
    """Los .mat que el usuario ya tiene para los materiales ``numbers`` (None: los que faltan en la carpeta, o todos
    si no falta ninguno): los elige, se emparejan, se copian y se escriben en el .in (un solo paso de deshacer). True
    si se ha usado alguno."""
    if host.input is None or not host._settle():
        return False
    folder = in_folder(host)
    if folder is None:
        QMessageBox.information(host, "ARGUS", "Save the .in first: the .mat files are copied to its folder, where "
                                "penhmain looks for them.")
        return False
    s = host.session
    geo = s.geo if s is not None and s.ok else None
    doc = host.input.doc
    rows = [r for r in materials_table(doc, geo, folder, host._penhan_database()) if r.declared]
    if not rows:
        QMessageBox.information(host, "ARGUS", "The .in declares no material yet (MFNAME): add one first.")
        return False
    if numbers:
        targets = [r for r in rows if r.number in set(numbers)]
    else:
        targets = [r for r in rows if not r.exists] or rows
    if not targets:
        return False
    if len(targets) == 1:
        r = targets[0]
        title = f"A .mat file you already have for material {r.number} ({r.fname})"
        path, _ = QFileDialog.getOpenFileName(host, title, start_dir(host), FILTER)
        files = [Path(path)] if path else []
    else:
        title = "The .mat files you already have (one or several)"
        paths, _ = QFileDialog.getOpenFileNames(host, title, start_dir(host), FILTER)
        files = [Path(p) for p in paths]
    if not files:
        return False
    remember_dir(host, files[0])
    mlist = host.materials._mlist
    pairs, left = pair_files(files, targets, mlist)
    for f in left:  # los que no se sabe de qué material son: se pregunta
        free = [r for r in targets if r.number not in pairs]
        if not free:
            break
        options = [f"Material {r.number} ({r.fname}{', ' + r.description if r.description else ''})" for r in free]
        options.append("Do not use this file")
        choice, ok = QInputDialog.getItem(host, "ARGUS", f"Which material is {f.name}?", options, 0, False)
        if not ok:
            return False
        if choice in options[:-1]:
            pairs[free[options.index(choice)].number] = f
    if not pairs:
        return False
    # Lo que se hará con cada uno (los nombres que ya tienen los demás no se pueden repetir).
    by_n = {r.number: r for r in rows}
    hadrons = hadrons_of(host)
    links: dict[int, MatLink] = {}
    planned: set[str] = set()
    for n in sorted(pairs):
        # (Sin pedir un nombre: el del fichero si está libre o es el mismo fichero; si en la carpeta hay otro
        # distinto con ese nombre, uno parecido, «aire2.mat», en vez de no poder usarlo.)
        taken = {o.fname for o in rows if o.number != n and o.number not in pairs and o.fname} | planned
        lk = plan_link(pairs[n], folder, taken, hadrons=hadrons, mlist=mlist)
        links[n] = lk
        if lk.ok:
            planned.add(lk.fname)
    good = {n: lk for n, lk in links.items() if lk.ok}
    bad = {n: lk for n, lk in links.items() if not lk.ok}
    lines = []
    for n, lk in sorted(links.items()):
        head = f"<b>Material {n}</b> ← {html.escape(lk.source.name)}: "
        if not lk.ok:
            lines.append(head + f"<span style='color:#b42318'>✖ {html.escape(lk.error or '')}</span>")
            continue
        extra = "".join(f"<br><span style='color:#8a5a00'>⚠ {html.escape(w)}</span>" for w in lk.warnings)
        extra += "".join(f"<br>{html.escape(t)}" for t in lk.notes)
        lines.append(head + html.escape(lk.summary()) + extra)
    unusual = bool(bad) or any(lk.warnings or lk.notes for lk in good.values()) or len(pairs) < len(files)
    if unusual or len(good) > 1:
        if not good:
            QMessageBox.warning(host, "ARGUS", "<br><br>".join(lines))
            return False
        unused = [f.name for f in files if f not in pairs.values()]
        tail = (f"<br><br>Not used: {html.escape(', '.join(unused))}." if unused else "")
        box = QMessageBox(QMessageBox.Icon.Question, "ARGUS", "<br><br>".join(lines) + tail, parent=host)
        go = box.addButton(f"Use {plural(len(good), 'file')}" if len(good) > 1 else "Use it",
                           QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(go)
        box.exec()
        accepted = box.clickedButton() is go
        box.deleteLater()
        if not accepted:
            return False
    if not apply_links(host, list(good.values())):
        host.materials.refresh()
        return False
    descs = {n: description_for(by_n.get(n), lk) for n, lk in good.items()}

    def apply(d):
        for n, lk in good.items():
            set_material(d, n, fname=lk.fname, description=descs[n])
            set_recipe(d, n, None)  # el material es el del fichero: sin la composición para generarlo

    what = f"material {next(iter(good))}" if len(good) == 1 else plural(len(good), "material")
    try:
        host.input.edit(f"Use your .mat file for {what}" if len(good) == 1 else f"Use your .mat files for {what}",
                        apply)
    except ValueError as exc:
        QMessageBox.warning(host, "ARGUS", f"The .in has not been changed: {exc}")
        return False
    host.materials.refresh()
    host._refresh_messages()
    names = ", ".join(f"{n}: {lk.fname}" for n, lk in sorted(good.items()))
    host.statusBar().showMessage(f"Using your .mat {'file' if len(good) == 1 else 'files'} ({names}), in the folder "
                                 "of the .in; save the .in to write it.", 10000)
    return True


__all__ = ["FILTER", "SETTINGS_KEY", "apply_links", "choose_for", "description_for", "in_folder", "pair_files",
           "use_existing"]
