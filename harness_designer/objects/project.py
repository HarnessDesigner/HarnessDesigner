# © 2025-2026 Kevin G. Schlosser

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtWidgets
import threading
import time
import weakref as _weakref

from . import ObjectBase as _ObjectBase
from . import boot as _boot
from . import bundle as _bundle
from . import bundle_layout as _bundle_layout
from . import circuit as _circuit
from . import cover as _cover
from . import cavity as _cavity
from . import cpa_lock as _cpa_lock
from . import housing as _housing
from . import note as _note
from . import project_model as _project_model
from . import seal as _seal
from . import splice as _splice
from . import terminal as _terminal
from . import tpa_lock as _tpa_lock
from . import transition as _transition
from . import wire as _wire
from . import cable as _cable
from . import wire_layout as _wire_layout
from . import wire_marker as _wire_marker
from . import wire_service_loop as _wire_service_loop
from .. import config as _config
from .. import utils as _utils
from .. import logger as _logger
from .. import task_threads as _task_threads
from ..gl import vbo as _vbo_handler
from .. import check_types as _check_types
from ..database import id_generator as _id_generator
from ..crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ..database.project_db import pjt_bases as _pjt_bases
    from .. import ui as _ui
    from ..database.project_db import project as _project
    from ..database.global_db import model3d as _model3d


Config = _config.Config.project

# Projects created in this run whose plugin list has not been started yet (see Project.resolve_project_id / __init__).
_new_project_ids: set[int] = set()

# how often, at most, a loader thread stops to move the progress bar
_PROGRESS_INTERVAL = 0.05


class _LoadProgress:
    """What has been built of a project that is loading, shown on the progress bar. Used by every loader thread."""

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", total: int):
        self.count = 0

        self._mainframe = mainframe
        self._total = total
        self._shown_at = 0.0
        self._lock = threading.Lock()

    @_check_types.do
    def step(self, label: str) -> None:
        """One more *label* object is about to be built."""
        with self._lock:
            self.count += 1
            value = min(self.count, self._total - 1)
            now = time.monotonic()
            # the bar is the main thread's: a loader only stops for it a few times a second
            show = now - self._shown_at >= _PROGRESS_INTERVAL

            if show:
                self._shown_at = now

        if show:
            _task_threads.run_on_main(self._mainframe.set_progress, value, f'Loading {label}...')


@_check_types.do
def _load_tables(mainframe: "_ui.MainFrame", progress: _LoadProgress, tables: tuple) -> None:
    """Build the objects of *tables*, one table after the other. Runs on a loader thread.

    The object browser is filled by ``mainframe.add_object``, which every wrapper's constructor calls itself.
    """
    for rows, label, obj_cls, container in tables:
        for db_obj in rows:
            progress.step(label)

            container[db_obj.db_id] = obj_cls(mainframe, db_obj, project_load=True)

            _logger.info(f'{label} Loaded - db_id: {db_obj.db_id}')


@_check_types.do
def _load_side_by_side(mainframe: "_ui.MainFrame", progress: _LoadProgress, *lanes: tuple) -> None:
    """Build each lane (tables that are built in order) on a loader thread of its own, and wait for all of them."""
    tasks = [_task_threads.submit(_load_tables, mainframe, progress, lane, estimate=1.0, gl=True)
             for lane in lanes if any(rows for rows, *_ in lane)]

    # all of them, also when one fails: nothing may still be building when the load unwinds
    for task in tasks:
        task.wait()

    for task in tasks:
        if task.error is not None:
            raise task.error


@_check_types.do
def _link_junction_board_points(project: "Project") -> None:
    """Make every wire service loop and splice share its peg-board end points with the wires on its two sides.

    A wire is linked to a loop or a splice by a shared point id (the rope pull finds what a pull on a wire's end moves through the
    point ids on the board, as the sibling graph does through the 3D ones). A loop or a splice made before the board points were
    shared has two board points of its own, apart from the ends of the wires beside it: pulled on from one side, the wire there
    came away from it, and what was past it (the rest of a conductor, say) did not follow, so the wires added up to more than the
    length they have in 3D. The loop or splice takes the board end points of the wires on its sides, which is where the wires are:
    the wire that starts at its start point gives it that board point, the wire that ends at its stop point gives it that one.

    A junction with no wire (or more than one) on a side, or a wire without board end points, is left as it is. Runs before the
    loops and the splices are built: they read their board position when they are made.
    """
    ptables = project.ptables
    ends: dict[bytes, list[bytes]] = {}

    for start3d, stop3d, start_board, stop_board in ptables.pjt_wires_table.select(
            'start_point3d_id', 'stop_point3d_id', 'start_point_pegboard_id', 'stop_point_pegboard_id'):
        if start_board is None or stop_board is None:
            continue

        ends.setdefault(start3d, []).append(start_board)
        ends.setdefault(stop3d, []).append(stop_board)

    for table in (ptables.pjt_wire_service_loops_table, ptables.pjt_splices_table):
        for row in table:
            current = table.select('start_point_pegboard_id', 'stop_point_pegboard_id', id=row.db_id)[0]
            start_boards = ends.get(row.start_position3d_id, [])
            stop_boards = ends.get(row.stop_position3d_id, [])

            if len(start_boards) == 1 and start_boards[0] != current[0]:
                row.start_position_pegboard_id = start_boards[0]

            if len(stop_boards) == 1 and stop_boards[0] != current[1]:
                row.stop_position_pegboard_id = stop_boards[0]


