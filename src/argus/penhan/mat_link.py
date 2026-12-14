"""Use a .mat file the user already has (0.22.3): instead of generating it with penhmat.

Rafael (2026-12-13): many users have material files made years ago and only want to link them to the simulation.
penhmain reads the file of each MFNAME line from the folder of the .in, with a name of at most 20 characters (columns
8-27), so “linking” a file means: copy it to that folder (never replacing a different file there) and write its name
in the MFNAME line. The name of the material (the comment of that line) comes from the header of the file.

What is checked before using it:

* that it is a material data file of PENELOPE 2018, the version of penhan (PEMATR stops with “Corrupt material data
  file”, IRETRN 1009, with one of another version: :data:`argus.penhan.materials.PENELOPE_MAT_LINE`);
* the ENDF files it lists, if the simulation needs heavy-particle data: those next to it are copied with it; the
  rest are copied from the ENDF folder by “Generate .mat and ENDF…”, as for any other .mat.

Nothing here touches the .in: :func:`plan_link` says what would be done and :func:`apply_link` copies the files.
"""

from __future__ import annotations

import filecmp
import os
import re
import shutil
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from ..core.numfmt import plural
from .materials import MatHeader, mat_filename_problem, read_mat_header, read_mat_nuclear

MAX_NAME = 20  # penhmain lee el nombre de MFNAME en las columnas 8-27


@dataclass
class MatLink:
    """Lo que se haría para usar ``source`` como el .mat de un material."""

    source: Path
    folder: Path
    fname: str = ""  # el nombre en la carpeta del .in (el de la línea MFNAME)
    copy: bool = False  # copiarlo a la carpeta con ese nombre (False: ya está allí, el mismo fichero o uno igual)
    header: MatHeader | None = None
    description: str = ""  # el nombre del material (de la cabecera del fichero)
    endf: list[str] = field(default_factory=list)  # ficheros ENDF que lista, que faltan y están a su lado: se copian
    endf_missing: list[str] = field(default_factory=list)  # los que no están en ninguna de las dos carpetas
    error: str | None = None  # por qué no se puede usar
    warnings: list[str] = field(default_factory=list)  # lo que penhmain diría al leerlo (se puede usar igual)
    notes: list[str] = field(default_factory=list)  # lo que se hace (copiarlo con otro nombre…)

    @property
    def ok(self) -> bool:
        return self.error is None and bool(self.fname)

    def summary(self) -> str:
        """Una o dos frases: qué material es y qué se hará con el fichero."""
        if self.error:
            return self.error
        h = self.header
        what = self.description or self.source.name
        if h is not None and h.density:
            what += f", {h.density:.4g} g/cm³"
        if self.copy:
            act = f"It will be copied to the folder of the .in as {self.fname}"
        else:
            act = f"{self.fname} is already in the folder of the .in"
        if self.endf:
            act += f", with {plural(len(self.endf), 'ENDF file')} found next to it"
        return f"{what}. {act}."


def material_name(header: MatHeader | None, fallback: str, mlist: list[tuple[int, str]] | None = None) -> str:
    """El nombre del material para la línea MFNAME: con un número de la lista de PENELOPE, como lo escribe ARGUS al
    elegirlo de ella («Water, liquid (PENELOPE 278)», con el nombre de ``mlist`` si está; si no, el de la cabecera);
    sin él, el de la cabecera; sin cabecera, ``fallback``."""
    if header is None or not header.name:
        return fallback
    name = " ".join(header.name.split())
    if header.penelope_id:
        listed = dict(mlist or ()).get(header.penelope_id)
        return f"{listed or name} (PENELOPE {header.penelope_id})"
    return name


