"""Several cases open at once, each in its tab, and the session (0.20.0, ADR-029).

Rafael asked (30-10-2026) to open several files in tabs, to have several geometries open (even simulating) and switch
between them easily, with the main window and the simulation window each with its own tabs, and to get the previous
session back when ARGUS is opened: asking, or without asking when a simulation was running.

The main window has one set of views and panels; each tab keeps what is its own (``CaseTab``): the geometry
(GeometrySession) and the .in (InputController), their controllers with their undo, the slice and the 3D camera. To
show a tab, the window takes those and shows them; the others stay in memory, with their unsaved changes.

The session (``save_session`` / ``read_session``) is the list of files of each tab, the tab shown and the simulations
open in the simulation window, in the settings of ARGUS.
"""

from __future__ import annotations

import dataclasses
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

EMPTY_TAB = "No case"
SESSION_KEY = "session/cases"  # JSON: {"cases": [{"in": path|None, "geo": path|None}], "active": i, "results": {...}}


@dataclass
class CaseTab:
    """A case open in the main window, while another one is shown: everything that is its own."""

    session: object = None  # GeometrySession
    input: object = None  # InputController
    geo_ctrl: object = None  # GeoController
    case_problem: str | None = None
    timeline: list = field(default_factory=list)  # the undo of the case (``MainWindow._timeline``)
    redo_list: list = field(default_factory=list)
    last_follow_notes: list = field(default_factory=list)
    view_state: dict | None = None  # the slice and the 3D camera (``capture_view_state``)

    @property
    def empty(self) -> bool:
        return self.session is None and self.input is None


def case_paths(session, ctrl) -> tuple[Path | None, Path | None]:
    """(the .in, the geometry) of a case, as saved files (None if not saved yet)."""
    in_path = Path(ctrl.path) if ctrl is not None and getattr(ctrl, "path", None) else None
    geo_path = Path(session.path) if session is not None and getattr(session, "path", None) else None
    return in_path, geo_path


def case_label(session, ctrl) -> str:
    """The text of the tab: the .in (or the geometry), with «*» if something is not saved."""
    if ctrl is not None:
        name = getattr(ctrl, "name", None) or "new .in"
        dirty = bool(getattr(ctrl, "dirty", False))
    elif session is not None:
        name = getattr(session, "name", None) or "geometry"
        dirty = False
    else:
        return EMPTY_TAB
    return name + ("*" if dirty else "")


def same_file(a, b) -> bool:
    if a is None or b is None:
        return False
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))


# ---------------------------------------------------------------------------------------------------------------------
# The views of a case
# ---------------------------------------------------------------------------------------------------------------------

def capture_view_state(view, view3d) -> dict:
    """The slice (plane, center, zoom) and the 3D view (camera, clipping point, hidden bodies, materials seen)."""
    plane = view.plane
    if dataclasses.is_dataclass(plane):  # a copy: the view replaces its plane, but nothing must change the saved one
        plane = dataclasses.replace(plane, origin=plane.origin.copy(), u=plane.u.copy(), v=plane.v.copy())
    st = {"plane": plane, "center": tuple(view.center), "scale": float(view.scale)}
    auto = getattr(view, "auto_fitted", None)
    st["auto_fit"] = bool(auto()) if callable(auto) else False  # (the automatic framing follows the size of the view)
    cam = getattr(view3d, "camera", None)
    if cam is not None:
        st["camera"] = cam.copy()
    clip = getattr(view3d, "clip_point", None)
    if clip is not None:
        st["clip_point"] = [float(v) for v in clip]
    st["hidden"] = set(getattr(view3d, "hidden_bodies", set()))
    st["visibility"] = dict(getattr(view3d, "material_visibility", {}))
    return st