@_check_types.do
def _reconcile_wire_sibling_graph(project: "Project") -> None:
    """Rebuild the in-memory sibling graph (Wire <-> Terminal/Splice/
    WireServiceLoop) from persisted point-id matches.

    set_sibling/add_wire/set_siblings only ever build weakref bookkeeping
    in memory -- nothing about the graph itself is a DB column (a wire's
    own start/stop point ids already encode it; see
    objects.wire.Wire.set_sibling) -- so a freshly reloaded project has
    none of it until this runs once, after every Terminal/Wire/
    WireServiceLoop/Splice for the project already exists (see
    Project.load_project's own load order, which loads Splice last of
    the four for exactly this reason).

    Reaches directly into each object's own sibling-tracking attributes
    (_wire_refs, _start_sibling_ref, etc.) rather than through add_wire()/
    set_siblings() themselves -- those also perform the DB-mutation side
    of a *fresh* attach (routing waypoints, cross-section checks) that a
    reload must never redo; only the in-memory bookkeeping needs
    rebuilding here, from geometry already persisted.
    """
    for wire in project.wires:
        start_id = wire.db_obj.start_position3d_id
        stop_id = wire.db_obj.stop_position3d_id

        for terminal in project.terminals:
            attach_id = terminal.db_obj.attach_position3d_id_raw
            if attach_id is None:
                continue
            if attach_id == start_id:
                wire.set_sibling(terminal, wire.obj3d.start_position)
                terminal._wire_refs.append(_weakref.ref(wire))  # NOQA
            if attach_id == stop_id:
                wire.set_sibling(terminal, wire.obj3d.stop_position)
                terminal._wire_refs.append(_weakref.ref(wire))  # NOQA

        for splice in project.splices:
            sdb = splice.db_obj
            if sdb.start_position3d_id == start_id:
                wire.set_sibling(splice, wire.obj3d.start_position)
                splice._start_sibling_ref = _weakref.ref(wire)  # NOQA
            if sdb.start_position3d_id == stop_id:
                wire.set_sibling(splice, wire.obj3d.stop_position)
                splice._start_sibling_ref = _weakref.ref(wire)  # NOQA
            if sdb.stop_position3d_id == start_id:
                wire.set_sibling(splice, wire.obj3d.start_position)
                splice._stop_sibling_ref = _weakref.ref(wire)  # NOQA
            if sdb.stop_position3d_id == stop_id:
                wire.set_sibling(splice, wire.obj3d.stop_position)
                splice._stop_sibling_ref = _weakref.ref(wire)  # NOQA
            if sdb.branch_position3d_id == start_id:
                wire.set_sibling(splice, wire.obj3d.start_position)
                splice._branch_wire_refs.append(_weakref.ref(wire))  # NOQA
            if sdb.branch_position3d_id == stop_id:
                wire.set_sibling(splice, wire.obj3d.stop_position)
                splice._branch_wire_refs.append(_weakref.ref(wire))  # NOQA

        for loop in project.wire_service_loops:
            ldb = loop.db_obj
            if ldb.start_position3d_id == start_id:
                wire.set_sibling(loop, wire.obj3d.start_position)
                loop._start_sibling_ref = _weakref.ref(wire)  # NOQA
            if ldb.start_position3d_id == stop_id:
                wire.set_sibling(loop, wire.obj3d.stop_position)
                loop._start_sibling_ref = _weakref.ref(wire)  # NOQA
            if ldb.stop_position3d_id == start_id:
                wire.set_sibling(loop, wire.obj3d.start_position)
                loop._stop_sibling_ref = _weakref.ref(wire)  # NOQA
            if ldb.stop_position3d_id == stop_id:
                wire.set_sibling(loop, wire.obj3d.stop_position)
                loop._stop_sibling_ref = _weakref.ref(wire)  # NOQA

        # A lead of a cable's conductor ends, at the split plane, on that conductor (the junction between the conductor's leads).
        conductor_id = wire.db_obj.cable_conductor_id
        if conductor_id is not None:
            conductor_db = project.ptables.pjt_cable_conductors_table[conductor_id]
            cable = project.get_cable(conductor_db.cable_id)

            if cable is not None:
                node = cable.conductor_object(conductor_db)

                if conductor_db.start_split_point3d_id == stop_id:
                    wire.set_sibling(node, wire.obj3d.stop_position)
                    node.set_lead(True, wire)
                elif conductor_db.stop_split_point3d_id == stop_id:
                    wire.set_sibling(node, wire.obj3d.stop_position)
                    node.set_lead(False, wire)

    # the object browser lists each cable's leads, which are linked only now
    for cable in project.cables:
        cable.refresh_browser()

    # a conductor whose two leads both end on a terminal or splice is drawn in the schematic, on the path it stored (not routed anew)
    for cable in project.cables:
        for node in cable.conductor_objects:
            node.refresh_schematic(False)


@_check_types.do
def _register_connected_wires_in_schematic(project: "Project") -> None:
    """Register every already-fully-connected wire with the schematic
    canvas, once :func:`_reconcile_wire_sibling_graph` above has rebuilt
    the sibling graph -- ``mainframe.add_object`` (called unconditionally
    from every ``Wire.__init__``, including during this same load, well
    before the reconciliation above runs) fans out to
    ``gl.canvas_schematic.canvas.Canvas.add_object``, which skips
    registering a wire that isn't fully connected yet (see
    ``wire_routing.reroute.on_wire_attached``'s own
    docstring) -- during a reload every wire's sibling refs are still
    unset at that point, so every wire gets skipped there regardless of
    its real, persisted connection state. This is the catch-up pass.

    Deliberately does not re-route: each wire's 2D path is already
    persisted (``on_wire_attached`` only ever needs to run once, at the
    moment a fresh attach genuinely completes the connection for the
    first time) -- only the canvas registration needs to catch up here.
    """
    editor2d = project.mainframe.editor2d
    for wire in project.wires:
        if wire.is_connected:
            editor2d.add_object(wire)


@_check_types.do
def _reconcile_bundle_sibling_graph(project: "Project") -> None:
    """Rebuild the in-memory sibling graph (Bundle <-> Transition) from
    persisted point-id matches, mirroring _reconcile_wire_sibling_graph
    above -- see objects.bundle.Bundle.set_sibling and
    objects.transition.Transition.add_bundle for why none of this is a
    DB column needing no reconciliation in the first place.

    Reaches directly into Transition._bundle_refs rather than through
    add_bundle() itself -- that call also performs the DB-mutation side
    of a *fresh* attach (nothing here, today, but see add_bundle's own
    docstring), which a reload must never redo; only the in-memory
    bookkeeping needs rebuilding here, from geometry already persisted.
    """
    for bundle in project.bundles:
        bdb = bundle.db_obj
        start_id = bdb.start_position3d_id
        stop_id = bdb.stop_position3d_id

        for transition in project.transitions:
            for branch_id in range(1, 7):
                branch = transition.db_obj.branch_in_slot(branch_id)
                if branch is None:
                    continue

                branch_point_id = branch.position3d_id
                if branch_point_id == start_id:
                    bundle.set_sibling(transition, bundle.obj3d.start_position)
                    transition._bundle_refs[branch_id] = _weakref.ref(bundle)  # NOQA
                if branch_point_id == stop_id:
                    bundle.set_sibling(transition, bundle.obj3d.stop_position)
                    transition._bundle_refs[branch_id] = _weakref.ref(bundle)  # NOQA


