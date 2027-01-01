# © 2025-2026 Kevin G. Schlosser

"""
The in-memory scene graph of an open project.

:class:`Project` owns the scene object wrappers of everything placed in a
project. The module level functions build them on loader threads when a
project is opened and rebuild the in-memory links between them.
"""

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtWidgets
import functools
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
from . import electrical_symbol as _electrical_symbol
from . import electrical_shape as _electrical_shape
from . import electrical_trace as _electrical_trace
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
    """
    Count of what has been built of a loading project, shown on the progress bar.

    One instance is shared by every loader thread.

    Public attributes:

    * count: Number of objects started so far.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", total: int):
        """
        Start counting from zero.

        :param mainframe: Main application window, which owns the progress bar.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param total: Number of objects the project is stored as having.
        :type total: int
        """

        self.count = 0

        self._mainframe = mainframe
        self._total = total
        self._shown_at = 0.0
        self._lock = threading.Lock()

    @_check_types.do
    def step(self, label: str) -> None:
        """
        Count one more object that is about to be built.

        The progress bar is moved on the main thread, at most once every
        ``_PROGRESS_INTERVAL`` seconds, and never past one short of the total.

        :param label: Kind of object being loaded, shown in the progress message.
        :type label: str
        """

        with self._lock:
            self.count += 1
            value = min(self.count, self._total - 1)
            now = time.monotonic()
            # the bar is the main thread's: it is moved a few times a second, and no loader waits for it
            show = now - self._shown_at >= _PROGRESS_INTERVAL

            if show:
                self._shown_at = now

        if show:
            _task_threads.post_to_main(functools.partial(self._mainframe.set_progress, value, f'Loading {label}...'))


@_check_types.do
def _load_tables(mainframe: "_ui.MainFrame", progress: _LoadProgress, tables: tuple) -> None:
    """
    Build the objects of several tables, one table after the other.

    Runs on a loader thread. The object browser is filled by
    ``mainframe.add_object``, which every wrapper's constructor calls itself.

    :param mainframe: Main application window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param progress: Shared load progress.
    :type progress: :class:`_LoadProgress`

    :param tables: One tuple per table, in build order:

                   * rows: The table's rows.
                   * label: Name of the object kind, for progress and the log.
                   * obj_cls: Wrapper class to build from a row.
                   * container: Dict that keeps the objects, keyed by row id.
    :type tables: tuple
    """

    for rows, label, obj_cls, container in tables:
        for db_obj in rows:
            progress.step(label)

            container[db_obj.db_id] = obj_cls(mainframe, db_obj, project_load=True)

            _logger.info(f'{label} Loaded - db_id: {db_obj.db_id}')


@_check_types.do
def _load_when_ready(mainframe: "_ui.MainFrame", progress: _LoadProgress, tables: tuple, after: tuple) -> None:
    """
    Build some tables on a loader thread, once the tables they read from have been built.

    Nothing is built when one of those failed: the load is unwinding.

    :param mainframe: Main application window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param progress: Shared load progress.
    :type progress: :class:`_LoadProgress`

    :param tables: The tables, as :func:`_load_tables` takes them.
    :type tables: tuple

    :param after: The loader tasks to wait for; ``None`` stands for one that had nothing to build.
    :type after: tuple
    """

    for task in after:
        if task is None:
            continue

        task.wait()

        if task.error is not None:
            return

    _load_tables(mainframe, progress, tables)


class _Loaders:
    """
    The loader threads of one project load: one for each kind of object, a few small kinds sharing one.
    """

    def __init__(self, mainframe: "_ui.MainFrame", progress: _LoadProgress):
        """
        Start with no threads running.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param progress: Shared load progress.
        :type progress: :class:`_LoadProgress`
        """

        self._mainframe = mainframe
        self._progress = progress
        self._tasks = []

    @_check_types.do
    def start(self, *tables: tuple, after: tuple = (), lane: str = '') -> _task_threads.Task | None:
        """
        Build some tables, one after the other, on a loader thread.

        A kind must be started after every kind named in its ``after``: with fewer threads than kinds they share threads,
        and one that waited for a kind queued behind it would never finish.

        :param tables: The tables, as :func:`_load_tables` takes them.
        :type tables: tuple

        :param after: What :meth:`start` returned for the kinds these read while they are built.
        :type after: tuple

        :param lane: Starts with the same name run on one thread, in the order they were made.
        :type lane: str

        :returns: The task, or ``None`` when the tables have no rows.
        :rtype: :class:`~harness_designer.task_threads.Task` | None
        """

        if not any(rows for rows, *_ in tables):
            return None

        task = _task_threads.submit(_load_when_ready, self._mainframe, self._progress, tables, after,
                                    estimate=1.0, gl=True, lane=lane)
        self._tasks.append(task)
        return task

    @_check_types.do
    def wait(self) -> None:
        """
        Wait for every thread started so far.

        All of them are waited for, also when one fails: nothing may still be building when the load unwinds.

        :raises Exception: The first error one of the loader threads ended with.
        """

        tasks, self._tasks = self._tasks, []

        for task in tasks:
            task.wait()

        for task in tasks:
            if task.error is not None:
                raise task.error


@_check_types.do
def _link_junction_board_points(project: "Project") -> None:
    """
    Make loops and splices share their board points with the wires beside them.

    A wire is linked to a wire service loop or a splice by a shared point id
    (the rope pull finds what a pull on a wire's end moves through the point ids
    on the board, as the sibling graph does through the 3D ones). A loop or a
    splice made before the board points were shared has two board points of its
    own, apart from the ends of the wires beside it: pulled on from one side,
    the wire there came away from it, and what was past it (the rest of a
    conductor, say) did not follow, so the wires added up to more than the
    length they have in 3D. The loop or splice takes the board end points of the
    wires on its sides, which is where the wires are: the wire that starts at
    its start point gives it that board point, the wire that ends at its stop
    point gives it that one.

    A junction with no wire (or more than one) on a side, or a wire without
    board end points, is left as it is. Runs before the loops and the splices
    are built: they read their board position when they are made.

    :param project: The project being loaded.
    :type project: :class:`Project`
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
    """
    Rebuild the in-memory links between wires and what they end on.

    That covers terminals, splices, wire service loops and cable conductor
    junctions, matched by the persisted point ids. ``set_sibling`` /
    ``add_wire`` / ``set_siblings`` only ever build weak reference bookkeeping
    in memory, nothing about the graph itself is a database column (a wire's own
    start and stop point ids already encode it, see
    ``objects.wire.Wire.set_sibling``), so a freshly loaded project has none of
    it until this runs once, after every terminal, wire, wire service loop and
    splice of the project exists.

    It reaches directly into each object's own sibling tracking attributes
    (``_wire_refs``, ``_start_sibling_ref`` and so on) rather than going through
    ``add_wire()`` / ``set_siblings()``: those also perform the database side of
    a fresh attach (routing waypoints, cross section checks) that a reload must
    never redo.

    Afterwards the object browser lists each cable's leads, and every conductor
    with both leads on a terminal or splice is drawn in the schematic on its
    stored path.

    :param project: The project being loaded.
    :type project: :class:`Project`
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
    """
    Put every fully connected wire on the schematic canvas.

    Run after :func:`_reconcile_wire_sibling_graph`. ``mainframe.add_object``
    (called from every ``Wire.__init__``, long before the links are rebuilt)
    passes to the schematic canvas's ``add_object``, which skips a wire that is
    not fully connected yet (see ``wire_routing.reroute.on_wire_attached``).
    During a load every wire's sibling links are still unset at that point, so
    every wire is skipped there whatever its persisted connection state. This is
    the catch-up pass.

    It deliberately does not route: each wire's 2D path is already persisted
    (``on_wire_attached`` only needs to run once, at the moment a fresh attach
    completes the connection), only the canvas registration has to catch up.

    :param project: The project being loaded.
    :type project: :class:`Project`
    """

    editor2d = project.mainframe.editor2d
    for wire in project.wires:
        if wire.is_connected:
            editor2d.add_object(wire)


@_check_types.do
def _reconcile_bundle_sibling_graph(project: "Project") -> None:
    """
    Rebuild the in-memory links between bundles and transitions.

    Bundle ends are matched to transition branches by the persisted point ids,
    the counterpart of :func:`_reconcile_wire_sibling_graph`. See
    ``objects.bundle.Bundle.set_sibling`` and
    ``objects.transition.Transition.add_bundle``.

    It reaches directly into ``Transition._bundle_refs`` rather than calling
    ``add_bundle()``, which is the fresh attach path. A covered branch that has
    no bundle layout yet is given one.

    :param project: The project being loaded.
    :type project: :class:`Project`
    """

    from ..handlers import bundle_layout_handler as _bundle_layout_handler  # NOQA -- avoid a cycle at import time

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
                if branch_point_id in (start_id, stop_id):
                    _bundle_layout_handler.ensure_branch_layouts(project, branch)


@capturable(severity=2)
class Project:
    """
    An open project: the registries of every placed object.

    This is the top level in-memory container, not a scene object, so it has no
    :class:`~harness_designer.objects.object_base.ObjectBase` ancestor and its
    crash dump severity is given explicitly.

    Each kind of object has an ``add_<kind>`` / ``delete_<kind>`` pair and a list
    property; most kinds also have a ``get_<kind>``. The ``add`` and ``delete``
    methods only keep the registry and the stored object count; creating and
    deleting rows and views is the object's own job.

    Public attributes:

    * mainframe: The main window.
    * db_obj: The project's database row.
    * project_id: Row id of the project.
    * project_name: Name of the project.
    * ptables: The project database tables.
    * gtables: The global (catalog) database tables.
    * connector: The database connector.
    * cleanup: The project's database cleanup helper.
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
        """
        Build the project's own 3D model object once its model file is ready.

        The mesh is taken from the VBO pool, or loaded from the model's data file,
        turned by the model's angle and pooled.

        :param model3d: The loaded catalog model.
        :type model3d: :class:`~harness_designer.database.global_db.model3d.Model3D`
        """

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
        """
        Make a 3D model file this project's own model, replacing the current one.

        The load path is the one a project takes when it opens (see
        :meth:`__init__`): the model is converted on first use and :meth:`_set_model`
        builds the object once it is ready (immediately, if it already was). Nothing
        happens when the models table cannot take the file.

        :param path: Path of the 3D model file.
        :type path: str

        :param color_id: Id of the color the model is drawn in.
        :type color_id: bytes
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
        """
        Open a project: load its tables and build every object in it.

        The project assigns itself to ``mainframe.project`` before any object is
        built, because object constructors read it. The three editors are framed
        from the bounds stored at the last unload, then the objects are built on a
        loader thread while this thread keeps the event loop running with editing
        locked, and :meth:`_finish_load` does the main thread work.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The project's database row.
        :type db_obj: :class:`~harness_designer.database.project_db.project.Project`

        :param project_name: Name of the project.
        :type project_name: str

        :param project_id: Row id of the project.
        :type project_id: int

        :raises Exception: Whatever error building the objects ended with.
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
        self._electrical_symbols = {}
        self._electrical_shapes = {}
        self._electrical_traces = {}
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
        """
        Build the project's objects.

        Runs on a loader thread, which gives every kind of object a loader thread of
        its own (see :class:`_Loaders`) and waits for them all before the service
        loops, which have to be built alone. The sibling links are rebuilt at the end.

        :returns: How many objects were built.
        :rtype: int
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

        symbols = (list(ptables.pjt_electrical_symbols_table), 'Schematic Symbol',
                   _electrical_symbol.ElectricalSymbol, self._electrical_symbols)
        shapes = (list(ptables.pjt_electrical_shapes_table), 'Schematic Box or Line',
                  _electrical_shape.ElectricalShape, self._electrical_shapes)
        traces = (list(ptables.pjt_electrical_traces_table), 'Schematic Trace',
                  _electrical_trace.ElectricalTrace, self._electrical_traces)

        loaders = _Loaders(mainframe, progress)

        with _wire_slack_handler.WireSlackHandler.loading():
            # Each kind has a thread of its own and starts as soon as what it reads while being built is there. Cavities
            # before their housings: a housing whose model is already cached matches its surfaces to its cavities while it
            # is built (match_cavity_surfaces), and a cavity not there yet would stay unclickable. Terminals after their
            # housings: a terminal's schematic view places itself by its housing's.
            cavity_loader = loaders.start(cavities)
            housing_loader = loaders.start(housings, after=(cavity_loader,))
            loaders.start(terminals, after=(housing_loader,))
            wire_loader = loaders.start(wires)
            loaders.start(cables, after=(wire_loader,))
            loaders.start(seals)
            loaders.start(covers)
            loaders.start(boots)
            loaders.start(notes)
            loaders.start(circuits)
            loaders.start(symbols, shapes, traces)
            loaders.start(cpa_locks, tpa_locks, lane='load small parts')
            loaders.wait()

            # A loop's and a splice's board points are the board ends of the wires beside them (see the function); before they are built.
            _link_junction_board_points(self)

            # Alone: a service loop looks for collisions while it is built, and moves out of the way of what it finds. The
            # bundles come after it, so that it does not move out of the way of those.
            loaders.start(loops)
            loaders.wait()

            # A bundle layout reads its bundle's diameter while it is built, and a bundle resizes its transitions.
            loaders.start(markers, lane='load small parts')
            loaders.start(wire_layouts, lane='load layouts')
            loaders.start(splices)
            bundle_loader = loaders.start(bundles)
            loaders.start(bundle_layouts, after=(bundle_loader,), lane='load layouts')
            loaders.start(transitions, after=(bundle_loader,))
            loaders.wait()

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
    def _finish_load(self, count: int, start_time: float, bounds_3d, schematic_bounds,
                     pegboard_bounds) -> None:
        """
        Finish loading on the main thread, after the objects are built.

        Builds the concentric section widgets, corrects the stored object count,
        frames any view that had no stored bounds, straightens pinned wires, loads
        the circuit editor, redraws the editors and warns about required plugins
        that are not usable.

        :param count: Number of objects that were built.
        :type count: int

        :param start_time: ``time.time()`` at the start of the load.
        :type start_time: float

        :param bounds_3d: Stored 3D bounds, or ``None`` when there are none.
        :type bounds_3d: 

        :param schematic_bounds: Stored schematic bounds, or ``None``.
        :type schematic_bounds: 

        :param pegboard_bounds: Stored peg board bounds, or ``None``.
        :type pegboard_bounds: 
        """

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

        mainframe.editor_circuit.editor.load_project(self.ptables)
        mainframe.editor_concentric.editor.load_project(self.ptables)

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
        """
        Open one move or rotate gesture.

        See ``ptables.begin_gesture`` and WRITE_DESIGN.md section 4.12.
        """

        self.ptables.begin_gesture()

    @_check_types.do
    def end_gesture(self) -> None:
        """
        Close one move or rotate gesture, flushing on the outermost close.

        See ``ptables.end_gesture`` and WRITE_DESIGN.md section 4.12.

        The outermost close first writes any rope pull drag overlay still open
        (``rope_pull_handler.finalize_drag``): every frame of a drag (a peg board
        drag's own, and the slack handler's reconcile for a 3D one alike) runs with
        ``in_progress=True`` while a gesture is open, which only repositions an
        in-memory overlay and never writes the chain's route, so nothing but this
        release time commit ever does. It runs while the gesture is still open so
        that its row inserts and deletes batch into the same flush, and the gesture
        is closed even if it raises: a gesture left open would silently defer every
        later write app wide.
        """

        try:
            if self.ptables.gesture_depth == 1:
                from ..handlers import rope_pull_handler as _rope_pull_handler  # NOQA -- avoid a cycle at import time

                _rope_pull_handler.finalize_drag(self.mainframe)
        finally:
            self.ptables.end_gesture()

    @_check_types.do
    def gesture(self) -> "_pjt_bases._GestureContext":
        """
        Context manager for one move or rotate gesture.

        Used as ``with project.gesture():``, it is the drag and rotate handlers'
        entry point for the write suppression of WRITE_DESIGN.md section 4.12. See
        ``ptables.gesture``.

        :returns: The context manager.
        :rtype: :class:`~harness_designer.database.project_db.pjt_bases._GestureContext`
        """

        return self.ptables.gesture()

    @_check_types.do
    def close(self) -> None:
        """
        Drop every reference to the registered objects without deleting anything.

        The database is not touched and no object's ``delete()`` is called. Used when
        switching to another project while the app is running, by
        :meth:`~harness_designer.ui.mainframe.MainFrame.unload`, the only caller,
        which first clears every other place that holds these objects (the three
        canvases, the object browser, the object editor dock, the current
        selection). Once nothing references them, normal garbage collection releases
        their pooled VBOs back to the pool (see ``gl.vbo.VBOSingleton._remove_ref``),
        so nothing here touches a VBO.
        """

        self._boots.clear()
        self._bundles.clear()
        self._bundle_layouts.clear()
        self._covers.clear()
        self._cpa_locks.clear()
        self._housings.clear()
        self._notes.clear()
        self._electrical_symbols.clear()
        self._electrical_shapes.clear()
        self._electrical_traces.clear()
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
        """
        Delete every object in the project, then the project's own row.

        A project has no views of its own, so there is no single view teardown hook:
        the registries are walked and each object's own ``delete()`` is called (the
        object is the entry point for a delete, the ``delete_<kind>`` methods only
        pop the registry). Housings go first: ``Housing.delete()`` cascades to its
        cavities, each cavity's seated terminal and seal, its own seal, its CPA lock,
        both TPA locks, its cover and its boot, so by the time the terminals are
        swept only bare terminals are left. Circuits go after their members, and the
        project's plugin rows are deleted last, before the project row.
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
        """
        Number of objects in the project.

        :returns: The object count.
        :rtype: int
        """

        return self._obj_count

    @obj_count.setter
    @_check_types.do
    def obj_count(self, value: int) -> None:
        """
        Set the object count and store it in the projects table.

        :param value: The new count.
        :type value: int
        """

        self._obj_count = value
        self.ptables.projects_table.set_object_count(self.project_id, value)

    @classmethod
    @_check_types.do
    def resolve_project_id(cls, mainframe: "_ui.MainFrame") -> tuple[str, int] | None:
        """
        Ask which project to open and give its name and id.

        Shows the open project dialog; a typed name that does not exist yet is
        created through ``AddProjectDialog``. Canceling that second dialog goes back
        to the first.

        It is split out of :meth:`select_project` so that a caller that needs the id
        before deciding whether to build a new :class:`Project` (such as
        :meth:`~harness_designer.ui.mainframe.MainFrame.load_project`, which does
        nothing when the project that is already open is picked) can reuse the same
        picking and creation flow.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :returns: ``(project_name, project_id)``, or ``None`` if the user canceled.
        :rtype: tuple[str, int] | None
        """

        from ..ui.dialogs.project_dialog import OpenProjectDialog

        connector = mainframe.db_connector
        projects_table = mainframe.project_db.projects_table
        projects_table.refresh()

        project_names = [row[0] for row in projects_table.select('name')]

        dlg = OpenProjectDialog(mainframe, Config.last_project, project_names)
        try:
            res = dlg.exec()
            if res != QtWidgets.QDialog.DialogCode.Rejected:
                project_name = dlg.GetValue()
            else:
                return None
        finally:
            dlg.deleteLater()
        res = projects_table.select('id', name=project_name)

        if res:
            project_id = res[0][0]
        else:
            from ..ui.dialogs import add_project as _add_project

            dlg = _add_project.AddProjectDialog(mainframe, project_name, projects_table)
            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:

                project_name, creator, description, model_path, color_id = dlg.GetValue()

                if model_path:
                    model_id = _id_generator.generate_global_row_id(connector).bytes
                    connector.execute(
                        'INSERT INTO models3d (id, path) VALUES (?, ?);', (model_id, model_path))
                    connector.commit()
                else:
                    model_id = None

                project_id = projects_table.insert(project_name, description, creator, model_id, color_id).db_id
                _new_project_ids.add(project_id)
            else:
                return cls.resolve_project_id(mainframe)

        return project_name, project_id

    @classmethod
    @_check_types.do
    def select_project(cls, mainframe: "_ui.MainFrame") -> _Union["Project", None]:
        """
        Let the user pick a project and open it.

        The choice is remembered as the last project.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :returns: The opened project, or ``None`` if the user canceled.
        :rtype: :class:`Project` | None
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
    def add_electrical_symbol(self, obj: _electrical_symbol.ElectricalSymbol) -> None:
        """
        Put a symbol in the project's registry and count it.

        :param obj: The symbol object.
        :type obj: :class:`~harness_designer.objects.electrical_symbol.ElectricalSymbol`
        """

        self._electrical_symbols[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def delete_electrical_symbol(self, db_id: bytes) -> None:
        """
        Take a symbol out of the project's registry.

        :param db_id: Row id of the symbol.
        :type db_id: bytes
        """

        if self._electrical_symbols.pop(db_id, None) is not None:
            self.obj_count -= 1

    @property
    @_check_types.do
    def electrical_symbols(self) -> list[_electrical_symbol.ElectricalSymbol]:
        """
        Every registered symbol of the project.

        :returns: A new list of them.
        :rtype: list[:class:`~harness_designer.objects.electrical_symbol.ElectricalSymbol`]
        """

        return list(self._electrical_symbols.values())

    @_check_types.do
    def add_electrical_shape(self, obj: _electrical_shape.ElectricalShape) -> None:
        """
        Put a box or line in the project's registry and count it.

        :param obj: The shape object.
        :type obj: :class:`~harness_designer.objects.electrical_shape.ElectricalShape`
        """

        self._electrical_shapes[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def delete_electrical_shape(self, db_id: bytes) -> None:
        """
        Take a box or line out of the project's registry.

        :param db_id: Row id of the shape.
        :type db_id: bytes
        """

        if self._electrical_shapes.pop(db_id, None) is not None:
            self.obj_count -= 1

    @property
    @_check_types.do
    def electrical_shapes(self) -> list[_electrical_shape.ElectricalShape]:
        """
        Every registered box and line of the project.

        :returns: A new list of them.
        :rtype: list[:class:`~harness_designer.objects.electrical_shape.ElectricalShape`]
        """

        return list(self._electrical_shapes.values())

    @_check_types.do
    def add_electrical_trace(self, obj: _electrical_trace.ElectricalTrace) -> None:
        """
        Put a trace in the project's registry and count it.

        :param obj: The trace object.
        :type obj: :class:`~harness_designer.objects.electrical_trace.ElectricalTrace`
        """

        self._electrical_traces[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def delete_electrical_trace(self, db_id: bytes) -> None:
        """
        Take a trace out of the project's registry.

        :param db_id: Row id of the trace.
        :type db_id: bytes
        """

        if self._electrical_traces.pop(db_id, None) is not None:
            self.obj_count -= 1

    @property
    @_check_types.do
    def electrical_traces(self) -> list[_electrical_trace.ElectricalTrace]:
        """
        Every registered trace of the project.

        :returns: A new list of them.
        :rtype: list[:class:`~harness_designer.objects.electrical_trace.ElectricalTrace`]
        """

        return list(self._electrical_traces.values())

    @_check_types.do
    def refresh_electrical_traces(self, housing_id: bytes) -> None:
        """
        Redraw the traces of one housing, after one was added, changed or removed.

        :param housing_id: The project housing's row id.
        :type housing_id: bytes
        """

        for obj in list(self._electrical_traces.values()):
            if obj.db_obj.housing_id == housing_id:
                obj.objschematic.refresh()

    @_check_types.do
    def delete_note(self, db_id: bytes) -> None:
        """
        Take a note out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the note.
        :type db_id: bytes
        """

        if self._notes.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_note(self, obj: _note.Note) -> None:
        """
        Put a note in the project's registry and count it.

        :param obj: The note object.
        :type obj: :class:`~harness_designer.objects.note.Note`
        """

        self._notes[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_note(self, db_id: bytes) -> _note.Note:
        """
        The note object bound to a row id.

        :param db_id: Row id of the note.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.note.Note`
        """

        db_obj = self.ptables.pjt_notes_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def notes(self) -> list[_note.Note]:
        """
        Every registered note of the project.

        :returns: A new list of the notes.
        :rtype: list[:class:`~harness_designer.objects.note.Note`]
        """

        return list(self._notes.values())

    @_check_types.do
    def delete_seal(self, db_id: bytes) -> None:
        """
        Take a seal out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the seal.
        :type db_id: bytes
        """

        if self._seals.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_seal(self, obj: _seal.Seal) -> None:
        """
        Put a seal in the project's registry and count it.

        :param obj: The seal object.
        :type obj: :class:`~harness_designer.objects.seal.Seal`
        """

        self._seals[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_seal(self, db_id: bytes) -> _seal.Seal:
        """
        The seal object bound to a row id.

        :param db_id: Row id of the seal.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.seal.Seal`
        """

        db_obj = self.ptables.pjt_seals_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def seals(self) -> list[_seal.Seal]:
        """
        Every registered seal of the project.

        :returns: A new list of the seals.
        :rtype: list[:class:`~harness_designer.objects.seal.Seal`]
        """

        return list(self._seals.values())

    @_check_types.do
    def delete_terminal(self, db_id: bytes) -> None:
        """
        Take a terminal out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the terminal.
        :type db_id: bytes
        """

        if self._terminals.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_terminal(self, obj: _terminal.Terminal) -> None:
        """
        Put a terminal in the project's registry and count it.

        :param obj: The terminal object.
        :type obj: :class:`~harness_designer.objects.terminal.Terminal`
        """

        self._terminals[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_terminal(self, db_id: bytes) -> _terminal.Terminal:
        """
        The terminal object bound to a row id.

        :param db_id: Row id of the terminal.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.terminal.Terminal`
        """

        db_obj = self.ptables.pjt_terminals_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def terminals(self) -> list[_terminal.Terminal]:
        """
        Every registered terminal of the project.

        :returns: A new list of the terminals.
        :rtype: list[:class:`~harness_designer.objects.terminal.Terminal`]
        """

        return list(self._terminals.values())

    @_check_types.do
    def delete_cavity(self, db_id: bytes) -> None:
        """
        Take a cavity out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the cavity.
        :type db_id: bytes
        """

        if self._cavities.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_cavity(self, obj: _cavity.Cavity) -> None:
        """
        Put a cavity in the project's registry and count it.

        :param obj: The cavity object.
        :type obj: :class:`~harness_designer.objects.cavity.Cavity`
        """

        self._cavities[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_cavity(self, db_id: bytes) -> _cavity.Cavity:
        """
        The cavity object bound to a row id.

        :param db_id: Row id of the cavity.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.cavity.Cavity`
        """

        db_obj = self.ptables.pjt_cavities_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def cavities(self) -> list[_cavity.Cavity]:
        """
        Every registered cavity of the project.

        :returns: A new list of the cavities.
        :rtype: list[:class:`~harness_designer.objects.cavity.Cavity`]
        """

        return list(self._cavities.values())

    @_check_types.do
    def delete_tpa_lock(self, db_id: bytes) -> None:
        """
        Take a TPA lock out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the TPA lock.
        :type db_id: bytes
        """

        if self._tpa_locks.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_tpa_lock(self, obj: _tpa_lock.TPALock) -> None:
        """
        Put a TPA lock in the project's registry and count it.

        :param obj: The TPA lock object.
        :type obj: :class:`~harness_designer.objects.tpa_lock.TPALock`
        """

        self._tpa_locks[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_tpa_lock(self, db_id: bytes) -> _tpa_lock.TPALock:
        """
        The TPA lock object bound to a row id.

        :param db_id: Row id of the TPA lock.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.tpa_lock.TPALock`
        """

        db_obj = self.ptables.pjt_tpa_locks_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def tpa_locks(self) -> list[_tpa_lock.TPALock]:
        """
        Every registered TPA lock of the project.

        :returns: A new list of the TPA locks.
        :rtype: list[:class:`~harness_designer.objects.tpa_lock.TPALock`]
        """

        return list(self._tpa_locks.values())

    @_check_types.do
    def delete_wire_marker(self, db_id: bytes) -> None:
        """
        Take a wire marker out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the wire marker.
        :type db_id: bytes
        """

        if self._wire_markers.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_wire_marker(self, obj: _wire_marker.WireMarker) -> None:
        """
        Put a wire marker in the project's registry and count it.

        :param obj: The wire marker object.
        :type obj: :class:`~harness_designer.objects.wire_marker.WireMarker`
        """

        self._wire_markers[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_wire_marker(self, db_id: bytes) -> _wire_marker.WireMarker:
        """
        The wire marker object bound to a row id.

        :param db_id: Row id of the wire marker.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.wire_marker.WireMarker`
        """

        db_obj = self.ptables.pjt_wire_markers_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def wire_markers(self) -> list[_wire_marker.WireMarker]:
        """
        Every registered wire marker of the project.

        :returns: A new list of the wire markers.
        :rtype: list[:class:`~harness_designer.objects.wire_marker.WireMarker`]
        """

        return list(self._wire_markers.values())

    @_check_types.do
    def delete_wire_service_loop(self, db_id: bytes) -> None:
        """
        Take a wire service loop out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the wire service loop.
        :type db_id: bytes
        """

        if self._wire_service_loops.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_wire_service_loop(self, obj: _wire_service_loop.WireServiceLoop) -> None:
        """
        Put a wire service loop in the project's registry and count it.

        :param obj: The wire service loop object.
        :type obj: :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`
        """

        self._wire_service_loops[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_wire_service_loop(self, db_id: bytes) -> _wire_service_loop.WireServiceLoop:
        """
        The wire service loop object bound to a row id.

        :param db_id: Row id of the wire service loop.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`
        """

        db_obj = self.ptables.pjt_wire_service_loops_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def wire_service_loops(self) -> list[_wire_service_loop.WireServiceLoop]:
        """
        Every registered wire service loop of the project.

        :returns: A new list of the wire service loops.
        :rtype: list[:class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`]
        """

        return list(self._wire_service_loops.values())

    @_check_types.do
    def delete_circuit(self, db_id: bytes) -> None:
        """
        Take a circuit out of the project's registry.

        Only the registry entry is dropped; the row and the object's own teardown are
        :meth:`~harness_designer.objects.circuit.Circuit.delete`'s job.

        :param db_id: Row id of the circuit.
        :type db_id: bytes
        """

        if self._circuits.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_circuit(self, obj: _circuit.Circuit) -> None:
        """
        Put a circuit in the project's registry and count it.

        :param obj: The circuit to register.
        :type obj: :class:`~harness_designer.objects.circuit.Circuit`
        """

        self._circuits[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_circuit(self, db_id: bytes) -> _circuit.Circuit:
        """
        The circuit object bound to a row id.

        :param db_id: Row id of the circuit.
        :type db_id: bytes

        :returns: The circuit object.
        :rtype: :class:`~harness_designer.objects.circuit.Circuit`
        """

        db_obj = self.ptables.pjt_circuits_table[db_id]
        return db_obj.get_object()

    @_check_types.do
    def create_circuit(self, circuit_num: int | None = None, name: str = '',
                       description: str = '') -> _circuit.Circuit:
        """
        Create a circuit: insert its row, wrap it and register it.

        The one place a circuit comes into being after the project has loaded, so the
        property panel, the wire handlers and the circuit editor all end up with a
        registered object and an object browser node.

        :param circuit_num: The circuit number. ``None`` takes the next free number
                            (``PJTCircuitsTable.next_circuit_num``).
        :type circuit_num: int | None

        :param name: The circuit's name.
        :type name: str

        :param description: The circuit's description.
        :type description: str

        :returns: The new circuit object.
        :rtype: :class:`~harness_designer.objects.circuit.Circuit`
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
        """
        Merge one circuit into another and delete the emptied one.

        :param keep_id: Row id of the circuit that survives.
        :type keep_id: bytes

        :param drop_id: Row id of the circuit whose members move to *keep_id* and
                        which is then deleted (object, browser node and row).
        :type drop_id: bytes
        """

        circuits_table = self.ptables.pjt_circuits_table
        circuits_table[keep_id].merge_from(circuits_table[drop_id])

        self.get_circuit(drop_id).delete()

    @property
    @_check_types.do
    def circuits(self) -> list[_circuit.Circuit]:
        """
        Every registered circuit of the project.

        :returns: A new list of the circuits.
        :rtype: list[:class:`~harness_designer.objects.circuit.Circuit`]
        """

        return list(self._circuits.values())

    @_check_types.do
    def delete_cpa_lock(self, db_id: bytes) -> None:
        """
        Take a CPA lock out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the CPA lock.
        :type db_id: bytes
        """

        if self._cpa_locks.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_cpa_lock(self, obj: _cpa_lock.CPALock) -> None:
        """
        Put a CPA lock in the project's registry and count it.

        :param obj: The CPA lock object.
        :type obj: :class:`~harness_designer.objects.cpa_lock.CPALock`
        """

        self._cpa_locks[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_cpa_lock(self, db_id: bytes) -> _cpa_lock.CPALock:
        """
        The CPA lock object bound to a row id.

        :param db_id: Row id of the CPA lock.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.cpa_lock.CPALock`
        """

        db_obj = self.ptables.pjt_cpa_locks_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def cpa_locks(self) -> list[_cpa_lock.CPALock]:
        """
        Every registered CPA lock of the project.

        :returns: A new list of the CPA locks.
        :rtype: list[:class:`~harness_designer.objects.cpa_lock.CPALock`]
        """

        return list(self._cpa_locks.values())

    @_check_types.do
    def delete_cover(self, db_id: bytes) -> None:
        """
        Take a cover out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the cover.
        :type db_id: bytes
        """

        if self._covers.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_cover(self, obj: _cover.Cover) -> None:
        """
        Put a cover in the project's registry and count it.

        :param obj: The cover object.
        :type obj: :class:`~harness_designer.objects.cover.Cover`
        """

        self._covers[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_cover(self, db_id: bytes) -> _cover.Cover:
        """
        The cover object bound to a row id.

        :param db_id: Row id of the cover.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.cover.Cover`
        """

        db_obj = self.ptables.pjt_covers_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def covers(self) -> list[_cover.Cover]:
        """
        Every registered cover of the project.

        :returns: A new list of the covers.
        :rtype: list[:class:`~harness_designer.objects.cover.Cover`]
        """

        return list(self._covers.values())

    @_check_types.do
    def delete_boot(self, db_id: bytes) -> None:
        """
        Take a boot out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the boot.
        :type db_id: bytes
        """

        if self._boots.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_boot(self, obj: _boot.Boot) -> None:
        """
        Put a boot in the project's registry and count it.

        :param obj: The boot object.
        :type obj: :class:`~harness_designer.objects.boot.Boot`
        """

        self._boots[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_boot(self, db_id: bytes) -> _boot.Boot:
        """
        The boot object bound to a row id.

        :param db_id: Row id of the boot.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.boot.Boot`
        """

        db_obj = self.ptables.pjt_boots_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def boots(self) -> list[_boot.Boot]:
        """
        Every registered boot of the project.

        :returns: A new list of the boots.
        :rtype: list[:class:`~harness_designer.objects.boot.Boot`]
        """

        return list(self._boots.values())

    @_check_types.do
    def delete_transition(self, db_id: bytes) -> None:
        """
        Take a transition out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the transition.
        :type db_id: bytes
        """

        if self._transitions.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_transition(self, obj: _transition.Transition) -> None:
        """
        Put a transition in the project's registry and count it.

        :param obj: The transition object.
        :type obj: :class:`~harness_designer.objects.transition.Transition`
        """

        self._transitions[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_transition(self, db_id: bytes) -> _transition.Transition:
        """
        The transition object bound to a row id.

        :param db_id: Row id of the transition.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.transition.Transition`
        """

        db_obj = self.ptables.pjt_transitions_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def transitions(self) -> list[_transition.Transition]:
        """
        Every registered transition of the project.

        :returns: A new list of the transitions.
        :rtype: list[:class:`~harness_designer.objects.transition.Transition`]
        """

        return list(self._transitions.values())

    @_check_types.do
    def delete_housing(self, db_id: bytes) -> None:
        """
        Take a housing out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the housing.
        :type db_id: bytes
        """

        if self._housings.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_housing(self, obj: _housing.Housing) -> None:
        """
        Put a housing in the project's registry and count it.

        :param obj: The housing object.
        :type obj: :class:`~harness_designer.objects.housing.Housing`
        """

        self._housings[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_housing(self, db_id: bytes) -> _housing.Housing:
        """
        The housing object bound to a row id.

        :param db_id: Row id of the housing.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.housing.Housing`
        """

        db_obj = self.ptables.pjt_housings_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def housings(self) -> list[_housing.Housing]:
        """
        Every registered housing of the project.

        :returns: A new list of the housings.
        :rtype: list[:class:`~harness_designer.objects.housing.Housing`]
        """

        return list(self._housings.values())

    @_check_types.do
    def delete_splice(self, db_id: bytes) -> None:
        """
        Take a splice out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the splice.
        :type db_id: bytes
        """

        if self._splices.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_splice(self, obj: _splice.Splice) -> None:
        """
        Put a splice in the project's registry and count it.

        :param obj: The splice object.
        :type obj: :class:`~harness_designer.objects.splice.Splice`
        """

        self._splices[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_splice(self, db_id: bytes) -> _splice.Splice:
        """
        The splice object bound to a row id.

        :param db_id: Row id of the splice.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.splice.Splice`
        """

        db_obj = self.ptables.pjt_splices_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def splices(self) -> list[_splice.Splice]:
        """
        Every registered splice of the project.

        :returns: A new list of the splices.
        :rtype: list[:class:`~harness_designer.objects.splice.Splice`]
        """

        return list(self._splices.values())

    @_check_types.do
    def delete_wire(self, db_id: bytes) -> None:
        """
        Take a wire out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the wire.
        :type db_id: bytes
        """

        if self._wires.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_wire(self, obj: _wire.Wire) -> None:
        """
        Put a wire in the project's registry and count it.

        :param obj: The wire object.
        :type obj: :class:`~harness_designer.objects.wire.Wire`
        """

        self._wires[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_wire(self, db_id: bytes) -> _wire.Wire:
        """
        The wire object bound to a row id.

        :param db_id: Row id of the wire.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.wire.Wire`
        """

        db_obj = self.ptables.pjt_wires_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def wires(self) -> list[_wire.Wire]:
        """
        Every registered wire of the project.

        :returns: A new list of the wires.
        :rtype: list[:class:`~harness_designer.objects.wire.Wire`]
        """

        return list(self._wires.values())

    @_check_types.do
    def delete_cable(self, db_id: bytes) -> None:
        """
        Take a cable out of the project's registry.

        The object count drops by one when it was registered.

        :param db_id: The cable's row id.
        :type db_id: bytes
        """

        if self._cables.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_cable(self, obj: _cable.Cable) -> None:
        """
        Put a placed cable in the project's registry and count it.

        :param obj: The cable.
        :type obj: :class:`~harness_designer.objects.cable.Cable`
        """

        self._cables[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_cable(self, db_id: bytes) -> _cable.Cable:
        """
        The cable object bound to a row id.

        :param db_id: The cable's row id.
        :type db_id: bytes

        :returns: The cable object.
        :rtype: :class:`~harness_designer.objects.cable.Cable`
        """

        return self.ptables.pjt_cables_table[db_id].get_object()

    @_check_types.do
    def reload_cable_looks(self, part_id: bytes) -> None:
        """
        Draw every placed cable of one catalog wire, and its leads, again.

        The conductors' colours and sizes are the catalog's, so an edit of the part
        changes all of them.

        :param part_id: The catalog wire's row id.
        :type part_id: bytes
        """

        for cable in self.cables:
            if cable.db_obj.part_id == part_id:
                cable.reload_looks()

    @property
    @_check_types.do
    def cables(self) -> list[_cable.Cable]:
        """
        Every placed cable.

        :returns: A new list of the cables.
        :rtype: list[:class:`~harness_designer.objects.cable.Cable`]
        """

        return list(self._cables.values())

    @property
    @_check_types.do
    def schematic_wires(self) -> list:
        """
        Every wire the schematic draws or routes.

        That is the project's wires plus the cable conductors that are drawn there (a
        :class:`~harness_designer.objects.cable_conductor.ConductorRun` answers what
        the router asks of a wire). The router, the overlap sweep and Auto Arrange
        read this instead of :attr:`wires`, so that a conductor is an obstacle and is
        rerouted like any other wire.

        :returns: The wire objects followed by the drawn conductor runs.
        :rtype: list
        """

        runs = [node.run for cable in self._cables.values() for node in cable.drawn_conductor_objects()
                if node.run is not None]

        return list(self.wires) + runs

    @_check_types.do
    def delete_wire_layout(self, db_id: bytes) -> None:
        """
        Take a wire layout out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the wire layout.
        :type db_id: bytes
        """

        if self._wire_layouts.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_wire_layout(self, obj: _wire_layout.WireLayout) -> None:
        """
        Put a wire layout in the project's registry and count it.

        :param obj: The wire layout object.
        :type obj: :class:`~harness_designer.objects.wire_layout.WireLayout`
        """

        self._wire_layouts[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @property
    @_check_types.do
    def wire_layouts(self) -> list[_wire_layout.WireLayout]:
        """
        Every registered wire layout of the project.

        :returns: A new list of the wire layouts.
        :rtype: list[:class:`~harness_designer.objects.wire_layout.WireLayout`]
        """

        return list(self._wire_layouts.values())

    @_check_types.do
    def delete_bundle(self, db_id: bytes) -> None:
        """
        Take a bundle out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the bundle.
        :type db_id: bytes
        """

        if self._bundles.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_bundle(self, obj: _bundle.Bundle) -> None:
        """
        Put a bundle in the project's registry and count it.

        :param obj: The bundle object.
        :type obj: :class:`~harness_designer.objects.bundle.Bundle`
        """

        self._bundles[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_bundle(self, db_id: bytes) -> _bundle.Bundle:
        """
        The bundle object bound to a row id.

        :param db_id: Row id of the bundle.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.bundle.Bundle`
        """

        db_obj = self.ptables.pjt_bundles_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def bundles(self) -> list[_bundle.Bundle]:
        """
        Every registered bundle of the project.

        :returns: A new list of the bundles.
        :rtype: list[:class:`~harness_designer.objects.bundle.Bundle`]
        """

        return list(self._bundles.values())

    @_check_types.do
    def delete_bundle_layout(self, db_id: bytes) -> None:
        """
        Take a bundle layout out of the project's registry.

        The object count drops by one when it was registered. The database row is
        not touched.

        :param db_id: Row id of the bundle layout.
        :type db_id: bytes
        """

        if self._bundle_layouts.pop(db_id, None) is not None:
            self.obj_count -= 1

    @_check_types.do
    def add_bundle_layout(self, obj: _bundle_layout.BundleLayout) -> None:
        """
        Put a bundle layout in the project's registry and count it.

        :param obj: The bundle layout object.
        :type obj: :class:`~harness_designer.objects.bundle_layout.BundleLayout`
        """

        self._bundle_layouts[obj.db_obj.db_id] = obj
        self.obj_count += 1

    @_check_types.do
    def get_bundle_layout(self, db_id: bytes) -> _bundle_layout.BundleLayout:
        """
        The bundle layout object bound to a row id.

        :param db_id: Row id of the bundle layout.
        :type db_id: bytes

        :returns: The object bound to that row.
        :rtype: :class:`~harness_designer.objects.bundle_layout.BundleLayout`
        """

        db_obj = self.ptables.pjt_bundle_layouts_table[db_id]
        return db_obj.get_object()

    @property
    @_check_types.do
    def bundle_layouts(self) -> list[_bundle_layout.BundleLayout]:
        """
        Every registered bundle layout of the project.

        :returns: A new list of the bundle layouts.
        :rtype: list[:class:`~harness_designer.objects.bundle_layout.BundleLayout`]
        """

        return list(self._bundle_layouts.values())
