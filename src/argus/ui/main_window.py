"""Ventana principal de ARGUS."""

from __future__ import annotations

import json
import math
import os
import shutil
from pathlib import Path

import numpy as np
from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QDockWidget,
    QFileDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSlider,
    QSplitter,
    QStyle,
    QTabBar,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..core.files import SaveError, backup_file, same_content, write_files, write_latin1
from ..core.numfmt import plural
from ..ct.importer import split_summary
from ..pengeom import edit as ge
from ..pengeom import placement as pl
from ..pengeom import surfaces as sf
from ..pengeom.duplicate import materialize_clone
from ..pengeom.edit import FACE_NAMES
from ..pengeom.extent import element_box, element_extent, locate_bound, locator_for, source_extent
from ..pengeom.identity import is_identity, renumber_map
from ..pengeom.newgeo import new_geometry
from ..pengeom.parinp import parinp_uses
from ..pengeom.parser import load_geometry
from ..pengeom.writer import write_geo_text
from ..penhan import sections as sc
from ..penhan import source_edit as se
from ..penhan.follow import follow_geometry, references_to
from ..penhan.inputfile import parse_in_text
from ..penhan.materials import (
    MAXMAT,
    add_material,
    ct_tissues,
    distinct_isotopes,
    hadron_data_needed,
    material_description,
    material_recipe,
    materials_table,
    materials_txt,
    no_endf_reason,
    remove_last_material,
    set_material,
    set_recipe,
    write_materials_txt,
)
from ..penhan.quickscan import inputs_for_geometry, looks_like_input
from ..penhan.simfolder import in_name_problem
from ..penhan.template import complete_for_geometry, new_input_document, scratch_input_document
from ..penhan.validate import validate_case
from ..render.colors import material_color
from ..render.raytrace import RayTracer
from ..render.slice2d import nice_length
from ..session import open_case, open_geometry, provisional_parinp_notes, session_from_document
from .add_body_dialog import AddBodyDialog
from .add_material_dialog import AddMaterialDialog
from .case_tabs import EMPTY_TAB, CaseTab, capture_view_state, case_label, case_paths, restore_view_state, same_file
from .choose_input_dialog import GEOMETRY_ONLY, ChooseInputDialog
from .complex_geo.workspace import ComplexGeometryWorkspace
from .duplicate_dialog import DuplicateDialog
from .geo_controller import GeoController
from .geo_panel import GeometryEditPanel
from .glue_dialog import GlueDialog, glue_candidates
from .icons import ICON_STYLES, argus_icon, icon_style, set_icon_style
from .input_controller import InputController, input_geomfn
from .materials_panel import MaterialsPanel
from .new_geometry_dialog import NewGeometryDialog
from .panels import (
    GeometryTree,
    InputTextView,
    MessagesPanel,
    PropertiesPanel,
    SourceText,
    body_title,
)
from .screen_fit import fit_to_screen
from .settings import (
    app_settings,
    ct_density_fixed,
    cttrack_fixed,
    remember_sim_folder,
    results_folder_for,
    set_cttrack_fixed,
)
from .sim_panel import SimulationPanel
from .slice_view import SliceViewWidget
from .source_panel import SourcePanel
from .spectrum_dialog import SpectrumDialog
from .spinbox import DecimalSpinBox
from .surface_dialog import SurfaceDialog
from .view3d import HIDDEN, OPAQUE, TRANSLUCENT, View3D
from .wheel_guard import install_shortcut_guard, install_wheel_guard
from .wrap_dialog import WrapDialog

OPEN_FILTER = ("ARGUS files (*.in *.IN *.geo *.GEO);;penhmain input files (*.in *.IN);;"
               "PENGEOM geometry files (*.geo *.GEO);;All files (*)")
IN_FILTER = "penhmain input files (*.in);;All files (*)"
GEO_FILTER = "PENGEOM geometry files (*.geo *.GEO);;All files (*)"
GEOMFN_MAX = 20  # penhmain lee GEOMFN con A20
SB = QMessageBox.StandardButton
# La pregunta de guardar el .geo y el .in que lo sigue (van juntos).
PAIR_BUTTONS = {SB.Save: "Save both", SB.Discard: "Save neither"}


def _looks_like_geometry(path) -> bool:
    """¿Parece una geometría de PENGEOM? Una línea de 64 ceros (la que separa los elementos) en su principio."""
    try:
        with open(path, "rb") as f:
            head = f.read(16384)
    except OSError:
        return False
    return any(ln.rstrip(b" \t\r").startswith(b"0" * 64) for ln in head.split(b"\n")[:200])


def _same_path(a, b) -> bool:
    if a is None or b is None:
        return False
    try:
        return os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))
    except (TypeError, ValueError):
        return False