def _plain_stem(stem: str) -> str:
    """El nombre sin tildes ni caracteres que no se deben usar en un nombre de fichero."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", stem) if not unicodedata.combining(c))
    plain = re.sub(r"[^A-Za-z0-9._+\-]+", "_", plain).strip("._")
    return plain or "material"


def _listing(folder: Path) -> dict[str, Path]:
    try:
        return {p.name.lower(): p for p in folder.iterdir() if p.is_file()}
    except OSError:
        return {}


def _same_content(a: Path, b: Path) -> bool:
    try:
        return filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


def _same_path(a: Path, b: Path) -> bool:
    try:
        return a.exists() and b.exists() and os.path.samefile(a, b)
    except OSError:
        return False


def free_name(stem: str, ext: str, taken: set[str], listing: dict[str, Path], source: Path | None = None) -> str:
    """Un nombre de 20 caracteres como mucho que no es el de otro material del .in ni el de otro fichero de la carpeta
    (sí el de uno igual que ``source``): «agua.mat», «agua2.mat»… Sin distinguir mayúsculas (en Windows son el mismo
    fichero)."""
    ext = ext if re.fullmatch(r"\.[A-Za-z0-9]{1,4}", ext or "") else ".mat"
    stem = _plain_stem(stem)
    low_taken = {t.lower() for t in taken}
    for k in range(1, 1000):
        suffix = "" if k == 1 else str(k)
        cand = stem[:MAX_NAME - len(ext) - len(suffix)] + suffix + ext
        if cand.lower() in low_taken:
            continue
        have = listing.get(cand.lower())
        if have is None or (source is not None and _same_content(source, have)):
            return cand
    raise ValueError("no free file name in the folder of the .in")


def plan_link(source: str | os.PathLike, folder: str | os.PathLike, taken: set[str] | None = None, *,
              hadrons: bool | None = True, fname: str | None = None,
              mlist: list[tuple[int, str]] | None = None) -> MatLink:
    """Qué se hará para usar ``source`` como el .mat de un material del .in de ``folder``.

    ``taken``: los ficheros de los demás materiales del .in (no se pueden repetir). ``hadrons``: si la simulación lee
    los datos de hadrones (:func:`argus.penhan.materials.hadron_data_needed`: True, False o None si depende del
    radionúclido); solo entonces importan los ficheros ENDF. ``fname``: el nombre que se quiere en la carpeta (si no,
    el del fichero, o uno libre parecido). ``mlist``: la lista de PENELOPE (para el nombre del material)."""
    src = Path(source)
    out = MatLink(src, Path(folder))
    taken = set(taken or ())
    if not src.is_file():
        out.error = f"{src.name} is not a file that can be read."
        return out
    head = read_mat_header(src)
    out.header = head
    out.description = material_name(head, src.stem, mlist)
    if head is None:
        out.error = (f"{src.name} is not a PENELOPE material data file (its first line is not “PENELOPE … "
                     "Material data file”): penhmain could not read it.")
        return out
    if not head.current:
        out.error = (f"{src.name} is a material data file of {head.version or 'another version of PENELOPE'}, and "
                     "penhmain reads only those of PENELOPE 2018 (it would stop with “Corrupt material data file”, "
                     "IRETRN 1009). Generate the material with penhmat instead.")
        return out
    folder_p = out.folder
    listing = _listing(folder_p)
    low_taken = {t.lower() for t in taken}
    inside = _same_path(src.parent, folder_p)
    wanted = (fname or "").strip()
    if wanted:
        problem = mat_filename_problem(wanted)
        if problem:
            out.error = problem
            return out
        if wanted.lower() in low_taken:
            out.error = f"{wanted} is already the file of another material of the .in."
            return out
        have = listing.get(wanted.lower())
        if have is not None and not _same_path(have, src) and not _same_content(have, src):
            out.error = (f"There is already another file called {have.name} in the folder of the .in; ARGUS does not "
                         "replace files: choose another name.")
            return out
        out.fname = wanted
        out.copy = have is None
    elif inside and mat_filename_problem(src.name) is None and src.name.lower() not in low_taken:
        out.fname, out.copy = src.name, False  # ya está en la carpeta del .in
    else:
        name_ok = mat_filename_problem(src.name) is None
        if name_ok and src.name.lower() not in low_taken and (
                (have := listing.get(src.name.lower())) is None or _same_content(have, src)):
            out.fname = have.name if have is not None else src.name
            out.copy = have is None
        else:
            try:
                out.fname = free_name(src.stem, src.suffix, taken, listing, src)
            except ValueError as exc:
                out.error = str(exc)
                return out
            have = listing.get(out.fname.lower())
            out.copy = have is None
            why = ("its name is not valid for penhmain: " + (mat_filename_problem(src.name) or "").rstrip(".")
                   if not name_ok else
                   "another material of the .in already uses that name" if src.name.lower() in low_taken else
                   f"there is already a different {src.name} in the folder")
            out.notes.append(f"It is used as {out.fname} ({why}).")
        if out.copy is False and not inside:
            out.notes.append(f"The folder of the .in already has an identical copy ({out.fname}): it is not copied "
                             "again.")
    # Los ficheros ENDF (solo si penhmain lee los datos de hadrones).
    nuc = read_mat_nuclear(src)
    if hadrons is not False:
        if nuc is None or nuc.nisot is None:
            out.warnings.append("It has no heavy-particle data (it was not generated with penhmat): penhmain needs "
                                "them to simulate protons, alphas or neutrons"
                                + (" (here it depends on the radionuclide)." if hadrons is None else "."))
        elif nuc.uses_endf:
            names = [f for f, _iza, _ab in nuc.isotopes]
            here = {k for k in _listing(folder_p)}
            beside = _listing(src.parent)
            for f in names:
                if f.lower() in here:
                    continue
                if f.lower() in beside and not inside:
                    out.endf.append(beside[f.lower()].name)
                else:
                    out.endf_missing.append(f)
            if out.endf_missing:
                n = len(out.endf_missing)
                out.notes.append(f"{plural(n, 'ENDF file')} that it lists {'is' if n == 1 else 'are'} not next to it: "
                                 "“Generate .mat and ENDF…” copies them from the ENDF folder of penhan.")
    return out


def apply_link(link: MatLink) -> list[str]:
    """Copia a la carpeta del .in lo que dice ``link`` (el .mat y los ENDF que estaban a su lado), sin reemplazar
    nunca un fichero distinto: devuelve los nombres copiados. ``OSError`` si no se puede copiar (o si mientras tanto
    ha aparecido otro fichero con ese nombre)."""
    if not link.ok:
        raise ValueError(link.error or "nothing to link")
    done: list[str] = []
    link.folder.mkdir(parents=True, exist_ok=True)
    jobs = [(link.source, link.folder / link.fname)] if link.copy else []
    jobs += [(link.source.parent / f, link.folder / f) for f in link.endf]
    for src, dst in jobs:
        if dst.exists():
            if _same_path(src, dst) or _same_content(src, dst):
                continue
            raise FileExistsError(f"{dst.name} already exists in the folder of the .in (ARGUS does not replace "
                                  "files)")
        tmp = dst.with_name(dst.name + ".argus-tmp")
        shutil.copy2(src, tmp)
        try:
            os.replace(tmp, dst)
        except OSError:
            tmp.unlink(missing_ok=True)
            raise
        done.append(dst.name)
    return done


__all__ = ["MAX_NAME", "MatLink", "apply_link", "free_name", "material_name", "plan_link"]
