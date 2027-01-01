# © 2025-2026 Kevin G. Schlosser

"""A per-wire safety net for peg-board/3D slack and rope-pull reconcile.

Every existing trigger for ``rope_pull_handler.realize_length_change``
(``drag_handlers.editor_3d.generic.Generic._realize_pegboard_length``,
``resolve_rigid_move``, and so on) is an explicit call made by whichever
drag handler happens to be moving a point that matters to a wire. Each
one of those has to correctly enumerate every point that could matter --
confirmed live, 2026-10-12, that at least one of them (a housing drag)
didn't, letting a wire stretch straight past its real length with
nothing ever pulling back.

:class:`WireSlackHandler` closes that gap from the other direction: one
instance is owned by each ``objects.wire.Wire`` facade, and it binds its
own callback directly onto every one of that wire's own points, in both
views, so ANY move of ANY of them -- however it happens, from wherever,
enumerated by the mover or not -- re-runs this wire's own reconcile. It
is a supplement to the existing explicit call sites, not a replacement
for them: a bound callback only ever fires AFTER a point has already
moved, so it can reshape this wire's own interior/slack to match, but it
can never retroactively stop an anchor from having been dragged too far
in the first place -- that still has to be prevented at the mover's own
call site (see ``drag_handlers.editor_pegboard.generic.Generic.__init__``'s
own ``_point_starts`` enumeration for exactly this kind of fix).
"""

from typing import TYPE_CHECKING, Union as _Union

import contextlib
import weakref

from . import rope_pull_handler as _rope_pull_handler
from . import rope_board as _rope_board
from .. import check_types as _check_types
from .. import logger as _logger
from .. import step_batch as _step_batch
from .. import debug as _debug
from .. import mouse_log as _mouse_log


if TYPE_CHECKING:
    from ..objects import wire as _wire_obj
    from ..objects import cable as _cable_obj