class _Declined(ge.EditError):
    """El usuario no ha querido hacer el cambio de la geometría (no se avisa de nada más)."""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        install_wheel_guard()  # la rueda no cambia valores de campos que no se han pulsado
        self.setWindowTitle("ARGUS")
        self.setWindowIcon(argus_icon())
        fit_to_screen(self, 1400, 880)
        self.session = None  # GeometrySession
        self.input: InputController | None = None
        self.geo_ctrl: GeoController | None = None
        # Deshacer común al .in y al .geo: el último cambio, sea del fichero que sea. Cada entrada es
        # (pila, índice, grupo): los pasos de un mismo grupo (un cambio del .geo y el del .in que lo sigue)
        # se deshacen y rehacen juntos.
        self._timeline: list[tuple[object, int, int]] = []
        self._redo_list: list[tuple[object, int, int]] = []
        self._in_undo = False
        self._group = 0
        self._group_seq = 0
        self.last_follow_notes: list[str] = []
        self.material_colors: dict[int, str] = {}
        self.material_names: dict[int, str] = {}
        self.case_problem: str | None = None
        self.settings = app_settings()
        # Las ejecuciones de penhmain lanzadas desde ARGUS (0.19.0): su Terminal, pararlas, y al abrir ARGUS las que
        # siguieron simulando mientras estaba cerrado.
        from .runs import RunManager

        self.runs = RunManager(self.settings, self)
        self.runs.restored.connect(self._runs_restored)
        self.runs.ended.connect(self._run_ended)
        self.runs.changed.connect(self._update_runs_indicator)
        self.runs.ticked.connect(self._update_runs_indicator)
        self.runs.changed.connect(self._update_case_tab)  # (● on the tab of a case that is running)
        # Cajas exactas de los elementos (para pegar), de la geometría actual.
        self._extent_geo = None
        self._extent_cache: dict[int, tuple] = {}
        self._analytic_cache: dict[int, tuple] = {}
        self._parts_cache: dict[tuple, list] = {}
        self._source_cache: dict[int, tuple] = {}
        self._bound_cache: dict[int, tuple] = {}
        self._own_tracer = None
        self._mdrag: dict | None = None  # arrastre de un módulo en el corte

        self.view = SliceViewWidget(self)
        self.view3d = View3D(self, backend=os.environ.get("ARGUS_3D", "auto"))
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.addWidget(self.view)
        self.splitter.addWidget(self.view3d)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        self.view_tab = QWidget()
        vt = QVBoxLayout(self.view_tab)
        vt.setContentsMargins(0, 0, 0, 0)
        vt.addWidget(self.splitter)
        self.central = QTabWidget(self)
        self.central.setDocumentMode(True)
        self.central.addTab(self.view_tab, "Geometry")
        # 0.20.0 (ADR-029): a tab for each case open (its geometry and its .in), above everything; the views and the
        # panels show the one chosen, and the others keep their unsaved changes and their undo.
        self.cases: list[CaseTab] = [CaseTab()]
        self.case_index = 0
        self.case_bar = QTabBar(self)
        self.case_bar.setDocumentMode(True)
        self.case_bar.setTabsClosable(True)
        self.case_bar.setMovable(True)
        self.case_bar.setExpanding(False)
        self.case_bar.setUsesScrollButtons(True)
        self.case_bar.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.case_bar.addTab(EMPTY_TAB)
        holder = QWidget(self)
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(0)
        hl.addWidget(self.case_bar)
        hl.addWidget(self.central, 1)
        self.setCentralWidget(holder)
        self._preview_session = None  # vista previa de «Geometrías complejas» en las vistas (o None)
        self._dock_state = None
        self.view_mode = "2d"

        self.tree = GeometryTree()
        self.props = PropertiesPanel()
        self.source = SourceText()
        self.input_text = InputTextView()
        self.messages = MessagesPanel()
        self.materials = MaterialsPanel()
        self.source_panel = SourcePanel()
        self.sim_panel = SimulationPanel()
        self.geo_panel = GeometryEditPanel()
        area = Qt.DockWidgetArea
        self.dock_tree = self._dock("Geometry", self.tree, area.LeftDockWidgetArea)
        self.dock_mats = self._dock("Materials", self.materials, area.LeftDockWidgetArea)
        self.dock_srcpanel = self._dock("Source", self.source_panel, area.RightDockWidgetArea)
        self.dock_sim = self._dock("Simulation", self.sim_panel, area.RightDockWidgetArea)
        self.dock_props = self._dock("Properties", self.props, area.RightDockWidgetArea)
        self.dock_edit = self._dock("Edit", self.geo_panel, area.RightDockWidgetArea)
        self.dock_source = self._dock(".geo text", self.source, area.RightDockWidgetArea)
        self.dock_input = self._dock(".in text", self.input_text, area.RightDockWidgetArea)
        self.dock_msgs = self._dock("Messages", self.messages, area.BottomDockWidgetArea)
        self.splitDockWidget(self.dock_tree, self.dock_mats, Qt.Orientation.Vertical)
        self.splitDockWidget(self.dock_srcpanel, self.dock_input, Qt.Orientation.Vertical)
        self.tabifyDockWidget(self.dock_srcpanel, self.dock_sim)
        self.tabifyDockWidget(self.dock_sim, self.dock_props)
        self.tabifyDockWidget(self.dock_props, self.dock_edit)
        self.tabifyDockWidget(self.dock_input, self.dock_source)
        self.dock_srcpanel.raise_()
        self.dock_input.raise_()
        self.resizeDocks([self.dock_tree, self.dock_srcpanel], [320, 460], Qt.Orientation.Horizontal)
        self.resizeDocks([self.dock_tree, self.dock_mats], [380, 300], Qt.Orientation.Vertical)
        self.resizeDocks([self.dock_srcpanel, self.dock_input], [560, 240], Qt.Orientation.Vertical)
        self.resizeDocks([self.dock_msgs], [110], Qt.Orientation.Vertical)

        # «Geometrías complejas»: el .geo con las pestañas de PenGeomJar, el texto y la geometría en vivo (ADR-019).
        self.complex = ComplexGeometryWorkspace(self)
        self.central.addTab(self.complex, "Complex geometries (PenGeomJar)")
        self.central.setTabToolTip(0, "The geometry in 2D and 3D with the ARGUS panels")
        self.central.setTabToolTip(1, "Build the geometry block by block with the PenGeomJar tabs (Surface, Body, "
                                      "Module, Clone…), seeing the text and the geometry at the same time")
        self._central_index = 0
        self.central.currentChanged.connect(self._on_central_tab)
        self.case_bar.currentChanged.connect(self._on_case_tab)
        self.case_bar.tabCloseRequested.connect(self.close_case_tab)
        self.case_bar.tabMoved.connect(self._on_case_moved)

        self._build_actions()
        self._build_toolbar()
        self._build_menus()
        self._build_status()
        # «.in»: the penhmain input file as text and as forms, with the help of each keyword and the checklist of a
        # new .in (0.21.0, ADR-030).
        from .input_tab.workspace import InputWorkspace

        self.in_tab = InputWorkspace(self)
        self.central.addTab(self.in_tab, ".in (penhmain input)")
        self.central.setTabToolTip(2, "The .in as text and as forms, section by section in the order of penhmain, "
                                      "with the help of each keyword and what is missing")
        self.input_text.setToolTip("The .in as penhmain will read it. Double-click a line to open it in the .in tab, "
                                   "where it can be written (F7).")
        self.input_text.lineActivated.connect(self._open_in_tab_line)

        self.view.cursorMoved.connect(self._on_cursor)
        self.view.bodyPicked.connect(self._on_view_pick)
        self.view.viewChanged.connect(self._sync_depth_widgets)
        self.view.renderTime.connect(self._on_render_time_2d)
        self.view.sourceMoved.connect(self._on_source_dragged)
        self.view.directionChanged.connect(self._on_direction_dragged)
        self.view.boxResized.connect(self._on_box_dragged)
        self.view.dragCancelled.connect(self._on_drag_cancelled)
        self.view.gridChanged.connect(self._on_grid_dragged)
        self.view.moduleDragged.connect(self._on_module_dragged)
        self.view.contextRequested.connect(self._on_context_menu)
        self.view.viewChanged.connect(self._sync_slice_plane_3d)
        self.view3d.bodyPicked.connect(self._on_view_pick)
        self.view3d.cursorMoved.connect(self._on_cursor)
        self.view3d.renderInfo.connect(self._on_render_info_3d)
        self.view3d.contextRequested.connect(self._on_context_menu_3d)
        self.view3d.gridChanged.connect(self._on_grid_dragged)
        self.view3d.dragCancelled.connect(self._on_drag_cancelled)
        self.view3d.visibilityChanged.connect(lambda: self.materials.set_visibility(self.view3d.material_visibility))
        self.materials.visibilityChanged.connect(self.view3d.set_material_visibility)
        self.tree.bodySelected.connect(self.select_body)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_tree_menu)
        self.geo_panel.editRequested.connect(self.edit_geometry)
        self.geo_panel.addRequested.connect(lambda kb: self.add_body_dialog(kb or None))
        self.geo_panel.deleteRequested.connect(self.delete_body)
        self.geo_panel.glueRequested.connect(lambda kb: self.glue_module_dialog(kb))
        self.geo_panel.convertRequested.connect(self.convert_to_module)
        self.geo_panel.duplicateRequested.connect(self.duplicate_dialog)
        self.geo_panel.wrapRequested.connect(self.wrap_dialog)
        self.geo_panel.rotateRequested.connect(self.rotate_element)
        self.geo_panel.surfaceAddRequested.connect(self.add_surface_dialog)
        self.geo_panel.materializeRequested.connect(self.materialize_clone)
        self.geo_panel.selectRequested.connect(self.select_body)
        self.geo_panel.saveRequested.connect(self.save_geometry)
        self.messages.lineRequested.connect(self._goto_line)
        self.source_panel.newInputRequested.connect(self.new_input)
        self.source_panel.spectrumRequested.connect(self.edit_spectrum)
        # La fuente extensa y sus cuerpos activos: la caja exacta de cada cuerpo la da la ventana.
        self.source_panel.uncovered_fn = self.uncovered_bodies
        self.source_panel.fit_fn = self.fit_source_box
        self.source_panel.bodies_fn = self.set_source_bodies
        self.source_panel.database_fn = self._penhan_database
        self.sim_panel.newInputRequested.connect(self.new_input)
        self.sim_panel.highlightChanged.connect(self.set_highlight)
        self.sim_panel.bodySelected.connect(lambda kb: self.select_body(kb) if kb else None)
        self.sim_panel.doseGridShow.connect(self.show_dose_grid)
        self.sim_panel.doseGridFit.connect(self.fit_dose_grid)
        self.sim_panel.editFailed.connect(lambda msg: self.statusBar().showMessage(f"Not changed: {msg}", 10000))
        self.materials.newInputRequested.connect(self.new_input)
        self.materials.writeTxtRequested.connect(self.write_materials_now)
        self.materials.colorsChanged.connect(self._on_colors_changed)
        self.materials.addMaterialRequested.connect(self.add_material_dialog)
        self.materials.removeMaterialRequested.connect(self.remove_material)
        self.materials.completeRequested.connect(self.complete_materials)
        self.materials.compositionRequested.connect(self.edit_material_dialog)
        self.materials.assignRequested.connect(self.assign_materials)
        self.materials.libraryRequested.connect(self.material_library)
        self.materials.existingRequested.connect(self.use_existing_mat)  # 0.22.3
        self.materials.database_fn = self._penhan_database
        self.materials.penhan_fn = self._run_database
        # Durante los arrastres, el texto y los mensajes se actualizan con un pequeño retraso.
        self._slow_timer = QTimer(self)
        self._slow_timer.setSingleShot(True)
        self._slow_timer.setInterval(120)
        self._slow_timer.timeout.connect(self._refresh_slow)
        self.setAcceptDrops(True)
        geom = self.settings.value("window/geometry")
        if geom is not None:
            self.restoreGeometry(geom)
        self._warm_up_wsl()
        self._render_2d = self._render_3d = ""
        self.set_view_mode(str(self.settings.value("view/mode", "split")))
        self._update_actions()

    def _warm_up_wsl(self) -> None:
        """En Windows, con un penhmain o un penhmat de Linux elegidos, se pregunta ya (en otro hilo) si WSL funciona:
        la primera vez tarda unos segundos (hasta que arranca WSL) y, si no, «Ejecutar» o «Generar .mat» dejarían la
        ventana parada mientras."""
        import threading

        from ..penhan.programs import HOST, exe_info, wsl_status
        from .settings import penhan_setup

        if HOST != "windows":
            return
        try:
            setup = penhan_setup(self.settings)
            linux = any(p is not None and Path(p).is_file() and exe_info(p).system in ("linux", "script")
                        for p in (setup.penhmain, setup.penhmat))
        except OSError:
            return
        if linux:
            threading.Thread(target=wsl_status, name="argus-wsl", daemon=True).start()

    # -- construcción ------------------------------------------------------------
    def _dock(self, title: str, widget: QWidget, area) -> QDockWidget:
        d = QDockWidget(title, self)
        d.setObjectName("dock_" + title)
        d.setWidget(widget)
        d.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable
                      | QDockWidget.DockWidgetFeature.DockWidgetFloatable
                      | QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.addDockWidget(area, d)
        return d

    def _build_actions(self) -> None:
        st = self.style()
        icon = st.standardIcon
        SP = QStyle.StandardPixmap
        self.act_open = QAction(icon(SP.SP_DialogOpenButton), "&Open…", self)
        self.act_open.setShortcut(QKeySequence.StandardKey.Open)
        self.act_open.setToolTip("Open an input file (.in) or a geometry file (.geo)")
        self.act_open.triggered.connect(self.open_dialog)
        self.act_open_geo = QAction("Open &geometry only…", self)
        self.act_open_geo.setShortcut(QKeySequence("Ctrl+Shift+O"))
        self.act_open_geo.setToolTip("Open a .geo without any .in, even if its folder has one that uses it")
        self.act_open_geo.triggered.connect(self.open_geometry_dialog)
        self.act_new_geo = QAction("Ne&w geometry…", self)
        self.act_new_geo.setShortcut(QKeySequence("Ctrl+Shift+N"))
        self.act_new_geo.setToolTip("A geometry from scratch: empty or with a first body or module")
        self.act_new_geo.triggered.connect(lambda: self.new_geometry())
        self.act_import_ct = QAction("Import a &CT (DICOM)…", self)
        self.act_import_ct.setToolTip("Converts a DICOM CT series into a PENGEOM voxel box (CTBOX), with its .ct file "
                                      "and the materials of the .in")
        self.act_import_ct.triggered.connect(self.import_ct)
        self.act_prepare_sim = QAction("&Prepare simulation folder…", self)
        self.act_prepare_sim.setToolTip("Copies into a folder everything penhmain needs for this .in: the geometry, "
                                        "the .ct, the .mat files, the ENDF files and the executable")
        self.act_prepare_sim.triggered.connect(self.prepare_simulation_folder)
        self.act_new_in = QAction(icon(SP.SP_FileIcon), "&New .in…", self)
        self.act_new_in.setShortcut(QKeySequence.StandardKey.New)
        self.act_new_in.setToolTip("A new penhmain input file: for a geometry or from scratch, in the .in tab with a "
                                   "checklist of what it needs")
        self.act_new_in.triggered.connect(lambda: self.new_input_dialog())
        self.act_save = QAction(icon(SP.SP_DialogSaveButton), "&Save .in", self)
        self.act_save.setShortcut(QKeySequence.StandardKey.Save)
        self.act_save.triggered.connect(self.save_all)
        self.act_save.setText("&Save")
        self.act_save.setToolTip("Save the modified .in and geometry (.bak copies of the previous versions)")
        self.act_save_geo = QAction("Save geo&metry (.geo)", self)
        self.act_save_geo.triggered.connect(self.save_geometry)
        self.act_save_geo_as = QAction("Sav&e geometry as…", self)
        self.act_save_geo_as.triggered.connect(self.save_geometry_as)
        self.act_add_body = QAction("Add a body…", self)
        self.act_add_body.setShortcut(QKeySequence("Ctrl+B"))
        self.act_add_body.setToolTip("Sphere, cylinder, box or slab inside the selected body")
        self.act_add_body.triggered.connect(lambda: self.add_body_dialog(self.view.selected))
        self.act_add_detector = QAction("Add a detector…", self)
        self.act_add_detector.setToolTip("A body shaped as a square, rectangle, circle, triangle, pentagon or hexagon "
                                         "(with its height) and its penhmain detector")
        self.act_add_detector.triggered.connect(lambda: self.add_detector_dialog(self.view.selected))
        self.act_add_cell = QAction("Add a detector cell…", self)
        self.act_add_cell.setToolTip("A box filled with identical detectors in rows, columns and layers")
        self.act_add_cell.triggered.connect(lambda: self.add_cell_dialog(self.view.selected))
        self.act_delete_body = QAction("Delete the selected body or module…", self)
        self.act_delete_body.setShortcut(QKeySequence.StandardKey.Delete)
        self.act_delete_body.triggered.connect(lambda: self.view.selected and self.delete_body(self.view.selected))
        self.act_duplicate = QAction("Duplicate…", self)
        self.act_duplicate.setShortcut(QKeySequence("Ctrl+D"))
        self.act_duplicate.setToolTip("Copies or clones of the selected body or module")
        self.act_duplicate.triggered.connect(lambda: self.view.selected and self.duplicate_dialog(self.view.selected))
        self.act_wrap = QAction("Wrap in a module…", self)
        self.act_wrap.setToolTip("A new module around the selected element (and others next to it)")
        self.act_wrap.triggered.connect(lambda: self.view.selected and self.wrap_dialog(self.view.selected))
        self.act_overlaps = QAction("Find overlaps in the geometry", self)
        self.act_overlaps.setToolTip("Bodies that share volume without one being a limiting body of the other, and "
                                     "daughters that stick out of their module (PENGEOM does not check this)")
        self.act_overlaps.triggered.connect(self.check_overlaps_now)
        self.act_save_as = QAction("Save .in &as…", self)
        self.act_save_as.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.act_save_as.triggered.connect(self.save_input_as)
        self.act_reload = QAction(icon(SP.SP_BrowserReload), "&Reload", self)
        self.act_reload.setShortcut(QKeySequence("F5"))
        self.act_reload.triggered.connect(self.reload)
        self.act_quit = QAction("E&xit", self)
        self.act_quit.setShortcut(QKeySequence.StandardKey.Quit)
        self.act_quit.triggered.connect(self.close)
        # 0.20.0: the tabs of the cases.
        self.act_new_tab = QAction("New &tab", self)
        self.act_new_tab.setShortcut(QKeySequence("Ctrl+T"))
        self.act_new_tab.setToolTip("An empty tab: what is opened next goes in it (the cases open stay in theirs)")
        self.act_new_tab.triggered.connect(self.new_case_tab)
        self.act_close_tab = QAction("C&lose tab", self)
        self.act_close_tab.setShortcut(QKeySequence("Ctrl+W"))
        self.act_close_tab.setToolTip("Closes the case of this tab (asking about its unsaved changes)")
        self.act_close_tab.triggered.connect(lambda: self.close_case_tab())
        self.act_next_tab = QAction("Next tab", self)
        self.act_next_tab.setShortcuts([QKeySequence("Ctrl+Tab"), QKeySequence("Ctrl+PgDown")])
        self.act_next_tab.triggered.connect(lambda: self.next_case_tab(1))
        self.act_prev_tab = QAction("Previous tab", self)
        self.act_prev_tab.setShortcuts([QKeySequence("Ctrl+Shift+Tab"), QKeySequence("Ctrl+PgUp")])
        self.act_prev_tab.triggered.connect(lambda: self.next_case_tab(-1))
        for a in (self.act_next_tab, self.act_prev_tab):
            self.addAction(a)
        self.act_undo = QAction(icon(SP.SP_ArrowBack), "&Undo", self)
        self.act_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.act_undo.triggered.connect(self.undo)
        self.act_redo = QAction(icon(SP.SP_ArrowForward), "&Redo", self)
        # Ctrl+Y y Ctrl+Mayús+Z en todos los sistemas, sin repetir: en Windows la tecla estándar ya es Ctrl+Y y
        # un atajo repetido en la misma acción es «ambiguo» para Qt (no hace nada).
        redo_keys: list[QKeySequence] = []
        for k in (*QKeySequence.keyBindings(QKeySequence.StandardKey.Redo), QKeySequence("Ctrl+Y"),
                  QKeySequence("Ctrl+Shift+Z")):
            if k.toString() and all(k.toString() != x.toString() for x in redo_keys):
                redo_keys.append(k)
        self.act_redo.setShortcuts(redo_keys)
        self.act_redo.triggered.connect(self.redo)
        self.act_fit = QAction("Fit view", self)
        self.act_fit.setShortcut(QKeySequence("F"))
        self.act_fit.setToolTip("Fit the geometry in the views (F)")
        self.act_fit.triggered.connect(self.fit_views)
        self.act_fit_ct = QAction("Zoom to the CT", self)
        self.act_fit_ct.setToolTip("Moves the slice to the center of the CT (CT box) and fits the views to it in 2D "
                                   "and 3D")
        self.act_fit_ct.triggered.connect(self.frame_ct)
        self.mode_group = QActionGroup(self)
        self.mode_actions = {}
        for mode, text, key, tip in (("2d", "2D", "F2", "Only the 2D slice"),
                                     ("3d", "3D", "F3", "Only the 3D view"),
                                     ("split", "2D + 3D", "F4", "The 2D slice and the 3D view, side by side")):
            a = QAction(text, self, checkable=True)
            a.setShortcut(QKeySequence(key))
            a.setToolTip(f"{tip} ({key})")
            a.triggered.connect(lambda checked=False, m=mode: self.set_view_mode(m))
            self.mode_group.addAction(a)
            self.mode_actions[mode] = a
        self.act_slice_in_3d = QAction("2D slice plane in the 3D view", self, checkable=True)
        self.act_slice_in_3d.setChecked(True)
        self.act_slice_in_3d.toggled.connect(self._toggle_slice_in_3d)
        self.act_complex = QAction("Complex geometries (PenGeomJar format)", self, checkable=True)
        self.act_complex.setShortcut(QKeySequence("F6"))
        self.act_complex.setToolTip("The tab to build the geometry block by block with the PenGeomJar tabs, with the "
                                    "text and the geometry in view")
        self.act_complex.triggered.connect(lambda on: self.central.setCurrentIndex(1 if on else 0))
        self.act_in_tab = QAction(".in (penhmain input)", self, checkable=True)
        self.act_in_tab.setShortcut(QKeySequence("F7"))
        self.act_in_tab.setToolTip("The tab of the .in: its text and its sections, with the help of each keyword")
        self.act_in_tab.triggered.connect(lambda on: self.central.setCurrentIndex(2 if on else 0))
        self.act_cpu3d = QAction("3D view without GPU (CPU ray tracing)", self, checkable=True)
        self.act_cpu3d.setToolTip("In case the graphics card causes problems: slower, same result")
        self.act_cpu3d.toggled.connect(lambda on: self.view3d.use_backend("cpu" if on else "auto"))
        self.act_focus_source = QAction("Go to the source", self)
        self.act_focus_source.setShortcut(QKeySequence("G"))
        self.act_focus_source.setToolTip("Move the slice to the source and fit the views to it")
        self.act_focus_source.triggered.connect(self._focus_source)
        self.plane_group = QActionGroup(self)
        self.plane_actions = {}
        for name, key in (("XY", "1"), ("XZ", "2"), ("YZ", "3")):
            a = QAction(f"Plane {name}", self, checkable=True)
            a.setShortcut(QKeySequence(key))
            a.triggered.connect(lambda checked, n=name: self.set_plane(n))
            self.plane_group.addAction(a)
            self.plane_actions[name] = a
        self.plane_actions["XZ"].setChecked(True)
        self.color_group = QActionGroup(self)
        self.act_color_mat = QAction("Color by material", self, checkable=True)
        self.act_color_body = QAction("Color by body", self, checkable=True)
        self.act_color_mat.setChecked(True)
        for a, mode in ((self.act_color_mat, "material"), (self.act_color_body, "body")):
            self.color_group.addAction(a)
            a.triggered.connect(lambda checked, m=mode: self.set_color_mode(m))
        self.act_edges = QAction("Boundaries", self, checkable=True)
        self.act_edges.setChecked(True)
        self.act_edges.toggled.connect(self.view.set_draw_edges)
        self.act_edges.toggled.connect(self.view3d.set_draw_edges)
        self.act_show_source = QAction("Source", self, checkable=True)
        self.act_show_source.setChecked(True)
        self.act_show_source.setToolTip("Show the source of the .in in the slice and in 3D")
        self.act_show_source.toggled.connect(self.view.set_show_source)
        self.act_show_source.toggled.connect(self.view3d.set_show_source)
        self.act_show_grid = QAction("Dose grid", self, checkable=True)
        self.act_show_grid.setChecked(True)
        self.act_show_grid.toggled.connect(self.view.set_show_dose_grid)
        self.act_show_grid.toggled.connect(self.view3d.set_show_dose_grid)
        self.act_about = QAction("About ARGUS", self)
        self.act_about.triggered.connect(self.about)
        self.act_results_case = QAction("Show the results of &this case", self)
        self.act_results_case.setShortcut(QKeySequence("Ctrl+R"))
        self.act_results_case.setToolTip("The penhmain results of this .in (in its folder or in the last simulation "
                                         "folder prepared for it), while it runs and when it ends")
        self.act_results_case.triggered.connect(self.show_case_results)
        self.act_results_open = QAction("&Open the results of a folder…", self)
        self.act_results_open.setShortcut(QKeySequence("Ctrl+Shift+R"))
        self.act_results_open.setToolTip("Any folder where penhmain has been run (or with several runs in subfolders)")
        self.act_results_open.triggered.connect(self.open_results_folder)
        self.act_outputs = QAction("&Choose the outputs requested by the .in…", self)
        self.act_outputs.setToolTip("3D dose, spectra and fluence in a body, phase-space file, deposited energy, "
                                    "follow the simulation…: what penhmain computes")
        self.act_outputs.triggered.connect(self.choose_outputs)
        self.act_parallel = QAction("Para&llel simulations…", self)
        self.act_parallel.setToolTip("The same .in in several folders with independent seeds (like MultiRuns): ARGUS "
                                     "prepares the folders and the commands to launch them, and follows the results")
        self.act_parallel.triggered.connect(lambda: self.prepare_batch("paralelo"))
        self.act_campaign = QAction("Simulation ca&mpaign…", self)
        self.act_campaign.setToolTip("Variants of the case that change one or two parameters (energy, position, a "
                                     "material, a PARINP…), to compare them and plot a measurement against the "
                                     "parameter")
        self.act_campaign.triggered.connect(lambda: self.prepare_batch("campana"))
        self.act_run = QAction(icon(SP.SP_MediaPlay), "&Run penhmain…", self)
        self.act_run.setShortcut(QKeySequence("F9"))
        self.act_run.setIconText("Run")
        self.act_run.setToolTip("Runs penhmain with this .in in its folder, without a window (F9): copies your "
                                "penhmain and anything missing there and opens the results with its Terminal (the "
                                "output and the time left) and the showers")
        self.act_run.triggered.connect(self.run_simulation)
        self.act_terminal = QAction("T&erminal of the simulation", self)
        self.act_terminal.setToolTip("The output of penhmain as it runs, the time left and “Stop penhmain”, in the "
                                     "results window")
        self.act_terminal.triggered.connect(self.show_terminal)
        self.act_cascade = QAction("View &showers (3D)", self)
        self.act_cascade.setToolTip("The real tracks of the first showers of the case, simulated with your penhmain, "
                                    "in 3D on the geometry and animated")
        self.act_cascade.triggered.connect(self.show_cascade)
        self.act_complete_mats = QAction("&Generate missing .mat and ENDF files…", self)
        self.act_complete_mats.setToolTip("With your penhmat, in the folder of the .in")
        self.act_complete_mats.triggered.connect(self.complete_materials)
        # Las teclas sueltas (F, G, 1-3, F2-F4, Supr) no se disparan desde un campo, una lista, una tabla o un
        # texto de los paneles; en el corte, la vista 3D y el árbol de la geometría, sí.
        install_shortcut_guard(self, exempt=(self.tree,))

    def _build_toolbar(self) -> None:
        tb = QToolBar("Main toolbar", self)
        tb.setObjectName("toolbar_main")
        tb.setMovable(True)
        self.addToolBar(tb)
        tb.addAction(self.act_open)
        tb.addAction(self.act_save)
        tb.addAction(self.act_reload)
        tb.addSeparator()
        # «Ejecutar», con su texto y al principio (es la acción principal: no puede quedar escondida al final de la
        # barra en una pantalla estrecha).
        tb.addAction(self.act_run)
        self._run_button = tb.widgetForAction(self.act_run)
        if isinstance(self._run_button, QToolButton):
            self._run_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            self._run_button.setStyleSheet("QToolButton { font-weight: 600; }")
        tb.addSeparator()
        tb.addAction(self.act_undo)
        tb.addAction(self.act_redo)
        tb.addSeparator()
        for a in self.mode_actions.values():
            tb.addAction(a)
        tb.addSeparator()
        for a in self.plane_actions.values():
            tb.addAction(a)
        tb.addAction(self.act_fit)
        tb.addAction(self.act_focus_source)
        tb.addSeparator()
        self.depth_label = QLabel("  z = ")
        tb.addWidget(self.depth_label)
        self.depth_spin = DecimalSpinBox()
        self.depth_spin.setDecimals(6)
        self.depth_spin.setRange(-1e9, 1e9)
        self.depth_spin.setKeyboardTracking(False)
        self.depth_spin.setSuffix(" cm")
        self.depth_spin.setMinimumWidth(130)
        self.depth_spin.valueChanged.connect(self._on_depth_spin)
        tb.addWidget(self.depth_spin)
        self.depth_slider = QSlider(Qt.Orientation.Horizontal)
        self.depth_slider.setRange(0, 1000)
        self.depth_slider.setMinimumWidth(160)
        self.depth_slider.valueChanged.connect(self._on_depth_slider)
        tb.addWidget(self.depth_slider)
        tb.addSeparator()
        tb.addAction(self.act_color_mat)
        tb.addAction(self.act_color_body)
        tb.addAction(self.act_edges)
        tb.addAction(self.act_show_source)
        self._syncing = False

    def _build_menus(self) -> None:
        m = self.menuBar().addMenu("&File")
        m.addAction(self.act_open)
        m.addAction(self.act_open_geo)
        m.addAction(self.act_new_geo)
        m.addAction(self.act_import_ct)
        self.recent_menu = m.addMenu("Recent &files")
        self._update_recent_menu()
        m.addSeparator()
        m.addAction(self.act_new_in)
        m.addAction(self.act_save)
        m.addAction(self.act_save_as)
        m.addAction(self.act_save_geo)
        m.addAction(self.act_save_geo_as)
        m.addSeparator()
        m.addAction(self.act_prepare_sim)
        m.addSeparator()
        m.addAction(self.act_reload)
        m.addSeparator()
        m.addAction(self.act_new_tab)
        m.addAction(self.act_close_tab)
        m.addSeparator()
        m.addAction(self.act_quit)
        e = self.menuBar().addMenu("&Edit")
        e.addAction(self.act_undo)
        e.addAction(self.act_redo)
        e.addSeparator()
        e.addAction(self.act_add_body)
        e.addAction(self.act_add_detector)
        e.addAction(self.act_add_cell)
        e.addAction(self.act_duplicate)
        e.addAction(self.act_wrap)
        e.addAction(self.act_delete_body)
        e.addSeparator()
        e.addAction(self.act_overlaps)
        v = self.menuBar().addMenu("&View")
        for a in self.mode_actions.values():
            v.addAction(a)
        v.addSeparator()
        for a in self.plane_actions.values():
            v.addAction(a)
        v.addAction(self.act_fit)
        v.addAction(self.act_fit_ct)
        v.addAction(self.act_focus_source)
        v.addSeparator()
        v.addAction(self.act_color_mat)
        v.addAction(self.act_color_body)
        v.addAction(self.act_edges)
        v.addAction(self.act_show_source)
        v.addAction(self.act_show_grid)
        v.addAction(self.act_slice_in_3d)
        v.addAction(self.act_cpu3d)
        v.addSeparator()
        v.addAction(self.act_complex)
        v.addAction(self.act_in_tab)
        v.addSeparator()
        for d in (self.dock_tree, self.dock_mats, self.dock_srcpanel, self.dock_props, self.dock_edit,
                  self.dock_source, self.dock_input, self.dock_msgs):
            v.addAction(d.toggleViewAction())
        sim = self.menuBar().addMenu("&Simulation")
        sim.addAction(self.act_complete_mats)
        sim.addAction(self.act_outputs)
        sim.addSeparator()
        sim.addAction(self.act_run)
        sim.addAction(self.act_terminal)
        self.runs_menu = sim.addMenu("Simulations launched from ARGUS")
        self.runs_menu.setToolTipsVisible(True)
        self.runs_menu.aboutToShow.connect(self._fill_runs_menu)
        sim.addAction(self.act_cascade)
        sim.addAction(self.act_results_case)
        sim.addSeparator()
        sim.addAction(self.act_prepare_sim)
        sim.addAction(self.act_parallel)
        sim.addAction(self.act_campaign)
        sim.setToolTipsVisible(True)
        self.sim_menu = sim
        r = self.menuBar().addMenu("&Results")
        r.addAction(self.act_outputs)
        r.addSeparator()
        r.addAction(self.act_results_case)
        r.addAction(self.act_results_open)
        r.addSeparator()
        r.addAction(self.act_parallel)
        r.addAction(self.act_campaign)
        r.setToolTipsVisible(True)
        self.results_menu = r
        o = self.menuBar().addMenu("&Options")
        self.act_cttrack = QAction("My penhmain has CTTRACK fixed (DEE = EORIG − E)", self)
        self.act_cttrack.setCheckable(True)
        self.act_cttrack.setChecked(cttrack_fixed(self.settings))
        self.act_cttrack.setToolTip("Check it only if you have replaced, in penhmain.f (CTTRACK, lines 11082–11084), "
                                    "“DEE=MIN(SSOFT*DSEF,EORIG)” and “E=MAX(EORIG-DEE,2.0D-16)” with “DEE=EORIG-E” and "
                                    "recompiled it, or if your penhmain is that of PENHAN 2026.6 or later: then the "
                                    "tissues of a CT need not be split by density and ARGUS stops warning. It is only "
                                    "about your own penhmain: ARGUS knows whether PENHAN of ARGUS needs it.")
        self.act_cttrack.toggled.connect(self._on_cttrack)
        o.addAction(self.act_cttrack)
        self.act_penhan = QAction("penhan programs (penhmat and penhmain)…", self)
        self.act_penhan.setToolTip("Where your penhan folder, penhmat and penhmain are (Windows, Linux or macOS "
                                   "builds): with penhmat, ARGUS generates the missing .mat files and copies the ENDF "
                                   "files")
        self.act_penhan.triggered.connect(self.penhan_programs)
        o.addAction(self.act_penhan)
        self.act_library = QAction("Custom materials…", self)
        self.act_library.setToolTip("Your materials with a custom composition (alloys, plastics…), saved to choose "
                                    "them in any case: edit, copy, export and import them")
        self.act_library.triggered.connect(self.material_library)
        o.addAction(self.act_library)
        o.setToolTipsVisible(True)
        self.sim_menu.addSeparator()
        self.sim_menu.addAction(self.act_penhan)
        h = self.menuBar().addMenu("&Help")
        h.addAction(self.act_about)
        im = h.addMenu("ARGUS icon")
        self.icon_group = QActionGroup(self)
        for key, text in ICON_STYLES.items():
            a = im.addAction(text)
            a.setCheckable(True)
            a.setChecked(key == icon_style())
            a.setIcon(argus_icon(key))
            a.triggered.connect(lambda checked=False, k=key: self.set_app_icon(k))
            self.icon_group.addAction(a)

    def _build_status(self) -> None:
        sb = self.statusBar()
        self.coord_label = QLabel("")
        self.body_label = QLabel("")
        self.render_label = QLabel("")
        sb.addWidget(self.coord_label, 2)
        sb.addWidget(self.body_label, 2)
        sb.addPermanentWidget(self.render_label)
        # penhmain simulando (0.19.0): qué, cuánto lleva y cuánto le queda; al pulsarlo, su Terminal.
        self.runs_button = QToolButton()
        self.runs_button.setAutoRaise(True)
        self.runs_button.setVisible(False)
        self.runs_button.clicked.connect(self.show_terminal)
        sb.addPermanentWidget(self.runs_button)

    def _update_actions(self) -> None:
        has_geo = self.session is not None and self.session.ok
        has_in = self.input is not None
        has_edit = self.geo_ctrl is not None
        can_edit = self._can_edit()
        self.act_new_in.setEnabled(True)
        self.act_save.setEnabled(has_in or (has_edit and self.geo_ctrl.dirty))
        self.act_save_as.setEnabled(has_in)
        self.act_save_geo.setEnabled(has_edit and self.geo_ctrl.dirty)
        self.act_save_geo_as.setEnabled(has_edit)
        self.act_add_body.setEnabled(can_edit)
        self.act_add_detector.setEnabled(can_edit)
        self.act_add_cell.setEnabled(can_edit)
        self.act_delete_body.setEnabled(can_edit and bool(self.view.selected))
        self.act_duplicate.setEnabled(can_edit and bool(self.view.selected))
        self.act_wrap.setEnabled(can_edit and bool(self.view.selected))
        self.act_overlaps.setEnabled(has_geo)
        self.act_prepare_sim.setEnabled(has_in)
        self.act_results_case.setEnabled(has_in and self.input.path is not None)
        self.act_outputs.setEnabled(has_in)
        self.act_run.setEnabled(has_in)
        self.act_cascade.setEnabled(has_in and self.input.path is not None)
        self.act_complete_mats.setEnabled(has_in)
        self.act_parallel.setEnabled(has_in)
        self.act_campaign.setEnabled(has_in)
        self.act_fit_ct.setEnabled(has_geo and self.session.geo.ct is not None)
        self.act_import_ct.setEnabled(self.geo_ctrl is None or (has_geo and self.session.geo.ct is None))
        self.act_reload.setEnabled(self.session is not None or has_in)
        if self._in_undo:  # a mitad de deshacer/rehacer: se actualiza al terminar
            return
        u = self._undo_text()
        r = self._redo_text()
        self.act_undo.setEnabled(u is not None)
        self.act_redo.setEnabled(r is not None)
        self.act_undo.setText("&Undo " + u if u is not None else "&Undo")
        self.act_redo.setText("&Redo " + r if r is not None else "&Redo")
        src_ok = has_in and not self.input.doc.model.source.from_psf
        self.act_focus_source.setEnabled(has_geo and src_ok)

    # -- ficheros ----------------------------------------------------------------
    def open_dialog(self) -> None:
        start = self.settings.value("last_dir", str(Path.home()))
        path, _ = QFileDialog.getOpenFileName(self, "Open", start, OPEN_FILTER)
        if path:
            self.open_in_tab(path)

    def open_geometry_dialog(self) -> None:
        """Abrir un .geo sin .in (aunque en su carpeta haya alguno que lo use)."""
        start = self.settings.value("last_dir", str(Path.home()))
        path, _ = QFileDialog.getOpenFileName(self, "Open geometry only", start, GEO_FILTER)
        if path:
            self.open_in_tab(path, with_input=False)

    def open_file(self, path: str | os.PathLike, with_input: bool = True, ask: bool = True) -> None:
        """Abre un .in (con su geometría) o una geometría.

        Con una geometría se buscan en su carpeta los .in cuyo GEOMFN es ella
        (penhmain la abriría con ellos): si hay uno, se abre con él; si hay
        varios, se pregunta cuál (o solo la geometría). ``with_input=False``:
        solo la geometría.
        """
        if ask and not self.maybe_save():
            return
        path = str(path)
        is_input = Path(path).suffix.lower() == ".in"
        input_path: Path | None = None
        note = ""
        if not is_input and with_input:
            found = inputs_for_geometry(path)
            if len(found) == 1:
                input_path = found[0].path
                note = (f"Opened with {input_path.name}, the .in of the folder that uses this geometry (to view it "
                        "without the .in: File → “Open geometry only…”).")
            elif len(found) > 1:
                choice = self._choose_input(Path(path), found)
                if choice is None:
                    return
                if choice != GEOMETRY_ONLY:
                    input_path = Path(choice)
                    note = f"Opened with {input_path.name}."
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            if is_input or input_path is not None:
                case = open_case(path) if is_input else open_case(input_path, geometry=path)
                session, doc, problem = case.session, case.input_doc, case.problem
                ctrl = InputController(doc, str(case.input_path), stamp=case.input_stamp)
            else:
                session = open_geometry(path, search_input=False)
                problem = None
                ctrl = None
        except Exception as exc:  # pragma: no cover - errores de E/S
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "ARGUS", f"Cannot open {path}:\n{exc}")
            return
        QApplication.restoreOverrideCursor()
        self.settings.setValue("last_dir", str(Path(path).parent))
        self._add_recent(path)
        self.set_case(session, ctrl, problem)
        if note:
            self.statusBar().showMessage(note, 10000)

    def _choice_key(self, geo_path: Path) -> str:
        return "inputs/" + os.path.normcase(os.path.abspath(str(geo_path))).replace("\\", "/")

    def _choose_input(self, geo_path: Path, found: list) -> Path | str | None:
        """Pregunta con qué .in abrir la geometría: su ruta, GEOMETRY_ONLY o None (cancelado).

        Se propone lo que se eligió la vez anterior para esta geometría.
        """
        key = self._choice_key(geo_path)
        raw = self.settings.value(key)  # nombre del .in elegido, o «*» si se abrió sola
        last = GEOMETRY_ONLY if raw == "*" else (raw if isinstance(raw, str) and raw else None)
        try:
            used = list(parinp_uses(load_geometry(geo_path)))
        except Exception:  # noqa: BLE001 - la geometría se leerá (y se dirá qué le pasa) al abrirla
            used = []
        dlg = ChooseInputDialog(self, geo_path, found, last=last, parinp_used=used)
        if not self._exec_dialog(dlg):
            return None
        choice = dlg.choice()
        if choice is not None:
            self.settings.setValue(key, choice.name if isinstance(choice, Path) else "*")
        return choice

    def reload(self) -> None:
        if self.input is not None and self.input.path is not None:
            self.open_file(self.input.path)
        elif self.session is not None:
            self.open_file(self.session.path, with_input=False)

    # -- the tabs of the cases (0.20.0, ADR-029) ------------------------------------------------------------------
    @property
    def case_empty(self) -> bool:
        """The tab shown has no case (nothing open in it)."""
        return self.session is None and self.input is None

    def case_tab_paths(self, i: int) -> tuple[Path | None, Path | None]:
        """(the .in, the geometry) of the case of tab ``i``."""
        if i == self.case_index:
            return case_paths(self.session, self.input)
        t = self.cases[i]
        return case_paths(t.session, t.input)

    def find_case_tab(self, path) -> int | None:
        """The tab where this file is open (as its .in or as its geometry), or None."""
        for i in range(len(self.cases)):
            in_path, geo_path = self.case_tab_paths(i)
            if same_file(in_path, path) or (Path(path).suffix.lower() != ".in" and same_file(geo_path, path)):
                return i
        return None

    def _update_case_tab(self) -> None:
        bar = getattr(self, "case_bar", None)
        if bar is None or not (0 <= self.case_index < bar.count()):
            return
        rows = []
        for i in range(bar.count()):
            if i == self.case_index:
                session, ctrl, geo = self.session, self.input, self.geo_ctrl
            else:
                t = self.cases[i]
                session, ctrl, geo = t.session, t.input, t.geo_ctrl
            text = case_label(session, ctrl)
            if geo is not None and getattr(geo, "dirty", False) and not text.endswith("*"):
                text += "*"
            rows.append((text, session, ctrl))
        names = [r[0].rstrip("*") for r in rows]
        for i, (text, session, ctrl) in enumerate(rows):
            in_path, geo_path = case_paths(session, ctrl)
            if names.count(names[i]) > 1 and (in_path or geo_path) is not None:
                text += f" ({(in_path or geo_path).parent.name})"  # two cases with the same name: their folders
            tip = "\n".join(str(p) for p in (in_path, geo_path) if p is not None) or text
            if self._case_running(in_path):
                text = "● " + text
                tip += "\npenhmain is running in its folder (Simulation → “Terminal of the simulation”)"
            if bar.tabText(i) != text:
                bar.setTabText(i, text)
            bar.setTabToolTip(i, tip)

    def _case_running(self, in_path: Path | None) -> bool:
        runs = getattr(self, "runs", None)
        if runs is None or in_path is None:
            return False
        e = runs.find(in_path.parent)
        return e is not None and e.alive() and e.record.input == in_path.name

    def _detach_case(self) -> None:
        """Keeps in its tab the case shown (with its views) and lets go of it in the window (without closing it)."""
        t = self.cases[self.case_index]
        t.session, t.input, t.geo_ctrl = self.session, self.input, self.geo_ctrl
        t.case_problem = self.case_problem
        t.timeline, t.redo_list = self._timeline, self._redo_list
        t.last_follow_notes = self.last_follow_notes
        ok = self.session is not None and self.session.ok
        t.view_state = capture_view_state(self.view, self.view3d) if ok else None
        if self.input is not None:
            ctrl = self.input
            for sig, slot in ((ctrl.changed, self._on_input_changed), (ctrl.dirtyChanged, self._update_title),
                              (ctrl.stack.indexChanged, self._on_stack_index)):
                try:
                    sig.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
        if self.geo_ctrl is not None:
            self._disconnect_geo(self.geo_ctrl)
        self.session = self.input = self.geo_ctrl = None

    def _attach_case(self, t: CaseTab) -> None:
        """Shows the case of a tab in the window (its controllers, its undo, its views)."""
        self._mdrag = None
        self.view.abort_drag()
        self.view3d.abort_drag()
        self.input, self.session, self.geo_ctrl = t.input, t.session, t.geo_ctrl
        self.case_problem = t.case_problem
        self._timeline, self._redo_list = t.timeline, t.redo_list
        self.last_follow_notes = t.last_follow_notes
        if self.input is not None:
            self.input.changed.connect(self._on_input_changed)
            self.input.dirtyChanged.connect(self._update_title)
            self.input.stack.indexChanged.connect(self._on_stack_index)
        if self.geo_ctrl is not None:
            self._connect_geo(self.geo_ctrl)
        self.geo_panel.set_context(self.geo_ctrl)
        self._extent_geo = None
        # What the results window put on the geometry belongs to the other case.
        self.view.set_results_overlay(None)
        self.view.set_tracks(None)
        self.view3d.set_tracks(None)
        self.material_colors = self._load_colors(self.session)
        self._show_case(view_state=t.view_state)
        t.view_state = None
        self._notice_external_changes()  # (its files may have been changed by another program meanwhile)

    def _can_leave_case(self) -> bool:
        """Whether the case shown can be left for another tab: nothing half done (a drag, something typed, the
        manual edit of «Complex geometries»)."""
        if not self._settle():
            return False
        if self.complex.manual:
            QMessageBox.information(self, "ARGUS", "Finish the manual edit in “Complex geometries” first (“End manual "
                                                   "edit”).")
            return False
        return self.complex.confirm_discard("switch to another case")

    def _on_case_tab(self, index: int) -> None:
        if index == self.case_index or not (0 <= index < len(self.cases)):
            return
        if not self._can_leave_case():
            with QSignalBlocker(self.case_bar):
                self.case_bar.setCurrentIndex(self.case_index)
            return
        self._detach_case()
        self.case_index = index
        self._attach_case(self.cases[index])

    def show_case_tab(self, index: int) -> bool:
        """Shows the case of tab ``index``; False if the one shown cannot be left now."""
        if index != self.case_index:
            self.case_bar.setCurrentIndex(index)
        return self.case_index == index

    def new_case_tab(self) -> bool:
        """A new empty tab, shown (the case shown stays in its tab). False if it cannot be left now."""
        if not self.case_empty and not self._can_leave_case():
            return False
        self._detach_case()
        self.cases.append(CaseTab())
        with QSignalBlocker(self.case_bar):
            self.case_bar.addTab(EMPTY_TAB)
            self.case_bar.setCurrentIndex(len(self.cases) - 1)
        self.case_index = len(self.cases) - 1
        self._attach_case(self.cases[-1])
        return True

    def close_case_tab(self, index: int | None = None) -> bool:
        """Closes the case of a tab (asking about its unsaved changes). False if it is not closed."""
        index = self.case_index if index is None else index
        if not (0 <= index < len(self.cases)):
            return False
        if index != self.case_index and not self.show_case_tab(index):
            return False
        if not self.maybe_save():
            return False
        # The case is closed: its controllers go (as when another file is opened in its place).
        self.set_case(None, None)
        if len(self.cases) == 1:
            return True  # (the last one stays, empty)
        self._detach_case()
        del self.cases[index]
        with QSignalBlocker(self.case_bar):
            self.case_bar.removeTab(index)
        self.case_index = min(index, len(self.cases) - 1)
        with QSignalBlocker(self.case_bar):
            self.case_bar.setCurrentIndex(self.case_index)
        self._attach_case(self.cases[self.case_index])
        return True

    def _on_case_moved(self, frm: int, to: int) -> None:
        self.cases.insert(to, self.cases.pop(frm))
        self.case_index = self.case_bar.currentIndex()

    def next_case_tab(self, step: int = 1) -> None:
        if len(self.cases) > 1:
            self.show_case_tab((self.case_index + step) % len(self.cases))

    def open_in_tab(self, path: str | os.PathLike, with_input: bool = True) -> None:
        """«Open…» (and the recent files, a file dropped on the window, the command line): in its tab if it is
        already open, in the tab shown if it is empty, and if not, in a new tab."""
        found = self.find_case_tab(path)
        if found is not None:
            self.show_case_tab(found)
            return
        if not self.case_empty:
            if not self.new_case_tab():
                return
        new = len(self.cases) > 1 and self.case_empty
        self.open_file(path, with_input=with_input, ask=False)
        if new and self.case_empty and len(self.cases) > 1:
            self.close_case_tab()  # it could not be opened (or it was cancelled): the empty tab goes

    def case_tabs(self) -> list[tuple[Path | None, Path | None]]:
        """(the .in, the geometry) of each tab, in order (for the session)."""
        return [self.case_tab_paths(i) for i in range(len(self.cases))]

    def maybe_save_all(self) -> bool:
        """Asks about the unsaved changes of every tab (showing each one that has them); False if cancelled."""
        start = self.case_index
        for i in [start] + [k for k in range(len(self.cases)) if k != start]:
            t = self.cases[i]
            if i != self.case_index:
                dirty = any(c is not None and getattr(c, "dirty", False) for c in (t.input, t.geo_ctrl))
                if not dirty:
                    continue
                if not self.show_case_tab(i):
                    return False
            if not self.maybe_save():
                return False
        return True

    def set_case(self, session, ctrl: InputController | None, problem: str | None = None,
                 keep_geometry: bool = False) -> None:
        """Muestra una geometría y (opcionalmente) su fichero de entrada.

        ``keep_geometry``: la geometría es la que ya está abierta (solo cambia el
        .in); se conservan sus cambios sin guardar y su deshacer.
        """
        self._mdrag = None  # un arrastre del fichero anterior no sigue en el nuevo
        self.view.abort_drag()
        last = self._last_dialog
        try:
            if last is not None and not last.isVisible():
                self._release_dialog()  # ya cerrado: tiene la geometría y el .in de antes
        except RuntimeError:  # ya destruido
            self._last_dialog = None
        old_stack = self.input.stack if self.input is not None else None
        same_input = ctrl is not None and ctrl is self.input  # se vuelve a abrir solo la geometría
        if self.input is not None and not same_input:
            self.input.changed.disconnect(self._on_input_changed)
            self.input.dirtyChanged.disconnect(self._update_title)
            self.input.stack.indexChanged.disconnect(self._on_stack_index)
            self.input.deleteLater()
        self.input = ctrl
        self.case_problem = problem
        if ctrl is not None and not same_input:
            ctrl.setParent(self)
            ctrl.changed.connect(self._on_input_changed)
            ctrl.dirtyChanged.connect(self._update_title)
            ctrl.stack.indexChanged.connect(self._on_stack_index)
        self.session = session
        ok = session is not None and session.ok
        keep_geometry = keep_geometry and self.geo_ctrl is not None and self.geo_ctrl.session is session
        if not keep_geometry:
            self._set_geo_controller(GeoController(session, self) if ok else None)
        kept = [ctrl.stack] if ctrl is not None else []
        if keep_geometry:
            kept.append(self.geo_ctrl.stack)
        timeline = self._timeline
        if same_input and not keep_geometry:
            # Se conserva el .in y la geometría se vuelve a abrir: sus pasos que siguieron a pasos de la geometría
            # (que ya no están) no se pueden deshacer, ni los anteriores.
            groups = {g for st, _i, g in timeline if st is ctrl.stack and g}
            cut = max((i for i, e in enumerate(timeline) if e[2] in groups), default=-1)
            timeline = timeline[cut + 1:]
        if keep_geometry and old_stack is not None and (ctrl is None or ctrl.stack is not old_stack):
            # Los pasos de la geometría agrupados con cambios del .in que se cierra (renumeraciones)
            # ya no se pueden deshacer: ese .in no seguiría a la geometría y quedaría nombrando otros
            # cuerpos. Tampoco los anteriores (se deshace en orden).
            groups = {g for st, _i, g in timeline if st is old_stack and g}
            cut = max((i for i, e in enumerate(timeline) if e[2] in groups), default=-1)
            timeline = timeline[cut + 1:]
        self._timeline = [e for e in timeline if any(e[0] is k for k in kept)]
        self._redo_list = []
        self.material_colors = self._load_colors(session)
        self._show_case(keep_complex=keep_geometry)
        self._update_case_tab()

    def _show_case(self, view_state: dict | None = None, keep_complex: bool = False) -> None:
        """Shows the case of the window (``self.session`` and ``self.input``) in the views and the panels;
        ``view_state``: the slice and the 3D camera it had (when its tab is shown again)."""
        session, ctrl, problem = self.session, self.input, self.case_problem
        ok = session is not None and session.ok
        self.view.material_colors = dict(self.material_colors)
        self._push_source_to_view()
        self.view3d.material_colors = dict(self.material_colors)
        self.view3d.set_session(session)
        # El corte se encuadra en lo que tiene material (no en la esfera de vacío que suele rodearlo).
        self.view.fit_box = (self.view3d.scene_lo, self.view3d.scene_hi) if ok else None
        self.view.set_session(session)
        self._sync_slice_plane_3d()
        if session is None:
            self.view.set_status_text(problem or "No geometry.")
        self._update_material_names()
        self.tree.set_geometry(session.geo if ok else None, self.view.color_mode, self.material_colors)
        self.materials.set_context(ctrl, session, self.material_colors, defaults=self._default_colors(session))
        if self.materials.visibility:  # p. ej. el aire de un CT, oculto en 3D
            self.view3d.set_material_visibility(self.materials.visibility)
        self.props.show_body(session, None)
        self.source.show_document(session.doc if session is not None else None)
        self.source_panel.set_context(ctrl, session)
        self.sim_panel.set_context(ctrl, session)
        self._outputs_context(ctrl, session)
        self.input_text.show_input(ctrl)
        in_tab = getattr(self, "in_tab", None)
        if in_tab is not None:
            in_tab.set_context(ctrl, session)
        if ctrl is not None and view_state is None:
            self.dock_srcpanel.raise_()
            self.dock_input.raise_()
            if ok:
                self.view.focus_source()
                self._sync_slice_plane_3d()
        if view_state is not None and ok:
            restore_view_state(self.view, self.view3d, view_state)
            self._sync_slice_plane_3d()
        self._refresh_messages()
        self._update_title()
        self._update_actions()
        self._sync_depth_widgets()
        self._preview_session = None
        if keep_complex:
            # La misma geometría (solo cambia el .in: «Nuevo .in», recargar el .in…): lo escrito sin aplicar en las
            # pestañas de «Geometrías complejas» se queda (revisión de 0.16.2: se perdía sin preguntar).
            self.complex.refresh()
        else:
            self.complex.reset()

    def _source_read(self) -> bool:
        """¿Hay un .in y penhmain lee su fuente? (si se para antes o en la fuente, lo que hay son valores por defecto:
        ni se dibujan ni se editan; 0.16.3)."""
        ctrl = self.input
        return ctrl is not None and (ctrl.doc.model.ok or ctrl.doc.model.source_read)

    def _source_unread_message(self) -> bool:
        """Si la fuente no se puede leer, lo dice y devuelve True (quien llama no cambia nada)."""
        if self.input is None or self._source_read():
            return False
        self.statusBar().showMessage("The source has not been changed: penhmain cannot read the source of the .in (see "
                                     "the Messages panel); correct it in the text.", 10000)
        return True

    def _push_source_to_view(self) -> None:
        ctrl = self.input
        if ctrl is None or not self._source_read():
            self.view.set_source(None)
            self.view3d.set_source(None)
            return
        geo = self.session.geo if self.session is not None and self.session.ok else None
        m = ctrl.doc.model
        active = se.active_bodies(ctrl.doc, geo)
        grids, grid_kw = m.grids, {}
        dumped = self._resume_dose_grid()
        if dumped is not None:
            # penhmain seguirá con la del volcado (RESUME): esa se dibuja, sin asas (no se cambia desde el .in).
            grids = dumped
            grid_kw = {"grid_editable": False, "grid_label": "dose grid of the dump file (RESUME), not of the .in"}
        self.view.set_source(m.source, active, grids, editable=not m.source.from_psf, **grid_kw)
        self.view3d.set_source(m.source, active, grids, editable=not m.source.from_psf, **grid_kw)

    def _resume_dose_grid(self) -> dict | None:
        """Con RESUME de un volcado que penhmain usará, la rejilla de dosis del volcado (como en ``doc.model.grids``)
        si no es la del .in: penhmain toma la del volcado (undécima revisión: las vistas dibujaban y dejaban estirar
        la del .in). None si no hay RESUME, el volcado no se usará o la rejilla es la misma."""
        from ..penhan import resume as rs
        from ..penhan.dumpfile import tally_diffs

        ctrl = self.input
        if ctrl is None or ctrl.folder is None:
            return None
        out = rs.resume_outcome(ctrl.doc, ctrl.folder)  # lo mismo que los mensajes (duodécima revisión)
        if out is None or not out.follows or out.info.tallies is None:
            return None
        info = out.info
        if not tally_diffs(info, ctrl.doc, ("grid",)):
            return None
        g = info.tallies.grid
        out: dict = {}
        if g is not None:
            for k in ("x", "y", "z"):
                v = getattr(g, k)
                if v is not None:
                    out["GRID" + k.upper()] = [float(v[0]), float(v[1]), int(v[2])]
            if g.r is not None:
                out["GRIDR"] = [float(g.r[0]), int(g.r[1])]
        return out

    def _on_input_changed(self) -> None:
        self._sync_parinp()  # si han cambiado los PARINP, se recalcula la geometría
        self._push_source_to_view()
        self.source_panel.refresh()
        dragging = self.view.dragging or self.view3d.dragging
        if not dragging:
            self.materials.refresh()
            self._update_material_names()
            self.sim_panel.refresh()
        self._update_title()
        self._update_actions()
        in_tab = getattr(self, "in_tab", None)
        if in_tab is not None:
            in_tab.on_input_changed()
        if dragging:
            self._slow_timer.start()  # arrastrando: texto y mensajes, con retraso
        else:
            self._refresh_slow()

    def _on_stack_index(self, *args) -> None:
        stack = self.sender()
        if not self._in_undo and stack is not None:
            self._timeline.append((stack, stack.index(), self._group))
            self._redo_list.clear()
        self._update_actions()

    # -- deshacer común (.in y .geo) -------------------------------------------------------
    def _stacks(self) -> list:
        out = []
        if self.input is not None:
            out.append(self.input.stack)
        if self.geo_ctrl is not None:
            out.append(self.geo_ctrl.stack)
        return out

    def _undo_target(self):
        stacks = self._stacks()
        while self._timeline:
            st, idx, _g = self._timeline[-1]
            if st in stacks and st.index() == idx and st.canUndo():
                return st
            self._timeline.pop()
        return None

    def _undo_text(self) -> str | None:
        """Texto del paso que se desharía (el primero del grupo: el cambio que pidió el usuario)."""
        if self._undo_target() is None:
            return None
        st, idx, g = self._timeline[-1]
        if g:
            for e in self._timeline:
                if e[2] == g:
                    st, idx = e[0], e[1]
                    break
        return st.text(idx - 1) if idx > 0 else st.undoText()

    def _redo_text(self) -> str | None:
        if not self._redo_list:
            return None
        st = self._redo_list[-1][0]
        return st.redoText() if st in self._stacks() and st.canRedo() else None

    def undo(self) -> None:
        if not self._settle():
            return
        st = self._undo_target()
        if st is None:
            return
        text = self._undo_text()
        self._in_undo = True
        try:
            while st is not None:
                _, idx, g = self._timeline.pop()
                st.undo()
                self._redo_list.append((st, idx, g))
                st = self._undo_target() if g else None
                if st is not None and self._timeline[-1][2] != g:
                    st = None
        finally:
            self._in_undo = False
        self._update_actions()
        self._show_step("Undone", text)

    def redo(self) -> None:
        if not self._settle():
            return
        if not self._redo_list:
            return
        text = self._redo_text()
        self._in_undo = True
        try:
            while self._redo_list:
                st, idx, g = self._redo_list.pop()
                if st not in self._stacks() or not st.canRedo():
                    self._redo_list.clear()
                    break
                st.redo()
                self._timeline.append((st, st.index(), g))
                if not g or not self._redo_list or self._redo_list[-1][2] != g:
                    break
        finally:
            self._in_undo = False
        self._update_actions()
        self._show_step("Redone", text)

    def _show_step(self, what: str, text: str | None) -> None:
        """La barra de estado dice qué se ha deshecho o rehecho (no se queda el mensaje del cambio anterior)."""
        self.statusBar().showMessage(f"{what}: “{text}”." if text else f"{what}.", 8000)

    def _refresh_slow(self) -> None:
        self.input_text.show_input(self.input)
        self._refresh_messages()

    def _refresh_messages(self) -> None:
        diags = []
        info = []
        s = self.session
        if s is not None:
            diags.extend(s.diagnostics)
            if s.ok:
                g = s.geo
                info.append(f"{s.name}: {plural(g.nsurf, 'surface')}, "
                            f"{plural(g.nbodys, 'body or module', 'bodies and modules')}, materials "
                            f"{', '.join(map(str, g.materials())) or '—'}.")
        if self.case_problem:
            info.append(self.case_problem)
        ctrl = self.input
        if ctrl is not None:
            doc = ctrl.doc
            diags.extend(doc.diagnostics)
            folder = ctrl.folder or (s.path.parent if s is not None else None)
            geo = s.geo if s is not None and s.ok else None
            if folder is not None or geo is not None:
                diags.extend(validate_case(doc, geo, folder, cttrack_fixed=cttrack_fixed(self.settings),
                                           database=self._penhan_database(), penhan=self._run_database()))
            msg = f"Input file: {ctrl.name}"
            if doc.model.geomfn:
                msg += f" (GEOMFN {doc.model.geomfn}"
                if doc.model.parinp:
                    msg += ", PARINP " + ", ".join(f"{k}={v:g}" for k, v in sorted(doc.model.parinp.items()))
                msg += ")"
            info.append(msg + ".")
        elif s is not None and s.ok:
            info.append("Geometry without a .in: to define the source, use File → “New .in for this geometry”.")
        self.messages.set_messages(diags, info)
        self.case_errors = [d for d in diags if d.severity == 2]  # (lo nuevo lo dice también «Geometrías complejas»)
        self.source_panel.set_diagnostics(diags)
        self.sim_panel.set_diagnostics(diags)
        in_tab = getattr(self, "in_tab", None)
        if in_tab is not None:
            in_tab.set_diagnostics(diags)
        if any(d.severity == 2 for d in diags):
            self.dock_msgs.raise_()

    def _update_title(self, *args) -> None:
        parts = []
        if self.input is not None:
            parts.append(self.input.name + ("*" if self.input.dirty else ""))
        if self.session is not None:
            parts.append(self.session.name + ("*" if self.geo_ctrl is not None and self.geo_ctrl.dirty else ""))
        self.setWindowTitle("ARGUS — " + " · ".join(parts) if parts else "ARGUS")
        self._update_case_tab()

    # -- guardar: el .geo y el .in que lo sigue van juntos (ADR-008 §4) -------------------------
    def maybe_save(self) -> bool:
        """Pregunta si hay cambios sin guardar en el .in o en el .geo; False si el usuario cancela.

        Si el .in tiene cambios que siguen a los de la geometría (cuerpos renumerados, materiales de un TAC),
        una sola pregunta: los dos se guardan o se descartan juntos (si no, el .in guardado nombraría otros
        cuerpos). Con cambios independientes, una pregunta para cada fichero.
        """
        if not self._settle():  # (se sigue escribiendo a mano: PENGEOM no aceptaría el texto)
            return False
        if not self.complex.confirm_discard("close this case"):
            return False
        if self._linked_changes():
            r = self._ask(self._pair_text() + "\n\nSave both?", SB.Save | SB.Discard | SB.Cancel, SB.Save,
                          PAIR_BUTTONS)
            if r == SB.Save:  # (uno sin cambios ya está guardado así)
                return self._save_files(geo=self.geo_ctrl.dirty, inp=self.input.dirty)
            return r == SB.Discard
        return self._maybe_save_geometry() and self._maybe_save_input()

    def _ask(self, text: str, buttons, default, labels: dict | None = None):
        """``QMessageBox.question`` con textos propios en algunos botones (``labels``: botón → texto).

        Los textos se ponen en cuanto se muestra la pregunta: así sigue siendo la pregunta estándar de Qt (con
        sus botones traducidos y la misma respuesta), la que sustituyen las pruebas.
        """
        if labels:
            def relabel() -> None:
                box = QApplication.activeModalWidget()
                if isinstance(box, QMessageBox) and box.text() == text:
                    for button, label in labels.items():
                        b = box.button(button)
                        if b is not None:
                            b.setText(label)

            QTimer.singleShot(0, relabel)
        return QMessageBox.question(self, "ARGUS", text, buttons, default)

    def _pair_text(self) -> str:
        return (f"The .in “{self.input.name}” has been updated to follow the changes of the geometry "
                f"“{self.geo_ctrl.name}” (body numbers and labels, materials): if only one of the two were saved, the "
                "saved .in would name other bodies.")

    def _confirm_pair(self, question: str) -> bool:
        """«Guardar los dos» o «Cancelar»."""
        r = self._ask(self._pair_text() + "\n\n" + question, SB.Save | SB.Cancel, SB.Save,
                      {SB.Save: PAIR_BUTTONS[SB.Save]})
        return r == SB.Save

    def _linked_changes(self) -> bool:
        """¿Guardar (o descartar) solo la geometría o solo el .in dejaría en el disco un .in que nombra otros
        cuerpos? Entonces se guardan juntos."""
        gc, ic = self.geo_ctrl, self.input
        if gc is None or ic is None or not (gc.dirty or ic.dirty) or self._pair_mismatch(True, True):
            return False  # (si ni guardando los dos quedarían bien, véase _maybe_save_input)
        return self._pair_mismatch(True, False) or self._pair_mismatch(False, True)

    def _pair_mismatch(self, save_geo: bool, save_in: bool, in_path: Path | None = None) -> bool:
        """¿Tras guardar la geometría (``save_geo``) y/o el .in (``save_in``, en ``in_path``), el .in guardado
        nombraría otros cuerpos de la geometría guardada que nombra su GEOMFN?

        Los pasos de la geometría y los del .in que los siguen llevan el mismo número de grupo (``link``, véase
        ``_link_pair``): un .in y su geometría guardados están de acuerdo si tienen los mismos grupos de este .in.
        """
        gc, ic = self.geo_ctrl, self.input
        if gc is None or ic is None:
            return False
        groups = ic.links(applied=False) | ic.saved_links
        if not groups:
            return False
        if save_in:
            target = Path(in_path) if in_path is not None else ic.path
            if target is None:
                return False
            links, geomfn, folder = ic.links(), input_geomfn(ic.doc), target.parent
        else:
            if ic.path is None or ic.is_new:
                return False  # no hay .in guardado
            links, geomfn, folder = ic.saved_links, ic.saved_geomfn, ic.path.parent
        if not geomfn:
            return False
        geo_file = folder / geomfn
        if save_geo and _same_path(geo_file, gc.path):
            geo_links = gc.links()
        else:
            geo_links = gc.disk_links_of(geo_file)
            if geo_links is None:
                return False  # el .in nombra otro fichero de geometría
        return (set(links) & groups) != (set(geo_links) & groups)

    def _link_pair(self) -> None:
        """El último paso del .in sigue al último de la geometría (grupo ``_group``): se guardarán juntos."""
        if self._group and self.input is not None and self.geo_ctrl is not None:
            self.input.link_last(self._group)
            self.geo_ctrl.link_last(self._group)

    def _maybe_save_geometry(self) -> bool:
        if self.geo_ctrl is None or not self.geo_ctrl.dirty:
            return True
        r = QMessageBox.question(self, "ARGUS", f"Save the changes to the geometry {self.geo_ctrl.name}?",
                                 QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                                 | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Save)
        if r == QMessageBox.StandardButton.Cancel:
            return False
        if r == QMessageBox.StandardButton.Save and not self.save_geometry():
            return False
        return True

    def _maybe_save_input(self) -> bool:
        if self.input is None or not self.input.dirty:
            return True
        text = f"Save the changes to {self.input.name}?"
        if self._pair_mismatch(False, True):  # p. ej. se ha deshecho su GEOMFN tras «Guardar la geometría como…»
            text += ("\n\nNote: its body numbers follow the changes of the open geometry, which is not saved in the "
                     "file named by its GEOMFN; saved like this, it would name other bodies.")
        r = QMessageBox.question(self, "ARGUS", text, SB.Save | SB.Discard | SB.Cancel, SB.Save)
        if r == SB.Cancel:
            return False
        if r == SB.Save:
            return self._save_input(mismatch_ok=True)  # (el aviso ya iba en la pregunta)
        return True

    def save_input(self) -> bool:
        return self._save_input(mismatch_ok=False)

    def _save_input(self, mismatch_ok: bool) -> bool:
        if not self._settle():
            return False
        if self.input is None:
            return False
        if self.input.path is None:
            path = self._ask_input_path()
            return path is not None and self._save_input_to(path)
        return self._save_input_to(self.input.path, mismatch_ok)

    def save_input_as(self) -> bool:
        if not self._settle():
            return False
        if self.input is None:
            return False
        path = self._ask_input_path()
        return path is not None and self._save_input_to(path)

    def _ask_input_path(self) -> Path | None:
        """Dónde guardar el .in (diálogo); avisa si no es la carpeta de la geometría. None si se cancela."""
        if self.input.path is not None:
            start = str(self.input.path)
        elif self.session is not None:
            start = str(self.session.path.with_suffix(".in"))
        else:
            start = str(Path(self.settings.value("last_dir", str(Path.home()))) / "input.in")
        path, _ = QFileDialog.getSaveFileName(self, "Save input file", start, IN_FILTER)
        if not path:
            return None
        if not path.lower().endswith(".in"):
            path += ".in"
        # penhmain abre GEOMFN en la carpeta del .in: desde la carpeta nueva, ¿es la misma geometría?
        s = self.session
        geomfn = input_geomfn(self.input.doc)
        now = (self.input.folder or s.path.parent) / geomfn if s is not None and geomfn else None
        if now is not None and not _same_path(Path(path).parent / geomfn, now):
            r = QMessageBox.warning(
                self, "ARGUS",
                f"penhmain looks for the geometry (GEOMFN {geomfn}) in the folder of the .in, and this .in is going to "
                f"be saved in another folder: it will not find the current one ({now}) there.\n\nSave anyway?",
                SB.Save | SB.Cancel)
            if r != SB.Save:
                return None
        return Path(path)

    def _save_input_to(self, path: Path, mismatch_ok: bool = False) -> bool:
        """Guarda el .in en ``path``; si sigue a cambios de la geometría sin guardar, también la geometría."""
        both = self._pair_mismatch(False, True, path) and not self._pair_mismatch(True, True, path)
        if both and not self._confirm_pair("Save the geometry too?"):
            return False
        if not both and not mismatch_ok and not self._confirm_mismatch(False, True, path):
            return False
        return self._save_files(geo=both, inp=True, in_path=path)

    def _confirm_mismatch(self, save_geo: bool, save_in: bool, in_path: Path | None = None) -> bool:
        """Si, guardando así, el .in guardado nombraría otros cuerpos de la geometría guardada que nombra su GEOMFN
        (y guardar los dos no lo arregla: p. ej. tras deshacer el cambio de GEOMFN de «Guardar la geometría
        como…»), se pregunta si se guarda de todos modos. False: no guardar."""
        if not self._pair_mismatch(save_geo, save_in, in_path):
            return True
        ic = self.input
        name = Path(in_path).name if in_path is not None else ic.name
        geomfn = input_geomfn(ic.doc) if save_in else ic.saved_geomfn
        r = self._ask(f"Saved like this, the .in “{name}” would name other bodies of “{geomfn}”, the geometry of its "
                      f"GEOMFN: its body numbers follow the changes of the open geometry, and “{geomfn}” is not saved "
                      "with them.\n\nSave anyway?",
                      SB.Save | SB.Cancel, SB.Cancel, {SB.Save: "Save anyway"})
        return r == SB.Save

    def _confirm_other_inputs(self, geo_target: Path, in_target: Path | None) -> bool:
        """Otros .in de la carpeta que usan la geometría que se va a guardar y, con la versión nueva, nombrarían
        otros cuerpos (p. ej. el .in original tras «Guardar .in como…» una copia): se pregunta. False: no guardar."""
        broken = self._other_inputs_broken(geo_target, in_target)
        if not broken:
            return True
        lines = []
        for path, stale in broken[:5]:
            lines.append(f"• {path.name}: " + "; ".join(stale[:3]) + (" …" if len(stale) > 3 else ""))
        if len(broken) > 5:
            lines.append(f"(and {len(broken) - 5} more)")
        r = self._ask(f"Other .in files in the folder use “{geo_target.name}” and, with the version about to be saved, "
                      "would name other bodies (their numbers change):\n\n" + "\n".join(lines)
                      + "\n\nIf it is saved, penhmain would apply those lines to other bodies; they would have to be "
                      "corrected (or the bodies named by their labels).\n\nSave anyway?",
                      SB.Save | SB.Cancel, SB.Cancel, {SB.Save: "Save anyway"})
        return r == SB.Save

    def _other_inputs_broken(self, geo_target: Path, in_target: Path | None) -> list[tuple[Path, list[str]]]:
        """(.in, líneas) de los .in de la carpeta de ``geo_target`` que la usan (GEOMFN) y cuyas líneas de cuerpos
        nombrarían otro cuerpo con la geometría abierta que con la del disco. No cuentan el que se guarda ahora ni
        el abierto si sigue a la geometría (de ese se encarga :meth:`_pair_mismatch`)."""
        from ..pengeom.compiler import compile_geometry
        from ..penhan.follow import stale_references
        from ..penhan.inputfile import parse_in_file

        s, ic = self.session, self.input
        if s is None or not s.ok or not geo_target.is_file():
            return []
        exclude = [in_target] if in_target is not None else []
        if ic is not None and ic.path is not None and in_target is None and (ic.links(applied=False) | ic.saved_links):
            exclude.append(ic.path)  # el .in guardado del abierto, que lo sigue (con «Guardar como», sí cuenta)
        try:
            others = [f.path for f in inputs_for_geometry(geo_target)
                      if not any(_same_path(f.path, e) for e in exclude)]
        except OSError:
            return []
        if not others:
            return []
        try:
            disk = load_geometry(geo_target)
        except Exception:  # noqa: BLE001 - la versión del disco no se puede leer: no hay con qué comparar
            return []
        compiled: dict[tuple, object] = {}

        def old_geometry(parinp: list[float]):
            """La versión del disco con los PARINP de ese .in (la numeración no depende de ellos, pero sin ellos
            PENGEOM no la acepta)."""
            key = tuple(parinp)
            if key not in compiled:
                try:
                    geo = compile_geometry(disk, parinp=list(parinp), base_dir=geo_target.parent)
                except Exception:  # noqa: BLE001
                    geo = None
                compiled[key] = geo if geo is not None and geo.ok else None
            return compiled[key]

        out = []
        for path in others:
            try:
                doc = parse_in_file(path)
            except (OSError, ValueError):
                continue
            old = old_geometry(doc.model.parinp_list())
            if old is None:
                continue
            stale = stale_references(doc, old, s.geo)
            if stale:
                out.append((path, stale))
        return out

    def _save_files(self, geo: bool, inp: bool, *, geo_path: Path | None = None, in_path: Path | None = None) -> bool:
        """Escribe la geometría y/o el .in, los dos enteros o ninguno (``core.files.write_files``).

        Antes, si otro programa ha cambiado uno de ellos en el disco desde que se leyó o se guardó, se pregunta
        si se recarga, se sobrescribe o no se guarda.
        """
        jobs = []
        if geo and self.geo_ctrl is not None:
            jobs.append((self.geo_ctrl, Path(geo_path) if geo_path is not None else self.geo_ctrl.path))
        if inp and self.input is not None:
            target = Path(in_path) if in_path is not None else self.input.path
            if target is None:
                target = self._ask_input_path()
                if target is None:
                    return False
            jobs.append((self.input, target))
        if not jobs:
            return False
        for ctrl, target in jobs:
            if _same_path(target, ctrl.path) and ctrl.changed_on_disk():
                answer = self._ask_external(ctrl.name)
                if answer == "reload":
                    self._reload_from_disk(ctrl)
                if answer != "write":
                    return False
        geo_target = next((t for c, t in jobs if c is self.geo_ctrl), None)
        in_target = next((t for c, t in jobs if c is self.input), None)
        if geo_target is not None and not self._confirm_other_inputs(geo_target, in_target):
            return False
        try:
            data = [ctrl.encoded() for ctrl, _target in jobs]
        except ValueError as exc:  # p. ej. un nombre que no cabe en su campo
            QMessageBox.critical(self, "ARGUS", f"Nothing has been saved:\n{exc}")
            return False
        existed = [target.is_file() for _ctrl, target in jobs]
        try:
            write_files([(target, d) for (_ctrl, target), (d, _bad) in zip(jobs, data, strict=True)])
        except OSError as exc:
            QMessageBox.critical(self, "ARGUS", self._save_error_text(exc, [target for _ctrl, target in jobs]))
            return False
        for (ctrl, target), (d, bad) in zip(jobs, data, strict=True):
            ctrl.mark_saved(target, d, bad)
        self._after_save(jobs, existed)
        return True

    @staticmethod
    def _save_error_text(exc: OSError, targets: list[Path]) -> str:
        if isinstance(exc, SaveError):
            return exc.strerror
        from ..core.files import TMP_SUFFIX

        def target_of(filename) -> Path | None:
            """El fichero que se guardaba, también si el error es del temporal de ARGUS («.caso.in.1a2b3c4d»
            + TMP_SUFFIX): el usuario no sabe de él (revisión de 0.16.2)."""
            n = Path(filename).name if filename else ""
            return next((t for t in targets if n == t.name or (n.startswith(f".{t.name}.") and n.endswith(TMP_SUFFIX))),
                        None)

        gone = next((t.parent for t in targets if not t.parent.is_dir()), None)
        if gone is not None:  # la carpeta del caso ya no está (cambiada de nombre, movida, un disco quitado)
            text = (f"Cannot save {' or '.join(t.name for t in targets)}: the folder {gone} no longer exists (has it "
                    "been renamed or moved, or has the disk been removed?). Save it under another name or in another "
                    "folder (File → “Save .in as…” or “Save geometry as…”).")
        else:
            target = target_of(exc.filename) or target_of(getattr(exc, "filename2", None))
            name = target.name if target is not None else " and ".join(t.name for t in targets)
            text = f"Cannot save {name} ({exc.strerror or exc})."
            if isinstance(exc, PermissionError) and target is not None:
                text += (" Another program may have it open (on Windows, penhmain while it runs, or a text editor): "
                         "close it and save again.")
        if len(targets) > 1:
            text += (f"\n\nNothing has been saved: {' and '.join(t.name for t in targets)} are saved together and "
                     "remain as they were.")
        return text

    def _after_save(self, jobs: list, existed: list[bool]) -> None:
        """Tras guardar: mensaje, recientes, materiales.txt, caracteres que no caben en Latin-1 y paneles."""
        parts = []
        for (ctrl, target), was in zip(jobs, existed, strict=True):
            what = "the geometry" if ctrl is self.geo_ctrl else "the .in"
            parts.append(f"{what} {target}" + (f" (previous copy in {target.name}.bak)" if was else ""))
        msg = "Saved " + " and ".join(parts)
        if any(ctrl is self.input for ctrl, _target in jobs):
            self._follow_work_dir()
            self._add_recent(str(self.input.path))
            txt = self._write_materials_txt()
            if txt is not None:
                msg += f"; list of materials in {txt.name}"
        self.statusBar().showMessage(msg, 8000)
        for ctrl, target in jobs:
            self._warn_replaced(target, getattr(ctrl, "replaced_chars", ""))
        if any(ctrl is self.geo_ctrl for ctrl, _target in jobs):
            self.geo_panel.refresh()
        self._refresh_messages()
        self.materials.refresh()
        self._update_title()
        self._update_actions()

    def _follow_work_dir(self) -> None:
        """El .in que usa la geometría se ha guardado en otra carpeta: penhmain se ejecutará allí y PENGEOM buscará
        allí los INCLUDE y el .ct. Se copian si faltan (como con «Guardar la geometría como…») y ARGUS los lee de
        allí."""
        ic, gc = self.input, self.geo_ctrl
        if ic is None or gc is None or ic.folder is None or not self._input_uses_geometry():
            return
        old, new = gc.work_dir, ic.folder
        if _same_path(old, new):
            return
        self._copy_geometry_files(old, new)
        try:
            gc.move_work_dir(new)
        except Exception as exc:  # noqa: BLE001 - un INCLUDE que no se puede leer: la geometría lo dirá
            self.statusBar().showMessage(f"Could not read the geometry from {new}: {exc}", 10000)

    def _ask_external(self, name: str) -> str:
        """``name`` ha cambiado en el disco (otro programa): 'reload', 'write' o 'cancel'."""
        r = self._ask(f"“{name}” has changed on disk since ARGUS read or saved it: another program has modified it.\n\n"
                      f"Reload: open the version of “{name}” on disk (its unsaved changes in ARGUS are lost).\n"
                      f"Overwrite: save the ARGUS version (the version of the other program is kept in {name}.bak).\n"
                      "Cancel: save nothing.",
                      SB.Reset | SB.Save | SB.Cancel, SB.Cancel, {SB.Reset: "Reload", SB.Save: "Overwrite"})
        return {SB.Reset: "reload", SB.Save: "write"}.get(r, "cancel")

    def _reload_from_disk(self, changed=None) -> None:
        """Abre otra vez, como está en el disco, lo que otro programa ha cambiado (``changed``: su controlador), sin
        preguntar por los cambios que se pierden.

        Solo se vuelve a abrir el que ha cambiado si los cambios sin guardar del otro no dependen de él (0.16.3): el .in
        si los de la geometría no cambian los números ni las etiquetas de sus cuerpos, la geometría si el .in no sigue
        cambios suyos que se descartan. Si no, el .in y la geometría que usa se vuelven a abrir juntos (los cambios de
        uno pueden seguir a los del otro) y, si el otro tiene cambios sin guardar, se pregunta antes. Si el .in no usa
        la geometría (p. ej. tras guardarla con un nombre que no cabe en GEOMFN), solo se vuelve a abrir el que ha
        cambiado. Un .in nuevo (nunca guardado) se conserva al volver a abrir la geometría; si sigue cambios de ella
        que se descartan, se pregunta.
        """
        ic, gc = self.input, self.geo_ctrl
        saved_in = ic is not None and ic.path is not None and not ic.is_new
        if saved_in and (self._input_uses_geometry() or self.session is None):
            # Solo el que ha cambiado en el disco, si los cambios sin guardar del otro no dependen de él (revisión de
            # 0.16.2: se volvían a abrir los dos y se perdían, sin decirlo, los cambios del otro).
            other = gc if changed is ic else ic if changed is gc and changed is not None else None
            if other is not None and other.dirty and not other.changed_on_disk():
                if changed is ic and self._geometry_keeps_numbers():
                    self._reload_input_only()
                    return
                if changed is gc and not self._pair_mismatch(False, True):
                    self._reload_geometry_only(ic)
                    return
                r = self._ask(f"To open the version of “{changed.name}” on disk, “{other.name}” must be reopened too: "
                              "the .in follows the geometry (body numbers and labels) and its unsaved changes are not "
                              f"valid for the other version. The unsaved changes of “{other.name}” will be lost.\n\n"
                              "Reload both?", SB.Yes | SB.No, SB.No)
                if r != SB.Yes:
                    return
            self.open_file(ic.path, ask=False)
            return
        if saved_in and changed is ic:
            self._reload_input_only()
            return
        if self.session is None:
            return
        keep = ic
        if keep is not None and keep.is_new and keep.links() and self._input_uses_geometry():
            r = self._ask(f"The new .in “{keep.name}” (unsaved) follows changes of the geometry that are discarded "
                          "when it is reopened: it would name other bodies.\n\nKeep it anyway?",
                          SB.Yes | SB.No, SB.No)
            if r != SB.Yes:
                keep = None
        self._reload_geometry_only(keep)

    def _geometry_keeps_numbers(self) -> bool:
        """¿Con los cambios sin guardar de la geometría, los cuerpos siguen con los números y las etiquetas de la
        geometría del disco (las que nombra el .in del disco)? Entonces se puede volver a abrir solo el .in."""
        s, gc = self.session, self.geo_ctrl
        if s is None or not s.ok or gc is None or self._pair_mismatch(True, False):
            return False
        from ..pengeom.compiler import compile_geometry

        try:
            disk = compile_geometry(load_geometry(gc.path), parinp=list(s.parinp), base_dir=s.work_dir)
        except Exception:  # noqa: BLE001 - si no se puede leer, no se sabe: se vuelven a abrir los dos
            return False
        return disk.ok and is_identity(renumber_map(disk, s.geo))

    def _reload_input_only(self) -> None:
        """El .in, como está en el disco; la geometría se queda como está (con sus cambios sin guardar: o no la usa, o
        esos cambios no cambian los números ni las etiquetas de sus cuerpos)."""
        from ..core.files import file_stamp
        from ..penhan.inputfile import parse_in_text

        path = self.input.path
        try:
            data = path.read_bytes()
            doc = parse_in_text(data.decode("latin-1"), str(path))
        except OSError as exc:
            QMessageBox.critical(self, "ARGUS", f"Cannot open {path}:\n{exc}")
            return
        self.set_case(self.session, InputController(doc, str(path), stamp=file_stamp(path, data)), self.case_problem,
                      keep_geometry=True)

    def _reload_geometry_only(self, keep) -> None:
        """La geometría, como está en el disco (con la misma carpeta de trabajo y los mismos PARINP); ``keep``: el
        .in que se conserva (o None)."""
        s = self.session
        try:
            session = open_geometry(s.path, parinp=None if s.parinp_provisional else list(s.parinp),
                                    search_input=False, work_dir=s.work_dir)
        except Exception as exc:  # noqa: BLE001 - errores de E/S
            QMessageBox.critical(self, "ARGUS", f"Cannot open {s.path}:\n{exc}")
            return
        self.set_case(session, keep)

    def _warn_replaced(self, path: Path, chars: str) -> None:
        """PENGEOM y penhmain leen Latin-1: un carácter que no cabe se ha escrito como «?»."""
        if chars:
            QMessageBox.warning(self, "ARGUS", f"{Path(path).name} has characters that cannot be written in PENGEOM "
                                f"and penhmain files (Latin-1): {' '.join(chars)}. They have been saved as “?”; change "
                                "them (in titles, descriptions or comments) if they matter.")

    def _write_materials_txt(self) -> Path | None:
        """Escribe materiales.txt junto al .in (qué ficheros .mat hacen falta y cuáles faltan)."""
        ctrl = self.input
        if ctrl is None or ctrl.path is None:
            return None
        s = self.session
        geo = s.geo if s is not None and s.ok else None
        db = self._penhan_database()
        ours = self._run_database()  # 0.23.2: PENHAN of ARGUS will run it (what it reads by itself is not missing)
        rows = materials_table(ctrl.doc, geo, ctrl.folder, db, penhan=ours)
        text = materials_txt(rows, ctrl.name, geo, s.name if s is not None else ctrl.doc.model.geomfn,
                             hadrons=hadron_data_needed(ctrl.doc, db, penhan=ours),
                             cttrack_fixed=ct_density_fixed(self.settings),  # (0.23.3: of the one that will run it)
                             mlist=self.materials._mlist, no_endf=no_endf_reason(ctrl.doc, ours))
        try:
            return write_materials_txt(ctrl.folder, text)
        except OSError as exc:
            self.statusBar().showMessage(f"Could not write materials.txt: {exc}", 8000)
            return None

    def write_materials_now(self) -> None:
        if self.input is None:
            return
        if self.input.path is None:
            QMessageBox.information(self, "ARGUS", "Save the .in first: materials.txt is written in its folder.")
            return
        txt = self._write_materials_txt()
        if txt is not None:
            self.statusBar().showMessage(f"Written: {txt}", 6000)

    def new_input(self, kparp: int = 4, energy: float = 100e6, title: str | None = None,
                  nuclide: str | None = None) -> None:
        """A new .in for the geometry of the tab (the source in front of it, along +z; a material for each material of
        the geometry; its PARINP). ``nuclide``: the .nuc file of a radioactive source (``kparp`` 0)."""
        if not self._settle():
            return
        s = self.session
        if s is None or not s.ok:
            return
        why = in_name_problem(s.path.name, GEOMFN_MAX)
        if why:
            QMessageBox.warning(self, "ARGUS", f"The geometry cannot be named in a .in (GEOMFN): {why}. Save it with a "
                                f"name of {GEOMFN_MAX} characters or fewer, with no accented letters (File → “Save "
                                "geometry as…”), and then create the .in.")
            return
        if self._pair_mismatch(True, False) and not self._pair_mismatch(True, True):
            # El .in que se cierra sigue a cambios de la geometría sin guardar: si no se guardan los dos, al guardar
            # después la geometría, el .in guardado nombraría otros cuerpos.
            if not self._confirm_pair("To create another .in, this one must be closed. Save both?") \
                    or not self._save_files(geo=True, inp=True):
                return
        elif not self._maybe_save_input():  # la geometría se queda como está (con sus cambios)
            return
        geo = s.geo
        nmat = max(1, geo.nmat)
        tissues = ct_tissues(geo)  # materiales de un TAC importado: sus ficheros .mat propuestos
        materials = [tissues[i].mat_file if i in tissues else f"material{i}.mat" for i in range(1, nmat + 1)]
        pos = self._front_position(s)
        # Los PARINP que usa la geometría, con los valores con que se está viendo (sin ellos, penhmain no la lee).
        parinp = {i: s.parinp[i - 1] for i in geo.parinp_used if i <= len(s.parinp)}
        doc = new_input_document(s.path.name, materials, position=pos, parinp=parinp, kparp=kparp, energy=energy,
                                 title=title, nuclide=nuclide)
        for n, t in tissues.items():
            if n <= nmat:
                set_material(doc, n, description=f"{t.name} (CT)")
        ctrl = InputController(doc, None, new=True)
        doc.path = None
        if s.parinp_provisional:  # los valores escritos en el .geo pasan a ser los PARINP del .in nuevo
            notes = provisional_parinp_notes(s.doc, s.geo.ok)
            s.diagnostics = [d for d in s.diagnostics if d not in notes]
            s.parinp_provisional = False
        self.set_case(s, ctrl, keep_geometry=True)
        from .input_tab.forms import source_summary

        self.statusBar().showMessage(f"New .in: {source_summary(doc)}. Change it in the Source panel, in the .in tab "
                                     "or by dragging it.", 8000)

    @staticmethod
    def _front_position(s) -> list[float]:
        """Where a new source goes: in front of the geometry (below it in z), on the axis of its box."""
        lo, hi = s.bounds
        span = float(max(hi - lo)) or 1.0
        q = nice_length(span / 100.0)
        cx, cy = (round(0.5 * float(lo[i] + hi[i]) / q) * q for i in (0, 1))
        z0 = (round((float(lo[2]) - 0.1 * span) / q)) * q
        return [se.clean(cx), se.clean(cy), se.clean(z0)]

    # -- the creator of a .in (0.21.0, ADR-030) ------------------------------------------------------------------------
    def new_input_dialog(self) -> None:
        """File → «New .in…»: its geometry (the one of the tab, a file, a new one or none yet) and its primary
        particles; then the .in tab, with the checklist of what it needs."""
        from .input_tab.new_input_dialog import NewInputDialog

        if not self._settle():
            return
        s = self.session
        here = s.path if s is not None and s.ok and self.input is None else None
        dlg = NewInputDialog(self, here, s.path if s is not None else None, self.settings,
                             nuclides=se.nuclide_files(self._penhan_database()))
        if not self._exec_dialog(dlg):
            return
        choice, kparp, energy, title = dlg.choice(), dlg.kparp(), dlg.energy(), dlg.title_text()
        nuclide = dlg.nuclide()
        if choice == "this":
            self.new_input(kparp, energy, title, nuclide)
        elif choice == "file":
            if not self.case_empty and not self.new_case_tab():
                return
            self.open_file(dlg.geometry_path(), with_input=False, ask=False)
            if self.session is None or not self.session.ok:
                self.statusBar().showMessage("No .in has been created: PENGEOM cannot read that geometry (see "
                                             "“Messages”). Fix it, or start the .in without geometry.", 12000)
                return
            self.new_input(kparp, energy, title, nuclide)
        elif choice == "new":
            before = self.session
            self.new_geometry(ask_input=False)
            if self.session is None or self.session is before or not self.session.ok:
                return
            self.new_input(kparp, energy, title, nuclide)
        else:
            if not self.case_empty and not self.new_case_tab():
                return
            doc = scratch_input_document(title=title or "New simulation", kparp=kparp, energy=energy,
                                         nuclide=nuclide)
            ctrl = InputController(doc, None, new=True)
            doc.path = None
            self.set_case(None, ctrl, problem="Choose the geometry of the .in (GEOMFN): its checklist in the .in tab.")
        if self.input is not None:
            self.central.setCurrentIndex(2)
            self.in_tab.checklist.set_open(True)
            self.in_tab.open_section("title")

    def choose_input_geometry(self, path: str | os.PathLike | None = None) -> bool:
        """The geometry of the .in (GEOMFN): a .geo file, which the .in names (copied into the folder of the .in if it
        is elsewhere) and which is shown, with a material for each material of the geometry and its PARINP."""
        if not self._settle():
            return False
        ctrl = self.input
        if ctrl is None:
            return False
        if path is None:
            start = str(ctrl.folder or (self.session.path.parent if self.session is not None else
                                        Path(str(self.settings.value("last_dir", str(Path.home()))))))
            path, _ = QFileDialog.getOpenFileName(self, "Geometry of the .in (GEOMFN)", start, GEO_FILTER)
            if not path:
                return False
        path = Path(path)
        why = in_name_problem(path.name, GEOMFN_MAX)
        if why:
            QMessageBox.warning(self, "ARGUS", f"The .in cannot name this geometry (GEOMFN): {why}. Save it with a "
                                f"name of {GEOMFN_MAX} characters or fewer, with no accented letters (File → “Save "
                                "geometry as…”).")
            return False
        folder = ctrl.folder
        if folder is not None and not _same_path(path.parent, folder):
            target = folder / path.name
            if target.exists() and target.read_bytes() != path.read_bytes():
                QMessageBox.warning(self, "ARGUS", f"penhmain opens the geometry in the folder of the .in ({folder}), "
                                    f"and there is already another {path.name} there (it is not replaced). Choose "
                                    "that one, or rename one of them.")
                return False
            if not target.exists():
                r = QMessageBox.question(
                    self, "ARGUS", f"penhmain opens the geometry in the folder of the .in ({folder}). Copy "
                    f"{path.name} there?\n\n(The files it includes, if any, and its CT are not copied: “Prepare "
                    "simulation folder…” copies everything a simulation needs.)", SB.Yes | SB.Cancel, SB.Yes)
                if r != SB.Yes:
                    return False
                try:
                    shutil.copy2(path, target)
                except OSError as exc:
                    QMessageBox.critical(self, "ARGUS", f"Cannot copy {path.name}:\n{exc}")
                    return False
            path = target
        if self.geo_ctrl is not None and self.geo_ctrl.dirty and self.session is not None \
                and not _same_path(self.session.path, path):
            r = self._ask(f"The open geometry “{self.session.name}” has changes that are not saved. Save them before "
                          "the .in uses another geometry?", SB.Save | SB.Discard | SB.Cancel, SB.Save)
            if r == SB.Cancel or (r == SB.Save and not self._save_files(geo=True, inp=False)):
                return False
        return self._attach_input_geometry(path, place_source=not input_geomfn(ctrl.doc))

    def _attach_input_geometry(self, path: Path, place_source: bool = False) -> bool:
        ctrl = self.input
        try:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                s = open_geometry(path, parinp=None, search_input=False, work_dir=ctrl.folder or path.parent)
                values = dict(sc.parinp(ctrl.doc))  # the PARINP of the .in, over those written in the .geo
                if values and s.ok:
                    merged = list(s.parinp)
                    for i, v in values.items():
                        while len(merged) < i:
                            merged.append(0.0)
                        merged[i - 1] = float(v)
                    s = open_geometry(path, parinp=merged, search_input=False, work_dir=ctrl.folder or path.parent)
            finally:
                QApplication.restoreOverrideCursor()
        except Exception as exc:  # pragma: no cover - errores de E/S
            QMessageBox.critical(self, "ARGUS", f"Cannot open {path}:\n{exc}")
            return False
        if s.parinp_provisional:
            notes = provisional_parinp_notes(s.doc, s.geo.ok)
            s.diagnostics = [d for d in s.diagnostics if d not in notes]
            s.parinp_provisional = False
        self.set_case(s, ctrl)
        if not s.ok:
            QMessageBox.warning(self, "ARGUS", f"{path.name} has errors (see “Messages”): the .in names it, and its "
                                "materials are added when PENGEOM can read it.")
            ctrl.edit(f"Geometry of the .in: {path.name}", lambda d: d.set("GEOMFN", text=path.name)
                      if d.first("GEOMFN") is not None else complete_for_geometry(d, path.name, 0))
            return True
        self.complete_input_for_geometry(place_source=place_source)
        self.statusBar().showMessage(f"The .in uses {path.name} (GEOMFN), with a material for each material of the "
                                     "geometry. The .mat files are generated from the Materials section.", 10000)
        return True

    def complete_input_for_geometry(self, place_source: bool = False) -> None:
        """What the .in needs for its geometry: GEOMFN, a material for each material of the geometry and the PARINP it
        uses (one undo step); with ``place_source``, the source in front of the geometry."""
        ctrl, s = self.input, self.session
        if ctrl is None or s is None or not s.ok:
            return
        geo = s.geo
        tissues = ct_tissues(geo)
        names = {n: (t.mat_file, f"{t.name} (CT)") for n, t in tissues.items()}
        parinp = {i: s.parinp[i - 1] for i in geo.parinp_used if i <= len(s.parinp)}
        pos = self._front_position(s) if place_source else None

        def fn(d):
            complete_for_geometry(d, s.path.name, max(1, geo.nmat), parinp, names)
            if pos is not None and not d.model.source.from_psf:
                se.set_position(d, pos)

        ctrl.edit(f"Geometry of the .in: {s.path.name}", fn)

    def set_input_geomfn(self, name: str) -> None:
        """The name of the geometry typed in the .in tab: the .in names it and, if it is in the folder of the .in, it is
        shown."""
        ctrl = self.input
        if ctrl is None or not name:
            return
        try:
            ctrl.edit(f"GEOMFN {name}", lambda d: d.set("GEOMFN", text=name))
        except ValueError as exc:
            QMessageBox.warning(self, "ARGUS", f"GEOMFN has not been changed: {exc}")
            self.in_tab.forms.geometry_file.restore()  # (the field goes back to the name the .in has)
            return
        p = (ctrl.folder / name) if ctrl.folder is not None else None
        if p is not None and p.is_file() and (self.session is None or not _same_path(self.session.path, p)):
            self._attach_input_geometry(p)

    def new_geometry_for_input(self) -> None:
        """«New geometry…» from the .in tab: a new geometry, which this .in uses."""
        if self.input is None:
            return
        path = self.new_geometry_file()
        if path is not None:
            self.choose_input_geometry(path)

    def apply_input_text(self, text: str) -> bool:
        """«Edit the text» of the .in tab: the text written becomes the .in (one undo step)."""
        ctrl = self.input
        if ctrl is None:
            return False
        self._abort_drags()
        before = input_geomfn(ctrl.doc)

        def fn(d):
            d.restore(parse_in_text(text, d.path).lines)

        changed = ctrl.edit("Edit the text of the .in", fn)
        after = input_geomfn(ctrl.doc)
        if changed and after and after != before and ctrl.folder is not None and (ctrl.folder / after).is_file() \
                and (self.session is None or not _same_path(self.session.path, ctrl.folder / after)):
            self._attach_input_geometry(ctrl.folder / after)
        return changed

    def _add_recent(self, path: str) -> None:
        rec = self.settings.value("recent", []) or []
        if isinstance(rec, str):
            rec = [rec]
        rec = [p for p in rec if not _same_path(p, path)]
        rec.insert(0, path)
        self.settings.setValue("recent", rec[:12])
        self._update_recent_menu()

    def _update_recent_menu(self) -> None:
        self.recent_menu.clear()
        rec = self.settings.value("recent", []) or []
        if isinstance(rec, str):
            rec = [rec]
        for p in rec:
            a = self.recent_menu.addAction(p)
            a.triggered.connect(lambda checked=False, path=p: self.open_in_tab(path))
        self.recent_menu.setEnabled(bool(rec))

    @staticmethod
    def _dropped_file(mime) -> tuple[str | None, str | None]:
        """(el primer fichero .in o de geometría que se arrastra, el nombre del primero de otro tipo). Una geometría
        puede tener otra extensión (o ninguna): se reconoce por su contenido (:func:`_looks_like_geometry`)."""
        other = None
        for url in mime.urls() if mime.hasUrls() else []:
            path = url.toLocalFile()
            if path and os.path.isfile(path) and (Path(path).suffix.lower() in (".in", ".geo")
                                                  or _looks_like_geometry(path)):
                return path, other
            other = other or (Path(path).name if path else url.toString())
        return None, other

    def _refuse_drop(self, e, other: str | None) -> None:
        e.ignore()
        if other:
            self.statusBar().showMessage("ARGUS only "
                                         f"opens .in files and PENGEOM geometry files: “{other}” is neither.", 8000)

    def dragEnterEvent(self, e) -> None:
        path, other = self._dropped_file(e.mimeData())
        if path is None:
            self._refuse_drop(e, other)
        else:
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        path, other = self._dropped_file(e.mimeData())
        if path is None:
            self._refuse_drop(e, other)
            return
        e.acceptProposedAction()
        self.open_in_tab(path)

    # -- edición de la fuente desde la vista ------------------------------------------
    def _drag_edit(self, text: str, fn, finished: bool) -> None:
        if self.input is None:
            return
        try:
            self.input.live(fn)
        except ValueError as exc:
            # Lo que penhmain no aceptaría (set_dose_grid lo comprueba antes de escribir): esta posición no se
            # aplica, el .in se queda con la última que valía y el arrastre sigue (o se cierra con ella).
            self.statusBar().showMessage(str(exc), 8000)
        if finished:
            self.input.commit_live(text)
            # Al soltar, el corte aún se da por «arrastrando» y _on_input_changed no ha refrescado estos
            # paneles: la sección de la rejilla de dosis se quedaba con los límites de antes (y el siguiente
            # cambio en ella los volvía a escribir, deshaciendo el arrastre sin avisar).
            self.materials.refresh()
            self._update_material_names()
            self.sim_panel.refresh()
            self._refresh_slow()

    def _on_source_dragged(self, pos, finished: bool) -> None:
        pos = [float(v) for v in pos]
        self._drag_edit("Move the source", lambda d: se.set_position(d, pos), finished)

    def _on_direction_dragged(self, theta: float, phi: float, finished: bool) -> None:
        self._drag_edit("Change the beam direction", lambda d: se.set_direction(d, theta, phi), finished)

    def _on_box_dragged(self, size, finished: bool) -> None:
        size = [float(v) for v in size]
        self._drag_edit("Change the source box", lambda d: se.set_box(d, size), finished)

    def _on_grid_dragged(self, grid, finished: bool) -> None:
        self._drag_edit("Move the dose grid", lambda d: sc.set_dose_grid(d, grid), finished)

    def _on_drag_cancelled(self) -> None:
        # Siempre se olvida el arrastre del módulo: si Esc llega antes de que se aplique el primer
        # movimiento (aún pendiente en el temporizador), no hay nada «en vivo» que anular, pero ese
        # movimiento no debe aplicarse después.
        self._mdrag = None
        if self.input is not None:
            self.input.cancel_live()
        if self.geo_ctrl is not None and self.geo_ctrl.in_live:
            self.geo_ctrl.cancel_live()

    def _abort_drags(self) -> None:
        """Anula el arrastre en curso (fuente, rejilla o módulo) antes de deshacer, guardar, abrir,
        editar por otro lado o cambiar de vista: si no, quedaría a medias (y podría guardarse)."""
        busy = self._mdrag is not None or (self.geo_ctrl is not None and self.geo_ctrl.in_live) \
            or (self.input is not None and self.input.in_live)
        if busy:
            self.view.abort_drag()
            self.view3d.abort_drag()
            self._on_drag_cancelled()

    def _commit_pending(self) -> None:
        """Confirma lo que se está escribiendo en un campo de los paneles (sin Enter todavía).

        Los botones de la barra y los menús no se llevan el foco: sin esto, Guardar
        guardaría el valor anterior, al cerrar se perdería lo escrito sin preguntar,
        y al abrir otro fichero se escribiría en el nuevo al salir del campo.
        """
        w = QApplication.focusWidget()
        if not isinstance(w, (QLineEdit, QAbstractSpinBox)):
            return
        p = w
        while p is not None and p is not self:
            p = p.parentWidget()
        if p is self:
            # Con su lista desplegada (el nombre del material enseña lo que coincide con lo escrito), el campo no se
            # confirma al perder el foco: es lo que pasa al abrirse la lista. Se cierra antes, y lo escrito se guarda
            # (0.17.1: con la lista de ARGUS siempre hay lista, y Guardar perdía el nombre recién escrito).
            popup = QApplication.activePopupWidget()
            if popup is not None:
                popup.hide()
            w.clearFocus()  # como al salir del campo: se confirma (o se descarta si no es válido)

    def _settle(self) -> bool:
        """Antes de guardar, deshacer, rehacer, abrir, cerrar o crear: nada a medias. False si no se puede seguir: se
        estaba escribiendo a mano en «Geometrías complejas», PENGEOM no aceptaría el texto y se ha elegido «Seguir
        editando» (quien llama no hace nada)."""
        self.complex.settle()
        if self.complex.manual:
            return False
        in_tab = getattr(self, "in_tab", None)
        if in_tab is not None:
            in_tab.settle()  # (what was written in the text of the .in is applied, and its forms' pending changes)
        self._abort_drags()
        self._commit_pending()
        # Lo que se acaba de confirmar en los paneles (o en sus tablas y listas) se aplica en la vuelta
        # siguiente del bucle de eventos: se aplica ya, antes de la acción y en su orden.
        for panel in (self.source_panel, self.sim_panel, self.materials):
            panel.flush_pending()
        dlg = getattr(self, "_outputs_dialog", None)
        if dlg is not None:
            dlg.flush_pending()
        return True

    def _on_context_menu(self, global_pos, point, kb: int) -> None:
        if self.complex.manual:  # escribiendo a mano: lo que se ve es el texto sin aplicar, no se edita desde aquí
            self.statusBar().showMessage("Finish “Manual edit” first (End manual edit or Cancel edit).", 6000)
            return
        if self._preview_session is not None:  # lo que se veía era una vista previa: se quita y se mira otra vez
            self.complex.drop_preview()
            lp = self.view.mapFromGlobal(global_pos)
            kb = self.view.body_at(lp.x(), lp.y())[0]
        menu = QMenu(self)
        geo = self.session.geo if self.session is not None and self.session.ok else None
        p = [se.clean(float(v), 6) for v in point]
        where = f"({p[0]:g}, {p[1]:g}, {p[2]:g}) cm"
        ctrl = self.input
        src = ctrl.doc.model.source if ctrl is not None else None
        if ctrl is not None and self._source_read() and not src.from_psf:
            a = menu.addAction(f"Place the source here {where}")
            a.triggered.connect(lambda: ctrl.edit("Place the source", lambda d: se.set_position(d, p)))
            if not src.radioactive:
                a = menu.addAction("Aim the beam here")
                a.setEnabled(any(abs(x - y) > 1e-12 for x, y in zip(p, src.position)))
                a.triggered.connect(lambda: ctrl.edit("Aim the beam", lambda d: se.aim_at(d, p)))
            if kb and geo is not None and kb <= geo.nbodys and geo.body(kb).origin != "enclosure":
                menu.addSeparator()
                self._add_source_body_actions(menu, kb)
        elif ctrl is None and geo is not None:
            a = menu.addAction("Create a .in with the source here")
            a.triggered.connect(lambda: self._new_input_at(p))
        if kb and geo is not None and kb <= geo.nbodys:
            menu.addSeparator()
            a = menu.addAction(f"Select {body_title(geo, kb)}")
            a.triggered.connect(lambda: self.select_body(kb))
            self._add_detector_actions(menu, kb)
        if geo is not None:
            self._add_edit_actions(menu, kb, np.asarray(p, dtype=float))
        if self.view.results_overlay is not None:
            menu.addSeparator()
            pl = self.view.plane
            for axis, label in ((pl.u, pl.u_label), (pl.v, pl.v_label)):
                a = menu.addAction(f"Profile of the results map along {label} through here")
                a.triggered.connect(lambda _c=False, d=axis, n=label: self.results_profile(point, d, n))
        if not menu.isEmpty():
            self._exec_menu(menu, global_pos)
        else:
            menu.deleteLater()

    def _exec_menu(self, menu: QMenu, global_pos) -> None:
        try:
            menu.exec(global_pos)
        finally:
            # Sin esto, cada menú se quedaría como hijo oculto de la ventana, con sus funciones y la geometría
            # que nombran (también después de abrir otros ficheros).
            menu.deleteLater()

    # -- detectores desde las vistas --------------------------------------------------------
    _DETECTORS = (("impact", "impact"), ("energy", "energy-deposition"))

    def _detector_api(self, kind: str):
        from .sim_outputs import EnergySection, ImpactSection

        if kind == "impact":
            return sc.impact_detectors, sc.set_impact_detectors, lambda: sc.ImpactDetector(0.0, 0.0, 100, 0, 1), \
                ImpactSection
        return sc.energy_detectors, sc.set_energy_detectors, lambda: sc.EnergyDetector(0.0, 0.0, 100), EnergySection

    def _add_detector_actions(self, menu: QMenu, kb: int) -> None:
        """Submenú para poner o quitar el cuerpo en los detectores de impacto y de energía."""
        from .sim_widgets import resolve_ref

        ctrl = self.input
        s = self.session
        if ctrl is None or s is None or not s.ok or not ctrl.doc.model.ok or not 1 <= kb <= s.geo.nbodys:
            return
        geo = s.geo
        if geo.body(kb).origin == "enclosure":
            return
        sub = menu.addMenu(f"Detectors with {body_title(geo, kb)}")
        if geo.body(kb).material == 0:
            a = sub.addAction("A void body cannot be part of a detector")
            a.setEnabled(False)
            return
        for kind, name in self._DETECTORS:
            read, _, _, _ = self._detector_api(kind)
            dets = read(ctrl.doc)
            for i, d in enumerate(dets, start=1):
                a = sub.addAction(f"{name.capitalize()} detector {i}")
                a.setCheckable(True)
                a.setChecked(any(resolve_ref(geo, r.label, r.kb, kind != "impact") == kb for r in d.bodies))
                a.triggered.connect(lambda checked=False, kind=kind, i=i: self.toggle_detector_body(kind, i, kb))
            if len(dets) < sc.MAX_DETECTORS:
                a = sub.addAction(f"New {name} detector with this body")
                a.triggered.connect(lambda checked=False, kind=kind: self.toggle_detector_body(kind, 0, kb))

    def toggle_detector_body(self, kind: str, index: int, kb: int) -> None:
        """Pone o quita el cuerpo ``kb`` en el detector ``index`` (1, 2...; 0 = uno nuevo)."""
        from .sim_widgets import body_ref_for, resolve_ref

        ctrl = self.input
        geo = self.session.geo
        read, write, maker, section = self._detector_api(kind)
        dets = read(ctrl.doc)
        if index == 0:
            dets.append(maker())
            index = len(dets)
        det = dets[index - 1]
        inside = [r for r in det.bodies if resolve_ref(geo, r.label, r.kb, kind != "impact") == kb]
        if inside:
            det.bodies = [r for r in det.bodies if r not in inside]
        else:
            det.bodies.append(sc.BodyRef(*body_ref_for(geo, kb)))
        try:
            ctrl.edit("Detector bodies", lambda d: write(d, dets))
        except ValueError as exc:
            QMessageBox.warning(self, "Detectors", str(exc))
            return
        sec = self.sim_panel.section(section)
        sec.current = index - 1
        self.sim_panel.frame(section).set_expanded(True)
        self.sim_panel.refresh()
        self.dock_sim.raise_()

    # -- la fuente extensa en unos cuerpos ---------------------------------------------------------------------
    def _boxable(self, kbs) -> list[int]:
        """Los cuerpos que una caja puede cubrir: no la envolvente que añade PENGEOM (todo lo de alrededor; un
        `SBODY 0` la nombra)."""
        geo = self.session.geo
        return [kb for kb in kbs if 1 <= kb <= geo.nbodys and geo.body(kb).origin != "enclosure"]

    def source_bound(self, kb: int):
        """Cota [lo, hi] de lo que LOCATE puede situar en ``kb`` (``extent.locate_bound``: al momento, siempre mayor
        que el cuerpo; puede tener infinitos, y lo > hi si sus superficies no dejan nada)."""
        self._extent_caches()
        box = self._bound_cache.get(kb)
        if box is None:
            box = self._bound_cache[kb] = locate_bound(self.session.geo, kb)
        return box

    def source_extent(self, kb: int):
        """(lo, hi, estado) de los puntos que LOCATE sitúa en ``kb``, lo que penhmain acepta como cuerpo activo
        (``extent.source_extent``; se guarda con la geometría). Estado «ok», «vacío» (lo, hi = None) o «sin cota»."""
        s = self.session
        self._extent_caches()
        ext = self._source_cache.get(kb)
        if ext is None:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                ext = source_extent(s.geo, kb, s.bounds)
            finally:
                QApplication.restoreOverrideCursor()
            self._source_cache[kb] = ext
        return ext

    def bodies_extent(self, kbs) -> tuple[np.ndarray, np.ndarray] | None:
        """La caja que contiene todo lo que LOCATE sitúa en esos cuerpos (la unión de la de cada uno; sin la
        envolvente ni los cuerpos vacíos). None si no hay nada."""
        boxes = [e for e in (self.source_extent(kb) for kb in self._boxable(kbs)) if e[0] is not None]
        if not boxes:
            return None
        return np.min([b[0] for b in boxes], axis=0), np.max([b[1] for b in boxes], axis=0)

    def uncovered_bodies(self, kbs) -> list[int]:
        """Los cuerpos de ``kbs`` que la caja de la fuente extensa no cubre enteros (de ellos solo emite lo que queda
        dentro). Primero con su cota, al momento (si la caja la cubre, cubre el cuerpo); si no, con la caja de lo que
        LOCATE sitúa en el cuerpo (se guarda). Un cuerpo vacío no cuenta."""
        ctrl = self.input
        s = self.session
        if ctrl is None or s is None or not s.ok or not ctrl.doc.model.source.extended:
            return []
        src = ctrl.doc.model.source
        out = []
        for kb in self._boxable(kbs):
            lo, hi = self.source_bound(kb)
            if np.any(hi < lo) or (np.all(np.isfinite(lo)) and np.all(np.isfinite(hi)) and
                                   se.box_contains(src, lo, hi)):
                continue
            e_lo, e_hi, _state = self.source_extent(kb)
            if e_lo is not None and not se.box_contains(src, e_lo, e_hi):
                out.append(kb)
        return out

    def source_box_covers(self, kbs) -> bool:
        """¿La caja de la fuente extensa cubre enteros esos cuerpos?"""
        return not self.uncovered_bodies(kbs)

    def organ_parts(self, group) -> list[list[int]]:
        """Las partes separadas de un órgano partido en varios cuerpos (los dos pulmones de sus siete trozos):
        ``source_edit.connected_parts`` con la caja de lo que LOCATE sitúa en cada cuerpo. Las cotas (al momento, y
        siempre mayores que el cuerpo) separan ya lo que está lejos; solo las partes de más de un cuerpo necesitan las
        cajas de verdad (se guardan, como las partes). Los cuerpos vacíos no están en ninguna parte (de uno solo se
        mira antes si LOCATE lo encuentra con unos puntos al azar en su cota: al momento)."""
        self._extent_caches()
        key = tuple(sorted(int(k) for k in group))
        parts = self._parts_cache.get(key)
        if parts is None:
            inf = (np.full(3, -np.inf), np.full(3, np.inf))
            rough = {}
            for kb in key:
                lo, hi = self.source_bound(kb)
                if np.any(hi < lo):
                    continue  # sus superficies no dejan nada: vacío
                ok = np.all(np.isfinite(lo)) and np.all(np.isfinite(hi))
                rough[kb] = (lo, hi) if ok else inf  # sin cota: puede tocar a cualquiera
            parts = []
            for p in se.connected_parts(list(rough), rough):
                if len(p) == 1:
                    parts.extend([p] if self._body_found(p[0], *rough[p[0]]) else [])
                    continue
                boxes = {kb: e[:2] for kb in p if (e := self.source_extent(kb))[0] is not None}
                parts.extend(se.connected_parts(list(boxes), boxes))
            parts = self._parts_cache[key] = sorted(parts)
        return [list(p) for p in parts]

    def _body_found(self, kb: int, lo, hi) -> bool:
        """¿LOCATE sitúa algún punto en ``kb``? Con su caja si ya se tiene; si no, con unos puntos al azar en su
        cota [lo, hi] (al momento) y, si ninguno cae en él, con la caja de verdad (``source_extent``, a fondo)."""
        ext = self._source_cache.get(kb)
        if ext is not None:
            return ext[0] is not None
        if np.all(np.isfinite(lo)) and np.all(np.isfinite(hi)) and np.all(hi > lo):
            pts = np.random.default_rng(kb).uniform(lo, hi, (500, 3))
            if np.any(locator_for(self.session.geo).locate(pts)[0] == kb):
                return True
        return self.source_extent(kb)[0] is not None

    def _organ_choices(self, kb: int) -> list[tuple[str, list[int], str]]:
        """(texto, cuerpos, ayuda) del órgano de ``kb`` si está partido en varios cuerpos: su parte, si tiene más de un
        cuerpo y no es todo el órgano (un pulmón), y todo el órgano (los dos)."""
        geo = self.session.geo
        group = se.body_group(geo, kb)
        if len(group) < 2:
            return []
        desc = se.body_description(geo, kb)
        parts = self.organ_parts(group)
        part = next((p for p in parts if kb in p), [kb])
        out = []
        if len(parts) > 1 and len(part) > 1:
            out.append((f"This “{desc}” ({len(part)} joined bodies)", part,
                        f"The part of the organ where this body is: the “{desc}” bodies that touch it (one of "
                        f"{len(parts)})"))
        if len(parts) > 1:
            out.append((f"The {len(parts)} “{desc}” ({len(group)} bodies)", group,
                        f"The {len(parts)} separate parts: all the bodies with the description “{desc}” and the same "
                        "material"))
        else:
            out.append((f"All of “{desc}” ({len(group)} bodies)", group,
                        f"The organ split into {len(group)} bodies that touch each other: all the bodies with the "
                        f"description “{desc}” and the same material"))
        return out

    def _lazy_menu(self, menu: QMenu, fill) -> None:
        """Rellena el submenú al abrirlo: lo que cuesta calcular (las partes de un órgano) no retrasa el menú."""
        menu.setToolTipsVisible(True)

        def once():
            if not menu.property("argus_filled"):
                menu.setProperty("argus_filled", True)
                fill(menu)

        menu.aboutToShow.connect(once)

    def _body_label(self, kb: int) -> str:
        """«Cuerpo «126» (BODY LUNGS)» para los menús: el nombre del cuerpo con su descripción (un «&» se ve como
        tal, no como la tecla del menú)."""
        geo = self.session.geo
        name = body_title(geo, kb)
        desc = se.body_description(geo, kb)
        if desc:
            name = name[:-1] + f", {desc})" if name.endswith(")") else f"{name} ({desc})"
        return name.replace("&", "&&")

    def _add_source_body_actions(self, menu, kb: int) -> None:
        """En el menú de un cuerpo: «Fuente extensa en» él, en su parte del órgano (un pulmón) o en todo el órgano
        (los dos) y, si la fuente ya es extensa, si el cuerpo es uno de los activos y añadir su parte o su órgano."""
        ctrl = self.input
        geo = self.session.geo
        src = ctrl.doc.model.source
        name = self._body_label(kb)
        multi = len(se.body_group(geo, kb)) > 1

        def choices():
            for text, kbs, tip in self._organ_choices(kb):
                yield text.replace("&", "&&"), kbs, tip, len(kbs) > se.MAX_SOURCE_BODIES

        too_many = (f"penhmain accepts at most {se.MAX_SOURCE_BODIES} active bodies (MKBS): choose a part or check the "
                    "bodies in the Source panel")

        def fill_extended(sub):
            a = sub.addAction(name)
            a.setToolTip("Only this body: the SBOX box just around it, and the body as the active body (SBODY). "
                         "Particles are emitted from the whole body and only from it, not from the rest of the box")
            a.triggered.connect(lambda: self.extended_source_in([kb]))
            for text, kbs, tip, over in choices():
                a = sub.addAction(text)
                a.setToolTip(too_many if over else tip + ". Particles are emitted only from those bodies, not from the "
                             "rest of the box")
                a.setEnabled(not over)
                a.triggered.connect(lambda _c=False, k=kbs: self.extended_source_in(k))

        self._lazy_menu(menu.addMenu("Extended source in"), fill_extended)
        if not src.extended:
            return
        active = se.active_bodies(ctrl.doc, geo)
        a = menu.addAction(f"Active source body: {name}")
        a.setCheckable(True)
        a.setChecked(kb in active)
        a.setToolTip("If the source box does not cover it entirely, the box is fitted to the active bodies so that it "
                     "does")
        if kb in active:
            a.triggered.connect(lambda: self.set_source_bodies(sorted(active - {kb})))
        else:
            a.triggered.connect(lambda: self.set_source_bodies(sorted(active | {kb})))
        if multi and not set(se.body_group(geo, kb)) <= active:

            def fill_add(sub):
                kept = len(se.unresolved_refs(ctrl.doc, geo))  # las líneas SBODY que no son de la geometría se quedan
                for text, kbs, tip, _over in choices():
                    a = sub.addAction(text)
                    over = len(active | set(kbs)) + kept > se.MAX_SOURCE_BODIES
                    a.setToolTip(too_many if over else tip)
                    a.setEnabled(not set(kbs) <= active and not over)  # (ya lo son, o serían demasiados)
                    a.triggered.connect(lambda _c=False, k=kbs: self.set_source_bodies(sorted(active | set(k))))

            self._lazy_menu(menu.addMenu("Add to the active bodies"), fill_add)
        if active and not self.source_box_covers(active):
            a = menu.addAction("Fit the source box to the active bodies")
            a.setToolTip("Some active bodies are not entirely covered by the box: only the part inside it emits")
            a.triggered.connect(self.fit_source_box)

    def _source_notes(self, kbs) -> str:
        """Lo que conviene saber de esos cuerpos al poner la caja: los vacíos y los que no tienen cota."""
        geo = self.session.geo
        states = {kb: self.source_extent(kb)[2] for kb in self._boxable(kbs)}
        notes = []
        empty = [kb for kb, st in states.items() if st == "vacío"]
        open_ = [kb for kb, st in states.items() if st == "sin cota"]
        if empty:
            names = ", ".join(body_title(geo, kb) for kb in empty[:3]) + (" …" if len(empty) > 3 else "")
            if len(empty) > 1:
                notes.append(f"{names} are empty (LOCATE does not find them at any point: they emit nothing)")
            else:
                notes.append(f"{names} is empty (LOCATE does not find it at any point: it emits nothing)")
        if open_:
            names = ", ".join(body_title(geo, kb) for kb in open_[:3]) + (" …" if len(open_) > 3 else "")
            verb = "have no" if len(open_) > 1 else "has no"
            notes.append(f"{names} {verb} bound along some axis: the box covers only the part close to the geometry")
        return "; ".join(notes)

    def extended_source_in(self, kbs) -> None:
        """Fuente extensa en esos cuerpos: la caja justo alrededor de todo lo que LOCATE sitúa en ellos y ellos, los
        cuerpos activos."""
        s = self.session
        if self.input is None or s is None or not s.ok or self._source_unread_message():
            return
        geo = s.geo
        kbs = sorted(set(int(k) for k in kbs))
        if len(kbs) > se.MAX_SOURCE_BODIES:
            self.statusBar().showMessage("The source has not been changed: penhmain accepts at most "
                                         f"{se.MAX_SOURCE_BODIES} active bodies (MKBS); there are {len(kbs)}.", 10000)
            return
        ext = self.bodies_extent(kbs)
        notes = self._source_notes(kbs)
        if ext is None:
            QMessageBox.information(self, "Extended source", "The source has not been changed: "
                                    + (notes or "those bodies are not found in the geometry") + ".")
            return
        lo, hi = ext

        def fn(d):
            se.set_box_around(d, lo, hi)
            se.set_active_bodies(d, geo, kbs)

        self.input.edit("Extended source in " + (body_title(geo, kbs[0]) if len(kbs) == 1 else
                                                f"{len(kbs)} bodies"), fn)
        box = " × ".join(f"{v:g}" for v in self.input.doc.model.source.box)
        who = "the whole body and only from it" if len(kbs) == 1 else f"all {len(kbs)} bodies and only from them"
        self.statusBar().showMessage(f"Extended source: particles are emitted from {who} (active bodies, SBODY); the "
                                     f"SBOX box, {box} cm, is where penhmain samples the points."
                                     + (f" Warning: {notes}." if notes else ""), 15000 if notes else 10000)

    def set_source_bodies(self, kbs, extra_refs=None) -> None:
        """Cuerpos activos de la fuente extensa. Si se añade alguno que la caja no cubre entero, la caja se ajusta a
        todos los activos (si no, de ese cuerpo solo emitiría lo que quedase dentro de la caja). ``extra_refs``: las
        referencias SBODY que no son cuerpos de la lista (las da el panel); sin ellas, se conservan las del .in que no
        llevan a ningún cuerpo de esta geometría."""
        ctrl = self.input
        s = self.session
        if self._source_unread_message():
            self.source_panel.refresh()
            return
        if ctrl is None or s is None or not s.ok:
            # Sin geometría no se sabe qué cubre la caja: solo las líneas SBODY.
            if ctrl is not None:
                ctrl.edit("Active source bodies",
                          lambda d: se.set_active_bodies(d, None, kbs, extra_refs or ()))
            return
        geo = s.geo
        kbs = [int(k) for k in kbs]
        extra = list(extra_refs) if extra_refs is not None else se.unresolved_refs(ctrl.doc, geo)
        if len(set(kbs)) + len(extra) > se.MAX_SOURCE_BODIES:
            self.statusBar().showMessage("The active bodies have not been changed: penhmain accepts at most "
                                         f"{se.MAX_SOURCE_BODIES} (MKBS).", 10000)
            self.source_panel.refresh()
            return
        added = set(kbs) - se.active_bodies(ctrl.doc, geo)
        refit = bool(self.uncovered_bodies(sorted(added)))
        ext = self.bodies_extent(kbs) if refit else None
        refit = ext is not None

        def fn(d):
            if refit:
                se.set_box_around(d, *ext)
            se.set_active_bodies(d, geo, kbs, extra)

        ctrl.edit("Active source bodies", fn)
        if refit:
            self.statusBar().showMessage("The source box has been fitted to cover the active bodies entirely (Undo "
                                         "restores it).", 8000)

    def fit_source_box(self) -> None:
        """La caja de la fuente extensa justo alrededor de sus cuerpos activos."""
        ctrl = self.input
        geo = self.session.geo if self.session is not None and self.session.ok else None
        if ctrl is None or geo is None or not ctrl.doc.model.source.extended or self._source_unread_message():
            return
        ext = self.bodies_extent(sorted(se.active_bodies(ctrl.doc, geo)))
        if ext is None:
            return
        ctrl.edit("Fit the source box", lambda d: se.set_box_around(d, *ext))

    def _new_input_at(self, point) -> None:
        self.new_input()
        if self.input is not None:
            self.input.edit("Place the source", lambda d: se.set_position(d, point))

    def _focus_source(self) -> None:
        self.view.focus_source()
        self.view3d.focus_source()
        self._sync_depth_widgets()
        self._sync_slice_plane_3d()

    # -- edición de la geometría (F6) ---------------------------------------------------
    def _set_geo_controller(self, ctrl: GeoController | None) -> None:
        old = self.geo_ctrl
        if old is not None:
            self._disconnect_geo(old)
            old.deleteLater()
        self.geo_ctrl = ctrl
        if ctrl is not None:
            self._connect_geo(ctrl)
        self.geo_panel.set_context(ctrl)

    def _connect_geo(self, ctrl: GeoController) -> None:
        ctrl.changed.connect(self._on_geometry_changed)
        ctrl.dirtyChanged.connect(self._update_title)
        ctrl.dirtyChanged.connect(self._on_geo_dirty)
        ctrl.stack.indexChanged.connect(self._on_stack_index)

    def _disconnect_geo(self, ctrl: GeoController) -> None:
        for sig, slot in ((ctrl.changed, self._on_geometry_changed), (ctrl.dirtyChanged, self._update_title),
                          (ctrl.dirtyChanged, self._on_geo_dirty), (ctrl.stack.indexChanged, self._on_stack_index)):
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass

    def _on_geo_dirty(self, _dirty: bool) -> None:
        self._update_actions()

    def _can_edit(self) -> bool:
        """¿Se puede editar la geometría? Tiene que leerse sin errores: con un PARINP del .in que GEOMIN no acepta
        se ve rota (con su aviso) y no se edita hasta corregirlo o deshacerlo. Tampoco mientras se escribe a mano en
        «Geometrías complejas» (al terminar, lo escrito sustituye a la geometría: desharía el cambio)."""
        return self.geo_ctrl is not None and self.session is not None and self.session.ok and not self.complex.manual

    def _refuse_not_editable(self, kb: int, what: str) -> bool:
        """True, y dice por qué, si ``kb`` no es un cuerpo o módulo del fichero que se pueda ``what`` (duplicar...)."""
        try:
            ge.editable_body(self.session.geo, kb)
        except ge.EditError as exc:
            QMessageBox.information(self, "ARGUS", f"Cannot {what} {body_title(self.session.geo, kb)}: {exc}")
            return True
        return False

    def edit_geometry(self, text: str, fn, renames: dict[str, str] | None = None, key_map=None, then=None,
                      errors=None) -> object:
        """Aplica un cambio a la geometría (un paso de deshacer); avisa si PENGEOM no lo aceptaría.

        Si el cambio renumera los cuerpos (o cambia etiquetas: ``renames``, o
        identidades: ``key_map``), el .in abierto se actualiza en el mismo paso
        de deshacer (véase ``penhan.follow``); lo que ha cambiado en él queda en
        ``last_follow_notes``. ``fn.renames`` y ``fn.check`` (comprobación de
        solapes) también valen. ``then(resultado)``: lo que se hace después en
        el .in en el mismo paso de deshacer (p. ej. los detectores de un cuerpo
        nuevo; con ``_link_pair``). ``errors(exc)``: quien dice por qué no se ha
        hecho (si no, una ventana).
        """
        self.last_follow_notes = []
        if self.geo_ctrl is None:
            return None
        if self.complex.manual:  # al terminar «Manual edit», lo escrito sustituiría (desharía) este cambio
            msg = "Finish “Manual edit” first (End manual edit or Cancel edit)."
            if errors is not None:
                errors(ge.EditError(msg))
            else:
                QMessageBox.information(self, "ARGUS", msg)
            return None
        self._abort_drags()  # p. ej. Supr o Ctrl+D con el botón del ratón aún pulsado en un arrastre
        renames = renames if renames is not None else getattr(fn, "renames", None)
        old = self.geo_ctrl.session.geo
        self._group_seq += 1
        self._group = self._group_seq
        self._edit_identity = (renames, key_map)  # para seguir la selección y lo oculto en 3D (_body_map)
        try:
            result = self.geo_ctrl.edit(text, fn, check=self._follow_guard(fn, renames, key_map))
            new = self.geo_ctrl.session.geo
            if new is not old and old is not None and old.ok and new.ok:
                self._follow_geometry(old, new, renames, key_map() if callable(key_map) else key_map)
            if then is not None and result is not None:
                then(result)
            return result
        except _Declined as exc:
            if errors is not None:  # (quien lo pidió dice que no se ha hecho)
                errors(ge.EditError(str(exc)))
            self.geo_panel.refresh()
            return None
        except ge.EditError as exc:
            if errors is not None:
                errors(exc)
            else:
                QMessageBox.warning(self, "ARGUS", f"The change “{text}” has not been made:\n\n{exc}")
            self.geo_panel.refresh()
            return None
        finally:
            self._group = 0
            self._edit_identity = None

    def _input_uses_geometry(self) -> bool:
        """¿El .in abierto usa esta geometría (GEOMFN)? También con errores de lectura en el .in: GEOMFN se lee
        línea a línea, como al abrirlo (``input_geomfn``)."""
        ctrl, s = self.input, self.session
        if ctrl is None or s is None:
            return False
        name = input_geomfn(ctrl.doc)
        return bool(name) and _same_path(s.path, (ctrl.folder or s.path.parent) / name)

    def _follow_guard(self, fn, renames=None, key_map=None):
        """``check`` para ``GeoController.edit``: el de ``fn`` (p. ej. los solapes) y, si el cambio renumera los
        cuerpos y alguna línea de cuerpos del .in no se puede leer (no se podrá actualizar), la pregunta de si se
        hace de todos modos, antes de hacerlo."""
        previous = getattr(fn, "check", None)
        ctrl = self.input
        bad = [ln for ln in ctrl.doc.lines if ln.spec is not None and ln.spec.mode == "body" and ln.error] \
            if ctrl is not None and self._input_uses_geometry() else []

        def check(before, after) -> None:
            if previous is not None:
                previous(before, after)
            if not bad:
                return
            mapping = renumber_map(before, after, renames, key_map() if callable(key_map) else key_map)
            if is_identity(mapping) and not {k: v for k, v in (renames or {}).items() if k != v}:
                return
            rows = [f"{ln.kw.strip()} on line {ctrl.doc.row(ln) + 1}" for ln in bad[:4]]
            r = QMessageBox.question(
                self, "ARGUS", "This change renumbers the bodies, but the .in has body lines that cannot be read "
                f"({', '.join(rows)}{' …' if len(bad) > 4 else ''}): they will not be updated and, when they are "
                "corrected, they will name other bodies.\n\nMake the change anyway?",
                SB.Yes | SB.No, SB.No)
            if r != SB.Yes:
                raise _Declined("Change cancelled.")

        return check

    def _follow_geometry(self, old, new, renames: dict[str, str] | None = None, key_map=None,
                         keep_gone: bool = False) -> None:
        """Números y etiquetas de cuerpos del .in tras un cambio de la geometría (mismo paso de deshacer).

        Se sigue línea a línea, también si el .in tiene errores de lectura; el paso del .in queda enlazado con el
        de la geometría (se guardan juntos). ``keep_gone``: las líneas de los cuerpos que ya no están se quedan
        como están (escrito a mano, no se sabe si se han borrado o han cambiado de etiqueta).
        """
        from ..penhan.follow import body_lines, is_unlabelled_ref, labels_still_resolve

        self.last_follow_notes = []
        if not self._input_uses_geometry():
            return
        mapping = renumber_map(old, new, renames, key_map)
        if keep_gone:
            mapping = {k: v for k, v in mapping.items() if v is not None}  # (sin número: la línea no se toca)
        deleted = {old.balias(kb) for kb, v in mapping.items() if v is None and old.balias(kb)}
        renames = {k: v for k, v in (renames or {}).items() if k != v}
        if is_identity(mapping) and not renames and not deleted \
                and not any(is_unlabelled_ref(ln) for ln in body_lines(self.input.doc)) \
                and labels_still_resolve(self.input.doc, mapping, old, new):
            return  # (con 0 o una etiqueta en blanco, el último cuerpo sin etiqueta puede ser otro)
        notes: list[str] = []
        if self.input.edit("The .in follows the geometry",
                           lambda d: notes.extend(follow_geometry(d, mapping, renames, deleted, old_geo=old,
                                                                  new_geo=new))):
            self._link_pair()
        self.last_follow_notes = notes

    def lost_in_lines(self, old, new, renames: dict[str, str] | None = None, key_map=None) -> list[str]:
        """Las líneas del .in abierto que se quitarían si la geometría pasara de ``old`` a ``new`` (las de los cuerpos
        que desaparecen y las de los detectores que se quedan sin cuerpos), sin cambiar nada: para preguntar antes.
        Lo mismo que hará ``_follow_geometry``, en una copia del .in."""
        import copy

        if self.input is None or old is None or new is None or not old.ok or not new.ok \
                or not self._input_uses_geometry():
            return []
        mapping = renumber_map(old, new, renames, key_map)
        if all(v is not None for v in mapping.values()):
            return []
        deleted = {old.balias(kb) for kb, v in mapping.items() if v is None and old.balias(kb)}
        work = copy.deepcopy(self.input.doc)
        shown = {id(ln): t for ln, t in zip(work.lines, work.display_lines(), strict=True)}
        dropped: list = []
        follow_geometry(work, mapping, {k: v for k, v in (renames or {}).items() if k != v}, deleted,
                        old_geo=old, new_geo=new, dropped=dropped)
        return [shown.get(id(ln), ln.kw).rstrip() for ln in dropped]

    def _report(self, message: str, timeout: int = 10000) -> None:
        """Mensaje en la barra de estado, con lo que haya cambiado en el .in por el último cambio del .geo."""
        if self.last_follow_notes:
            message = message.rstrip() + " In the .in: " + "; ".join(self.last_follow_notes) + "."
        self.statusBar().showMessage(message, timeout)

    _edit_identity = None  # (renames, key_map) de la edición en curso (edit_geometry)
    case_errors: list = []  # los errores del caso (geometría y .in) que enseña el panel de mensajes

    def _body_map(self, old, new) -> dict[int, int | None] | None:
        """Número en ``new`` de cada cuerpo de ``old`` (None si ya no está), por su identidad y no por su etiqueta:
        las copias de un CLONE, la envolvente y los cuerpos de un INCLUDE sin «*» no la tienen. None si alguna de
        las dos geometrías tiene errores."""
        if old is None or new is None or not old.ok or not new.ok:
            return None
        renames, key_map = self._edit_identity or (None, None)
        return renumber_map(old.geo, new.geo, renames, key_map() if callable(key_map) else key_map)

    def _on_geometry_changed(self, session) -> None:
        """La geometría ha cambiado (edición, deshacer o rehacer): se actualiza todo sin mover las vistas."""
        if self.geo_ctrl is not None and self.geo_ctrl.in_live:
            # Arrastrando un módulo: solo las vistas (el resto, al soltar). Los cuerpos no cambian de número.
            sel = self.view.selected
            self.session = session
            same = {kb: kb for kb in self.view3d.hidden_bodies}
            self.view3d.set_session(session, keep_camera=True, keep_bounds=True, body_map=same)
            self.view.set_session(session, keep_view=True)
            self.view.set_selected(sel)
            self.view3d.set_selected(sel)
            return
        old = self.session
        old_sel = self.view.selected
        mapping = self._body_map(old, session)
        self.session = session
        ok = session.ok
        self._push_source_to_view()
        self.view3d.set_session(session, keep_camera=True, body_map=mapping)
        self.view.fit_box = (self.view3d.scene_lo, self.view3d.scene_hi) if ok else None
        self.view.set_session(session, keep_view=True)
        self._sync_slice_plane_3d()
        self._update_material_names()
        self.tree.set_geometry(session.geo if ok else None, self.view.color_mode, self.material_colors)
        self.materials.set_context(self.input, session, self.material_colors, keep_visibility=True,
                                   defaults=self._default_colors(session))
        self.view3d.set_material_visibility(self.materials.visibility)
        self.source.show_document(session.doc)
        self._preview_session = None
        self.complex.refresh()
        self.source_panel.set_context(self.input, session)
        self.sim_panel.set_context(self.input, session)
        self._outputs_context(self.input, session)
        self._refresh_messages()
        self._update_title()
        self._update_actions()
        kb = None
        label = self.geo_ctrl.last_result if isinstance(self.geo_ctrl.last_result, str) else None
        self.geo_ctrl.last_result = None
        if label and ok:  # lo que acaba de crear (o renombrar) la edición
            b = session.geo.find_body(label)
            kb = b.index if b is not None else None
        elif old_sel and mapping is not None:  # lo que estaba seleccionado, con su número nuevo
            kb = mapping.get(old_sel)
        self.select_body(kb or 0)

    def add_body_dialog(self, container: int | None, center=None, module: bool = False,
                        glue_target: int | None = None, glue_face: str | None = None) -> None:
        """Diálogo para añadir un cuerpo o un módulo dentro de ``container`` (o de la envolvente).

        Con ``glue_target``, el nuevo va pegado a esa cara (``glue_face``) del
        elemento, en el mismo contenedor que él.
        """
        if not self._can_edit():
            return
        s = self.session
        geo = s.geo
        cont = ge.container_of(geo, container)
        if glue_target is not None and not glue_face:
            glue_face = self._face_near(glue_target, center)
        if center is None:
            if glue_target is not None:
                lo, hi = self.element_extent(glue_target)
                center = 0.5 * (np.asarray(lo) + np.asarray(hi))
            elif container and container <= geo.nbodys and geo.body(container).origin != "enclosure":
                center = self._body_point(container)
            else:
                lo, hi = s.bounds
                center = 0.5 * (np.asarray(lo) + np.asarray(hi))
        if not ge.container_chain(geo, ge.logical_parent(geo, glue_target) if glue_target else cont):
            QMessageBox.information(self, "ARGUS", "Cannot add here: it is inside a clone, an INCLUDE file or the CT "
                                    "box (edit them in their original module or file).")
            return
        ref = glue_target if glue_target is not None else cont
        mat = geo.body(ref).material if ref <= geo.nbodys and geo.body(ref).material > 0 else None
        dlg = AddBodyDialog(self, s, cont, center, self.material_names, material=mat, module=module,
                            glue_target=glue_target, glue_face=glue_face, extent_fn=self.element_extent)
        if not self._exec_dialog(dlg):
            return
        try:
            prim, fn = dlg.primitive(), dlg.edit_fn()
        except (ge.EditError, ValueError) as exc:
            QMessageBox.information(self, "ARGUS", f"Nothing has been added:\n\n{exc}")
            return
        module = dlg.is_module()
        what = "module" if module else ge.PRIMITIVES[prim.kind].lower()
        label = self.edit_geometry(f"Add a {what}", fn)
        if label:
            kind = "the module" if module else "the body"
            self._report(f"Added {kind} “{str(label).strip()}” ({prim.describe()}). "
                         "Save the geometry to write the .geo.")

    # -- detectores -------------------------------------------------------------------------
    def _detector_input_doc(self):
        """El .in al que se añaden los detectores (el abierto, si usa esta geometría)."""
        return self.input.doc if self.input is not None and self._input_uses_geometry() else None

    def _add_detectors(self, choice, groups: list[list[str]], what: str) -> str:
        """Pone los cuerpos nuevos en sus detectores de penhmain (en el paso de deshacer de la geometría)."""
        from .detector_dialogs import apply_choice

        if choice.kind == "none" or self.input is None or not groups:
            return ""
        created = []
        try:
            if self.input.edit(what, lambda d: created.append(apply_choice(d, choice, groups))):
                self._link_pair()
        except ValueError as exc:
            QMessageBox.warning(self, "ARGUS", f"It has been added to the geometry, but not to the detector:\n\n{exc}")
            return ""
        from .sim_outputs import EnergySection, ImpactSection

        section = EnergySection if choice.kind == "energy" else ImpactSection
        self.sim_panel.refresh()
        self.sim_panel.frame(section).set_expanded(True)
        n = created[0] if created else 0
        kind = "energy-deposition" if choice.kind == "energy" else "impact"
        if n:
            return f" In the .in, {plural(n, 'new ' + kind + ' detector')}."
        return f" In the .in, in {kind} detector {choice.target}."

    def _dialog_context(self, container: int | None, center):
        """(sesión, contenedor, centro, material) para los diálogos de añadir, o None si aquí no se puede."""
        if not self._can_edit():
            return None
        s = self.session
        geo = s.geo
        cont = ge.container_of(geo, container)
        if center is None:
            if container and container <= geo.nbodys and geo.body(container).origin != "enclosure":
                center = self._body_point(container)
            else:
                lo, hi = s.bounds
                center = 0.5 * (np.asarray(lo) + np.asarray(hi))
        if not ge.container_chain(geo, cont):
            QMessageBox.information(self, "ARGUS", "Cannot add here: it is inside a clone, an INCLUDE file or the CT "
                                    "box (edit them in their original module or file).")
            return None
        mat = geo.body(cont).material if cont <= geo.nbodys and geo.body(cont).material > 0 else None
        return s, cont, center, mat

    def add_detector_dialog(self, container: int | None, center=None) -> None:
        """«Añadir un detector»: un cuerpo de una forma habitual y, en el .in, su detector de penhmain."""
        from .detector_dialogs import DetectorDialog

        ctx = self._dialog_context(container, center)
        if ctx is None:
            return
        s, cont, center, mat = ctx
        dlg = DetectorDialog(self, s, cont, center, self.material_names, material=mat,
                             input_doc=self._detector_input_doc(), extent_fn=self.element_extent)
        if not self._exec_dialog(dlg):
            return
        try:
            prim, fn = dlg.primitive(), dlg.edit_fn()
            choice = dlg.detector_choice()
        except (ge.EditError, ValueError) as exc:
            QMessageBox.information(self, "ARGUS", f"Nothing has been added:\n\n{exc}")
            return
        note: list[str] = []
        label = self.edit_geometry("Add a detector", fn,
                                   then=lambda lab: note.append(self._add_detectors(choice, [[str(lab)]],
                                                                                    "New detector")))
        if label:
            self._report(f"Added the detector “{str(label).strip()}” ({prim.describe()})."
                         + "".join(note) + " Save the geometry to write the .geo.")

    def add_cell_dialog(self, container: int | None, center=None) -> None:
        """«Añadir una celda de detectores»: una caja llena de detectores iguales (y sus detectores de penhmain)."""
        from ..pengeom import detcell as dc
        from .detector_dialogs import CellDialog

        ctx = self._dialog_context(container, center)
        if ctx is None:
            return
        s, cont, center, mat = ctx
        dlg = CellDialog(self, s, cont, center, self.material_names, material=mat,
                         input_doc=self._detector_input_doc())
        if not self._exec_dialog(dlg):
            return
        try:
            plan = dlg.plan()
            mat_det, mat_box, name = dlg.element_material(), dlg.housing_material(), dlg.cell_name()
            choice = dlg.detector_choice()
        except (ge.EditError, ValueError) as exc:
            QMessageBox.information(self, "ARGUS", f"Nothing has been added:\n\n{exc}")
            return
        cont = dlg.container()
        note: list[str] = []

        def then(res) -> None:
            groups = [[res.elements[n] for n in g] for g in dc.detector_groups(plan, choice.grouping)]
            note.append(self._add_detectors(choice, groups if choice.kind != "none" else [], "Detectors of the cell"))

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            res = self.edit_geometry("Add a detector cell",
                                     lambda doc, g: dc.add_cell(doc, g, plan, mat_det, mat_box, cont, name,
                                                                parinp=s.parinp), then=then)
        finally:
            QApplication.restoreOverrideCursor()
        if res:
            self._report(f"Added the cell “{res.cell.strip()}” with {len(res.elements)} detectors (labels "
                         f"{res.elements[0].strip()} to {res.elements[-1].strip()}; in the .geo, their row and column)."
                         + "".join(note) + " penhmain gives the energy deposited in each body in penhmain-res.dat. "
                         "Save the geometry to write the .geo.")

    # -- módulos: pegar y convertir ---------------------------------------------------------
    def _tracer(self):
        s = self.session
        t = self.view3d.tracer
        if t is not None and t.geo is s.geo:
            return t
        if self._own_tracer is None or self._own_tracer.geo is not s.geo:
            self._own_tracer = RayTracer(s.geo)
        return self._own_tracer

    def _extent_caches(self) -> None:
        """Las cajas guardadas son de una geometría: con otra, se empieza de nuevo."""
        s = self.session
        if self._extent_geo is not s.geo:
            self._extent_geo = s.geo
            self._extent_cache = {}
            self._analytic_cache = {}
            self._parts_cache = {}
            self._source_cache = {}
            self._bound_cache = {}

    def analytic_extent(self, kb: int):
        """Cota analítica [lo, hi] de un cuerpo o módulo (sin rayos, al momento; puede ser mayor que el cuerpo o
        infinita). El cuerpo está siempre dentro."""
        self._extent_caches()
        box = self._analytic_cache.get(kb)
        if box is None:
            box = self._analytic_cache[kb] = element_box(self.session.geo, kb)
        return box

    def element_extent(self, kb: int):
        """Caja exacta [lo, hi] de un cuerpo o módulo (con todo lo que tiene dentro)."""
        s = self.session
        self._extent_caches()
        ext = self._extent_cache.get(kb)
        if ext is None:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                ext = element_extent(s.geo, self._tracer(), kb, s.bounds)
            finally:
                QApplication.restoreOverrideCursor()
            self._extent_cache[kb] = ext
        return ext

    def _face_near(self, kb: int, point) -> str:
        if point is None:
            return "+x"
        return ge.nearest_face(self.element_extent(kb), point)

    def _can_glue(self, moving: int, target: int) -> bool:
        geo = self.session.geo
        if not moving or moving > geo.nbodys or not self._placeable(moving):
            return False
        return target in glue_candidates(geo, moving)

    def _placeable(self, kb: int) -> bool:
        """¿Es un módulo o un clon que se puede mover y girar como un todo?"""
        s = self.session
        if s is None or not s.ok or not kb or kb > s.geo.nbodys:
            return False
        try:
            pl.placeable(s.geo, kb)
        except ge.EditError:
            return False
        return not pl.starred_surfaces(s.geo, kb)

    def _is_clone(self, kb: int) -> bool:
        s = self.session
        if s is None or not s.ok or not kb or kb > s.geo.nbodys:
            return False
        b = s.geo.body(kb)
        return b.origin == "clone" and b.element is b.clone_element and b.document is s.geo.document

    def glue_module_dialog(self, moving: int, target: int | None = None, face: str | None = None) -> None:
        """Mueve el módulo ``moving`` hasta que toca una cara de otro elemento."""
        if not self._can_edit() or not 1 <= moving <= self.session.geo.nbodys:
            return
        s = self.session
        if not glue_candidates(s.geo, moving):
            QMessageBox.information(self, "ARGUS", "There is no element to attach it to.")
            return
        dlg = GlueDialog(self, s, moving, self.element_extent, target=target, face=face)
        if not self._exec_dialog(dlg):
            return
        delta, tgt = dlg.delta(), dlg.target()
        name, tname = body_title(s.geo, moving), body_title(s.geo, tgt)
        done = self.edit_geometry(f"Attach {name} to {tname}", dlg.edit_fn())
        if done:
            d = ", ".join(f"{v:g}" for v in delta)
            self._report(f"{name} attached to {tname} (shifted by {d} cm).")

    def convert_to_module(self, kb: int) -> None:
        """Convierte un cuerpo en módulo (mismo volumen y material; lo que tiene dentro pasa a ser hijas)."""
        if not self._can_edit() or not 1 <= kb <= self.session.geo.nbodys:
            return
        s = self.session
        chk = ge.check_convert(s.geo, s.locator, kb, s.bounds)
        name = body_title(s.geo, kb)
        if not chk.ok:
            QMessageBox.information(self, "ARGUS", f"Cannot convert {name} into a module:\n\n{chk.message}")
            return
        label = s.geo.balias(kb)
        notes = self.edit_geometry(f"Convert {name} into a module",
                                   lambda doc, g: ge.convert_to_module(doc, g, g.find_body(label).index))
        if notes:
            self._report(" ".join(notes) + " It can now be moved and attached to others.")

    # -- punto 4: mover y girar, duplicar, envolver, superficies y etiquetas ----------------------
    def _update_module_handle(self, kb: int | None) -> None:
        """Asas de mover y girar en el corte para el módulo o clon seleccionado.

        La caja exacta del módulo se calcula con rayos y en una geometría grande tarda (segundos en la `mlc`): en
        «Geometrías complejas», donde se va de bloque en bloque, se calcula un momento después de elegirlo, y solo
        la del último elegido."""
        if self.geo_ctrl is not None and self.geo_ctrl.in_live:
            return
        self._handle_pending = None
        if self.geo_ctrl is None or not kb or not self._placeable(kb) or self.complex.manual:
            self.view.set_module_handle(None)
            return
        s = self.session
        cached = getattr(self, "_extent_cache", {}).get(kb) if getattr(self, "_extent_geo", None) is s.geo else None
        if cached is None and self.complex.active:
            self.view.set_module_handle(None)
            self._handle_pending = (kb, s.geo)
            timer = getattr(self, "_handle_timer", None)
            if timer is None:
                timer = self._handle_timer = QTimer(self)
                timer.setSingleShot(True)
                timer.setInterval(250)
                timer.timeout.connect(self._deferred_module_handle)
            timer.start()
            return
        ext = self.element_extent(kb)
        self.view.set_module_handle(kb, pl.element_center(ext), ext)

    _handle_pending = None

    def _deferred_module_handle(self) -> None:
        pending, self._handle_pending = self._handle_pending, None
        s = self.session
        if pending is None or s is None or s.geo is not pending[1] or self.view.selected != pending[0] \
                or self._preview_session is not None or not self._can_edit():
            return
        ext = self.element_extent(pending[0])
        self.view.set_module_handle(pending[0], pl.element_center(ext), ext)

    @staticmethod
    def _motion(action) -> tuple:
        if action[0] == "move":
            return pl.translation(action[1])
        return pl.rotation_about(action[1], action[2], action[3])

    def _on_module_dragged(self, kb: int, action, finished: bool) -> None:
        """Arrastre de las asas de un módulo en el corte: en vivo y, al soltar, un paso de deshacer.

        Los movimientos del ratón se agrupan: si llegan más rápido de lo que se
        tarda en recalcular la geometría, solo se aplica el último.
        """
        gc = self.geo_ctrl
        if gc is None:
            return
        if self._mdrag is None:
            s = self.session
            label = s.geo.balias(kb) if s is not None and s.ok and kb <= s.geo.nbodys else ""
            if not label:
                self.view.abort_drag()
                return
            self._mdrag = {"label": label, "kb": kb, "extent": self.element_extent(kb), "start": s,
                           "pending": None}
        md = self._mdrag
        md["pending"] = action
        if not finished:
            if not md.get("scheduled"):
                md["scheduled"] = True
                QTimer.singleShot(0, self._apply_module_drag)
            return
        if not self._apply_module_drag():
            return
        self._mdrag = None
        start = md["start"]
        what = "move" if action[0] == "move" else "rotate"
        name = body_title(start.geo, md["kb"])
        chk = pl.check_motion(start.geo, start.locator, md["kb"], self._motion(action), md["extent"])
        if not chk.ok:
            gc.cancel_live()
            QMessageBox.information(self, "ARGUS", f"Could not {what} {name}:\n\n{chk.message}")
            return
        try:
            done = gc.commit_live(f"{what.capitalize()} {name}", check=pl.motion_guard(md["label"], start.bounds))
        except ge.EditError as exc:  # movería también otros cuerpos: se deshace el arrastre
            QMessageBox.information(self, "ARGUS", f"Could not {what} {name}:\n\n{exc}")
            return
        if done:
            self._report(f"{name}: {'moved' if what == 'move' else 'rotated'}. Undo with Ctrl+Z.")

    def _apply_module_drag(self) -> bool:
        """Aplica en vivo el último movimiento pedido del arrastre en curso; False si no se puede."""
        md = self._mdrag
        gc = self.geo_ctrl
        if md is None or gc is None:
            return False
        md["scheduled"] = False
        action = md["pending"]
        if action is None:
            return True
        md["pending"] = None
        start = md["start"]
        try:
            # separate: el arrastre en vivo da antes al módulo copias propias de las superficies que comparta
            values = pl.moved_values(start.geo, md["kb"], self._motion(action), start.parinp, separate=True)
            gc.live_transform(md["label"], values)
        except ge.EditError as exc:
            self._mdrag = None
            self.view.abort_drag()
            gc.cancel_live()
            self.statusBar().showMessage(f"Cannot move: {exc}", 10000)
            return False
        return True

    def rotate_element(self, kb: int, axis, angle: float) -> None:
        """Gira un módulo o clon ``angle`` grados alrededor de ``axis`` (global) por su centro."""
        if self.geo_ctrl is None or not self._placeable(kb):
            return
        s = self.session
        ext = self.element_extent(kb)
        center = pl.element_center(ext)
        name = body_title(s.geo, kb)
        if not (math.isfinite(float(angle)) and np.all(np.isfinite(center))):
            self.statusBar().showMessage(f"{name} has not been rotated: the angle or the center is not finite.",
                                         10000)
            return
        motion = pl.rotation_about(axis, angle, center)
        chk = pl.check_motion(s.geo, s.locator, kb, motion, ext)
        if not chk.ok:
            QMessageBox.information(self, "ARGUS", f"{name} has not been rotated:\n\n{chk.message}")
            return
        label = s.geo.balias(kb)
        done = self.edit_geometry(f"Rotate {name} {angle:g}°",
                                  lambda doc, g: pl.move_element(doc, g, g.find_body(label).index, motion,
                                                                 s.parinp, bounds=s.bounds) or True)
        if done:
            self._report(f"{name} rotated {angle:g}° about its center.")

    def duplicate_dialog(self, kb: int) -> None:
        """Copias independientes o clones de un cuerpo o módulo."""
        if not self._can_edit() or not kb:
            return
        s = self.session
        if kb > s.geo.nbodys or s.geo.body(kb).origin == "enclosure":
            return
        if not self._is_clone(kb) and self._refuse_not_editable(kb, "duplicate"):
            return  # p. ej. Ctrl+D con un cuerpo de un INCLUDE seleccionado
        dlg = DuplicateDialog(self, s, kb, self.element_extent)
        if not self._exec_dialog(dlg):
            return
        linked = dlg.linked()
        name = body_title(s.geo, kb)
        labels = self.edit_geometry(f"{'Clone' if linked else 'Duplicate'} {name}", dlg.edit_fn())
        if labels:
            what = plural(len(labels), "clone" if linked else "copy")
            self._report(f"{what} of {name}: " + ", ".join(f"“{x.strip()}”" for x in labels) + "."
                         + "".join(" " + n for n in getattr(labels, "notes", [])))
            b = self.session.geo.find_body(labels[0])
            if b is not None:
                self.select_body(b.index)

    def wrap_dialog(self, kb: int) -> None:
        """Un módulo nuevo alrededor de este elemento y de los que se elijan a su lado."""
        if not self._can_edit() or not kb:
            return
        s = self.session
        if kb > s.geo.nbodys or s.geo.body(kb).origin == "enclosure":
            return
        own_ct = kb == getattr(s.geo, "ct_body", None) and s.geo.body(kb).document is s.geo.document
        if not own_ct and not self._is_clone(kb) and self._refuse_not_editable(kb, "wrap"):
            return
        dlg = WrapDialog(self, s, kb, self.element_extent, self.material_names)
        if not self._exec_dialog(dlg):
            return
        labels = [s.geo.balias(k) for k in dlg.chosen()]
        try:
            fn = dlg.edit_fn()
        except (ge.EditError, ValueError) as exc:
            QMessageBox.information(self, "ARGUS", f"Nothing has been wrapped:\n\n{exc}")
            return
        lab = self.edit_geometry("Wrap in a module", fn)
        if lab:
            self._report(f"Module “{str(lab).strip()}” around " + ", ".join(f"“{x.strip()}”" for x in labels)
                         + ": they can now be moved, rotated or duplicated together.")

    def add_surface_dialog(self, kb: int) -> None:
        """Limitar un cuerpo con otra superficie (una que existe, un plano nuevo o una cuádrica)."""
        if not self._can_edit() or not kb:
            return
        s = self.session
        try:
            ge.editable_body(s.geo, kb)
        except ge.EditError as exc:
            QMessageBox.information(self, "ARGUS", str(exc))
            return
        dlg = SurfaceDialog(self, s, kb, point=self._body_point(kb))
        if not self._exec_dialog(dlg):
            return
        from ..pengeom.overlap import guard

        fn = dlg.edit_fn()
        label = s.geo.balias(kb)
        fn.check = guard(s.bounds, [label])
        notes = self.edit_geometry(f"Add a surface to {body_title(s.geo, kb)}", fn)
        if isinstance(notes, list) and notes:
            self._report(" ".join(notes))

    def materialize_clone(self, kb: int) -> None:
        """Convierte un clon en una copia independiente (mismo sitio y misma etiqueta)."""
        if self.geo_ctrl is None or not self._is_clone(kb):
            return
        s = self.session
        label = s.geo.balias(kb)
        name = body_title(s.geo, kb)
        holder: dict = {}

        def fn(doc, g):
            notes, holder["key_map"] = materialize_clone(doc, g, g.find_body(label).index, s.parinp)
            holder["notes"] = notes
            return label

        done = self.edit_geometry(f"Convert {name} into an independent copy", fn,
                                  key_map=lambda: holder.get("key_map"))
        if done:
            self._report(f"{name} is now an independent copy of the module: it can be edited separately. "
                         + " ".join(holder.get("notes", [])))

    def rename_dialog(self, kb: int) -> None:
        """Cambia la etiqueta de un cuerpo, módulo o clon (y la del .in, si lo nombra por etiqueta)."""
        from PySide6.QtWidgets import QInputDialog

        if not self._can_edit() or not 1 <= kb <= self.session.geo.nbodys:
            return
        s = self.session
        try:
            el = sf.renamable_body(s.geo, kb)
        except ge.EditError as exc:
            QMessageBox.information(self, "ARGUS", str(exc))
            return
        name = body_title(s.geo, kb)
        text, ok = QInputDialog.getText(self, "Change the label",
                                        f"New label of {name} (up to 4 characters):", text=el.label.strip())
        if not ok or text.strip() == el.label.strip():
            return
        try:
            new = sf.label_text(text)
        except ge.EditError as exc:
            QMessageBox.information(self, "ARGUS", str(exc))
            return
        old = el.label
        done = self.edit_geometry(f"Label “{old.strip()}” → “{new.strip()}”",
                                  lambda doc, g: sf.rename_body(doc, g, g.find_body(old).index, new)[1],
                                  renames={old: new})
        if done:
            self._report(f"{name} is now called “{new.strip()}”.")

    def check_overlaps_now(self) -> None:
        """Busca solapes y salientes en toda la geometría (con puntos de muestra)."""
        from ..pengeom.extent import analytic_box
        from ..pengeom.overlap import check_overlaps, sample_box

        s = self.session
        if s is None or not s.ok:
            return
        geo = s.geo
        lo, hi = (np.asarray(v, dtype=float) for v in s.bounds)
        rng = np.random.default_rng(0)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            chunks = [sample_box(lo, hi, 40000, rng)]
            for b in geo.bodies:
                if b.origin == "enclosure":
                    continue
                a_lo, a_hi = analytic_box(geo, b.index)
                if np.all(np.isfinite(a_lo)) and np.all(np.isfinite(a_hi)) and np.all(a_hi > a_lo):
                    chunks.append(sample_box(a_lo, a_hi, 60, rng))
            pts = np.vstack(chunks)[:120000]
            rep = check_overlaps(geo, pts, 1e-9 * float(np.max(hi - lo)))
        finally:
            QApplication.restoreOverrideCursor()
        if rep.ok:
            QMessageBox.information(self, "ARGUS", f"No overlap found in {plural(len(pts), 'sample point')}.")
            return
        lines = []
        for (a, b), f in sorted(rep.overlaps.items(), key=lambda kv: -kv[1])[:12]:
            lines.append(f"• {rep.names.get(a, a)} and {rep.names.get(b, b)} overlap ({100 * f:.3g}% of the points)")
        for (a, b), f in sorted(rep.escapes.items(), key=lambda kv: -kv[1])[:12]:
            lines.append(f"• {rep.names.get(a, a)} sticks out of {rep.names.get(b, b)} ({100 * f:.3g}%)")
        QMessageBox.warning(self, "ARGUS", "PENGEOM does not check this, but at these places a particle can cross a "
                            "boundary without seeing it:\n\n" + "\n".join(lines))

    def new_geometry(self, start_with: str = "body", ask_input: bool = True) -> None:
        """Una geometría desde cero (vacía o con un primer cuerpo o módulo). ``ask_input``: with its option «Also create
        a .in» (not when the .in is created by «New .in…»)."""
        if not self._settle():
            return
        if not self.case_empty and not self._can_leave_case():  # (0.20.0: it goes in a new tab; before writing it)
            return
        made = self._write_new_geometry(start_with, ask_input=ask_input)
        if made is None:
            return
        path, dlg = made
        # 0.20.0: in a tab of its own (the case shown stays in its tab, as it is).
        if not self.case_empty and not self.new_case_tab():
            return
        self.open_file(path, with_input=False, ask=False)
        if self.session is None or not _same_path(self.session.path, path):
            return
        if ask_input and dlg.create_input():
            self.new_input()
        self.statusBar().showMessage(f"New geometry {path.name}. Add bodies and modules by right-clicking in the slice "
                                     "or in the 3D view.", 10000)

    def _write_new_geometry(self, start_with: str = "body", start_dir: Path | None = None,
                            ask_input: bool = True) -> tuple[Path, NewGeometryDialog] | None:
        """The dialog «New geometry» and its file, written (None if cancelled or it cannot be written)."""
        start = Path(start_dir) if start_dir is not None else Path(str(self.settings.value("last_dir",
                                                                                            str(Path.home()))))
        dlg = NewGeometryDialog(self, start / "geometry.geo", start_with)
        if not ask_input:
            dlg.make_in.setChecked(False)
            dlg.make_in.setVisible(False)
        if not self._exec_dialog(dlg):
            return None
        path = dlg.path()
        doc = new_geometry(dlg.title(), dlg.primitive(), dlg.material_number(), dlg.is_module(), dlg.body_name(),
                           path=str(path))
        try:
            backup_file(path)
            write_latin1(path, write_geo_text(doc))
        except OSError as exc:
            QMessageBox.critical(self, "ARGUS", f"Cannot write {path}:\n{exc}")
            return None
        return path, dlg

    def new_geometry_file(self) -> Path | None:
        """A new geometry for the .in of the tab (in its folder, if it is saved): the file, not opened in a tab."""
        folder = self.input.folder if self.input is not None else None
        made = self._write_new_geometry(start_dir=folder, ask_input=False)
        return made[0] if made is not None else None

    # -- TAC (DICOM) -----------------------------------------------------------------------------
    def import_ct(self) -> None:
        """Importa una serie DICOM de TAC como caja de vóxeles (CTBOX) de la geometría abierta (o de una nueva)."""
        from ..ct.importer import add_ctbox, check_ct_box, ct_containers
        from .ct_import_dialog import CtImportDialog

        if not self._settle():
            return
        s = self.session if self.session is not None and self.session.ok else None
        if self.session is not None and not self.session.ok:
            QMessageBox.warning(self, "ARGUS", "The open geometry has errors: correct them before importing.")
            return
        if s is not None and s.geo.ct is not None:
            QMessageBox.information(self, "ARGUS", "The geometry already has a CT; PENGEOM accepts only one (to change "
                                    "it, delete it first: right-click on it → “Delete…”).")
            return
        if s is None and not self.case_empty and not self._can_leave_case():
            return  # (0.20.0: the new geometry of the CT goes in a new tab; checked before anything is written)
        containers = []
        if s is not None:
            for kb in ct_containers(s.geo, s.parinp):
                if ge.is_top_level(s.geo, kb):
                    text = "top level (outside everything else)" if kb == s.geo.nbodys else \
                        "top level (next to what is there; PENGEOM will add the enclosure)"
                else:
                    text = ge.element_name(s.geo, kb)
                containers.append((kb, text))
        # Los materiales nuevos van al .in abierto solo si usa esta geometría (o si no hay geometría).
        in_ctrl = self.input if self.input is not None and (s is None or self._input_uses_geometry()) else None
        if s is None:
            in_ctrl = None  # sin geometría abierta, la importación crea una geometría (y un .in) nuevos
        rows = materials_table(in_ctrl.doc if in_ctrl else None, s.geo if s else None,
                               in_ctrl.folder if in_ctrl else (s.path.parent if s else None), self._penhan_database())
        others = {(iza // 1000, iza % 1000) for iza in distinct_isotopes(rows)}
        start = self.settings.value("ct/last_dir", "") or self.settings.value("last_dir", str(Path.home()))
        dlg = CtImportDialog(self, s, in_ctrl.doc if in_ctrl is not None else None, start,
                             self.material_colors, containers, others,
                             hadron_data_needed(in_ctrl.doc, self._penhan_database()) if in_ctrl is not None
                             else True)
        try:
            if not self._exec_dialog(dlg) or dlg.result is None:
                return
            r = dlg.result
            self.settings.setValue("ct/last_dir", dlg.folder_edit.text())
        finally:
            dlg.deleteLater()  # el diálogo guarda el TAC entero (cientos de MB): no se deja vivo
            self.act_cttrack.setChecked(cttrack_fixed(self.settings))  # se puede cambiar en el diálogo
        name = r.imp.ct_name
        shape = "×".join(str(v) for v in r.built.ct.shape)
        if s is None:
            self._new_geometry_with_ct(r)
            return
        check = check_ct_box(s.geo, s.locator, r.built.frame, r.container)
        if not check.ok:
            QMessageBox.warning(self, "ARGUS", f"The .ct has been written ({r.ct_path}), but the CT box does not fit "
                                f"where requested:\n\n{check.message}\n\nChoose another placement or container and "
                                "import again (the .ct will be replaced).")
            return

        def add(doc, geo):
            return add_ctbox(doc, geo, name, r.built.rotation, r.built.shift, r.container, r.imp.label,
                             r.description, parinp=s.parinp)

        self._group_seq += 1
        self._group = self._group_seq
        try:
            old = self.geo_ctrl.session.geo
            self.geo_ctrl.edit(f"Import the CT {name}", add, check=self._follow_guard(add))
            new = self.geo_ctrl.session.geo
            if new is not old and old.ok and new.ok:
                self._follow_geometry(old, new)
            if in_ctrl is not None and r.plan.new:
                def materials(d):
                    for _n, f, desc in r.plan.new:
                        add_material(d, f, desc)

                if in_ctrl.edit("CT materials", materials):
                    self._link_pair()  # la geometría usa los materiales nuevos: se guardan juntos
        except _Declined:
            return
        except (ge.EditError, ValueError) as exc:
            QMessageBox.warning(self, "ARGUS", f"Could not add the CT:\n\n{exc}")
            return
        finally:
            self._group = 0
        self._hide_ct_air()
        self._family_colors(r)
        self.frame_ct()
        self.statusBar().showMessage(f"CT imported: {name} ({shape} voxels). Generate the .mat files of the tissues "
                                     "with “Generate .mat and ENDF…” (Materials panel) or with penhmat by hand (when "
                                     "the .in is saved, materials.txt says how)."
                                     + split_summary(r.built.subdivision), 20000)

    def _family_colors(self, r=None) -> None:
        """Tras importar un TAC: los trozos de un tejido partido por densidad, del color de su primer material (se
        ven como un tejido), también en la tabla de materiales."""
        defaults = self._default_colors(self.session)
        self.materials.default_colors = dict(defaults)
        colors = dict(self.material_colors)
        colors.update(defaults)
        self.materials.colors = dict(colors)
        self.materials.refresh()
        if colors != self.material_colors:
            self._on_colors_changed(colors)

    @staticmethod
    def _default_colors(session) -> dict[int, str]:
        """Colores por defecto que no son los de la paleta (``settings.default_material_colors``)."""
        from .settings import default_material_colors

        return default_material_colors(session)

    def prepare_simulation_folder(self) -> None:
        """Copia en una carpeta todo lo que necesita penhmain para el .in abierto (nunca sobrescribe)."""
        from .sim_folder_dialog import SimFolderDialog

        if not self._settle():
            return
        ctrl = self.input
        if ctrl is None:
            return
        dirty = ctrl.dirty or ctrl.path is None or (self.geo_ctrl is not None and self.geo_ctrl.dirty)
        if dirty:
            ans = QMessageBox.question(
                self, "ARGUS", "There are unsaved changes and penhmain will use the saved files. Save them before "
                "preparing the folder?",
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Save)
            if ans != QMessageBox.StandardButton.Save or not self.save_all():
                return
        if ctrl.path is None:
            return
        s = self.session
        dlg = SimFolderDialog(self, Path(ctrl.path), ctrl.doc, self.settings,
                              geo=s.geo if s is not None and s.ok else None)
        try:
            dlg.exec()
            plan, copied = dlg.plan, dlg.copied
        finally:
            dlg.deleteLater()
        self.materials.refresh()  # «Generar los .mat que faltan…» puede haber añadido ficheros junto al .in
        self._refresh_messages()
        if copied is None or plan is None:
            return
        if not plan.cancelled:
            remember_sim_folder(self.settings, Path(ctrl.path), Path(plan.dest))
        n_copied = plural(len(copied), "file copied", "files copied")
        if plan.cancelled:
            self.statusBar().showMessage(f"Preparation cancelled: {n_copied} to {plan.dest}; the partial copy has been "
                                         "deleted.", 12000)
        elif plan.problems:
            self.statusBar().showMessage(f"Simulation folder prepared with problems: {plan.dest} ({n_copied}, "
                                         f"{len(plan.problems)} to resolve).", 12000)
        else:
            self.statusBar().showMessage(f"Simulation folder prepared: {plan.dest} ({n_copied}).", 12000)

    # -- resultados --------------------------------------------------------------------------------------------
    def results_window(self):
        """La ventana de resultados (una sola, que se crea la primera vez)."""
        from .results.window import ResultsWindow

        w = getattr(self, "_results_window", None)
        if w is None:
            w = ResultsWindow(None, settings=self.settings, runs=self.runs)
            w.setWindowIcon(self.windowIcon())
            w.showOnGeometry.connect(self.show_results_on_geometry)
            w.showTracksOnGeometry.connect(self.show_tracks_on_geometry)
            self._results_window = w
        return w

    def show_case_results(self) -> None:
        """Resultados → «Ver los resultados de este caso»: la carpeta del .in o la última carpeta de simulación
        preparada para él (la que tenga resultados más recientes)."""
        ctrl = self.input
        if ctrl is None or ctrl.path is None:
            return
        folder = results_folder_for(self.settings, Path(ctrl.path))
        w = self.results_window()
        in_path = Path(ctrl.path)
        cand = folder / in_path.name
        w.show_folder(folder, cand if cand.is_file() else None)  # (its tab, as it was left, if it is open)
        w.show()
        w.raise_()
        w.activateWindow()

    def prepare_batch(self, mode: str) -> None:
        """Resultados → «Simulaciones en paralelo…» o «Campaña de simulaciones…» (se prepara, no se lanza)."""
        from .batch_dialog import BatchDialog

        if not self._settle():
            return
        ctrl = self.input
        if ctrl is None:
            return
        dirty = ctrl.dirty or ctrl.path is None or (self.geo_ctrl is not None and self.geo_ctrl.dirty)
        if dirty:
            ans = QMessageBox.question(
                self, "ARGUS", "There are unsaved changes and the simulations will use the saved files. Save them "
                "first?", QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save)
            if ans != QMessageBox.StandardButton.Save or not self.save_all():
                return
        if ctrl.path is None:
            return
        dlg = BatchDialog(self, Path(ctrl.path), ctrl.doc, self.settings, mode)
        dlg.openResults.connect(self._follow_batch)
        dlg.runBatch.connect(self._batch_started)
        self._exec_dialog(dlg)
        if dlg.written is not None and not dlg.written.cancelled and dlg.plan is not None:
            # «Ver los resultados de este caso» también mirará allí.
            remember_sim_folder(self.settings, Path(ctrl.path), Path(dlg.plan.dest))

    def _batch_started(self, batch) -> None:
        """The runs prepared in parallel, run from ARGUS (0.19.0): followed, and shown in the Terminal."""
        from .runs import run_label

        self.runs.add_batch(batch)
        self._show_terminal_of(batch.folder)
        self.statusBar().showMessage(f"Running {run_label(batch)}, {batch.record.jobs} at a time: their output and "
                                     "the time left are in the Terminal of the results window.", 20000)

    def _follow_batch(self, dest) -> None:
        w = self.results_window()
        w.open_folder(dest)
        w.show()
        w.raise_()
        w.activateWindow()

    def run_simulation(self) -> None:
        """Simulación → «Ejecutar penhmain» (F9): en la carpeta del .in, sin ventana; después se abre la ventana de
        resultados (que sigue la simulación) y, si se pide, se simula la cascada de partículas."""
        from .run_dialog import RunDialog

        if not self._settle():
            return
        ctrl = self.input
        if ctrl is None:
            QMessageBox.information(self, "ARGUS", "Open a .in (or create one for the geometry) to run it.")
            return
        dirty = ctrl.dirty or ctrl.path is None or (self.geo_ctrl is not None and self.geo_ctrl.dirty)
        if dirty:
            ans = QMessageBox.question(
                self, "ARGUS", "penhmain reads the saved files: the changes must be saved to run it. Save "
                "them now?", QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save)
            if ans != QMessageBox.StandardButton.Save or not self.save_all():
                return
        if ctrl.path is None:
            return
        s = self.session
        dlg = RunDialog(self, ctrl, s, self.settings, save=self.save_all,
                        outputs_bounds=self._matter_box() if s is not None and s.ok else None, runs=self.runs)
        self._exec_dialog(dlg)
        self.materials.refresh()
        self._refresh_messages()
        if dlg.handle is None:
            return
        from ..penhan import execution as ex

        in_path = Path(ctrl.path)
        remember_sim_folder(self.settings, in_path, in_path.parent)
        self.runs.add(dlg.handle)
        msg = "penhmain is running: its output and the time left are in the Terminal of the results window."
        if dlg.handle.record.on_close == ex.ON_CLOSE_KEEP:
            msg += " It keeps simulating if you close ARGUS."
        if dlg.stash is not None:
            msg += f" The previous results are in {dlg.stash.name}."
        w = self.results_window()
        w.show_terminal(in_path.parent, in_path)
        if dlg.cascade_n:
            from ..core.numfmt import plural
            from .cascade_ui import start_cascade

            try:
                # Con el mismo penhmain que la simulación (la primera tanda es la simulación misma).
                start_cascade(in_path, showers=dlg.cascade_n, settings=self.settings, exe=dlg.cascade_exe)
                msg += f" Simulating {plural(dlg.cascade_n, 'shower')} to view in 3D (“Showers (3D)”)."
            except (OSError, ValueError) as exc:
                msg += f" The showers cannot be simulated: {str(exc).rstrip('.')}."
        w.show()
        w.raise_()
        w.activateWindow()
        self.statusBar().showMessage(msg, 20000)

    # -- las ejecuciones lanzadas desde ARGUS (0.19.0) ---------------------------------------------------------
    def show_terminal(self) -> None:
        """Simulation → «Terminal of the simulation» (and the button of the status bar): the Terminal of the folder
        of the .in, if penhmain has run there; if not, of what was launched from ARGUS and is running (or the
        last one)."""
        from .results.terminal_view import has_terminal

        ctrl = self.input
        items = sorted(self.runs.active_items(), key=lambda x: x.record.launched)
        here = Path(ctrl.path).parent if ctrl is not None and ctrl.path is not None else None
        if here is not None and has_terminal(here) and (not items or any(
                os.path.normcase(os.path.abspath(x.folder)) == os.path.normcase(os.path.abspath(here))
                for x in items)):
            self._show_terminal_of(here, Path(ctrl.path))
            return
        if not items:
            items = sorted([*[e for e in self.runs.runs if not e.record.batch], *self.runs.batches],
                           key=lambda x: x.record.launched)
        if not items:
            QMessageBox.information(self, "ARGUS", "No simulation has been launched from ARGUS yet: “Run penhmain…” "
                                                   "(F9) runs the .in and shows its output here.")
            return
        self._show_item(items[-1])

    def _show_item(self, item) -> None:
        from .runs import show_target

        folder, in_path, run = show_target(item)
        self._show_terminal_of(folder, in_path, run)

    def _show_terminal_of(self, folder, in_path=None, run=None) -> None:
        w = self.results_window()
        w.show_terminal(folder, in_path if in_path is not None and Path(in_path).is_file() else None, run)
        w.show()
        w.raise_()
        w.activateWindow()

    def _fill_runs_menu(self) -> None:
        from ..penhan import execution as ex
        from .runs import PHASE_WORDS, item_phase, run_label

        m = self.runs_menu
        m.clear()
        items = sorted([*[e for e in self.runs.runs if not e.record.batch], *self.runs.batches],
                       key=lambda x: x.record.launched, reverse=True)
        if not items:
            a = m.addAction("None in this session")
            a.setEnabled(False)
            return
        for item in items:
            phase = item_phase(item)
            state = PHASE_WORDS.get(phase, phase)
            if phase == "running":
                c = item.clock()
                if c.left is not None:
                    state += f", {'at most' if c.bound else 'about'} {ex.fmt_clock(c.left)} left"
            a = m.addAction(f"{run_label(item)} — {state}")
            a.setToolTip(str(item.folder))
            a.triggered.connect(lambda _c=False, x=item: self._show_item(x))

    def _update_runs_indicator(self) -> None:
        from ..penhan import execution as ex
        from .runs import run_label

        b = getattr(self, "runs_button", None)
        if b is None:
            return
        items = self.runs.active_items()
        if not items:
            b.setVisible(False)
            return
        lines = []
        lefts = []
        for item in items:
            c = item.clock()
            left = f"{'≤' if c.bound else '≈'} {ex.fmt_clock(c.left)} left" if c.left is not None else ""
            if c.left is not None:
                lefts.append(c.left)
            pct = f"{100 * c.progress:.0f}%" if c.progress is not None else ""
            lines.append(" · ".join(x for x in (run_label(item), pct, left) if x))
        if len(items) == 1:
            text = "▶ " + lines[0].replace(f" ({Path(items[0].folder).name})", "", 1)
        else:
            text = f"▶ {len(items)} simulations" + (f" · next ends in {ex.fmt_clock(min(lefts))}" if lefts else "")
        b.setText(text)
        b.setToolTip("penhmain is running (click: its Terminal):\n" + "\n".join(lines))
        b.setVisible(True)

    # -- the session (0.20.0, ADR-029) -------------------------------------------------------------------------
    _pending_session: dict | None = None

    def save_session(self) -> None:
        """Notes the files open in the tabs, the one shown and the simulations of the simulation window."""
        from .case_tabs import save_session

        rw = getattr(self, "_results_window", None)
        results = rw.session_state() if rw is not None else {}
        save_session(self.settings, self.case_tabs(), self.case_index, results)

    def start_session(self, opened: bool = False) -> None:
        """When ARGUS is opened: the simulations launched from it that kept running (or ended) while it was closed,
        and the files of the last session: without asking if a simulation was running, asking if not. ``opened``: a
        file was given to open (then the files of the last session are not reopened)."""
        from .case_tabs import read_session

        self._pending_session = None if opened else read_session(self.settings)
        self.runs.restore()

    def _ask_restore(self, sess: dict) -> bool:
        from .case_tabs import session_text

        box = QMessageBox(QMessageBox.Icon.Question, "ARGUS", "Reopen the files of the last session?\n\n"
                          + session_text(sess["cases"]), parent=self)
        yes = box.addButton("Reopen them", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("No", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(yes)
        box.exec()
        return box.clickedButton() is yes

    def restore_session(self, sess: dict) -> None:
        """Opens again the files of a session (each case in its tab) and shows the tab that was shown."""
        for c in sess.get("cases") or []:
            path = c.get("in") or c.get("geo")
            if path:
                self.open_in_tab(path, with_input=bool(c.get("in")))
        cases = sess.get("cases") or []
        if cases:
            c = cases[min(max(int(sess.get("active", 0)), 0), len(cases) - 1)]
            i = self.find_case_tab(c.get("in") or c.get("geo"))
            if i is not None:
                self.show_case_tab(i)

    def _runs_restored(self, found: list) -> None:
        """When ARGUS is opened: the simulations that kept running while it was closed (or that ended meanwhile) are
        shown in the results window, in their Terminal; with the files of the last session (0.20.0) — without asking
        if there are such simulations, asking if not."""
        from .runs import run_label

        shown = self.runs.adopt(found)
        self._update_runs_indicator()
        sess, self._pending_session = self._pending_session, None
        if sess and (sess.get("cases") or sess["results"].get("tabs")):
            if shown or (sess.get("cases") and self._ask_restore(sess)):
                self.restore_session(sess)
                res = sess.get("results") or {}
                if res.get("tabs") and (shown or res.get("visible")):
                    rw = self.results_window()
                    rw.restore_session(res)
                    rw.show()
        if not shown:
            return
        alive = [x for x in shown if x.alive()]
        item = max(alive or shown, key=lambda x: x.record.launched)
        # Each one in its tab of the simulation window, in its Terminal (0.20.0); the most recent one, shown.
        for other in sorted(shown, key=lambda x: x.record.launched):
            if other is not item:
                self._show_item(other)
        self._show_item(item)
        if alive:
            msg = (f"penhmain kept simulating while ARGUS was closed: {run_label(item)}" if len(alive) == 1 else
                   f"{len(alive)} simulations kept running while ARGUS was closed (Simulation → “Simulations "
                   "launched from ARGUS”)")
        else:
            from .runs import item_phase

            # How it ended (0.22.1: it always said «finished», also for one stopped by an error).
            how = {"finished": "finished", "stopped": "stopped (see its Terminal)",
                   "error": "ended with an error (see its Terminal)"}.get(item_phase(item), "ended")
            msg = f"penhmain {how} while ARGUS was closed: {run_label(item)}"
        self.statusBar().showMessage(msg + ".", 20000)

    def _run_ended(self, item) -> None:
        from .runs import item_phase, run_label

        what = {"finished": "has finished", "killed": "was stopped", "stopped": "has stopped (see its Terminal)",
                "error": "ended with an error (see its Terminal)"}.get(item_phase(item), "has ended")
        self.statusBar().showMessage(f"penhmain {what}: {run_label(item)}.", 20000)
        rw = getattr(self, "_results_window", None)
        QApplication.alert(rw if rw is not None and rw.isVisible() else self, 0)

    def _ask_runs_on_close(self, text: str, one: bool) -> str:
        """«Stop penhmain and close» (ON_CLOSE_STOP), «Keep simulating in the background» (ON_CLOSE_KEEP) or
        «Cancel» ('')."""
        from ..penhan import execution as ex

        box = QMessageBox(QMessageBox.Icon.Question, "ARGUS", text, parent=self)
        b_stop = box.addButton("Stop penhmain and close" if one else "Stop them and close",
                               QMessageBox.ButtonRole.AcceptRole)
        b_keep = box.addButton("Keep simulating in the background", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(b_stop)
        box.exec()
        clicked = box.clickedButton()
        return ex.ON_CLOSE_STOP if clicked is b_stop else (ex.ON_CLOSE_KEEP if clicked is b_keep else "")

    def _confirm_runs_on_close(self) -> bool:
        """When ARGUS is closed with penhmain running: the runs to be stopped (chosen before running) are stopped
        after asking; the others keep simulating in the background. False: do not close."""
        from ..penhan import execution as ex
        from .runs import run_label

        stop, _keep = self.runs.on_close()
        if not stop:
            return True
        lines = []
        for e in stop:
            c = e.clock()
            pct = f"{100 * c.progress:.0f}%" if c.progress is not None else ""
            left = f"{'at most' if c.bound else 'about'} {ex.fmt_clock(c.left)} left" if c.left is not None else ""
            lines.append(run_label(e) + (" (" + ", ".join(x for x in (pct, left) if x) + ")" if pct or left else ""))
        one = len(stop) == 1
        text = (("penhmain is simulating " + lines[0] if one else
                 f"penhmain is simulating {len(stop)} cases:\n· " + "\n· ".join(lines))
                + ("\n\nYou chose to stop " + ("it" if one else "them") + " when ARGUS is closed. What penhmain "
                   "wrote at its last dump stays in the folder."))
        answer = self._ask_runs_on_close(text, one)
        if answer == ex.ON_CLOSE_KEEP:
            for e in stop:
                e.set_on_close(ex.ON_CLOSE_KEEP)
            return True
        if answer != ex.ON_CLOSE_STOP:
            return False
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            failed = self.runs.stop_now(stop)
        finally:
            QApplication.restoreOverrideCursor()
        for item in stop:
            if item not in failed:
                # The user has just stopped it: it is not shown as news the next time ARGUS is opened (0.22.1).
                ex.mark_seen(self.settings, item)
        if failed:
            QMessageBox.warning(self, "ARGUS", "Could not stop penhmain in " + ", ".join(
                str(e.folder) for e in failed) + ": it keeps running (stop it from the task manager of the system).")
        return True

    def show_cascade(self) -> None:
        """Simulación → «Ver la cascada de partículas»: la ventana de resultados de la carpeta del .in, en la
        cascada (si no hay, desde allí se simula)."""
        ctrl = self.input
        if ctrl is None or ctrl.path is None:
            return
        w = self.results_window()
        w.show_cascade(Path(ctrl.path))
        w.show()
        w.raise_()
        w.activateWindow()

    def choose_outputs(self) -> None:
        """Simulación → «Elegir qué resultados pide el .in…»: cada resultado con su editor (la matriz de dosis, los
        detectores…), sin cerrar la ventana: la matriz se ve y se mueve en el corte y en 3D mientras."""
        from .outputs_dialog import OutputsDialog

        if not self._settle():
            return
        if self.input is None:
            return
        s = self.session if self.session is not None and self.session.ok else None
        bounds = self._matter_box() if s is not None else None
        dlg = getattr(self, "_outputs_dialog", None)
        if dlg is None:
            dlg = OutputsDialog(self, self.input, s, bounds=bounds)
            dlg.showGridRequested.connect(self.show_dose_grid)
            dlg.fitGridRequested.connect(self.fit_dose_grid)
            self._outputs_dialog = dlg
        else:
            dlg.set_context(self.input, s, bounds)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _outputs_context(self, ctrl, session) -> None:
        """El diálogo de los resultados (si está abierto) sigue al .in y a la geometría de la ventana."""
        dlg = getattr(self, "_outputs_dialog", None)
        if dlg is None:
            return
        if ctrl is None:
            dlg.close()
            return
        if dlg.isVisible() or dlg.ctrl is not ctrl:
            s = session if session is not None and session.ok else None
            dlg.set_context(ctrl, s, self._matter_box() if s is not None else None)

    def open_results_folder(self) -> None:
        w = self.results_window()
        w.show()
        w.raise_()
        w.open_folder_dialog()

    def results_profile(self, point, direction, name: str) -> None:
        """Perfil del mapa que se ve sobre el corte, por ``point`` a lo largo de ``direction`` (u o v del corte), en
        toda la anchura de la vista; se muestra y se mide en la ventana de resultados."""
        from ..render.dose_overlay import segment_profile

        ov = self.view.results_overlay
        if ov is None:
            return
        d = np.asarray(direction, dtype=float)
        d = d / np.linalg.norm(d)
        p = np.asarray(point, dtype=float)
        w, h = self.view.width(), self.view.height()
        half = 0.5 * max(w, h) * self.view.scale * 1.5
        k = int(np.argmax(np.abs(d)))  # la coordenada del eje en ese punto (x, y o z) como origen del eje del perfil
        start = p - half * d
        try:
            c = segment_profile(ov, start, p + half * d, n=int(min(max(2 * max(w, h), 400), 4000)),
                                axis_name=name, x0=float(start[k]) * float(np.sign(d[k]) or 1.0))
        except ValueError as exc:
            self.statusBar().showMessage(f"No profile: {exc}", 8000)
            return
        others = [f"{'xyz'[i]} = {p[i]:.4g}" for i in range(3) if i != k]
        c.title = f"{c.y_name} along {name} ({', '.join(others)} cm)"
        rw = self.results_window()
        rw.show_profile(c)
        rw.show()
        rw.raise_()

    def show_tracks_on_geometry(self, tracks) -> None:
        """Trayectorias de LTRACK (lista de Tracks) sobre los cortes 2D y en la vista 3D, o None para quitarlas."""
        from ..core.numfmt import fmt_int

        self.view.set_tracks(tracks)
        self.view3d.set_tracks(tracks)
        if tracks:
            n = sum(t.count for t in tracks)
            note = getattr(tracks, "note", "")
            points = sum(len(t.points) for t in tracks)
            if not note and points > min(self.view.MAX_TRACK_POINTS, self.view3d.MAX_TRACK_POINTS):
                note = "they do not all fit: the first ones of each particle type"
            self.statusBar().showMessage(f"Particle tracks on the geometry: {fmt_int(n)}"
                                         + (f" ({note})" if note else ""), 15000 if note else 8000)

    def show_results_on_geometry(self, overlay) -> None:
        """Un mapa de la ventana de resultados (DoseOverlay) sobre los cortes, o None para quitarlo."""
        if overlay is None:
            self.view.set_results_overlay(None)
            return
        s = self.session
        if overlay.grid.geometry == "ct":
            from ..pengeom.ct import ct_frame

            geo = s.geo if s is not None and s.ok else None
            overlay.frame = ct_frame(geo) if geo is not None else None
            problem = overlay.check_ct(geo.ct if geo is not None else None)
            if problem:
                self.view.set_results_overlay(None)
                self.statusBar().showMessage(problem, 15000)
                return
        self.view.set_results_overlay(overlay)
        if s is None or not s.ok:
            self.statusBar().showMessage("Open the geometry of the simulation to view the map on its slices.",
                                         10000)
        else:
            self.statusBar().showMessage(f"On the slices: {overlay.title}", 8000)

    def frame_ct(self) -> None:
        """Lleva el corte 2D al centro del CT y encuadra el CT en 2D y en 3D."""
        s = self.session
        if s is None or not s.ok or s.geo.ct is None:
            return
        from ..pengeom.ct import ct_frame

        c = ct_frame(s.geo).corners()
        lo, hi = c.min(axis=0), c.max(axis=0)
        k = self.view.plane.depth_axis
        if k is not None:
            self.view.set_depth(float(0.5 * (lo[k] + hi[k])))
            self._sync_depth_widgets()
        keep = self.view.fit_box
        self.view.fit_box = (lo, hi)
        self.view.fit()
        self.view.fit_box = keep
        w, h = max(1, self.view3d.area.width()), max(1, self.view3d.area.height())
        self.view3d.camera.fit(lo, hi, w / h)
        self.view3d.fitted = self.view3d.isVisible()
        self.view3d._camera_changed()

    def penhan_programs(self) -> None:
        """Opciones → «Programas de penhan…»: la carpeta de penhan, penhmat y penhmain del usuario (ADR-013)."""
        from .penhan_dialogs import PenhanSetupDialog

        start = self.input.folder if self.input is not None else (self.session.path.parent if self.session else None)
        if self._exec_dialog(PenhanSetupDialog(self, self.settings, start=start)):
            self.materials.refresh()
            self.statusBar().showMessage("Saved the location of the penhan programs.", 6000)

    def complete_materials(self) -> None:
        """Panel Materiales → «Generar .mat y ENDF…»: los .mat que faltan, con el penhmat del usuario, y los ENDF
        que necesitan, en la carpeta del .in (nunca se sustituye nada)."""
        from .penhan_dialogs import CompleteMaterialsDialog, PenhanSetupDialog
        from .settings import effective_penhan_setup

        if not self._settle():
            return
        ctrl = self.input
        if ctrl is None:
            return
        if ctrl.path is None or ctrl.folder is None:
            QMessageBox.information(self, "ARGUS", "Save the .in first: the .mat and ENDF files go to its folder.")
            return
        if not effective_penhan_setup(self.settings).configured:  # 0.23.0: PENHAN of ARGUS is enough
            self._exec_dialog(PenhanSetupDialog(self, self.settings, start=ctrl.folder,
                                                reason="To generate the .mat files, say where your penhmat is (or that "
                                                       "it is not needed)."))
        s = self.session
        geo = s.geo if s is not None and s.ok else None
        dlg = CompleteMaterialsDialog(self, ctrl.doc, geo, ctrl.folder, self.settings, in_name=ctrl.name,
                                      assign=self.assign_materials)
        self._exec_dialog(dlg)
        plan = dlg.finished_plan
        if plan is not None and any(j.status == "done" for j in plan.mats) and not ctrl.dirty:
            self._write_materials_txt()  # ya no faltan: materiales.txt lo dice (con cambios sin guardar, al guardar)
        self.materials.refresh()
        self._refresh_messages()
        if plan is not None:
            from ..penhan.matgen import summary

            self.statusBar().showMessage(" ".join(summary(plan)) or "There was nothing to generate or copy.", 12000)

    def _on_cttrack(self, on: bool) -> None:
        """Opciones → «Mi penhmain tiene corregido CTTRACK»: se recuerda y cambian los avisos."""
        set_cttrack_fixed(bool(on), self.settings)
        self._refresh_messages()
        self.statusBar().showMessage(
            "Your penhmain is assumed to have CTTRACK fixed: CTs are imported without splitting the tissues by "
            "density." if on else "The standard penhmain is assumed: CTs are imported splitting the tissues by "
            "density (CTTRACK), unless they will be run with PENHAN of ARGUS (2026.6 or later).", 8000)

    def _hide_ct_air(self) -> None:
        """Oculta en 3D el aire del CT (si no, la caja se ve llena de aire)."""
        from .materials_panel import ct_air_hidden

        hide = ct_air_hidden(self.session)
        if hide:
            vis = {**self.materials.visibility, **hide}
            self.materials.set_visibility(vis)
            self.view3d.set_material_visibility(vis)

    def _new_geometry_with_ct(self, r) -> None:
        """Sin geometría abierta: una geometría nueva con solo la caja del CT."""
        from ..ct.importer import add_ctbox
        from ..pengeom.edit import compile_checked

        path = r.geo_path
        doc = new_geometry(r.description or "CT imported with ARGUS", None, path=str(path))
        try:
            geo = compile_checked(doc, None, path.parent)
            add_ctbox(doc, geo, r.imp.ct_name, r.built.rotation, r.built.shift, None, r.imp.label, r.description)
            backup_file(path)
            write_latin1(path, write_geo_text(doc))
        except (ge.EditError, OSError) as exc:
            QMessageBox.critical(self, "ARGUS", f"Cannot create the geometry {path}:\n{exc}")
            return
        # 0.20.0: in a tab of its own (a .in open without geometry stays in its tab).
        if not self.case_empty and not self.new_case_tab():
            return
        self.open_file(path, with_input=False, ask=False)
        if self.session is None or not _same_path(self.session.path, path):
            return
        self._hide_ct_air()
        self._family_colors(r)
        self.frame_ct()
        if r.new_input:
            self.new_input()
        self.statusBar().showMessage(f"New geometry {path.name} with the CT {r.imp.ct_name}."
                                     + split_summary(r.built.subdivision), 20000)

    _last_dialog = None  # el último diálogo mostrado: se libera al mostrar el siguiente o al abrir otro caso

    def _exec_dialog(self, dlg) -> bool:
        self._release_dialog()
        self._last_dialog = dlg
        return dlg.exec() == AddBodyDialog.DialogCode.Accepted

    def _release_dialog(self) -> None:
        """Libera el diálogo anterior (quien lo mostró ya ha terminado con él): si no, cada diálogo se quedaría como
        hijo oculto de la ventana, con la geometría y el .in de entonces.

        Uno que sigue abierto porque el nuevo se abre desde él («Asignar materiales…» → «Composición propia…») se
        libera después, ya cerrado: con deleteLater se borraba en cuanto se cerraba el de dentro, y se cerraba con él
        (revisión de 0.16)."""
        held = list(getattr(self, "_held_dialogs", ()))
        old, self._last_dialog = self._last_dialog, None
        if old is not None:
            held.append(old)
        keep = []
        for d in held:
            try:
                if d.isVisible():
                    keep.append(d)
                else:
                    d.deleteLater()
            except RuntimeError:  # ya destruido
                pass
        self._held_dialogs = keep

    # -- panel «Simulación» ---------------------------------------------------------------
    def set_highlight(self, kbs) -> None:
        """Resalta en el corte y en 3D los cuerpos de un detector (o nada)."""
        self.view.set_highlight(kbs)
        self.view3d.set_highlight(kbs)

    def show_dose_grid(self) -> None:
        """Muestra la rejilla de dosis y pone el corte en su centro."""
        from ..render.source2d import dose_region

        ctrl = self.input
        if ctrl is None or self.session is None or not self.session.ok:
            return
        reg = dose_region(ctrl.doc.model.grids)
        if reg is None:
            return
        act = getattr(self, "act_show_grid", None)
        if act is not None and not act.isChecked():
            act.setChecked(True)
        self.view.set_show_dose_grid(True)
        self.view3d.set_show_dose_grid(True)
        k = self.view.plane.depth_axis
        if k is not None:
            if reg.kind == "box":
                c = 0.5 * (reg.lo[k] + reg.hi[k])
            elif reg.kind == "cylinder":
                c = 0.5 * (reg.zlo + reg.zhi) if k == 2 else 0.0
            else:
                c = 0.0
            if math.isfinite(float(c)):  # con Inf o NaN en el .in, el corte no se mueve
                self.view.set_depth(float(c))
            self._sync_depth_widgets()
        if self.view_mode == "3d":
            self.set_view_mode("2d")
        self.dock_sim.raise_()

    def _matter_box(self) -> tuple[np.ndarray, np.ndarray] | None:
        """Caja de lo que tiene material (sin el vacío de alrededor), afinada con rayos."""
        from ..render.scene3d import matter_bounds

        lo, hi = np.asarray(self.view3d.scene_lo, float), np.asarray(self.view3d.scene_hi, float)
        if not (np.all(np.isfinite(lo)) and np.all(np.isfinite(hi))):
            return None
        tracer = self.view3d.tracer
        if tracer is None:
            return lo, hi
        box = matter_bounds(tracer, lo, hi, tracer.default_visibility())
        return (lo, hi) if box is None else box

    def fit_dose_grid(self) -> None:
        """Ajusta la rejilla de dosis a la caja de los cuerpos con material (conservando los intervalos)."""
        ctrl = self.input
        if ctrl is None or self.session is None or not self.session.ok:
            return
        box = self._matter_box()
        if box is None:
            return
        lo, hi = box
        g = sc.dose_grid(ctrl.doc)

        def r(v, k: int | None = None):
            """Con la escala del eje ``k`` (o, para un radio, de la mayor de la caja)."""
            span = hi[k] - lo[k] if k is not None else float(np.max(np.asarray(hi) - np.asarray(lo)))
            return sc.round_bound(v, span)

        if g.kind == "box":
            new = sc.DoseGrid((r(lo[0], 0), r(hi[0], 0), g.x[2]), (r(lo[1], 1), r(hi[1], 1), g.y[2]),
                              (r(lo[2], 2), r(hi[2], 2), g.z[2]))
        elif g.kind in ("cylinder", "sphere"):
            # El cilindro tiene el eje en x = y = 0 y la esfera, el centro en el origen: el mayor que cabe en la
            # caja. Si el eje (o el origen) no pasa por ella, no cabe ninguno: se toma el que la cubre.
            axes = (0, 1) if g.kind == "cylinder" else (0, 1, 2)
            inside = all(lo[i] < 0.0 < hi[i] for i in axes)
            if inside:
                rad = float(min(min(-lo[i], hi[i]) for i in axes))
            else:
                rad = float(math.sqrt(sum(max(lo[i] ** 2, hi[i] ** 2) for i in axes)))
                where = "the cylinder axis (x = y = 0)" if g.kind == "cylinder" else "the origin"
                self.statusBar().showMessage(f"The geometry does not surround {where}: the grid covers it all.", 10000)
            if g.kind == "cylinder":
                new = sc.DoseGrid(z=(r(lo[2], 2), r(hi[2], 2), g.z[2]), r=(r(rad), g.r[1]))
            else:
                new = sc.DoseGrid(r=(r(rad), g.r[1]))
        else:
            return
        ctrl.edit("Fit the dose grid", lambda d: sc.set_dose_grid(d, new))

    def _sync_parinp(self) -> bool:
        """Si han cambiado los PARINP del .in, recalcula la geometría con ellos. True si lo ha hecho."""
        ctrl, s, gc = self.input, self.session, self.geo_ctrl
        if ctrl is None or s is None or not ctrl.doc.model.ok or (gc is not None and gc.session is not s):
            return False
        if not ctrl.doc.model.geomfn or not _same_path(s.path, (ctrl.folder or s.path.parent) / ctrl.doc.model.geomfn):
            return False
        new = ctrl.doc.model.parinp_list()
        if list(new) == list(s.parinp) or (not new and s.parinp_provisional):
            return False
        if gc is None:
            # La geometría no se pudo usar al abrirla (p. ej. por los PARINP del .in): se prueba con los nuevos.
            if s.doc is None or not s.doc.ok:
                return False
            fresh = session_from_document(s.path, s.doc, list(new), s.input_file, provisional=False,
                                          work_dir=s.work_dir)
            self.set_case(fresh, ctrl, self.case_problem)
            return True
        gc.set_parinp(new)
        return True

    def edit_spectrum(self) -> None:
        """Editor del espectro de la fuente (SPECTR/SLINES); con energía única, parte de ella."""
        if not self._settle():  # lo que se estuviera escribiendo (la energía) antes de abrir el diálogo
            return
        ctrl = self.input
        if ctrl is None or self._source_unread_message():  # (no se sustituyen unas líneas SPECTR que no se leen)
            return
        src = ctrl.doc.model.source
        if src.radioactive or src.from_psf:
            return
        if src.spectrum:
            rows, lines = list(src.spectrum), False
        elif src.lines:
            rows, lines = list(src.lines), True
        else:
            # De una energía única a un espectro: ¿a mano o desde un fichero?
            from .source_panel import format_energy
            from .spectrum_import import SpectrumStartDialog, ask_spectrum_file

            has_e = ctrl.doc.first("SENERG") is not None and src.energy > 0
            e = src.energy if has_e else 1.0e6
            start = SpectrumStartDialog(self, format_energy(e) if has_e else "")
            if not self._exec_dialog(start) or start.choice is None:
                return
            if start.choice == SpectrumStartDialog.FILE:
                conv = ask_spectrum_file(self, self.settings, src.kparp, exec_fn=self._exec_dialog)
                if conv is None:
                    return
                rows, lines = conv.rows, conv.lines
            else:
                rows, lines = [(0.9 * e, 1.0), (e, -1.0)], False
        names = {1: "Electrons.", 2: "Photons.", 3: "Positrons.", 4: "Protons.", 5: "Alphas."}
        dlg = SpectrumDialog(self, rows, lines, particle=names.get(src.kparp, ""), kparp=src.kparp,
                             settings=self.settings)
        if not self._exec_dialog(dlg):
            return
        new_rows, new_lines = dlg.rows(), dlg.is_lines()
        fn = sc.set_energy_lines if new_lines else sc.set_spectrum
        ctrl.edit("Edit the spectrum", lambda d: fn(d, new_rows))

    def _body_point(self, kb: int):
        """Un punto dentro del cuerpo (para centrar el diálogo): del corte actual o de su caja."""
        s = self.session
        lo, hi = s.bounds
        rng = np.random.default_rng(0)
        pts = rng.uniform(lo, hi, size=(20000, 3))
        ib, _ = s.locator.locate(pts)
        inside = pts[ib == kb]
        if len(inside) == 0:
            return 0.5 * (np.asarray(lo) + np.asarray(hi))
        c = inside.mean(axis=0)
        # El punto medio puede caer fuera (cuerpos en forma de C): el más cercano que sí está dentro.
        return inside[np.argmin(np.linalg.norm(inside - c, axis=1))]

    def delete_body(self, kb: int) -> None:
        if not self._can_edit() or not kb or kb > self.session.geo.nbodys:
            return
        geo = self.session.geo
        name = body_title(geo, kb)
        # Lo que no se puede eliminar se dice antes de preguntar (no después, con un error de GEOMIN).
        problem = ge.delete_problem(self.geo_ctrl.doc, geo, kb)
        if problem:
            QMessageBox.information(self, "ARGUS", f"Cannot delete {name}:\n\n{problem}")
            return
        if kb == getattr(geo, "ct_body", None):
            self._delete_ct()
            return
        clone = self._is_clone(kb)
        try:
            el = geo.body(kb).element if clone else ge.editable_body(geo, kb)
        except ge.EditError as exc:
            QMessageBox.information(self, "ARGUS", f"Cannot delete: {exc}")
            return
        users = ge.body_users(self.geo_ctrl.doc, el.label)
        msg = f"Delete {name}?"
        if users:
            msg += ("\n\nIts volume will belong to: " + ", ".join(u.label.strip() for u in users)
                    + " (the body or module that contained it).")
        if self.input is not None and self._input_uses_geometry():
            refs = references_to(self.input.doc, geo, kb)
            if refs:
                kws = sorted({ln.kw.strip() for ln in refs})
                msg += ("\n\n"
                        f"The .in names it in {plural(len(refs), 'line')} ({', '.join(kws)}): they will be removed.")
                if "SBODY" in kws:
                    msg += " Note: it is an active source body (SBODY)."
                if "EDBODY" in kws or "IDBODY" in kws:
                    msg += (" A detector left without bodies is removed entirely (penhmain does not accept detectors "
                            "without bodies).")
        r = QMessageBox.question(self, "ARGUS", msg, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                 QMessageBox.StandardButton.No)
        if r != QMessageBox.StandardButton.Yes:
            return
        label = el.label
        if clone:
            notes = self.edit_geometry(f"Delete the clone {label.strip()}",
                                       lambda doc, g: pl.delete_clone(doc, g, g.find_body(label).index))
            if notes:
                self._report(" ".join(notes))
            return
        what = "the module" if geo.body(kb).is_module else "the body"
        notes = self.edit_geometry(f"Delete {what} {label.strip()}",
                                   lambda doc, g: ge.delete_body(doc, g, g.find_body(label).index))
        if notes:
            self._report(" ".join(notes))

    def _delete_ct(self) -> None:
        """Quita la caja CT de la geometría (el .ct no se borra); así se puede importar otro TAC."""
        geo = self.session.geo
        kb = geo.ct_body
        msg = (f"Delete {body_title(geo, kb)} (the voxel box of the CT)?\n\nThe file {geo.ct_file or '.ct'} is not "
               "deleted and the materials of the tissues stay in the .in.")
        if self.input is not None and self._input_uses_geometry():
            refs = references_to(self.input.doc, geo, kb)
            if refs:
                kws = sorted({ln.kw.strip() for ln in refs})
                msg += ("\n\n"
                        f"The .in names it in {plural(len(refs), 'line')} ({', '.join(kws)}): they will be removed.")
        r = QMessageBox.question(self, "ARGUS", msg, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                 QMessageBox.StandardButton.No)
        if r != QMessageBox.StandardButton.Yes:
            return
        notes = self.edit_geometry("Delete the CT", lambda doc, g: ge.delete_ct(doc, g))
        if notes:
            self._report(" ".join(notes))

    def save_geometry(self) -> bool:
        if not self._settle():
            return False
        if self.geo_ctrl is None:
            return False
        both = self._pair_mismatch(True, False) and not self._pair_mismatch(True, True)
        if both and not self._confirm_pair("Save the .in too?"):
            return False
        if not both and not self._confirm_mismatch(True, False):
            return False
        return self._save_files(geo=True, inp=both)

    def save_geometry_as(self) -> bool:
        """Guarda la geometría con otro nombre; el .in abierto la sigue (GEOMFN) si penhmain la puede encontrar.

        Tras guardarla, PENGEOM buscará sus INCLUDE y su .ct en la carpeta nueva: se copian allí si faltan y, si
        allí ya hay otros distintos con el mismo nombre, no se guarda (PENGEOM leería esos).
        """
        if not self._settle():
            return False
        if self.geo_ctrl is None:
            return False
        path, _ = QFileDialog.getSaveFileName(self, "Save geometry", str(self.geo_ctrl.path),
                                              "PENGEOM geometry files (*.geo);;All files (*)")
        if not path:
            return False
        if not Path(path).suffix:
            path += ".geo"
        path = Path(path)
        gc = self.geo_ctrl
        if path.suffix.lower() == ".in" or looks_like_input(path) or (
                self.input is not None and self.input.path is not None and _same_path(path, self.input.path)):
            QMessageBox.warning(self, "ARGUS", f"Not saved: “{path.name}” is a penhmain input file (.in). The geometry "
                                "is saved in a .geo.")
            return False
        if _same_path(path, gc.path):
            return self.save_geometry()  # el mismo fichero: guardar sin más (su carpeta de trabajo no cambia)
        used = self._input_uses_geometry()
        old_path, old_dir, new_dir = gc.path, gc.work_dir, path.parent
        clashes = [n for n, needed in self._geometry_files() if needed and not _same_path(old_dir, new_dir)
                   and os.path.lexists(new_dir / n) and not same_content(old_dir / n, new_dir / n)]
        if clashes:
            one = len(clashes) == 1
            QMessageBox.warning(self, "ARGUS", f"Not saved: {new_dir} already contains another "
                                + " and another ".join(f"“{n}”" for n in clashes)
                                + (", different from the one used by" if one else ", different from the ones used by")
                                + f" the geometry (in {old_dir}), and PENGEOM would read "
                                + ("the one in that folder" if one else "the ones in that folder")
                                + ". Save it in another folder, or first rename "
                                + ("that file." if one else "those files."))
            return False
        name_why = in_name_problem(path.name, GEOMFN_MAX)
        follows = used and _same_path(self.input.folder or new_dir, new_dir) and name_why is None
        in_target = self.input.path if used and self.input.path is not None else old_path.with_suffix(".in")
        if used and not follows and self._pair_mismatch(False, True, in_target):
            why = name_why or "the new geometry would go to another folder"
            QMessageBox.warning(self, "ARGUS", f"Not saved: the .in “{self.input.name}” has unsaved changes that "
                                "follow those of the geometry, and it would still use "
                                f"“{input_geomfn(self.input.doc)}” ({why}); saved later, it would name other bodies. "
                                f"Save both first (File → “Save”), or choose a name of {GEOMFN_MAX} characters or "
                                "fewer, with no accented letters, in the folder of the .in.")
            return False
        if not self._save_files(geo=True, inp=False, geo_path=path):
            return False
        gc.set_work_dir(None)  # la carpeta de la geometría nueva (la del .in, si este la sigue)
        self._copy_geometry_files(old_dir, new_dir)
        self._copy_geometry_settings(old_path, path)
        self._add_recent(str(path))
        if used:
            self._follow_geometry_file(path)
        elif name_why:
            QMessageBox.warning(self, "ARGUS", "That name cannot be used to name the geometry in a .in (GEOMFN): "
                                f"{name_why}. Use another one if this geometry is going to be used in a .in.")
        self._refresh_messages()
        self._update_title()
        self._update_actions()
        return True

    def _geometry_files(self) -> list[tuple[str, bool]]:
        """Los ficheros que usa la geometría, por su nombre en la carpeta de trabajo: los INCLUDE y el .ct (True:
        los lee PENGEOM) y la ficha del TAC (False: no la lee)."""
        from ..ct.importer import sidecar_path
        from ..pengeom.model import CtBoxElement, IncludeElement

        s = self.session
        if s is None:
            return []
        docs = [s.doc] + [e.document for e in s.doc.elements if isinstance(e, IncludeElement) and e.document]
        out = [(e.filename, True) for e in s.doc.elements if isinstance(e, IncludeElement) and e.filename]
        for d in docs:
            for e in d.elements:
                if isinstance(e, CtBoxElement) and e.filename:
                    out += [(e.filename, True), (sidecar_path(e.filename).name, False)]
        return list(dict.fromkeys(out))

    def _copy_geometry_settings(self, old: Path, new: Path) -> None:
        """Los ajustes de la geometría pasan a su nombre nuevo: los colores de los materiales y, en la misma
        carpeta, el .in con que se abre."""
        colors = self.settings.value(self._colors_key(old), "")
        if colors:
            self.settings.setValue(self._colors_key(new), colors)
        choice = self.settings.value(self._choice_key(old))
        if choice and _same_path(old.parent, new.parent):
            self.settings.setValue(self._choice_key(new), choice)

    def _copy_geometry_files(self, old: Path, new: Path) -> None:
        """La geometría se ha guardado en otra carpeta: allí tienen que estar también su .ct y sus INCLUDE.

        PENGEOM los busca en la carpeta de trabajo; ``old`` es la de antes (de
        donde los ha leído ARGUS). Se copian si faltan (a un temporal que luego
        toma el nombre, sin sobrescribir nunca: un fallo no deja un .ct a
        medias); si ya hay otro fichero con el mismo nombre, no se toca y se
        avisa.
        """
        from ..core.files import copy_new

        if _same_path(old, new) or self.session is None:
            return
        names = [n for n, _needed in self._geometry_files()]
        copied, clashes, errors = [], [], []
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for name in names:
                src, dst = old / name, new / name
                if not src.is_file():
                    continue
                try:
                    if copy_new(src, dst):
                        copied.append(name)
                    elif not same_content(src, dst):
                        clashes.append(name)
                except OSError as exc:
                    errors.append(f"{name} ({exc.strerror or exc})")
        finally:
            QApplication.restoreOverrideCursor()
        if errors:
            QMessageBox.warning(self, "ARGUS", "The files used by the geometry could not be copied to the new folder "
                                "(PENGEOM will not find them there): " + ", ".join(errors) + ".")
        if clashes:
            QMessageBox.warning(self, "ARGUS", "The new folder already has other files with the names of those used by "
                                "the geometry (they have not been touched): " + ", ".join(clashes) + ".")
        if copied:
            self.statusBar().showMessage("Files used by the geometry copied to the new folder: "
                                         + ", ".join(copied) + ".", 10000)

    def _follow_geometry_file(self, path: Path) -> None:
        """El .in abierto usaba la geometría que se acaba de guardar con otro nombre: su GEOMFN la sigue, si
        penhmain la puede encontrar (en la carpeta del .in y con un nombre de 20 caracteres como mucho)."""
        ctrl = self.input
        folder = ctrl.folder or path.parent
        old = input_geomfn(ctrl.doc)
        if not _same_path(folder, path.parent):
            QMessageBox.warning(self, "ARGUS", "The geometry has been saved in a folder other than that of the .in "
                                f"({folder}): penhmain will not find it. The .in still uses {old}.")
            return
        why = in_name_problem(path.name, GEOMFN_MAX)
        if why:
            QMessageBox.warning(self, "ARGUS", f"The geometry has been saved as “{path.name}”, but the .in cannot name "
                                f"it (GEOMFN): {why}. The .in still uses “{old}”. To use it in the .in, save it with a "
                                f"name of {GEOMFN_MAX} characters or fewer, with no accented letters.")
            return
        if old != path.name:
            ctrl.edit(f"GEOMFN: {path.name}", lambda d: d.set("GEOMFN", text=path.name))
            self.statusBar().showMessage(f"The .in now uses the geometry {path.name} (GEOMFN). Save the .in.", 10000)
        if ctrl.path is not None:  # al abrir la geometría, se propone este .in
            self.settings.setValue(self._choice_key(path), ctrl.name)

    def save_all(self) -> bool:
        """Guarda lo que haya cambiado, la geometría y el .in: los dos enteros o ninguno (si la geometría no se
        puede guardar, el .in tampoco: podría nombrar los cuerpos con la numeración nueva)."""
        if not self._settle():
            return False
        gc, ic = self.geo_ctrl, self.input
        geo = gc is not None and gc.dirty
        inp = ic is not None and (ic.dirty or ic.path is None)
        if geo and not inp and self._pair_mismatch(True, False) and not self._pair_mismatch(True, True):
            inp = True  # el .in guardado nombraría otros cuerpos de la geometría nueva
        if not geo and not inp:
            return True
        if not self._confirm_mismatch(geo, inp):
            return False
        return self._save_files(geo=geo, inp=inp)

    def _on_tree_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        kb = int(item.data(0, Qt.ItemDataRole.UserRole + 1) or 0) if item is not None else 0
        menu = QMenu(self)
        if kb:
            menu.addAction(f"Select {body_title(self.session.geo, kb)}", lambda: self.select_body(kb))
        self._add_edit_actions(menu, kb, None)
        if not menu.isEmpty():
            self._exec_menu(menu, self.tree.viewport().mapToGlobal(pos))
        else:
            menu.deleteLater()

    def _add_edit_actions(self, menu: QMenu, kb: int, point, face: str | None = None) -> None:
        """Acciones de edición de la geometría en un menú contextual.

        ``kb``: cuerpo pulsado; ``point``: punto dentro de él (o None, desde
        el árbol); ``face``: cara pulsada en 3D («+x»...), para pegar.
        """
        if not self._can_edit():
            return
        geo = self.session.geo
        chain = ge.container_chain(geo, ge.container_of(geo, kb))
        if not menu.isEmpty():
            menu.addSeparator()
        if chain:
            where = "here" if point is not None else "inside"
            cont = chain[0]
            a = menu.addAction(f"Add a body {where}…")
            a.triggered.connect(lambda: self.add_body_dialog(cont, point))
            a = menu.addAction(f"Add a module {where}…")
            a.setToolTip("A module groups: it can have bodies inside and moves with everything it contains")
            a.triggered.connect(lambda: self.add_body_dialog(cont, point, module=True))
            a = menu.addAction(f"Add a detector {where}…")
            a.setToolTip("Square, rectangle, circle, triangle, pentagon or hexagon, and its penhmain detector")
            a.triggered.connect(lambda: self.add_detector_dialog(cont, point))
            a = menu.addAction(f"Add a detector cell {where}…")
            a.setToolTip("A box filled with identical detectors in rows, columns and layers")
            a.triggered.connect(lambda: self.add_cell_dialog(cont, point))
        if not kb or kb > geo.nbodys or geo.body(kb).origin == "enclosure":
            return
        name = body_title(geo, kb)
        face_txt = f" at its {FACE_NAMES[face]} face" if face else ""
        parent = ge.logical_parent(geo, kb)
        if parent and ge.container_chain(geo, parent):
            a = menu.addAction(f"Add a module attached to {name}{face_txt}…")
            a.triggered.connect(lambda: self.add_body_dialog(parent, point, module=True, glue_target=kb,
                                                             glue_face=face))
        sel = self.view.selected
        if sel and sel != kb and self._can_glue(sel, kb):
            a = menu.addAction(f"Attach {body_title(geo, sel)} (the selected one) to {name}{face_txt}…")
            a.triggered.connect(lambda: self.glue_module_dialog(sel, kb, face))
        if kb == getattr(geo, "ct_body", None):  # la caja del TAC: se puede envolver o quitar, no editar
            if geo.body(kb).document is geo.document:
                menu.addSeparator()
                a = menu.addAction(f"Wrap {name} in a module…")
                a.setToolTip("A new module around it (the CT does not move)")
                a.triggered.connect(lambda: self.wrap_dialog(kb))
                a = menu.addAction(f"Delete {name}…")
                a.setToolTip("Removes the voxel box (the .ct is not deleted); then another CT can be imported")
                a.triggered.connect(lambda: self.delete_body(kb))
            return
        clone = self._is_clone(kb)
        if not clone and not ge.is_editable(geo, kb):
            return
        b = geo.body(kb)
        menu.addSeparator()
        a = menu.addAction(f"Duplicate {name}…")
        a.setToolTip("Independent copies or clones (CLONE), shifted or attached at a face")
        a.triggered.connect(lambda: self.duplicate_dialog(kb))
        a = menu.addAction(f"Wrap {name} in a module…")
        a.setToolTip("A new module around it (and others next to it), to move or rotate them together")
        a.triggered.connect(lambda: self.wrap_dialog(kb))
        if self._placeable(kb):
            self._add_rotate_menu(menu, kb, name)
            if glue_candidates(geo, kb):
                a = menu.addAction(f"Attach {name} to another body or module…")
                a.triggered.connect(lambda: self.glue_module_dialog(kb))
        if clone:
            orig = geo.find_body(b.clone_element.module_label)
            if orig is not None:
                a = menu.addAction(f"Select the original ({body_title(geo, orig.index)})")
                a.triggered.connect(lambda: self.select_body(orig.index))
            a = menu.addAction(f"Convert {name} into an independent copy")
            a.triggered.connect(lambda: self.materialize_clone(kb))
        elif not b.is_module:
            a = menu.addAction(f"Convert {name} into a module")
            a.setToolTip("Same volume and material; what it contains becomes daughters. A module can be moved, rotated "
                         "and attached to others.")
            a.triggered.connect(lambda: self.convert_to_module(kb))
        if not clone:
            a = menu.addAction(f"Add a surface to {name}…")
            a.setToolTip("Cut it with a plane or another surface")
            a.triggered.connect(lambda: self.add_surface_dialog(kb))
        a = menu.addAction(f"Change the label of {name}…")
        a.triggered.connect(lambda: self.rename_dialog(kb))
        el = b.element
        if clone or not b.is_module or not any(not r.is_surface for r in el.items):
            a = menu.addAction(f"Delete {name}…")
            a.triggered.connect(lambda: self.delete_body(kb))

    def _add_rotate_menu(self, menu: QMenu, kb: int, name: str) -> None:
        sub = menu.addMenu(f"Rotate {name}")
        for axis in "xyz":
            vec = [1.0 if a == axis else 0.0 for a in "xyz"]
            for ang in (90.0, -90.0):
                a = sub.addAction(f"{ang:+g}° about {axis} (around its center)")
                a.triggered.connect(lambda _c=False, v=vec, g=ang: self.rotate_element(kb, v, g))
        sub.addSeparator()
        a = sub.addAction("Other angle… (Edit panel)")
        a.triggered.connect(lambda: (self.select_body(kb), self.dock_edit.raise_()))

    # -- materiales ------------------------------------------------------------------------
    def add_material_dialog(self, existing: bool = False) -> bool:
        """Declara un material más en el .in (línea MFNAME), sin tener que crear antes un cuerpo. Con ``existing``, el
        diálogo empieza en «Usar uno que ya tengo» (0.22.3). True si se ha añadido."""
        from .existing_mat import apply_links, hadrons_of, remember_dir, start_dir

        s = self.session
        if self.input is None:
            if s is None or not s.ok:
                return False
            r = QMessageBox.question(
                self, "ARGUS", "Materials are declared in the .in (one MFNAME line per material) and this geometry has "
                "no .in open.\n\nCreate a new .in for it?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes)
            if r != QMessageBox.StandardButton.Yes:
                return False
            self.new_input()
            if self.input is None:
                return False
        doc = self.input.doc
        mf = doc.find("MFNAME")
        n = len(mf) + 1
        if n > MAXMAT:
            QMessageBox.information(self, "ARGUS", f"penhmain accepts at most {MAXMAT} materials and the .in already "
                                    f"declares {len(mf)}.")
            return False
        geo = s.geo if s is not None and s.ok else None
        used_by = ""
        if geo is not None:
            kbs = [b.index for b in geo.bodies if b.material == n and b.origin != "enclosure"]
            used_by = ", ".join(body_title(geo, kb) for kb in kbs[:6]) + (" and more" if len(kbs) > 6 else "")
        folder = self.input.folder or (s.path.parent if s is not None else None)
        taken = {ln.text.strip() for ln in mf if ln.text}
        dlg = AddMaterialDialog(self, n, self.materials._mlist, folder, taken, used_by,
                                self.material_colors.get(n) or material_color(n), hadrons=hadrons_of(self),
                                start_dir=start_dir(self))
        if existing:
            dlg.rb_existing.setChecked(True)  # (y se abre enseguida el selector del fichero)
        if not self._exec_dialog(dlg):
            return False
        choice = dlg.choice()
        fname, desc, color, comp = choice.fname, choice.description, choice.color, choice.composition
        if choice.link is not None:  # un .mat que ya se tiene: se copia a la carpeta del .in antes de nombrarlo
            remember_dir(self, choice.link.source)
            if not apply_links(self, [choice.link]):
                return False

        def add(d):
            set_material(d, n, fname=fname, description=desc)
            if comp is not None:
                set_recipe(d, n, comp)

        try:
            self.input.edit(f"Add material {n}", add)
        except ValueError as exc:
            QMessageBox.warning(self, "ARGUS", f"The material has not been added: {exc}")
            return False
        self._set_material_color(n, color)
        self.materials.reload_library()
        self.materials.refresh()
        saved = f" Also saved in your custom materials as “{dlg.saved_to_library}”." \
            if dlg.saved_to_library else ""
        mine = " (your .mat file, in the folder of the .in)" if choice.link is not None else ""
        self.statusBar().showMessage(f"Material {n} added ({fname}{mine}). It can now be used in the bodies (Edit "
                                     "panel or “Add a body…”); save the .in to write it"
                                     + (" and generate "
                                        "the .mat with “Generate .mat and ENDF…”." if comp is not None else ".")
                                     + saved, 10000)
        return True

    def use_existing_mat(self, n: int = 0) -> bool:
        """Panel Materiales → «Usar un .mat que ya tienes» (0.22.3): para el material ``n`` o, con 0, para uno nuevo
        (el diálogo de «Añadir un material», en «Usar uno que ya tengo»); con −1, para los que faltan. True si ha
        cambiado el .in."""
        from .existing_mat import use_existing

        if n == 0:
            return self.add_material_dialog(existing=True)
        return use_existing(self, [n] if n > 0 else None)

    def use_existing_mats(self) -> bool:
        """Los .mat que el usuario ya tiene para los materiales cuyo .mat falta (pestaña «.in», 0.22.3)."""
        from .existing_mat import use_existing

        return use_existing(self)

    def _set_material_color(self, n: int, color: str) -> None:
        if color != (self.material_colors.get(n) or material_color(n)):
            colors = dict(self.material_colors)
            colors[n] = color
            self.materials.colors = dict(colors)
            self._on_colors_changed(colors)

    def _penhan_database(self):
        from .settings import effective_penhan_setup

        return effective_penhan_setup(self.settings).database  # 0.23.0: that of PENHAN of ARGUS if none is chosen

    def _run_database(self):
        """0.23.2: the database that PENHAN of ARGUS reads by itself, if it is the program that will run the case."""
        from .settings import run_database

        return run_database(self.settings)

    def edit_material_dialog(self, n: int) -> bool:
        """Panel Materiales → «Composición del material N…»: de la lista de PENELOPE o propia (fórmula o elementos,
        densidad y energía media de excitación), su fichero .mat y su color. True si ha cambiado algo."""
        if self.input is None:
            return False
        if not self._settle():
            return False
        choice = self.ask_material(n)
        if choice is None:
            return False
        if choice.link is not None:  # 0.22.3: un .mat que ya se tiene, copiado a la carpeta del .in
            from .existing_mat import apply_links, remember_dir

            remember_dir(self, choice.link.source)
            if not apply_links(self, [choice.link]):
                return False
        old_color = self.material_colors.get(n) or material_color(n)

        def change(d):
            set_material(d, n, fname=choice.fname, description=choice.description)
            set_recipe(d, n, choice.composition)

        try:
            changed = self.input.edit(f"Material {n}: {choice.description or choice.fname}", change)
        except ValueError as exc:
            QMessageBox.warning(self, "ARGUS", f"Material {n} has not been changed: {exc}")
            return False
        self._set_material_color(n, choice.color)
        self.materials.reload_library()
        self.materials.refresh()
        self._refresh_messages()
        if choice.saved_to_library:
            self.statusBar().showMessage(f"Also saved in your custom materials as “{choice.saved_to_library}”.", 8000)
        return bool(changed) or choice.color != old_color

    def ask_material(self, n: int, current=None, pending=()):
        """El diálogo «Composición del material N», sin cambiar nada: lo elegido (:class:`MaterialChoice`) o None
        si se cancela. ``current``: lo elegido antes y aún no aplicado (para volver a abrirlo con ello); ``pending``:
        los ficheros .mat elegidos para otros materiales y aún no aplicados (no se pueden usar para este)."""
        if self.input is None:
            return None
        doc = self.input.doc
        mf = doc.find("MFNAME")
        if not 1 <= n <= len(mf):
            return None
        line = mf[n - 1]
        rec = material_recipe(doc, n)
        if current is None and rec is not None and rec.composition is None:
            QMessageBox.warning(self, "ARGUS", f"The composition of material {n} in the .in cannot be understood "
                                f"({rec.error}). It can be written again here: when saved, it replaces the previous "
                                "one.")
        s = self.session
        geo = s.geo if s is not None and s.ok else None
        used_by = ""
        if geo is not None:
            kbs = [b.index for b in geo.bodies if b.material == n and b.origin != "enclosure"]
            used_by = ", ".join(body_title(geo, kb) for kb in kbs[:6]) + (" and more" if len(kbs) > 6 else "")
        folder = self.input.folder or (s.path.parent if s is not None else None)
        taken = {ln.text.strip() for i, ln in enumerate(mf) if ln.text and i != n - 1} | set(pending)
        if current is not None:
            fname, desc, recipe, color = current.fname, current.description, current.composition, current.color
        else:
            fname, desc = line.text.strip(), material_description(line)
            recipe, color = (rec.composition if rec is not None else None), (self.material_colors.get(n) or
                                                                              material_color(n))
        from .existing_mat import hadrons_of, start_dir

        dlg = AddMaterialDialog(self, n, self.materials._mlist, folder, taken, used_by, color, fname=fname,
                                description=desc, recipe=recipe, edit=True, hadrons=hadrons_of(self),
                                start_dir=start_dir(self))
        if current is not None and current.link is not None:
            dlg.rb_existing.blockSignals(True)
            dlg.rb_existing.setChecked(True)
            dlg.rb_existing.blockSignals(False)
            dlg.set_existing(str(current.link.source))
            dlg._on_source(user=False)
        if not self._exec_dialog(dlg):
            return None
        return dlg.choice()

    def material_library(self) -> None:
        """Opciones → «Materiales personalizados…» (también en el panel Materiales)."""
        from .material_library_dialog import LibraryDialog

        self._exec_dialog(LibraryDialog(self))
        self.materials.reload_library()
        self.materials.refresh()

    def assign_materials(self) -> bool:
        """Panel Materiales → «Asignar materiales…»: a los materiales que ARGUS no sabe de qué están hechos se les
        elige uno de la lista de PENELOPE o de los personalizados, o se escribe su composición («Composición
        propia…»). Todo se aplica al «Asignar», en un solo paso de deshacer («Cancelar» no cambia nada). True si se
        ha asignado alguno."""
        from ..penhan.materials import materials_table, unidentified
        from .assign_materials_dialog import AssignMaterialsDialog

        if self.input is None or not self._settle():
            return False
        s = self.session
        geo = s.geo if s is not None and s.ok else None
        folder = self.input.folder or (s.path.parent if s is not None else None)
        rows = unidentified(materials_table(self.input.doc, geo, folder, self._penhan_database()),
                            self.materials._mlist)
        if not rows:
            QMessageBox.information(self, "ARGUS", "ARGUS knows what all the materials with a missing .mat are made "
                                    "of: there is nothing to assign.")
            return False

        def bodies(r) -> str:
            if geo is None or not r.bodies:
                return "no body uses it" if geo is not None else ""
            names = [body_title(geo, kb) for kb in r.bodies[:3]]
            return "in " + ", ".join(names) + (f" and {len(r.bodies) - 3} more" if len(r.bodies) > 3 else "")

        from .existing_mat import apply_links, choose_for

        dlg = AssignMaterialsDialog(self, rows, self.materials._mlist, self.materials.library,
                                    bodies=bodies, compose=self.ask_material,
                                    existing=lambda n, pending: choose_for(self, n, pending))
        accepted = self._exec_dialog(dlg)
        self.materials.reload_library()  # «Guardarlo también en mis materiales personalizados» (aunque se cancele)
        chosen = dlg.assignments() if accepted else []
        if not chosen:
            self.materials.refresh()
            return False
        # 0.22.3: los .mat que ya se tienen se copian antes (fuera de la edición, que se puede rehacer).
        if not apply_links(self, [a.link for a in chosen if a.link is not None]):
            self.materials.refresh()
            return False
        failed: list[str] = []

        def apply(d):
            failed.clear()
            for a in chosen:
                before = d.snapshot()
                try:
                    set_material(d, a.number, fname=a.fname, description=a.description)
                    set_recipe(d, a.number, a.composition)
                except ValueError as exc:  # este no (los demás sí): se dice cuál y por qué
                    d.restore(before)
                    failed.append(f"material {a.number}: {exc}")

        try:
            self.input.edit(f"Assign {plural(len(chosen), 'material')}", apply)
        except ValueError as exc:
            QMessageBox.warning(self, "ARGUS", f"The materials have not been assigned: {exc}")
            return False
        done = [a for a in chosen if not any(f.startswith(f"material {a.number}:") for f in failed)]
        for a in done:
            if a.color:
                self._set_material_color(a.number, a.color)
        self.materials.refresh()
        self._refresh_messages()
        if failed:
            QMessageBox.warning(self, "ARGUS", "Could not assign:\n" + "\n".join(failed))
        if done:
            one = len(done) == 1
            if all(a.link is not None for a in done):
                self.statusBar().showMessage(f"Assigned {plural(len(done), 'material')}, with your .mat "
                                             f"{'file' if one else 'files'} (in the folder of the .in).", 10000)
            else:
                self.statusBar().showMessage(f"Assigned {plural(len(done), 'material')}: {'its' if one else 'their'} "
                                             f".mat {'file' if one else 'files'} can now be generated with “Generate "
                                             ".mat and ENDF…” (or when running).", 10000)
        return bool(done)

    def remove_material(self, n: int) -> None:
        if self.input is None:
            return
        s = self.session
        if s is not None and s.ok and n in s.geo.used_materials():
            who = ("CT voxels" if n not in s.geo.materials() else "bodies of the geometry")
            QMessageBox.information(self, "ARGUS", f"Material {n} is used by {who}: it cannot be removed.")
            return
        if n != len(self.input.doc.find("MFNAME")):
            QMessageBox.information(self, "ARGUS", "Only the last material can be removed: the others would change "
                                    "number (penhmain numbers them by the order of the MFNAME lines).")
            return
        self.input.edit(f"Remove material {n}", remove_last_material)

    # -- icono ------------------------------------------------------------------------------------
    def set_app_icon(self, style: str) -> None:
        set_icon_style(style)
        icon = argus_icon(style)
        app = QApplication.instance()
        if app is not None:
            app.setWindowIcon(icon)
        self.setWindowIcon(icon)

    # -- vista 3D ------------------------------------------------------------------
    # -- «Geometrías complejas» (ADR-019) ----------------------------------------------------------------------------
    def _docks(self) -> list[QDockWidget]:
        return self.findChildren(QDockWidget)

    def _on_central_tab(self, index: int) -> None:
        """Entering «Complex geometries» or «.in» hides the panels (they are remembered) and takes the views to its
        column; going back to «Geometry», everything is as it was."""
        prev = self._central_index
        if index == prev:
            return
        if prev == 1 and self.complex.active:
            if self.complex.manual:
                self.complex.end_manual(ask_to_continue=True)
                if self.complex.manual:  # «Seguir editando»: se queda en la pestaña
                    with QSignalBlocker(self.central):
                        self.central.setCurrentIndex(1)
                    self._sync_tab_actions(1)
                    return
            self.complex.deactivate()
        elif prev == 2 and self.in_tab.active:
            self.in_tab.deactivate()  # (what was written in its text is applied)
        if self.splitter.parentWidget() is not self.view_tab:
            self.view_tab.layout().addWidget(self.splitter)
            self.splitter.setOrientation(Qt.Orientation.Horizontal)
        if prev == 0:
            self._abort_drags()
            self._dock_state = self.saveState()
            for d in self._docks():
                d.hide()
        elif index == 0 and self._dock_state is not None:
            self.restoreState(self._dock_state)
        self._central_index = index
        if index == 1:
            self.complex.view_layout.addWidget(self.splitter)
            self.splitter.setOrientation(Qt.Orientation.Vertical)
            self.complex.activate()
        elif index == 2:
            self.in_tab.activate()
        if self.view_mode == "split":
            self.splitter.setSizes([10000, 10000])
        self._sync_tab_actions(index)
        QTimer.singleShot(0, self._refit_after_mode)

    def _open_in_tab_line(self, line: int) -> None:
        """A double click in the «.in text» panel: that line in the .in tab."""
        if self.input is None:
            return
        self.central.setCurrentIndex(2)
        if self.in_tab.active:
            self.in_tab.goto_line(line)

    def _sync_tab_actions(self, index: int) -> None:
        self.act_complex.setChecked(index == 1)
        self.act_in_tab.setChecked(index == 2)

    def show_preview(self, session) -> None:
        """Las vistas enseñan una geometría sin aplicar (vista previa de «Geometrías complejas») o, con None, otra vez
        la de verdad. La cámara, el corte, la caja de la escena y lo oculto se conservan."""
        prev = self._preview_session or self.session
        if session is None:
            if self._preview_session is None:
                return
            self._preview_session = None
            target = self.session
        else:
            self._preview_session = session
            target = session
        mapping = None
        if prev is not None and target is not None and prev.ok and target.ok and prev.geo is not target.geo:
            mapping = renumber_map(prev.geo, target.geo)
        self.view3d.set_session(target, keep_camera=True, keep_bounds=True, body_map=mapping)
        self.view.set_session(target, keep_view=True)
        self.view3d.set_material_visibility(self.materials.visibility)

    def apply_geometry_text(self, text: str, label: str) -> bool:
        """«Manual edit»: el texto entero pasa a ser la geometría (un paso de deshacer), la acepte PENGEOM o no. El .in
        sigue a los cuerpos si las dos geometrías, la de antes y la nueva, se pueden construir."""
        if self.session is None:
            return False
        self._abort_drags()
        if self.geo_ctrl is None:  # una geometría que se abrió con errores: se arregla a mano
            self._set_geo_controller(GeoController(self.session, self))
        old = self.geo_ctrl.session.geo
        self.last_follow_notes = []
        self._group_seq += 1
        self._group = self._group_seq
        try:
            changed = self.geo_ctrl.replace_text(text, label)
            new = self.geo_ctrl.session.geo
            if changed and new.ok and self._input_uses_geometry():
                since = ""
                if old is None or not old.ok:
                    # Se arregla una geometría que PENGEOM no aceptaba: el .in sigue nombrando los cuerpos como en la
                    # última que aceptaba (revisión de 0.16.2: no se seguía y quedaban nombrando otros cuerpos).
                    old = self.geo_ctrl.last_good_geometry()
                    since = " (since the last geometry PENGEOM accepted)"
                if old is not None and old.ok:
                    # Escrito a mano no se sabe si un cuerpo que ya no está se ha borrado o ha cambiado de etiqueta:
                    # el .in sigue a los demás y las líneas que nombran alguno de esos se quedan como están (antes no
                    # se seguía a ninguno), para que se revisen.
                    mapping = renumber_map(old, new)
                    gone = [kb for kb, v in mapping.items() if v is None and references_to(self.input.doc, old, kb)]
                    self._follow_geometry(old, new, keep_gone=True)
                    if since and self.last_follow_notes:
                        self.last_follow_notes = [self.last_follow_notes[0] + since] + self.last_follow_notes[1:]
                    if gone:
                        names = ", ".join(body_title(old, kb) for kb in gone[:4]) + (" …" if len(gone) > 4 else "")
                        self.last_follow_notes.append(
                            f"the lines that name {names} have not been changed, since "
                            f"{'it is' if len(gone) == 1 else 'they are'} no longer there (or "
                            f"{'has' if len(gone) == 1 else 'have'} another label): check them")
        finally:
            self._group = 0
        self._update_actions()
        return changed

    def _on_view_pick(self, kb: int) -> None:
        """Clic en un cuerpo del corte o de la vista 3D. Si lo que se veía era una vista previa, se quita y se elige
        el mismo cuerpo en la geometría de verdad (el que aún no existe, nada). Escribiendo a mano, la vista previa se
        queda (lo que se ve es el texto escrito) y no se elige nada."""
        if self.complex.manual:
            return
        if self._preview_session is not None:
            mapping = self.complex.preview_body_map()
            kb = (mapping or {}).get(kb) or 0
            self.complex.drop_preview()
        self.select_body(kb)

    def set_view_mode(self, mode: str) -> None:
        """«2d», «3d» o «split» (el corte y la vista 3D lado a lado)."""
        self._abort_drags()  # un arrastre en el corte no puede seguir si el corte se oculta
        if mode not in ("2d", "3d", "split"):
            mode = "split"
        self.view_mode = mode
        self.view.setVisible(mode in ("2d", "split"))
        self.view3d.setVisible(mode in ("3d", "split"))
        self.mode_actions[mode].setChecked(True)
        if mode == "split":
            self.splitter.setSizes([10000, 10000])
        QTimer.singleShot(0, self._refit_after_mode)

    def _refit_after_mode(self) -> None:
        # F2, F3 y F4 no pierden el zoom ni la cámara: solo se encuadra la vista que aún no se había encuadrado
        # a la vista (p. ej. la 3D, si el fichero se abrió con ella oculta).
        if self.session is not None and self.session.ok:
            if self.view.isVisible() and not self.view.fitted:
                self.view.fit()
            if self.view3d.isVisible() and not self.view3d.fitted:
                self.view3d.fit()

    def fit_views(self) -> None:
        if self.view.isVisible():
            self.view.fit()
        if self.view3d.isVisible():
            self.view3d.fit()

    def _sync_slice_plane_3d(self) -> None:
        self.view3d.set_slice_plane(self.view.plane if self.act_slice_in_3d.isChecked() else None)

    def _toggle_slice_in_3d(self, on: bool) -> None:
        self.view3d.show_slice_plane = on
        self._sync_slice_plane_3d()

    def _on_render_time_2d(self, t: float) -> None:
        self._render_2d = f"slice: {1000 * t:.0f} ms"
        self._show_render_info()

    def _on_render_info_3d(self, text: str) -> None:
        self._render_3d = text
        self._show_render_info()

    def _show_render_info(self) -> None:
        parts = [x for x in (self._render_2d if self.view.isVisible() else "",
                             self._render_3d if self.view3d.isVisible() else "") if x]
        self.render_label.setText("   ·   ".join(parts))

    def _on_context_menu_3d(self, global_pos, info) -> None:
        """Menú contextual de la vista 3D: fuente, visibilidad, corte 2D y cámara."""
        if self.complex.manual:  # escribiendo a mano: solo la cámara (lo que se ve es el texto sin aplicar)
            menu = QMenu(self)
            menu.addAction("Fit view", self.view3d.fit)
            self._exec_menu(menu, global_pos)
            return
        if self._preview_session is not None:  # lo que se veía era una vista previa: se quita y se mira otra vez
            self.complex.drop_preview()
            lp = self.view3d.canvas.mapFromGlobal(global_pos)
            info = self.view3d.pick(lp.x(), lp.y())
        menu = QMenu(self)
        v3 = self.view3d
        geo = self.session.geo if self.session is not None and self.session.ok else None
        if info is None or geo is None:
            menu.addAction("Fit view", v3.fit)
            if v3.hidden_bodies or v3.material_visibility:
                menu.addAction("Show all bodies", v3.show_all)
            self._exec_menu(menu, global_pos)
            return
        kb = int(info["body"])
        p = [se.clean(float(x), 6) for x in info["point"]]
        where = f"({p[0]:g}, {p[1]:g}, {p[2]:g}) cm"
        name = body_title(geo, kb)
        mat = geo.body(kb).material
        if kb == getattr(geo, "ct_body", None):  # el material del vóxel pulsado, no la marca 9999 de la caja
            from ..pengeom.ct import voxel_at

            v = voxel_at(geo, info["point"], info.get("direction"), nudge=1e-6)
            mat = v[3] if v is not None else 0
        ctrl = self.input
        src = ctrl.doc.model.source if ctrl is not None else None
        if ctrl is not None and self._source_read() and not src.from_psf:
            if not src.radioactive:
                a = menu.addAction(f"Aim the beam here {where}")
                a.setEnabled(any(abs(x - y) > 1e-12 for x, y in zip(p, src.position)))
                a.triggered.connect(lambda: ctrl.edit("Aim the beam", lambda d: se.aim_at(d, p)))
            a = menu.addAction(f"Place the source here, on the surface {where}")
            a.triggered.connect(lambda: ctrl.edit("Place the source", lambda d: se.set_position(d, p)))
            seg = v3.tracer.segment_through(info["origin"], info["direction"], kb, float(info["t"]))
            if seg is not None and np.isfinite(seg[1]):
                mid = np.asarray(info["origin"]) + 0.5 * (seg[0] + seg[1]) * np.asarray(info["direction"])
                m = [se.clean(float(x), 6) for x in mid]
                a = menu.addAction(f"Place the source inside {name}, halfway through its thickness here "
                                   f"({m[0]:g}, {m[1]:g}, {m[2]:g})")
                a.triggered.connect(lambda: ctrl.edit("Place the source", lambda d: se.set_position(d, m)))
            if geo.body(kb).origin != "enclosure":
                self._add_source_body_actions(menu, kb)
            menu.addSeparator()
        elif ctrl is None:
            a = menu.addAction("Create a .in with the source here")
            a.triggered.connect(lambda: self._new_input_at(p))
            menu.addSeparator()
        k = self.view.plane.depth_axis
        if k is not None:
            a = menu.addAction(f"Move the 2D slice to {'xyz'[k]} = {p[k]:g} cm")
            a.triggered.connect(lambda: self._slice_through(p))
        menu.addAction("Center the 3D view here", lambda: v3.look_at(info["point"]))
        menu.addSeparator()
        menu.addAction(f"Hide {name} in 3D", lambda: v3.set_body_hidden(kb, True))
        if mat > 0:
            sub = menu.addMenu(f"Material {mat} in 3D")
            state = v3.material_visibility.get(mat, OPAQUE)
            for value, text in ((OPAQUE, "Opaque"), (TRANSLUCENT, "Translucent"), (HIDDEN, "Hidden")):
                a = sub.addAction(text)
                a.setCheckable(True)
                a.setChecked(state == value)
                a.triggered.connect(lambda checked=False, val=value: self._set_material_3d(mat, val))
        if v3.hidden_bodies or v3.material_visibility:
            menu.addAction("Show all bodies", v3.show_all)
        menu.addSeparator()
        a = menu.addAction(f"Select {name}")
        a.triggered.connect(lambda: self.select_body(kb))
        self._add_detector_actions(menu, kb)
        # Para añadir un cuerpo se toma el punto medio del tramo del rayo dentro del cuerpo pulsado.
        seg = v3.tracer.segment_through(info["origin"], info["direction"], kb, float(info["t"]))
        inner = info["point"]
        if seg is not None and np.isfinite(seg[1]):
            inner = np.asarray(info["origin"]) + 0.5 * (seg[0] + seg[1]) * np.asarray(info["direction"])
        face = None
        if int(info.get("surface", 0)) > 0:  # cara pulsada (no la de un plano de corte)
            face = ge.face_from_normal(v3.tracer.normal(int(info["surface"]), np.asarray(info["point"]),
                                                        np.asarray(info["direction"])))
        self._add_edit_actions(menu, kb, np.asarray(inner, dtype=float), face=face)
        self._exec_menu(menu, global_pos)

    def _set_material_3d(self, mat: int, value: int) -> None:
        vis = dict(self.view3d.material_visibility)
        if value == OPAQUE:
            vis.pop(mat, None)
        else:
            vis[mat] = value
        self.view3d.set_material_visibility(vis)

    def _slice_through(self, point) -> None:
        k = self.view.plane.depth_axis
        if k is None:
            return
        if not self.view.isVisible():
            self.set_view_mode("split")
        self.view.set_depth(float(point[k]))
        self._sync_depth_widgets()
        self._sync_slice_plane_3d()

    # -- vista ---------------------------------------------------------------------
    def set_plane(self, name: str) -> None:
        self.view.set_plane(name)
        self._sync_depth_widgets()
        self._sync_slice_plane_3d()

    def set_color_mode(self, mode: str) -> None:
        self.view.set_color_mode(mode)
        self.view3d.set_color_mode(mode)
        if self.session is not None and self.session.ok:
            self.tree.set_geometry(self.session.geo, mode, self.material_colors)

    # -- colores de los materiales (se recuerdan por geometría) -------------------------
    def _colors_key(self, session) -> str | None:
        """Clave de los colores de una geometría (su sesión o su ruta)."""
        from .settings import colors_key

        return colors_key(session)

    def _load_colors(self, session) -> dict[int, str]:
        """Los colores por defecto con los que ha elegido el usuario encima (``settings.saved_material_colors``)."""
        from .settings import saved_material_colors

        return saved_material_colors(session, self.settings)

    def _on_colors_changed(self, colors: dict) -> None:
        self.material_colors = dict(colors)
        key = self._colors_key(self.session)
        if key is not None:
            if colors and colors != self._default_colors(self.session):
                self.settings.setValue(key, json.dumps({str(k): v for k, v in colors.items()}))
            else:
                self.settings.remove(key)
        self.view.set_material_colors(self.material_colors)
        self.view3d.set_material_colors(self.material_colors)
        if self.session is not None and self.session.ok:
            self.tree.set_geometry(self.session.geo, self.view.color_mode, self.material_colors)

    def _sync_depth_widgets(self) -> None:
        self._syncing = True
        try:
            k = self.view.plane.depth_axis
            self.depth_label.setText(f"  {'xyz'[k] if k is not None else 'd'} = ")
            lo, hi = self.view.depth_range()
            d = self.view.plane.depth
            span = hi - lo
            self.depth_spin.setSingleStep(max(span / 100, 1e-9) if math.isfinite(span) else 1.0)
            if math.isfinite(d):
                self.depth_spin.setValue(d)
            f = (d - lo) / span if span > 0 else math.nan
            if math.isfinite(f):  # un corte fuera del intervalo, en su extremo
                self.depth_slider.setValue(round(1000 * min(max(f, 0.0), 1.0)))
            for n, a in self.plane_actions.items():
                a.setChecked(n == self.view.plane.name)
        finally:
            self._syncing = False

    def _on_depth_spin(self, value: float) -> None:
        if self._syncing:
            return
        self.view.set_depth(value)
        self._sync_depth_widgets()

    def _on_depth_slider(self, pos: int) -> None:
        if self._syncing:
            return
        lo, hi = self.view.depth_range()
        self.view.set_depth(lo + (hi - lo) * pos / 1000.0)
        self._syncing = True
        self.depth_spin.setValue(self.view.plane.depth)
        self._syncing = False

    # -- selección -----------------------------------------------------------------
    def select_body(self, kb: int) -> None:
        if self.session is None:
            return
        kb = kb or None
        if not self.session.ok:
            kb = None  # geometría con errores (p. ej. por un PARINP): nada seleccionado ni en los paneles
        elif kb is not None and not 1 <= kb <= self.session.geo.nbodys:
            # p. ej. una línea del .in escrita para otra versión de la geometría (DSMAX 9 con 3 cuerpos)
            self.statusBar().showMessage(f"The geometry has no body number {kb}.", 8000)
            kb = None
        self.view.set_selected(kb)
        self.view3d.set_selected(kb)
        self._update_module_handle(kb)
        self.geo_panel.show_body(kb)
        can_edit = self._can_edit() and bool(kb)
        self.act_delete_body.setEnabled(can_edit)
        self.act_duplicate.setEnabled(can_edit)
        self.act_wrap.setEnabled(can_edit)
        self.tree.select_body(kb)
        self.props.show_body(self.session, kb)
        if kb:
            b = self.session.geo.body(kb)
            el = b.element
            if el is not None and b.document is self.session.doc:
                end = el.terminator_line if el.terminator_line is not None else el.last_line
                self.source.highlight(el.first_line, end)
            else:
                self.source.highlight(None, None)
        else:
            self.source.highlight(None, None)
        if self.complex.active:
            self.complex.follow_body(kb)

    def _goto_line(self, file, line: int) -> None:
        if self.input is not None and file is not None and (_same_path(file, self.input.doc.path)
                                                             or file == self.input.doc.path):
            self.dock_input.raise_()
            self.input_text.highlight(line, line)
            return
        if self.input is not None and file is None and self.input.doc.path is None:
            self.dock_input.raise_()
            self.input_text.highlight(line, line)
            return
        self.dock_source.raise_()
        self.source.highlight(line, line, file)

    def _update_material_names(self) -> None:
        """«agua.mat · Water, liquid (PENELOPE 278)» para cada número de material."""
        names: dict[int, str] = {}
        if self.input is not None:
            s = self.session
            geo = s.geo if s is not None and s.ok else None
            folder = self.input.folder or (s.path.parent if s is not None else None)
            for r in materials_table(self.input.doc, geo, folder):
                if r.declared:
                    names[r.number] = r.fname + (f" · {r.display_name}" if r.display_name else "")
        self.material_names = names
        self.tree.set_material_names(names)
        self.props.material_names = names

    def _on_cursor(self, info) -> None:
        if not info:
            self.coord_label.setText("")
            self.body_label.setText("")
            return
        p = info["point"]
        self.coord_label.setText(f"x = {p[0]:.6g}   y = {p[1]:.6g}   z = {p[2]:.6g} cm" + self._overlay_text(p))
        kb, mat = info["body"], info["mat"]
        geo = (self._preview_session or self.session).geo  # lo que se ve (también una vista previa)
        if kb > geo.nbodys:
            self.body_label.setText("Outside the enclosure")
        else:
            txt = body_title(geo, kb)
            if getattr(geo, "ct", None) is not None and kb == geo.ct_body:
                self.body_label.setText(f"{txt}   ·   {self._voxel_text(geo, p, info.get('direction'))}")
                return
            if not mat:
                what = "0 (void)"
            else:
                what = f"{mat}" + (f" ({self.material_names[mat]})" if mat in self.material_names else "")
            self.body_label.setText(f"{txt}   ·   material {what}")

    def _overlay_text(self, point) -> str:
        """«   ·   Dosis 1,23 µGy ± 2 %» del mapa de resultados que se ve sobre el corte, en ese punto."""
        ov = getattr(self.view, "results_overlay", None)
        if ov is None:
            return ""
        try:
            v, e = ov.sample_with_error(point)
        except ValueError:
            return ""
        if not np.isfinite(v):
            return ""
        rel = f" ± {100 * e / abs(v):.2g}%" if v and np.isfinite(e) and e > 0 else ""
        return f"   ·   {ov.quantity or 'value'} {v * ov.unit_factor:.4g} {ov.unit}{rel}"

    def _voxel_text(self, geo, point, direction=None) -> str:
        """«vóxel (12, 40, 7) · material 3 (Pulmón) · 0,26 g/cm³» del punto del CT.

        ``direction``: la del rayo (vista 3D: el punto está en la cara del vóxel visible) o la normal del corte.
        """
        from ..pengeom.ct import voxel_at

        v = voxel_at(geo, point, direction, nudge=1e-6 if direction is not None else 0.0)
        if v is None:
            return "outside the CT box"
        i, j, k, m, rho = v
        name = f" ({self.material_names[m]})" if m in self.material_names else ""
        what = "0 (void)" if m == 0 else f"{m}{name}"
        dens = f"{rho:.4g}"
        return f"voxel ({i + 1}, {j + 1}, {k + 1})   ·   material {what}   ·   {dens} g/cm³"

    def about(self) -> None:
        QMessageBox.about(self, "About ARGUS",
                          f"<h3>ARGUS {__version__}</h3>"
                          "<p>Advanced Radiation Geometry &amp; User-interface System.</p>"
                          "<p>Viewer and builder of PENGEOM geometries and penhmain input files (PENELOPE). Reading "
                          "and location reproduce PENGEOM 2024 and the penhmain 2025 reader, and are verified against "
                          "them.</p>")

    def closeEvent(self, e) -> None:
        if not self.maybe_save_all():
            e.ignore()
            return
        if not self._confirm_runs_on_close():
            e.ignore()
            return
        self.save_session()
        self.settings.setValue("window/geometry", self.saveGeometry())
        self.settings.setValue("view/mode", self.view_mode)
        rw = getattr(self, "_results_window", None)
        if rw is not None:
            rw.close()
            rw.shutdown()
        from ..penhan.cascade import cancel_all

        cancel_all()  # las cascadas a medias se terminan la próxima vez («Simular…» en su vista)
        self.view.shutdown()
        self.view3d.shutdown()
        super().closeEvent(e)

    def changeEvent(self, e) -> None:
        super().changeEvent(e)
        if e.type() == e.Type.ActivationChange and self.isActiveWindow():
            self._notice_external_changes()

    def _notice_external_changes(self) -> None:
        """Al volver a la ventana: si otro programa ha cambiado el .in o el .geo abiertos, se dice (una vez por
        cambio). Al guardar, se preguntará antes de sobrescribirlo (``_save_files``)."""
        for ctrl in (self.input, self.geo_ctrl):
            if ctrl is None or ctrl.path is None:
                continue
            try:
                st = os.stat(ctrl.path)
            except OSError:
                continue
            seen = (st.st_mtime_ns, st.st_size)
            if getattr(ctrl, "_noticed", None) == seen or not ctrl.changed_on_disk():
                continue
            ctrl._noticed = seen
            self.statusBar().showMessage(f"“{ctrl.name}” has changed on disk (another program has modified it). "
                                         "Reload (F5) opens that version; when saving, ARGUS will ask before "
                                         "overwriting it.", 15000)

    _shown = False  # la ventana ya se ha mostrado una vez

    def showEvent(self, e) -> None:
        super().showEvent(e)
        # Solo la primera vez (entonces las vistas ya tienen su tamaño): al restaurar la ventana minimizada no se
        # reencuadra, se perderían el zoom y la cámara.
        if not self._shown and not e.spontaneous():
            self._shown = True
            QTimer.singleShot(0, self.fit_views)