@capturable(severity=2)
class Project:
    """Represent a project in :mod:`harness_designer.objects.project`.

    UNKNOWN details are inferred from the class name and surrounding code.

    No ``ObjectBase`` ancestor to inherit severity from (this is the
    top-level in-memory container, not a scene object) -- severity is
    given explicitly, same as ``ObjectBase`` itself does for every scene
    object's hierarchy.
    """
    __dump_schema__ = (
        Attr('project_id', severity=2),
        Attr('project_name', severity=2),
        Attr('db_obj', severity=2),
        Attr('_model', severity=2),
        Attr('_boots', severity=2),
        Attr('_bundles', severity=2),
        Attr('_bundle_layouts', severity=2),
        Attr('_covers', severity=2),
        Attr('_cpa_locks', severity=2),
        Attr('_housings', severity=2),
        Attr('_notes', severity=2),
        Attr('_seals', severity=2),
        Attr('_splices', severity=2),
        Attr('_terminals', severity=2),
        Attr('_tpa_locks', severity=2),
        Attr('_transitions', severity=2),
        Attr('_wires', severity=2),
        Attr('_cables', severity=2),
        Attr('_wire_markers', severity=2),
        Attr('_wire_service_loops', severity=2),
        Attr('_wire_layouts', severity=2),
        Attr('_circuits', severity=2),
        Attr('_cavities', severity=2),
        Attr('_obj_count', severity=1),
    )

    @_check_types.do
    def _set_model(self, model3d: "_model3d.Model3D") -> None:
        uuid = model3d.uuid
        project_obj = self.mainframe.project_db.projects_table[self.project_id]

        with self.mainframe.editor3d.context:
            if uuid in _vbo_handler.PooledVBOHandler:
                vbo = _vbo_handler.PooledVBOHandler(uuid)
            else:
                v_count = model3d.vertex_count
                obb = model3d.obb
                aabb = model3d.aabb
                data_path = model3d.data_path
                packed = _utils.load_hdm(data_path)

                angle = model3d.angle3d
                packed @= angle
                aabb @= angle
                obb @= angle

                vbo = _vbo_handler.PooledVBOHandler(uuid, packed, v_count, aabb, obb)

        self._model = _project_model.ProjectModel(self.mainframe, project_obj, vbo)

    @_check_types.do
    def set_project_model(self, path: str, color_id: bytes) -> None:
        """Make the 3D model file at *path*, drawn in the color *color_id*,
        this project's own model -- replacing the current one, if any.

        Same load path a project takes when it opens (see ``__init__``):
        the model is converted on first use and :meth:`_set_model` builds
        the object once it is ready (immediately, if it already was).
        """
        project_obj = self.mainframe.project_db.projects_table[self.project_id]

        model = self.gtables.models3d_table.insert(path)
        if model is None:
            return

        old_model = self._model
        self._model = None

        if old_model is not None:
            old_model.delete()

        project_obj.color_id = color_id
        project_obj.model_id = model.db_id

        model.load('project', self.project_id, self._set_model)

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", db_obj: "_project.Project", project_name: str, project_id: int):
        """Initialise the :class:`Project` instance.

        UNKNOWN details are inferred from the callable name and signature.

        :param mainframe: Main application frame.
        :type mainframe: :class:`_ui.MainFrame`
        :param db_obj: Database-backed object.
        :type db_obj: :class:`_project.Project`
        :param project_name: Value for ``project_name``.
        :type project_name: str
        :param project_id: Identifier for the project.
        :type project_id: int
        """

        _logger.info(f'project loading - db_id: {project_id}, name: {project_name}')
        self.db_obj = db_obj

        self.mainframe = mainframe
        self.gtables = mainframe.global_db
        self.connector = mainframe.db_connector
        self.project_id = project_id
        self.project_name = project_name
        self.ptables = ptables = mainframe.project_db
        ptables.load(project_id)
        mainframe.object_browser.reset()

        # A project that was just created lists every installed plugin; the user edits the list afterwards.
        if project_id in _new_project_ids:
            _new_project_ids.discard(project_id)

            from ..handlers import project_plugins_handler as _project_plugins_handler  # NOQA -- avoid a cycle at import time

            _project_plugins_handler.list_installed(ptables, mainframe.plugin_host.manager)

        project_obj = mainframe.project_db.projects_table[project_id]
        model = project_obj.model
        self._model = None

        if model is not None:
            model.load('project', project_id, self._set_model)

        from ..database.project_db.cleanup import ProjectCleanup

        self.cleanup = ProjectCleanup(self)

        self._boots = {}
        self._bundles = {}
        self._bundle_layouts = {}
        self._covers = {}
        self._cpa_locks = {}
        self._housings = {}
        self._notes = {}
        self._seals = {}
        self._splices = {}
        self._terminals = {}
        self._tpa_locks = {}
        self._transitions = {}
        self._wires = {}
        self._cables = {}
        self._wire_markers = {}
        self._wire_service_loops = {}
        self._wire_layouts = {}
        self._circuits = {}
        self._cavities = {}

        self._obj_count = mainframe.project_db.projects_table.get_object_count(project_id)

        mainframe.start_progress('Loading Project...', self._obj_count)

        # Every state an object might reflexively read via mainframe.project
        # during its own construction below (db_obj, ptables, the container
        # dicts) is already set at this point -- assign it now, before any
        # object loads, instead of waiting for this constructor to return.
        # Objects loaded further down (e.g. Wire, which reads
        # mainframe.project in its constructor) run inside
        # this same call stack, and mainframe.project's getter re-enters
        # _open_project() -- re-showing the open-project dialog -- for as
        # long as it's still None.
        mainframe.project = self

        # Frame the three editors from the bounds stored when this project
        # was last unloaded, so the camera is already in place while the
        # objects load. Each waits inside until its tab is actually shown,
        # since a tab that isn't selected has no real size to fit against.
        # A view with nothing stored yet (first load since bounds were
        # added, or an empty project) is framed from what actually loaded
        # instead -- see the end of this method.
        # Back after MainFrame.unload() deleted the previous project's.
        mainframe.editor3d.editor.create_focal_target()

        # The load below pumps the event loop, so the user can navigate the
        # views while it runs. Any button press / wheel turn from here on
        # makes the fit-to-project framing leave their camera alone.
        mainframe.editor3d.editor.clear_user_input()
        mainframe.editor2d.editor.clear_user_input()
        mainframe.editor_pegboard.editor.clear_user_input()

        bounds_3d = db_obj.bounds_3d
        schematic_bounds = db_obj.bounds_schematic
        pegboard_bounds = db_obj.bounds_pegboard

        if bounds_3d is not None:
            mainframe.editor3d.editor.request_fit_all(bounds_3d)

        if schematic_bounds is not None:
            mainframe.editor2d.editor.request_fit_all(schematic_bounds)

        if pegboard_bounds is not None:
            mainframe.editor_pegboard.editor.request_fit_all(pegboard_bounds)

        start_time = time.time()

        with mainframe.loading_project():
            # The objects are built on a loader thread. This thread keeps running the event loop meanwhile, so the window paints
            # and the views can be looked around; editing is locked until the load is over (see MainFrame.loading_project).
            task = _task_threads.submit(self._build_objects, estimate=5.0, gl=True)
            task.wait(user_input=True)

            if task.error is not None:
                raise task.error

            self._finish_load(task.result, start_time, bounds_3d, schematic_bounds, pegboard_bounds)

    @_check_types.do
    def _build_objects(self) -> int:
        """Build the project's objects. Runs on a loader thread, which hands the types that do not depend on each other to
        loader threads of their own and waits for them at the points where something does depend on them.

        :returns: How many were built.
        """
        # Nothing is reconciled while the objects load (see WireSlackHandler.loading).
        from ..handlers import wire_slack_handler as _wire_slack_handler  # NOQA -- avoid a cycle at import time

        mainframe = self.mainframe
        ptables = self.ptables
        progress = _LoadProgress(mainframe, self._obj_count)

        # one table: its rows (read here), its name, what is built from a row, and where that is kept
        notes = (list(ptables.pjt_notes_table), 'Note', _note.Note, self._notes)
        circuits = (list(ptables.pjt_circuits_table), 'Circuit', _circuit.Circuit, self._circuits)
        cavities = (list(ptables.pjt_cavities_table), 'Cavity', _cavity.Cavity, self._cavities)
        housings = (list(ptables.pjt_housings_table), 'Housing', _housing.Housing, self._housings)
        covers = (list(ptables.pjt_covers_table), 'Cover', _cover.Cover, self._covers)
        cpa_locks = (list(ptables.pjt_cpa_locks_table), 'CPA Lock', _cpa_lock.CPALock, self._cpa_locks)
        tpa_locks = (list(ptables.pjt_tpa_locks_table), 'TPA Lock', _tpa_lock.TPALock, self._tpa_locks)
        boots = (list(ptables.pjt_boots_table), 'Boot', _boot.Boot, self._boots)
        terminals = (list(ptables.pjt_terminals_table), 'Terminal', _terminal.Terminal, self._terminals)
        seals = (list(ptables.pjt_seals_table), 'Seal', _seal.Seal, self._seals)
        wires = (list(ptables.pjt_wires_table), 'Wire', _wire.Wire, self._wires)
        cables = (list(ptables.pjt_cables_table), 'Cable', _cable.Cable, self._cables)
        loops = (list(ptables.pjt_wire_service_loops_table), 'Wire Service Loop',
                 _wire_service_loop.WireServiceLoop, self._wire_service_loops)
        markers = (list(ptables.pjt_wire_markers_table), 'Wire Marker', _wire_marker.WireMarker, self._wire_markers)
        wire_layouts = (list(ptables.pjt_wire_layouts_table), 'Wire Layout', _wire_layout.WireLayout, self._wire_layouts)
        splices = (list(ptables.pjt_splices_table), 'Splice', _splice.Splice, self._splices)
        bundles = (list(ptables.pjt_bundles_table), 'Bundle', _bundle.Bundle, self._bundles)
        bundle_layouts = (list(ptables.pjt_bundle_layouts_table), 'Bundle Layout',
                          _bundle_layout.BundleLayout, self._bundle_layouts)
        transitions = (list(ptables.pjt_transitions_table), 'Transition', _transition.Transition, self._transitions)

        with _wire_slack_handler.WireSlackHandler.loading():
            # Cavities before their housings: a housing whose model is already cached matches its surfaces to its cavities
            # while it is built (match_cavity_surfaces), and a cavity not there yet would stay unclickable. Terminals after
            # their housings: a terminal's schematic view places itself by its housing's.
            _load_side_by_side(
                mainframe, progress,
                (cavities, housings, terminals),
                (wires, cables),
                (notes,), (circuits,), (covers,), (cpa_locks,), (tpa_locks,), (boots,), (seals,))

            # A loop's and a splice's board points are the board ends of the wires beside them (see the function); before they are built.
            _link_junction_board_points(self)

            # Alone: a service loop looks for collisions while it is built, and moves out of the way of what it finds. The
            # bundles come after it, so that it does not move out of the way of those.
            _load_side_by_side(mainframe, progress, (loops,))

            # A bundle layout reads its bundle's diameter while it is built.
            _load_side_by_side(
                mainframe, progress,
                (markers, wire_layouts, splices),
                (bundles, bundle_layouts, transitions))

            # Terminal/Wire/WireServiceLoop/Splice all exist by now -- rebuild
            # the in-memory sibling graph between them from persisted point-id
            # matches (set_sibling/add_wire's own bookkeeping is weakrefs only,
            # nothing DB-persisted -- see objects.wire.Wire.set_sibling).
            _reconcile_wire_sibling_graph(self)
            _register_connected_wires_in_schematic(self)

            # Bundle/Transition both exist by now -- rebuild the in-memory
            # sibling graph between them from persisted point-id matches
            # (see _reconcile_wire_sibling_graph above for why this is a
            # from-scratch rebuild rather than something reload can skip).
            _reconcile_bundle_sibling_graph(self)

        return progress.count

    @_check_types.do
    def _finish_load(self, count: int, start_time: float, bounds_3d: object, schematic_bounds: object,
                     pegboard_bounds: object) -> None:
        """What follows the objects, on the main thread: widgets, the camera framing and the plugin check."""
        mainframe = self.mainframe
        ptables = self.ptables

        # Concentric section widgets: one per placed row (``pjt_pegboard_
        # sections``, one per concentric), built once everything they sit
        # beside exists. Unlike a wire table there is no anchor whose own
        # peg-board view builds this, so the loader does. Not counted in
        # ``count``: it is not part of the stored object count, and the
        # canvases hold the facade (the row only keeps a weakref).
        #
        # Imported here, not at the top: the widget reaches the ``ui`` package
        # (the wire table's host), which imports this one.
        from . import pegboard_section as _pegboard_section  # NOQA -- avoid a cycle at import time

        for section_row in ptables.pjt_pegboard_sections_table:
            _pegboard_section.PegboardSection(mainframe, section_row)

        stop_time = time.time()

        duration = (stop_time - start_time)
        _logger.info('Project Load Time:', round(duration, 2), 'secs')
        mainframe.set_progress(self._obj_count, 'DONE!')

        if self._obj_count != count:
            _logger.warning(
                f'project object count inconsistant, correcting mismatch. '
                f'stored count: {self._obj_count}  actual count: {count}')

        self._obj_count = count
        self.obj_count = count

        _logger.info(f'project loaded: object count: {count}')

        # Nothing stored for a view -> frame it from the objects that just
        # loaded (see the top of this method for the stored-bounds case).
        if bounds_3d is None:
            mainframe.editor3d.editor.request_fit_all()

        if schematic_bounds is None:
            mainframe.editor2d.editor.request_fit_all()

        if pegboard_bounds is None:
            mainframe.editor_pegboard.editor.request_fit_all()

        # A pinned wire has no bends (a project saved before that rule, or after a drag that went wrong, has some): straighten them now,
        # as one write.
        from ..handlers import rope_pull_handler as _rope_pull_handler  # NOQA -- avoid a cycle at import time

        with self.gesture():
            _rope_pull_handler.straighten_pinned_leads(mainframe)

        mainframe.editor_circuit.editor.load_project(self.ptables)

        # Objects finished loading while the views may have painted only
        # part of them (or none) -- redraw every view so all of it shows.
        mainframe.editor3d.editor.Refresh()
        mainframe.editor2d.editor.Refresh()
        mainframe.editor_pegboard.editor.Refresh()

        # Plugins are helpers, so this only speaks up for a listed plugin that is marked required and is not usable.
        from ..handlers import project_plugins_handler as _project_plugins_handler  # NOQA -- avoid a cycle at import time

        missing = _project_plugins_handler.unmet(ptables, mainframe.plugin_host.manager)

        if missing:
            lines = '\n'.join(
                f'    {status.listed.name} {status.listed.version}  ({status.state.value})' for status in missing)
            QtWidgets.QMessageBox.warning(
                mainframe, 'Plugins',
                f'This project needs plugins that are not available:\n\n{lines}\n\n'
                'Turn them on in Settings > Plugins, or install them.')

    @_check_types.do
    def begin_gesture(self) -> None:
        """Open one move/rotate gesture -- see
        ``ptables.begin_gesture``/WRITE_DESIGN.md section 4.12.
        """
        self.ptables.begin_gesture()

    @_check_types.do
    def end_gesture(self) -> None:
        """Close one move/rotate gesture, flushing on the outermost close --
        see ``ptables.end_gesture``/WRITE_DESIGN.md section 4.12.

        The outermost close first writes any rope-pull drag overlay still
        open (``rope_pull_handler.finalize_drag``): every frame of a drag
        -- a peg-board drag's own, and the slack handler's reconcile for a
        3D one alike -- runs with ``in_progress=True`` while a gesture is
        open, which only repositions an in-memory overlay and never writes
        the chain's route, so nothing but this release-time commit ever
        does. It runs while the gesture is still open so its row
        inserts/deletes batch into the same flush, and the gesture is
        closed even if it raises -- a gesture left open would silently
        defer every later write app-wide.
        """
        try:
            if self.ptables.gesture_depth == 1:
                from ..handlers import rope_pull_handler as _rope_pull_handler  # NOQA -- avoid a cycle at import time

                _rope_pull_handler.finalize_drag(self.mainframe)
        finally:
            self.ptables.end_gesture()

    @_check_types.do
    def gesture(self) -> "_pjt_bases._GestureContext":
        """``with project.gesture():`` -- the drag/rotate handlers' entry
        point for section 4.12's write suppression. See ``ptables.gesture``.

        :returns: The context manager.
        :rtype: _pjt_bases._GestureContext
        """
        return self.ptables.gesture()

    @_check_types.do
    def close(self) -> None:
        """Drop every reference this project holds to its own registered
        objects, without touching the database or calling any object's
        own ``delete()``.

        Used when switching to a different project while the app is
        running -- see :meth:`harness_designer.ui.mainframe.MainFrame.
        unload`, the only caller, which clears every *other* place that
        holds a reference to these same objects (the three canvases, the
        object browser, the object editor dock, the current selection)
        before calling this. Once nothing referencing them is left, normal
        GC/weakref teardown releases their pooled VBOs back to the pool
        (see ``gl.vbo.VBOSingleton._remove_ref``) -- nothing here needs to
        touch a VBO directly.
        """
        self._boots.clear()
        self._bundles.clear()
        self._bundle_layouts.clear()
        self._covers.clear()
        self._cpa_locks.clear()
        self._housings.clear()
        self._notes.clear()
        self._seals.clear()
        self._splices.clear()
        self._terminals.clear()
        self._tpa_locks.clear()
        self._transitions.clear()
        self._wires.clear()
        self._cables.clear()
        self._wire_markers.clear()
        self._wire_service_loops.clear()
        self._wire_layouts.clear()
        self._circuits.clear()
        self._cavities.clear()
        self._model = None

    @_check_types.do
    def delete(self) -> None:
        """Delete every object in the project, then the project's own row.

        Project has no objschematic/obj3d/objpegboard of its own, so unlike a normal
        ObjectBase there is no single view-teardown hook to lean on --
        this walks every part-type registry directly instead, calling
        each object's own ``delete()`` (the object is the entry point for
        a delete, not project.delete_<type> -- those only pop the
        registry now). Housings first: Housing.delete() cascades to its
        cavities, each cavity's seated terminal and seal, its own seal,
        its CPA lock, both TPA locks, its cover, and its boot -- each via
        that child's own delete(), which pops itself out of the matching
        registry -- so by the time the terminals sweep below runs, only
        bare terminals (never seated in a cavity) are left in
        ``self._terminals``.
        """
        for obj in list(self._housings.values()):
            obj.delete()

        for obj in list(self._terminals.values()):
            obj.delete()

        for obj in list(self._transitions.values()):
            obj.delete()

        for obj in list(self._splices.values()):
            obj.delete()

        for obj in list(self._bundles.values()):
            obj.delete()

        for obj in list(self._bundle_layouts.values()):
            obj.delete()

        for obj in list(self._wire_layouts.values()):
            obj.delete()

        for obj in list(self._wire_service_loops.values()):
            obj.delete()

        for obj in list(self._wire_markers.values()):
            obj.delete()

        for obj in list(self._wires.values()):
            obj.delete()

        for obj in list(self._cables.values()):
            obj.delete()

        # After every member is gone, so each circuit is already empty.
        for obj in list(self._circuits.values()):
            obj.delete()

        for obj in list(self._notes.values()):
            obj.delete()

        for row in list(self.ptables.pjt_project_plugins_table):
            row.delete()

        self.db_obj.delete()

    @property
    @_check_types.do
    def obj_count(self) -> int:
        """Return the obj count.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: int
        """
        return self._obj_count

    @obj_count.setter
    @_check_types.do
    def obj_count(self, value: int) -> None:
        """Set the obj count.

        UNKNOWN details are inferred from the callable name and signature.

        :param value: Value to store or process.
        :type value: int
        """
        self._obj_count = value
        self.ptables.projects_table.set_object_count(self.project_id, value)

    @classmethod
    @_check_types.do
    def resolve_project_id(cls, mainframe: "_ui.MainFrame") -> tuple[str, int] | None:
        """Show the open-project dialog and resolve the chosen name to a
        project id, creating a new project row via ``AddProjectDialog`` if
        the typed name doesn't exist yet.

        Split out of :meth:`select_project` so a caller that needs to
        inspect the resolved id *before* deciding whether to construct a
        new :class:`Project` (e.g. :meth:`harness_designer.ui.mainframe.
        MainFrame.load_project`, which no-ops if the user picked the
        project that's already open) can reuse the exact same picking/
        creation flow without duplicating it.

        :param mainframe: Main application frame.
        :type mainframe: :class:`_ui.MainFrame`
        :returns: ``(project_name, project_id)``, or ``None`` if the user
            canceled.
        :rtype: tuple[str, int] | None
        """
        from ..ui.dialogs.project_dialog import OpenProjectDialog

        connector = mainframe.db_connector

        project_names = []

        connector.execute('SELECT name FROM projects;')
        for name in connector.fetchall():
            project_names.append(name[0])

        dlg = OpenProjectDialog(mainframe, Config.last_project, project_names)
        try:
            res = dlg.exec()
            if res != QtWidgets.QDialog.DialogCode.Rejected:
                project_name = dlg.GetValue()
            else:
                return None
        finally:
            dlg.deleteLater()
        connector.execute('SELECT id FROM projects WHERE name = ?;', (project_name,))
        res = connector.fetchall()

        if res:
            project_id = res[0][0]
        else:
            from ..ui.dialogs import add_project as _add_project

            dlg = _add_project.AddProjectDialog(mainframe, project_name, mainframe.project_db.projects_table)
            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:

                project_name, creator, description, model_path, color_id = dlg.GetValue()

                if model_path:
                    model_id = _id_generator.generate_global_row_id(connector).bytes
                    connector.execute(
                        'INSERT INTO models3d (id, path) VALUES (?, ?);', (model_id, model_path))
                    connector.commit()
                else:
                    model_id = None

                connector.execute('INSERT INTO projects (name, creator, description, model_id, color_id) VALUES (?, ?, ?, ?, ?);',
                                  (project_name, creator, description, model_id, color_id))
                connector.commit()
                project_id = connector.lastrowid
                _new_project_ids.add(project_id)
            else:
                return cls.resolve_project_id(mainframe)

        return project_name, project_id

    @classmethod
    @_check_types.do
    def select_project(cls, mainframe: "_ui.MainFrame") -> _Union["Project", None]:
        """Execute the select project operation.

        UNKNOWN details are inferred from the callable name and signature.

        :param mainframe: Main application frame.
        :type mainframe: :class:`_ui.MainFrame`
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`Project`
        """
        resolved = cls.resolve_project_id(mainframe)
        if resolved is None:
            return

        project_name, project_id = resolved

        mainframe.project_db.projects_table.set_project(project_id)
        db_obj = mainframe.project_db.projects_table[project_id]

        Config.last_project = project_name

        return cls(mainframe, db_obj, project_name, project_id)

    @_check_types.do
    def delete_note(self, db_id: bytes) -> None:
        """Delete the note.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._notes.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_note(self, obj: _note.Note) -> None:
        """Add a note.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_note.Note`
        """
        self._notes[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_note(self, db_id: bytes) -> _note.Note:
        """Return the note.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_note.Note`
        """
        db_obj = self.ptables.pjt_notes_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def notes(self) -> list[_note.Note]:
        """Return the notes.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_note.Note]
        """
        return list(self._notes.values())

    @_check_types.do
    def delete_seal(self, db_id: bytes) -> None:
        """Delete the seal.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._seals.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_seal(self, obj: _seal.Seal) -> None:
        """Add a seal.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_seal.Seal`
        """
        self._seals[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_seal(self, db_id: bytes) -> _seal.Seal:
        """Return the seal.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_seal.Seal`
        """
        db_obj = self.ptables.pjt_seals_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def seals(self) -> list[_seal.Seal]:
        """Return the seals.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_seal.Seal]
        """
        return list(self._seals.values())

    @_check_types.do
    def delete_terminal(self, db_id: bytes) -> None:
        """Delete the terminal.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._terminals.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_terminal(self, obj: _terminal.Terminal) -> None:
        """Add a terminal.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_terminal.Terminal`
        """
        self._terminals[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_terminal(self, db_id: bytes) -> _terminal.Terminal:
        """Return the terminal.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_terminal.Terminal`
        """
        db_obj = self.ptables.pjt_terminals_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def terminals(self) -> list[_terminal.Terminal]:
        """Return the terminals.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_terminal.Terminal]
        """
        return list(self._terminals.values())

    @_check_types.do
    def delete_cavity(self, db_id: bytes) -> None:
        """Delete the cavity.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._cavities.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_cavity(self, obj: _cavity.Cavity) -> None:
        """Add a cavity.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_cavity.Cavity`
        """
        self._cavities[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_cavity(self, db_id: bytes) -> _cavity.Cavity:
        """Return the cavity.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_cavity.Cavity`
        """
        db_obj = self.ptables.pjt_cavities_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def cavities(self) -> list[_cavity.Cavity]:
        """Return the cavities.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_cavity.Cavity]
        """
        return list(self._cavities.values())

    @_check_types.do
    def delete_tpa_lock(self, db_id: bytes) -> None:
        """Delete the TPA lock.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._tpa_locks.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_tpa_lock(self, obj: _tpa_lock.TPALock) -> None:
        """Add a TPA lock.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_tpa_lock.TPALock`
        """
        self._tpa_locks[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_tpa_lock(self, db_id: bytes) -> _tpa_lock.TPALock:
        """Return the TPA lock.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_tpa_lock.TPALock`
        """
        db_obj = self.ptables.pjt_tpa_locks_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def tpa_locks(self) -> list[_tpa_lock.TPALock]:
        """Return the TPA locks.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_tpa_lock.TPALock]
        """
        return list(self._tpa_locks.values())

    @_check_types.do
    def delete_wire_marker(self, db_id: bytes) -> None:
        """Delete the wire marker.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._wire_markers.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_wire_marker(self, obj: _wire_marker.WireMarker) -> None:
        """Add a wire marker.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_wire_marker.WireMarker`
        """
        self._wire_markers[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_wire_marker(self, db_id: bytes) -> _wire_marker.WireMarker:
        """Return the wire marker.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_wire_marker.WireMarker`
        """
        db_obj = self.ptables.pjt_wire_markers_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def wire_markers(self) -> list[_wire_marker.WireMarker]:
        """Return the wire markers.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_wire_marker.WireMarker]
        """
        return list(self._wire_markers.values())

    @_check_types.do
    def delete_wire_service_loop(self, db_id: bytes) -> None:
        """Delete the wire service loop.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._wire_service_loops.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_wire_service_loop(self, obj: _wire_service_loop.WireServiceLoop) -> None:
        """Add a wire service loop.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_wire_service_loop.WireServiceLoop`
        """
        self._wire_service_loops[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_wire_service_loop(self, db_id: bytes) -> _wire_service_loop.WireServiceLoop:
        """Return the wire service loop.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_wire_service_loop.WireServiceLoop`
        """
        db_obj = self.ptables.pjt_wire_service_loops_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def wire_service_loops(self) -> list[_wire_service_loop.WireServiceLoop]:
        """Return the wire service loops.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_wire_service_loop.WireServiceLoop]
        """
        return list(self._wire_service_loops.values())

    @_check_types.do
    def delete_circuit(self, db_id: bytes) -> None:
        """Remove a circuit from the registry.

        Only drops the registry entry; the row and the object's own teardown
        are :meth:`Circuit.delete`'s job.

        :param db_id: Row id of the circuit.
        :type db_id: bytes
        """
        if self._circuits.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_circuit(self, obj: _circuit.Circuit) -> None:
        """Add a circuit to the registry.

        :param obj: The circuit to register.
        :type obj: :class:`_circuit.Circuit`
        """
        self._circuits[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_circuit(self, db_id: bytes) -> _circuit.Circuit:
        """Return the circuit with the given row id.

        :param db_id: Row id of the circuit.
        :type db_id: bytes
        :returns: The circuit object.
        :rtype: :class:`_circuit.Circuit`
        """
        db_obj = self.ptables.pjt_circuits_table[db_id]
        return db_obj.get_object()

    @_check_types.do
    def create_circuit(self, circuit_num: int | None = None, name: str = '',
                       description: str = '') -> _circuit.Circuit:
        """Create a circuit: insert the row, wrap it and register it.

        The one place a circuit comes into being after the project has
        loaded, so the property panel, the wire handlers and the circuit
        editor all end up with a registered object and an object-browser
        node.

        :param circuit_num: The circuit number. ``None`` takes the next free
            number (:meth:`PJTCircuitsTable.next_circuit_num`).
        :type circuit_num: int | None
        :param name: The circuit's name.
        :type name: str
        :param description: The circuit's description.
        :type description: str
        :returns: The new circuit object.
        :rtype: :class:`_circuit.Circuit`
        """
        table = self.ptables.pjt_circuits_table

        if circuit_num is None:
            circuit_num = table.next_circuit_num()

        db_obj = table.insert(circuit_num, name, description)

        obj = _circuit.Circuit(self.mainframe, db_obj)
        self.add_circuit(obj)

        return obj

    @_check_types.do
    def merge_circuits(self, keep_id: bytes, drop_id: bytes) -> None:
        """Merge one circuit into another and delete the emptied one.

        :param keep_id: Row id of the circuit that survives.
        :type keep_id: bytes
        :param drop_id: Row id of the circuit whose members move to *keep_id*
            and which is then deleted (object, browser node and row).
        :type drop_id: bytes
        """
        circuits_table = self.ptables.pjt_circuits_table
        circuits_table[keep_id].merge_from(circuits_table[drop_id])

        self.get_circuit(drop_id).delete()

    @property
    @_check_types.do
    def circuits(self) -> list[_circuit.Circuit]:
        """Return the circuits.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_circuit.Circuit]
        """
        return list(self._circuits.values())

    @_check_types.do
    def delete_cpa_lock(self, db_id: bytes) -> None:
        """Delete the CPA lock.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._cpa_locks.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_cpa_lock(self, obj: _cpa_lock.CPALock) -> None:
        """Add a CPA lock.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_cpa_lock.CPALock`
        """
        self._cpa_locks[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_cpa_lock(self, db_id: bytes) -> _cpa_lock.CPALock:
        """Return the CPA lock.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_cpa_lock.CPALock`
        """
        db_obj = self.ptables.pjt_cpa_locks_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def cpa_locks(self) -> list[_cpa_lock.CPALock]:
        """Return the CPA locks.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_cpa_lock.CPALock]
        """
        return list(self._cpa_locks.values())

    @_check_types.do
    def delete_cover(self, db_id: bytes) -> None:
        """Delete the cover.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._covers.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_cover(self, obj: _cover.Cover) -> None:
        """Add a cover.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_cover.Cover`
        """
        self._covers[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_cover(self, db_id: bytes) -> _cover.Cover:
        """Return the cover.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_cover.Cover`
        """
        db_obj = self.ptables.pjt_covers_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def covers(self) -> list[_cover.Cover]:
        """Return the covers.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_cover.Cover]
        """
        return list(self._covers.values())

    @_check_types.do
    def delete_boot(self, db_id: bytes) -> None:
        """Delete the boot.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._boots.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_boot(self, obj: _boot.Boot) -> None:
        """Add a boot.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_boot.Boot`
        """
        self._boots[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_boot(self, db_id: bytes) -> _boot.Boot:
        """Return the boot.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_boot.Boot`
        """
        db_obj = self.ptables.pjt_boots_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def boots(self) -> list[_boot.Boot]:
        """Return the boots.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_boot.Boot]
        """
        return list(self._boots.values())

    @_check_types.do
    def delete_transition(self, db_id: bytes) -> None:
        """Delete the transition.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._transitions.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_transition(self, obj: _transition.Transition) -> None:
        """Add a transition.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_transition.Transition`
        """
        self._transitions[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_transition(self, db_id: bytes) -> _transition.Transition:
        """Return the transition.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_transition.Transition`
        """
        db_obj = self.ptables.pjt_transitions_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def transitions(self) -> list[_transition.Transition]:
        """Return the transitions.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_transition.Transition]
        """
        return list(self._transitions.values())

    @_check_types.do
    def delete_housing(self, db_id: bytes) -> None:
        """Delete the housing.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._housings.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_housing(self, obj: _housing.Housing) -> None:
        """Add a housing.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_housing.Housing`
        """
        self._housings[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_housing(self, db_id: bytes) -> _housing.Housing:
        """Return the housing.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_housing.Housing`
        """
        db_obj = self.ptables.pjt_housings_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def housings(self) -> list[_housing.Housing]:
        """Return the housings.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_housing.Housing]
        """
        return list(self._housings.values())

    @_check_types.do
    def delete_splice(self, db_id: bytes) -> None:
        """Delete the splice.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._splices.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_splice(self, obj: _splice.Splice) -> None:
        """Add a splice.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_splice.Splice`
        """
        self._splices[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_splice(self, db_id: bytes) -> _splice.Splice:
        """Return the splice.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_splice.Splice`
        """
        db_obj = self.ptables.pjt_splices_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def splices(self) -> list[_splice.Splice]:
        """Return the splices.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_splice.Splice]
        """
        return list(self._splices.values())

    @_check_types.do
    def delete_wire(self, db_id: bytes) -> None:
        """Delete the wire.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._wires.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_wire(self, obj: _wire.Wire) -> None:
        """Add a wire.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_wire.Wire`
        """
        self._wires[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_wire(self, db_id: bytes) -> _wire.Wire:
        """Return the wire.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_wire.Wire`
        """
        db_obj = self.ptables.pjt_wires_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def wires(self) -> list[_wire.Wire]:
        """Return the wires.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_wire.Wire]
        """
        return list(self._wires.values())

    @_check_types.do
    def delete_cable(self, db_id: bytes) -> None:
        """Take a cable out of the project's registry.

        :param db_id: The cable's row id.
        :type db_id: bytes
        """
        if self._cables.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_cable(self, obj: _cable.Cable) -> None:
        """Put a placed cable in the project's registry.

        :param obj: The cable.
        :type obj: :class:`_cable.Cable`
        """
        self._cables[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_cable(self, db_id: bytes) -> _cable.Cable:
        """Return the cable with the given row id.

        :param db_id: The cable's row id.
        :type db_id: bytes
        :rtype: :class:`_cable.Cable`
        """
        return self.ptables.pjt_cables_table[db_id].get_object()

    @_check_types.do
    def reload_cable_looks(self, part_id: bytes) -> None:
        """Draw every placed cable of the catalog wire *part_id* (and its leads) again: its conductors' colours and sizes are
        the catalog's, so an edit of the part changes all of them.

        :param part_id: The catalog wire's row id.
        :type part_id: bytes
        """
        for cable in self.cables:
            if cable.db_obj.part_id == part_id:
                cable.reload_looks()

    @property
    @_check_types.do
    def cables(self) -> list[_cable.Cable]:
        """Every placed cable.

        :rtype: list[:class:`_cable.Cable`]
        """
        return list(self._cables.values())

    @property
    @_check_types.do
    def schematic_wires(self) -> list:
        """Every wire the schematic draws or routes: the project's wires, and the cable conductors that are drawn there (a
        :class:`~harness_designer.objects.cable_conductor.ConductorRun` answers what the router asks of a wire). The router, the
        overlap sweep and Auto Arrange read this instead of :attr:`wires`, so that a conductor is an obstacle and is rerouted like
        any other wire.

        :rtype: list
        """
        runs = [node.run for cable in self._cables.values() for node in cable.drawn_conductor_objects()
                if node.run is not None]

        return list(self.wires) + runs

    @_check_types.do
    def delete_wire_layout(self, db_id: bytes) -> None:
        """Delete the wire layout.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._wire_layouts.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_wire_layout(self, obj: _wire_layout.WireLayout) -> None:
        """Add a wire layout.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_wire_layout.WireLayout`
        """
        self._wire_layouts[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @property
    @_check_types.do
    def wire_layouts(self) -> list[_wire_layout.WireLayout]:
        """Return the wire layouts.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_wire_layout.WireLayout]
        """
        return list(self._wire_layouts.values())

    @_check_types.do
    def delete_bundle(self, db_id: bytes) -> None:
        """Delete the bundle.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._bundles.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_bundle(self, obj: _bundle.Bundle) -> None:
        """Add a bundle.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_bundle.Bundle`
        """
        self._bundles[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_bundle(self, db_id: bytes) -> _bundle.Bundle:
        """Return the bundle.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_bundle.Bundle`
        """
        db_obj = self.ptables.pjt_bundles_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def bundles(self) -> list[_bundle.Bundle]:
        """Return the bundles.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_bundle.Bundle]
        """
        return list(self._bundles.values())

    @_check_types.do
    def delete_bundle_layout(self, db_id: bytes) -> None:
        """Delete the bundle layout.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        """
        if self._bundle_layouts.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_bundle_layout(self, obj: _bundle_layout.BundleLayout) -> None:
        """Add a bundle layout.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: :class:`_bundle_layout.BundleLayout`
        """
        self._bundle_layouts[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_bundle_layout(self, db_id: bytes) -> _bundle_layout.BundleLayout:
        """Return the bundle layout.

        UNKNOWN details are inferred from the callable name and signature.

        :param db_id: Identifier for the database.
        :type db_id: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_bundle_layout.BundleLayout`
        """
        db_obj = self.ptables.pjt_bundle_layouts_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def bundle_layouts(self) -> list[_bundle_layout.BundleLayout]:
        """Return the bundle layouts.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Property value. UNKNOWN details.
        :rtype: list[_bundle_layout.BundleLayout]
        """
        return list(self._bundle_layouts.values())