class WireSlackHandler:
    """
    Per-wire safety net that reconciles slack whenever a wire's points move.

    It binds its own callbacks onto every start, stop and waypoint point of a wire
    (or cable), in both the 3D and peg board views, see the module docstring.

    It holds no reference to any ``Point``: each ``Point.bind()`` call stores only
    a weak reference back to this handler's bound method, so a point dropped from
    the route (replaced or deleted) simply stops mattering and nothing here needs
    to unbind it. The handler's own lifetime is tied to whatever holds it (the
    owning ``Wire`` facade, as a plain attribute); once that is gone, every one of
    those weak references dies too and the bindings stop firing.

    A DELETED wire is not gone yet, though: its facade and this handler refer to
    each other, so both live on until the garbage collector breaks the cycle, and
    until then this handler would keep answering moves of the wire's points,
    reconciling a wire whose row no longer exists (``KeyError`` from the table,
    seen when a wire service loop was added: it deletes the piece of wire it
    replaces, then moves the very point that piece was bound to). So
    ``Wire.delete`` calls :meth:`release`, after which this handler does nothing.

    :cvar _reconciling_any: Set while any instance is reconciling.
    :cvar _loading: Number of project loads running, see :meth:`loading`.
    """

    # Shared by EVERY instance -- deliberately a class attribute, not
    # set per-instance in __init__ -- see _reconcile's own comment on
    # why a guard scoped to just one wire isn't enough to stop a
    # housing move from recursing through several different wires'
    # own handlers, each nested inside the last.
    _reconciling_any = False

    # How many project loads are running (see :meth:`loading`). Shared by every instance: while a project loads nothing is reconciled.
    _loading = 0

    # The add sessions (a wire, cable or bundle being placed) that are running, see :meth:`add_started`. Weak: a session that is
    # dropped without ending cannot hold reconciling off for good.
    _adding: "weakref.WeakSet" = weakref.WeakSet()

    # The handlers that were asked to reconcile while an add session was running; they are fitted when the last one ends.
    _waiting: "weakref.WeakSet" = weakref.WeakSet()

    @classmethod
    def add_started(cls, session) -> None:
        """
        Hold reconciling off while an add session (a wire, cable or bundle being placed) runs.

        Every step of the placement moves the new object's points, and each move would re-fit the wire's board route and run
        the rope pull, which costs tens of milliseconds a step. Nothing is reconciled until :meth:`add_ended`.

        :param session: The add handler.
        :type session: :class:`~harness_designer.add_handlers.base.AddHandlerBase`
        """

        cls._adding.add(session)

    @classmethod
    @_mouse_log.MOUSE_LOG.timed('wire_slack.add_ended')
    def add_ended(cls, session) -> None:
        """
        End the hold of an add session and, once the last one has ended, reconcile what was asked for meanwhile.

        Called by the add handler when it reports that it is finished (``is_finished``: the object clears the handler
        without calling ``delete`` when a session finishes) and by its ``delete`` (a cancel from outside); the second call
        does nothing.

        :param session: The add handler.
        :type session: :class:`~harness_designer.add_handlers.base.AddHandlerBase`
        """

        # a session that already ended (is_finished reports it, then delete may follow) is not ended twice
        if session not in cls._adding:
            return

        cls._adding.discard(session)

        if cls._adding:
            return

        waiting = list(cls._waiting)
        cls._waiting.clear()

        for handler in waiting:
            try:
                handler._reconcile()
            except Exception as err:  # NOQA
                _logger.traceback(err, 'wire slack: the fit after an add session failed')

    @classmethod
    @contextlib.contextmanager
    def loading(cls):
        """
        Context manager to wrap a project's load in; nothing reconciles inside it.

        A saved project's geometry is already right and is the authority. Objects being
        built one after another (a cable laying its split points on the trunk, a layout
        binding its point) move points that would each re-fit the wires in a project
        only half built, and the re-fit deletes route layouts the load has not reached
        yet (``KeyError`` out of the load of the next one).

        :returns: A context manager, usable in a ``with`` block.
        :rtype: contextlib._GeneratorContextManager
        """

        cls._loading += 1

        try:
            yield
        finally:
            cls._loading -= 1

    @_check_types.do
    def __init__(self, wire: _Union["_wire_obj.Wire", "_cable_obj.Cable"]):
        """
        Bind to the wire's current points in both views.

        A placed cable is a chain the solver treats as it does a wire (free ends, no
        stubs, no layouts), so it gets the same safety net.

        :param wire: The wire or cable facade that owns this handler.
        :type wire: :class:`~harness_designer.objects.wire.Wire` |
                    :class:`~harness_designer.objects.cable.Cable`
        """

        # a placed cable is a chain the solver treats as it does a wire (free ends, no stubs, no layouts): it has the same safety net
        self._wire = wire
        self._released = False
        self._suspended = 0

        # What register_3d()/register_pegboard() bound LAST time, as weak
        # refs -- not strong refs, so this still holds no Point reference
        # (see the class docstring) -- purely so the next call can unbind
        # from exactly those points before rebinding the current set. A
        # point that's gone (dropped from the route, GC'd) just yields a
        # dead ref, skipped on unbind.
        self._bound_3d_refs: list[weakref.ref] = []
        self._bound_pegboard_refs: list[weakref.ref] = []

        self.register_3d()
        self.register_pegboard()

    @staticmethod
    @_debug.logfunc
    @_check_types.do
    def _rebind(refs: list[weakref.ref], points: list, callback) -> list[weakref.ref]:  # NOQA -- points/callback: no clean static type here
        """
        Move a callback from the previously bound points to a new set of points.

        Mirrors the unbind-then-rebind idiom of ``objects_3d.wire.Wire._bind_waypoints``.
        Without the unbind half, registering again on every call (this runs on every
        ``refresh_waypoints()``, including a bare mid-drag reposition that never adds
        or removes a waypoint, see ``rope_pull_handler._apply_mid_drag``) piles up one
        extra duplicate binding per call on the points that stay the same across calls
        (start and stop, almost always). Confirmed live (2026-10-13): a drag with only
        two wires went "amazingly slow" and visibly corrupted point positions, both
        symptoms of this unbounded growth of the per-point callback list (each callback
        still only fires once per update thanks to ``CallbackMixin``'s own dedup, but
        the list it has to scan to find that out keeps growing every frame of the
        drag).

        :param refs: Weak references to the points bound last time. Dead ones are
                     skipped.
        :type refs: list[weakref.ref]

        :param points: The points to bind now.
        :type points: list

        :param callback: The bound method to move.
        :type callback: collections.abc.Callable

        :returns: Weak references to *points*, to pass as *refs* next time.
        :rtype: list[weakref.ref]
        """

        for ref in refs:
            point = ref()
            if point is not None:
                point.unbind(callback)

        for point in points:
            point.bind(callback)

        return [weakref.ref(point) for point in points]

    @_check_types.do
    def register_3d(self) -> None:
        """
        Bind, or re-bind, to the wire's current 3D start, stop and waypoints.

        Safe to call again after the waypoint list changes: it unbinds from whatever
        was bound last time first (see :meth:`_rebind`), so a point no longer part of
        the route stops mattering at once. Called from
        ``objects_3d.wire.Wire.refresh_waypoints``, the same place that re-binds that
        view's own ``_update_position`` callback when the route changes. Does nothing
        after :meth:`release`.
        """

        if self._released:
            return

        obj3d = self._wire.obj3d
        points = [obj3d.start_position, obj3d.stop_position]
        points.extend(waypoint.point for waypoint in self._wire.db_obj.waypoints3d)

        self._bound_3d_refs = self._rebind(self._bound_3d_refs, points, self._on_3d_changed)

    @_debug.logfunc
    @_check_types.do
    def register_pegboard(self) -> None:
        """
        Bind, or re-bind, to the wire's current peg board points.

        The peg board mirror of :meth:`register_3d`, called from
        ``objects_pegboard.wire.Wire.refresh_waypoints``.

        Only ONE point per rigidly coupled group at each end is bound. A terminal
        seated in a housing cavity gives the wire's end up to three such points: the
        terminal's ``attach_position_pegboard`` (the wire's true start or stop anchor),
        the terminal's ``wire_position_pegboard`` stub and the cavity's
        ``wire_position_pegboard`` stub, the structural stub waypoints that
        :func:`rope_pull_handler.stub_boundary_for_chain` already identifies for
        another reason (excluding them from the rope pull solver's free interior).
        All three only ever move together:
        ``PJTHousing._update_position_pegboard`` carries every one of a seated
        terminal's points by the same delta every time the housing moves, and no path
        moves one without the other two. Binding to all three made one housing move
        fire this wire's full reconcile three times (confirmed live, 2026-10-16: the
        dominant cost of a housing plus wire peg board drag). Binding to the INNERMOST
        point present at each end (the cavity's stub if seated, else the terminal's
        stub, else the wire's own start or stop anchor when that end is not on a
        terminal) observes the same rigid movement with exactly one callback.

        The free interior waypoints in between, which the rope pull solver can move
        independently, are each still bound.
        """

        if self._released:
            return

        wire_db_obj = self._wire.db_obj
        ptables = self._wire.mainframe.project.ptables
        leading, trailing = _rope_pull_handler.stub_boundary_for_chain(ptables, wire_db_obj)

        objpegboard = self._wire.objpegboard
        # the route as it is now: during a drag its bends are not stored yet
        route = _rope_board.board_for(ptables).route(wire_db_obj.db_id, wire_db_obj.route_table)
        waypoints = [node.point for node in route]
        tail_start = len(waypoints) - trailing

        start_point = objpegboard.start_position
        if leading:
            start_point = waypoints[leading - 1]

        stop_point = objpegboard.stop_position
        if trailing:
            stop_point = waypoints[tail_start]

        points = [start_point, stop_point]
        # a bend the drag has not stored yet is only ever moved by the rope pull itself
        points.extend(node.point for node in route[leading:tail_start] if node.point_id is not None)

        self._bound_pegboard_refs = self._rebind(
            self._bound_pegboard_refs, points, self._on_pegboard_changed)

    @_debug.logfunc
    @_check_types.do
    def unregister_pegboard(self) -> None:
        """
        Unbind from every currently tracked peg board point without re-binding.

        See :meth:`_reconcile`, which does this right before running the calculation
        that repositions those same points.
        """

        for ref in self._bound_pegboard_refs:
            point = ref()
            if point is not None:
                point.unbind(self._on_pegboard_changed)

        self._bound_pegboard_refs = []

    @contextlib.contextmanager
    def suspended(self):
        """
        Context manager inside which this handler does not reconcile.

        For a change that moves several of the wire's points one after the other and
        lands on a shape that is right as a whole (a cable seeded onto the board, an
        end moved by a split), where the steps in between would be read as a wire that
        is too long or too short and "fixed". Nothing is reconciled on leaving either;
        the caller asks for that with :meth:`reconcile` when it wants it.

        :returns: A context manager, usable in a ``with`` block.
        :rtype: contextlib._GeneratorContextManager
        """

        self._suspended += 1

        try:
            yield
        finally:
            self._suspended -= 1

    @_check_types.do
    def reconcile(self) -> None:
        """
        Fit the board's route to the wire's length now.

        This is what a move of one of its points does by itself.
        """

        self._reconcile()

    @_check_types.do
    def release(self) -> None:
        """
        Stop answering point moves for good, because the wire was deleted.

        Unbinds from every point it is bound to and makes every later call a no-op
        (``register_3d``/``register_pegboard`` bind nothing and :meth:`_reconcile`
        returns), so the deleted wire's row is never looked up again. Called by
        ``Wire.delete``.
        """

        self._released = True

        for refs, callback in ((self._bound_3d_refs, self._on_3d_changed),
                               (self._bound_pegboard_refs, self._on_pegboard_changed)):
            for ref in refs:
                point = ref()

                if point is not None:
                    point.unbind(callback)

        self._bound_3d_refs = []
        self._bound_pegboard_refs = []

    @_check_types.do
    def _on_3d_changed(self, point) -> None:  # NOQA -- point unused, Point.bind's own callback contract
        """
        Reconcile after one of the wire's 3D points moved.

        During a drag step the reconcile is deferred so it runs once, when the step
        ends and the wires have been rebuilt.

        :param point: The point that moved; unused, it is part of the ``Point.bind``
                      callback contract.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        # during a drag step: once, when the step ends and the wires have been rebuilt
        if _step_batch.later(self._reconcile, last=True):
            return

        self._reconcile()

    @_debug.logfunc
    @_check_types.do
    def _on_pegboard_changed(self, point) -> None:
        """
        Reconcile after one of the wire's peg board points moved.

        The point that moved is the one the user is dragging, so it is passed on as
        held: the rope pull must not pull it back while something else can give.

        :param point: The point that moved.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        # The point that moved is the one the user is dragging: the rope-pull
        # must not pull it back while something else can give.
        self._reconcile(point.db_id[:-2])

    @_mouse_log.MOUSE_LOG.timed('wire_slack.reconcile')
    @_debug.logfunc
    @_check_types.do
    def _reconcile(self, held_point_id: bytes | None = None) -> None:
        """
        Run this wire's slack and rope pull reconcile.

        Nothing happens after :meth:`release`, inside :meth:`suspended` or
        :meth:`loading`, while another reconcile is running, or while the rope pull
        handler is committing. A commit (``rope_pull_handler._commit_points``) already
        reconciles every chain its cascade touched, and the points it moves fire this
        callback synchronously: re-entering ran a second ``_apply_mid_drag`` on the
        SAME overlay/offline store while the outer one was mid-loop, corrupting the far
        end stub entries of a wire attached at both ends (see
        ``rope_pull_handler.is_committing()``; the class flag alone only covers a
        reconcile started by this handler).

        The guard is :attr:`_reconciling_any`, shared by every instance, because a per
        wire guard isn't enough: a housing move cascades through several DIFFERENT
        wires' points (``PJTHousing._update_position_pegboard`` touches a seated
        terminal's attach point, its wire stub point and its cavity's wire stub point
        for every terminal on the housing, each a separate ``Point.bind()`` callback),
        and the rope pull cascade this triggers can also move another wire's waypoints
        while reconciling this one. That second wire's handler would pass a per-wire
        guard, nesting full reconciles on the same call stack, and one of them
        recalculating geometry creates or resizes a real GL VBO. Confirmed live
        (2026-10-14): nested three deep, that VBO creation returned ``GLError 1282
        invalid operation``, since OpenGL's per-context state was never designed to be
        changed reentrantly. Skipping the nested call does not leave the other wire
        unreconciled: the cascade that moved its points reconciles it through
        ``rope_pull_handler``'s own ``_evaluate_points``/``_commit_points`` entries.
        This handler is always a redundant safety net call, never the only place it
        happens.

        ``realize_length_change`` also repositions this wire's own peg board waypoints
        one at a time (``_reconcile_interior``/``_apply_mid_drag``), so the peg board
        points are unbound first (:meth:`unregister_pegboard`) and re-registered in
        ``finally``, so that nothing those moves touch reaches any handler and a raised
        exception can't leave the wire unbound. Only the peg board side needs this, as
        this calculation never touches a 3D point.

        While a gesture is open the call passes ``in_progress``, as every other drag
        frame call does, so it only repositions and never creates or destroys a real
        ``WireLayout`` on every frame.

        :param held_point_id: Id of the point being moved, which the solver keeps
                              where it is.
        :type held_point_id: bytes | None
        """

        # The wire was deleted (see release): its row is gone, so there is nothing to reconcile and looking it up raises KeyError.
        if self._released or self._suspended or WireSlackHandler._loading:
            return

        # A wire, cable or bundle is being placed: the fit is made once, when the session ends (add_ended)
        if WireSlackHandler._adding:
            WireSlackHandler._waiting.add(self)
            return

        # A commit (rope_pull_handler._commit_points) already reconciles
        # every chain its own cascade touched, and the points it moves
        # fire this very callback synchronously -- re-entering here ran a
        # second _apply_mid_drag on the SAME overlay/offline store while
        # the outer one was mid-loop, corrupting the far-end stub entries
        # of a wire attached at both ends. See rope_pull_handler.
        # is_committing(). The class-level flag alone only covers a
        # reconcile started by this handler, not one started by a drag or
        # 3D call site.
        if WireSlackHandler._reconciling_any or _rope_pull_handler.is_committing():
            return

        WireSlackHandler._reconciling_any = True
        try:
            self.unregister_pegboard()

            mainframe = self._wire.mainframe
            in_progress = mainframe.project.ptables.gesture_depth > 0
            _rope_pull_handler.realize_length_change(
                mainframe, self._wire.db_obj, in_progress=in_progress, held_point_id=held_point_id, tolerate_stretch=True)
        finally:
            # The flag is cleared even when re-registering raises: left set, it would make every wire's reconcile return early for the
            # rest of the session.
            try:
                self.register_pegboard()
            finally:
                WireSlackHandler._reconciling_any = False