def restore_view_state(view, view3d, st: dict | None) -> None:
    """Puts back what ``capture_view_state`` saved (after showing the geometry of the case in the views)."""
    import numpy as np

    if not st:
        return
    if view.session is not None and getattr(view.session, "ok", False):
        view.plane = st.get("plane", view.plane)
        if st.get("auto_fit") and callable(getattr(view, "fit", None)):
            # It was the automatic framing: it is framed again, for the size the view has now (the case may have been
            # left with the view in another tab, with another size).
            view.fit()
        else:
            view.center = tuple(st.get("center", view.center))
            view.scale = float(st.get("scale", view.scale))
            view._request(quick=False)
            view.viewChanged.emit()
    if getattr(view3d, "session", None) is None or not getattr(view3d.session, "ok", False):
        return
    if st.get("hidden"):
        n = view3d.session.geo.nbodys
        view3d.hidden_bodies = {kb for kb in st["hidden"] if 1 <= kb <= n}
    if st.get("visibility"):
        view3d.set_material_visibility(st["visibility"])
    elif st.get("hidden"):
        view3d._colors_changed()
    if "clip_point" in st:
        view3d.clip_point = np.asarray(st["clip_point"], dtype=float)
        view3d._sync_clip_widgets()
    if "camera" in st:
        view3d.camera = st["camera"].copy()
        view3d._camera_changed()


# ---------------------------------------------------------------------------------------------------------------------
# The session
# ---------------------------------------------------------------------------------------------------------------------

def save_session(settings, cases: list[tuple[Path | None, Path | None]], active: int, results: dict | None = None
                 ) -> None:
    """Notes the open files (``cases``: (.in, geometry) of each tab; a tab with neither saved is not noted)."""
    items = []
    act = -1
    for i, (in_path, geo_path) in enumerate(cases):
        if in_path is None and geo_path is None:
            continue
        if i == active:
            act = len(items)
        items.append({"in": str(in_path) if in_path is not None else None,
                      "geo": str(geo_path) if geo_path is not None else None})
    data = {"cases": items, "active": max(act, 0), "results": results or {}}
    settings.setValue(SESSION_KEY, json.dumps(data))


def read_session(settings) -> dict:
    """What ``save_session`` noted: {"cases": [{"in", "geo"}], "active": i, "results": {...}}, only with the files that
    still exist."""
    try:
        data = json.loads(str(settings.value(SESSION_KEY, "") or "{}"))
    except (TypeError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    cases = []
    was_active = data.get("active", 0) if type(data.get("active", 0)) is int else 0
    active = 0
    for i, c in enumerate(data.get("cases") or []):
        if not isinstance(c, dict):
            continue
        in_path = c.get("in") if isinstance(c.get("in"), str) and os.path.isfile(c.get("in")) else None
        geo_path = c.get("geo") if isinstance(c.get("geo"), str) and os.path.isfile(c.get("geo")) else None
        if in_path or geo_path:
            if i == was_active:
                # The tab that was shown, by its place among those that are still there (0.22.0: with a file of the
                # session deleted or moved, the number noted pointed to another case, or to none).
                active = len(cases)
            cases.append({"in": in_path, "geo": geo_path})
    results = data.get("results") if isinstance(data.get("results"), dict) else {}
    folders = [f for f in results.get("tabs") or [] if isinstance(f, str) and os.path.isdir(f)]
    results = {"tabs": folders, "visible": bool(results.get("visible")),
               "active": results.get("active", 0) if isinstance(results.get("active", 0), int) else 0}
    return {"cases": cases, "active": active if isinstance(active, int) and 0 <= active < len(cases) else 0,
            "results": results}


def clear_session(settings) -> None:
    settings.remove(SESSION_KEY)


def session_text(cases: list[dict]) -> str:
    """«caso.in, otro.in and 2 more»."""
    names = [Path(c["in"] or c["geo"]).name for c in cases]
    if len(names) <= 3:
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return ", ".join(names[:3]) + f" and {len(names) - 3} more"


__all__ = ["CaseTab", "EMPTY_TAB", "SESSION_KEY", "capture_view_state", "case_label", "case_paths", "clear_session",
           "read_session", "restore_view_state", "same_file", "save_session", "session_text"]
