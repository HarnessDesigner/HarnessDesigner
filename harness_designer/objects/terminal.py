# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a placed terminal and the wires crimped into it.
"""

from typing import TYPE_CHECKING, Union as _Union

import math
import weakref

from . import ObjectBase as _ObjectBase
from .objects_schematic import terminal as _terminal_schematic
from .objects_3d import terminal as _terminal_3d
from .objects_pegboard import terminal as _terminal_pegboard
from .objects_pegboard import base_pegboard as _base_pegboard
from ..wire_routing import reroute as _wire_reroute
from . import wire_layout as _wire_layout
from ..geometry import point as _point
from .. import check_types as _check_types
from ..crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from ..database.project_db import pjt_point3d as _pjt_point3d
    from ..database.project_db import pjt_point_pegboard as _pjt_point_pegboard
    from .. import ui as _ui
    from ..database.project_db import pjt_terminal as _pjt_terminal
    from . import wire as _wire_obj


# The editors (``CanvasBase._editor_name``) in which selecting a terminal selects
# the cavity it sits in instead -- see Terminal.set_selected.
_CAVITY_SELECTING_EDITORS = ('editor3d', 'editor_pegboard')


@_check_types.do
def _wire_end_id(wire_db, end: str, view: str) -> bytes | None:
    """
    The point id one end of a wire uses in one view.

    The branches are explicit rather than a column name built from strings, so
    that a misspelled column fails at the line that reads it.

    :param wire_db: The wire's row.
    :type wire_db: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :param end: ``'start'``; anything else is taken as the stop end.
    :type end: str

    :param view: ``'3d'`` or ``'pegboard'``; anything else is the schematic.
    :type view: str

    :returns: The point's row id.
    :rtype: bytes | None
    """

    if end == 'start':
        if view == '3d':
            return wire_db.start_position3d_id
        if view == 'pegboard':
            return wire_db.start_position_pegboard_id
        return wire_db.start_position2d_id

    if view == '3d':
        return wire_db.stop_position3d_id
    if view == 'pegboard':
        return wire_db.stop_position_pegboard_id
    return wire_db.stop_position2d_id


@_check_types.do
def _set_wire_end_id(wire_db, end: str, view: str, value: bytes) -> None:
    """
    Point one end of a wire at a point id in one view.

    The counterpart of :func:`_wire_end_id`.

    :param wire_db: The wire's row.
    :type wire_db: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :param end: ``'start'``; anything else is taken as the stop end.
    :type end: str

    :param view: ``'3d'`` or ``'pegboard'``; anything else is the schematic.
    :type view: str

    :param value: Row id of the new point.
    :type value: bytes
    """

    if end == 'start':
        if view == '3d':
            wire_db.start_position3d_id = value
        elif view == 'pegboard':
            wire_db.start_position_pegboard_id = value
        else:
            wire_db.start_position2d_id = value
        return

    if view == '3d':
        wire_db.stop_position3d_id = value
    elif view == 'pegboard':
        wire_db.stop_position_pegboard_id = value
    else:
        wire_db.stop_position2d_id = value


@_check_types.do
def _wire_end_point(wire_db, end: str, view: str):
    """
    The point object one end of a wire resolves to in one view.

    :param wire_db: The wire's row.
    :type wire_db: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :param end: ``'start'``; anything else is taken as the stop end.
    :type end: str

    :param view: ``'3d'`` or ``'pegboard'``; anything else is the schematic.
    :type view: str

    :returns: The row's position for that end, or ``None``.
    :rtype: :class:`~harness_designer.geometry.point.Point` | None
    """

    if end == 'start':
        if view == '3d':
            return wire_db.start_position3d
        if view == 'pegboard':
            return wire_db.start_position_pegboard
        return wire_db.start_position2d

    if view == '3d':
        return wire_db.stop_position3d
    if view == 'pegboard':
        return wire_db.stop_position_pegboard
    return wire_db.stop_position2d


@capturable()
class Terminal(_ObjectBase):
    """
    A placed terminal, its editor views and the wires attached to it.

    A terminal has no fixed start and stop shape: any number of wires can be
    attached to it.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The terminal's project database row.
    """

    objschematic: _terminal_schematic.Terminal = None
    obj3d: _terminal_3d.Terminal = None
    objpegboard: _terminal_pegboard.Terminal = None
    db_obj: "_pjt_terminal.PJTTerminal" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_terminal.PJTTerminal", project_load: bool = False, free: bool = False):
        """
        Build the views of a terminal and put it on the canvases.

        A terminal that is not in a cavity is either a free standing one (created
        with *free*, or loaded from a project, since a preview that is about to be
        seated is never saved) or a placement preview, which the schematic view
        leaves unseen.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The terminal's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`

        :param project_load: Whether the terminal is being built while its project
                             loads.
        :type project_load: bool

        :param free: Whether it is being created as a free standing terminal.
        :type free: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _terminal_3d.Terminal(self, db_obj)
        self.objpegboard = _terminal_pegboard.Terminal(self, db_obj)

        # A terminal that is not in a cavity is either a free-standing one
        # (created with *free*, or loaded from a project -- a preview that is
        # about to be seated is never saved) or a placement preview, which
        # the schematic view leaves unseen.
        self.objschematic = _terminal_schematic.Terminal(
            self, db_obj, free or (project_load and db_obj.cavity is None))

        # Sibling graph: every Wire currently crimped into this terminal
        # (open-ended -- a terminal has no fixed start/stop shape, any
        # number of wires up to the combined cross-section max). See
        # add_wire and Wire.set_sibling.
        self._wire_refs: list[weakref.ReferenceType] = []

        self.mainframe.add_object(self)

    @property
    @dump_property(severity=2)
    @_check_types.do
    def wires(self) -> list["_wire_obj.Wire"]:
        """
        Every wire currently attached to the terminal.

        References to wires that no longer exist are dropped on the way.

        :returns: A new list of the wires.
        :rtype: list[:class:`~harness_designer.objects.wire.Wire`]
        """

        alive = []
        result = []

        for ref in self._wire_refs:
            obj = ref()
            if obj is not None:
                alive.append(ref)
                result.append(obj)

        self._wire_refs = alive
        return result

    @_check_types.do
    def replace_wire(self, old_wire: "_wire_obj.Wire", new_wire: "_wire_obj.Wire") -> None:
        """
        Swap one attached wire for another, keeping its place in the list.

        Used when a wire attached to the terminal is forked or merged elsewhere
        along its length (``handlers.wire_topology``): the terminal's end of the
        relationship does not change, only which object represents that end.

        :param old_wire: The wire being replaced.
        :type old_wire: :class:`~harness_designer.objects.wire.Wire`

        :param new_wire: Its replacement.
        :type new_wire: :class:`~harness_designer.objects.wire.Wire`
        """

        for i, ref in enumerate(self._wire_refs):
            if ref() is old_wire:
                self._wire_refs[i] = weakref.ref(new_wire)
                return

    @_check_types.do
    def remove_wire(self, wire: "_wire_obj.Wire") -> None:
        """
        Forget a wire. Called when the wire is deleted.

        The list holds weak references, and those only die once the wire is garbage
        collected, which can be long after its ``delete()`` (a wire and its views
        reference each other). Until then :attr:`wires` would keep returning the
        deleted wire.

        :param wire: The deleted wire.
        :type wire: :class:`~harness_designer.objects.wire.Wire`
        """

        self._wire_refs = [ref for ref in self._wire_refs if ref() is not wire]

    @_check_types.do
    def add_wire(self, wire: "_wire_obj.Wire", end: str) -> bool:
        """
        Attach one end of a wire to this terminal.

        The wire's own route is extended through the terminal's back point
        (``wire_point3d_id``) and, when seated in a cavity, on through the cavity's
        wire position point, as interior waypoints on this same wire (no new
        ``pjt_wires`` rows), each marked with its own
        :class:`~harness_designer.objects.wire_layout.WireLayout`. The peg board
        route gets the same walk. No 2D waypoints are added: the wire's 2D end is
        the terminal's ``wire_position2d_id`` (the far end of its wire stub line,
        past every cavity name in the housing, see
        ``objects_schematic/terminal.py``), distinct from ``position2d_id``, the
        terminal's own name anchor. A free standing (ring) terminal gives each wire
        its own point on the ring instead.

        When this is not the first wire on the terminal, the back and cavity points
        cannot be shared directly (one point row can only carry one wire's
        ``wire_id`` / ``idx`` tag at a time), so a new point is cloned at the same
        location for this wire. On the second wire the schematic stub is pushed
        further out and the first wire rerouted before this one.

        It never refuses because the combined cross section exceeds the terminal's
        ``wire_size_cross_max``: only the upper bound is ever a concern, and even
        that should never block the connection (there is no way to know whether more
        wires will be attached later; a design rules checker is the right place to
        flag it). ``handlers.wire_snap.check_terminal_compat``, which the
        interactive placement and drag code calls first, shows a non blocking
        capacity warning.

        :param wire: The wire to attach.
        :type wire: :class:`~harness_designer.objects.wire.Wire`

        :param end: Which end of the wire: ``'start'`` or ``'stop'``.
        :type end: str

        :returns: Always ``True``; it is kept because existing callers check it.
        :rtype: bool

        :raises ValueError: *end* is neither ``'start'`` nor ``'stop'``.
        """

        if end not in ('start', 'stop'):
            raise ValueError(f"end must be 'start' or 'stop', got {end!r}")

        existing_wires = self.wires

        ptables = self.mainframe.project.ptables
        project = self.mainframe.project
        is_first_wire = not existing_wires

        self._make_room_for_second_wire(len(existing_wires))

        attach_point = ptables.pjt_points3d_table[self.db_obj.attach_position3d_id]
        attach_point_pegboard = ptables.pjt_points_pegboard_table[
            self.db_obj.attach_position_pegboard_id]

        # A seated terminal's wires all share its one wire_position2d; a
        # free-standing (ring) terminal gives each wire its own point on the
        # ring (see objects_schematic.terminal.Terminal.attach_wire_point).
        if self.objschematic._is_free:  # NOQA
            point2d = self.objschematic.attach_wire_point(wire, end)
            point2d_id = point2d.db_id
            attach_point2d = point2d.point
        else:
            point2d_id = self.db_obj.wire_position2d_id
            attach_point2d = self.db_obj.wire_position2d

        if end == 'start':
            wire.db_obj.start_position3d_id = attach_point.db_id
            wire.db_obj.start_position2d_id = point2d_id
            wire.db_obj.start_position_pegboard_id = attach_point_pegboard.db_id
            wire.obj3d.set_start_position(attach_point.point)
            wire.objschematic.set_start_position(attach_point2d)
            wire.objpegboard.set_start_position(attach_point_pegboard.point)
        else:
            wire.db_obj.stop_position3d_id = attach_point.db_id
            wire.db_obj.stop_position2d_id = point2d_id
            wire.db_obj.stop_position_pegboard_id = attach_point_pegboard.db_id
            wire.obj3d.set_stop_position(attach_point.point)
            wire.objschematic.set_stop_position(attach_point2d)
            wire.objpegboard.set_stop_position(attach_point_pegboard.point)

        new_point_ids = [self._own_or_cloned_point_id(
            ptables.pjt_points3d_table, self.db_obj.wire_position3d_id, is_first_wire)]
        new_point_pegboard_ids = [self._own_or_cloned_point_id(
            ptables.pjt_points_pegboard_table, self.db_obj.wire_position_pegboard_id,
            is_first_wire)]

        pjt_cavity = self.db_obj.cavity
        if pjt_cavity is not None:
            new_point_ids.append(self._own_or_cloned_point_id(
                ptables.pjt_points3d_table, pjt_cavity.wire_position3d_id, is_first_wire))
            new_point_pegboard_ids.append(self._own_or_cloned_point_id(
                ptables.pjt_points_pegboard_table, pjt_cavity.wire_position_pegboard_id,
                is_first_wire))

        # Walking start->stop: a start-attach puts the back/cavity points
        # first (before whatever waypoints already exist); a stop-attach
        # puts them last, in the opposite order (cavity before back).
        if end == 'stop':
            new_point_ids.reverse()
            new_point_pegboard_ids.reverse()

        paths_table = ptables.pjt_wire_paths_table
        wire_id = wire.db_obj.db_id

        for offset, point_id in enumerate(new_point_ids):
            if end == 'start':
                paths_table.add(wire_id, '3d', offset, point_id)
            else:
                paths_table.append(wire_id, '3d', point_id)

            layout_db = ptables.pjt_wire_layouts_table.insert(point3d_id=point_id)
            layout_obj = _wire_layout.WireLayout(self.mainframe, layout_db)
            project.add_wire_layout(layout_obj)

        # The peg-board view has its own independent route (waypoint
        # counts genuinely differ per view), so the same walk is done
        # against the peg-board rows.
        for offset, point_id in enumerate(new_point_pegboard_ids):
            if end == 'start':
                paths_table.add(wire_id, 'pegboard', offset, point_id)
            else:
                paths_table.append(wire_id, 'pegboard', point_id)

            layout_db = ptables.pjt_wire_layouts_table.insert(point_pegboard_id=point_id)
            layout_obj = _wire_layout.WireLayout(self.mainframe, layout_db)
            project.add_wire_layout(layout_obj)

        wire.obj3d.refresh_waypoints()
        wire.objpegboard.refresh_waypoints()

        wire.set_sibling(self, wire.obj3d.start_position if end == 'start' else wire.obj3d.stop_position)
        self._wire_refs.append(weakref.ref(wire))

        # This terminal just became a junction (see
        # _make_room_for_second_wire, which already ran above): the ONE
        # wire that was already attached here had its route settled back
        # when this terminal still had its short, un-pushed stub -- its
        # own endpoint moved for free (it's bound to the same
        # wire_position2d Point this new wire now shares), but its
        # interior bends, if any, are stale relative to the new, further-
        # out attach point. Route it fresh FIRST -- junction wires claim
        # their lanes before anything else, see wire_routing.reroute.
        # is_junction_wire's own docstring -- so the new wire below routes
        # around an already-correct sibling instead of the other way
        # around.
        if len(existing_wires) == 1:
            _wire_reroute.reroute_wire(project, existing_wires[0])

        _wire_reroute.on_wire_attached(project, wire)

        cavity_db = self.db_obj.cavity
        if cavity_db is not None:
            cavity_obj = cavity_db.get_object()
            if cavity_obj is not None and cavity_obj.housing is not None:
                _base_pegboard.notify_table_wires_changed(cavity_obj.housing.db_obj)

        return True

    # How close (in scene units, in any one view) a wire's free end has to be
    # to a newly placed terminal's wire-side point for reconnect_free_wires
    # to infer the wire was cut from a terminal that used to sit there.
    _RECONNECT_TOLERANCE = 0.5

    @_check_types.do
    def detach_wires(self) -> None:
        """
        Cut every wire attached to this terminal free, in all three views.

        Which point is the cut depends on the view (see :meth:`add_wire`, which
        builds the route):

        * 3D and peg board: the wire's real end is the terminal's crimp point
          (``attach_position``), with interior waypoints (each with its own wire
          layout) at the terminal's back point and, when seated, the cavity's wire
          side point. The wire is trimmed back to the outermost of those (the
          cavity's when seated, else the terminal's own), which becomes its new free
          end, and the waypoints at or inside it are removed with their layouts.
        * Schematic: the wire's end is the terminal's ``wire_position2d`` (the far
          end of its stub). The wire keeps that location as its free end.

        In every view the free end gets a new point row of its own, so nothing is
        left shared with this terminal or its cavity. That location is what
        :meth:`reconnect_free_wires` later matches a replacement terminal against.

        Which end of a wire was attached comes from the sibling graph, not from
        proximity.
        """

        for wire in list(self.wires):
            if wire.start_sibling is self:
                end = 'start'
            elif wire.stop_sibling is self:
                end = 'stop'
            else:
                continue

            self._detach_wire_waypoints(wire, end, '3d')
            self._detach_wire_waypoints(wire, end, 'pegboard')
            self._detach_wire_2d(wire, end)

            wire.set_sibling(None, wire.obj3d.start_position if end == 'start' else wire.obj3d.stop_position)

        self._wire_refs = []

    @_check_types.do
    def _detach_wire_waypoints(self, wire: "_wire_obj.Wire", end: str, view: str) -> None:
        """
        Cut one wire end free in the 3D or the peg board view.

        The 3D / peg board half of :meth:`detach_wires`. The terminal's and cavity's
        own point rows are only taken out of the wire's route, never deleted; the
        wire's cloned points are deleted.

        :param wire: The wire being cut.
        :type wire: :class:`~harness_designer.objects.wire.Wire`

        :param end: ``'start'`` or ``'stop'``.
        :type end: str

        :param view: ``'3d'``; anything else is the peg board.
        :type view: str
        """

        ptables = self.mainframe.project.ptables
        db_obj = self.db_obj
        cavity = db_obj.cavity
        wire_db = wire.db_obj

        if view == '3d':
            points_table = ptables.pjt_points3d_table
            layout_column = 'point3d_id'
            waypoints = wire_db.waypoints3d
            view_obj = wire.obj3d
            back_id = db_obj.wire_position3d_id_raw

            if cavity is not None:
                cavity_id = cavity.wire_position3d_id_raw
            else:
                cavity_id = None
        else:
            points_table = ptables.pjt_points_pegboard_table
            layout_column = 'point_pegboard_id'
            waypoints = wire_db.waypoints_pegboard
            view_obj = wire.objpegboard
            back_id = db_obj.wire_position_pegboard_id_raw

            if cavity is not None:
                cavity_id = cavity.wire_position_pegboard_id_raw
            else:
                cavity_id = None

        # The canonical rows belong to the terminal/cavity, not to the wire:
        # they are only untagged from it, never deleted (the cavity keeps its
        # own wire-side point for the next terminal/wire). Any other wire
        # attached here got its own child row (parent_point_id, see
        # _own_or_cloned_point_id), which is the wire's own to delete.
        canonical_ids = {i for i in (back_id, cavity_id) if i is not None}
        if not canonical_ids:
            return

        if cavity_id is not None:
            outer_id = cavity_id
        else:
            outer_id = back_id

        new_point = points_table.insert(*points_table[outer_id].point.as_float)
        _set_wire_end_id(wire_db, end, view, new_point.db_id)

        if end == 'start':
            view_obj.set_start_position(new_point.point)
        else:
            view_obj.set_stop_position(new_point.point)

        removed = []

        for wp in waypoints:
            if wp.db_id in canonical_ids or wp.parent_point_id in canonical_ids:
                removed.append(wp)

        layouts_table = ptables.pjt_wire_layouts_table

        for wp in removed:
            for row in layouts_table.select('id', **{layout_column: wp.db_id}):
                layout_db = layouts_table[row[0]]
                layout_obj = layout_db.get_object()

                if layout_obj is not None:
                    layout_obj.delete()
                else:
                    layout_db.delete()
                break

            # Out of the wire's route (which renumbers what is left); the
            # canonical rows themselves stay -- they belong to the
            # terminal/cavity.
            ptables.pjt_wire_paths_table.remove(wire_db.db_id, view, wp.db_id)

            if wp.db_id not in canonical_ids:
                wp.delete()

        view_obj.refresh_waypoints()

    @_check_types.do
    def _detach_wire_2d(self, wire: "_wire_obj.Wire", end: str) -> None:
        """
        Cut one wire end free in the schematic.

        The wire's end gets a new point where the terminal's stub ends. Nothing is
        done for a free standing terminal, whose wires each attach at a point of
        their own, or when the stub point does not exist.

        :param wire: The wire being cut.
        :type wire: :class:`~harness_designer.objects.wire.Wire`

        :param end: ``'start'`` or ``'stop'``.
        :type end: str
        """

        # A ring's wires each attach at a point of their own (see
        # attach_wire_point), so there is no shared point to cut at.
        if self.objschematic._is_free:  # NOQA
            return

        ptables = self.mainframe.project.ptables
        stub_id = self.db_obj.wire_position2d_id_raw

        if stub_id is None:
            return

        new_point = ptables.pjt_points2d_table.insert(
            *ptables.pjt_points2d_table[stub_id].point.as_float)

        if end == 'start':
            wire.db_obj.start_position2d_id = new_point.db_id
            wire.objschematic.set_start_position(new_point.point)
        else:
            wire.db_obj.stop_position2d_id = new_point.db_id
            wire.objschematic.set_stop_position(new_point.point)

    @_check_types.do
    def reconnect_free_wires(self) -> None:
        """
        Reattach any wire whose free end sits on this terminal's wire side point.

        This is the "wrong terminal, replace it" case (see :meth:`detach_wires`,
        which leaves a cut wire's end at exactly that spot).

        Seated in a cavity, the spot is the cavity's wire side point; otherwise it
        is the terminal's own back point. A wire end matches when it is within
        ``_RECONNECT_TOLERANCE`` of that spot in any one of the three views (the
        schematic one is only compared when the stub or ring points exist) and is
        not already attached to something. The free end point rows that are left
        unused are deleted.
        """

        project = self.mainframe.project
        db_obj = self.db_obj
        cavity = db_obj.cavity

        if cavity is not None:
            target3d = cavity.wire_position3d
            target_pegboard = cavity.wire_position_pegboard
        else:
            target3d = db_obj.wire_position3d
            target_pegboard = db_obj.wire_position_pegboard

        # Schematic: the stub's end (seated) or ring center (free), plus, for
        # a ring, each of its four wire attach points -- a wire cut from a
        # ring ends at one of those.
        targets2d = []

        if db_obj.wire_position2d_id_raw is not None:
            targets2d.append(db_obj.wire_position2d)

        if self.objschematic._is_free:  # NOQA
            targets2d.extend(_point.Point(*p) for p in self.objschematic.free_slot_points())  # NOQA

        matches = []

        for wire in project.wires:
            wire_db = wire.db_obj

            for end in ('start', 'stop'):
                if end == 'start':
                    sibling = wire.start_sibling
                else:
                    sibling = wire.stop_sibling

                if sibling is not None:
                    continue

                ends = [
                    (target3d, _wire_end_point(wire_db, end, '3d')),
                    (target_pegboard, _wire_end_point(wire_db, end, 'pegboard'))]

                end2d = _wire_end_point(wire_db, end, '2d')
                ends.extend((target2d, end2d) for target2d in targets2d)

                for target, end_point in ends:
                    if target is None or end_point is None:
                        continue

                    if math.dist(target.as_float, end_point.as_float) <= self._RECONNECT_TOLERANCE:
                        matches.append((wire, end))
                        break

        ptables = project.ptables

        for wire, end in matches:
            wire_db = wire.db_obj

            stale_ends = (
                (ptables.pjt_points3d_table, _wire_end_id(wire_db, end, '3d')),
                (ptables.pjt_points_pegboard_table, _wire_end_id(wire_db, end, 'pegboard')),
                (ptables.pjt_points2d_table, _wire_end_id(wire_db, end, '2d')))

            self.add_wire(wire, end)

            # add_wire pointed the wire at this terminal's own points; the
            # free-end rows detach_wires made are now unused. delete() is a
            # no-op for anything still referenced.
            for table, point_id in stale_ends:
                if point_id is not None:
                    table[point_id].delete()

    # The floor on how far _junction_push_length pushes wire_position2d out,
    # as a multiple of this terminal's own original (un-extended) stub
    # length -- see that method's own docstring for when it pushes further.
    _JUNCTION_PUSH_MULTIPLIER = 3.0

    @_check_types.do
    def _make_room_for_second_wire(self, existing_wire_count: int) -> None:
        """
        Push the schematic wire point further out before a second wire arrives.

        This is the schematic view only. Unlike the 3D and peg board views (see
        :meth:`_own_or_cloned_point_id`), a terminal has no per wire clone of its
        wire attach point there: every wire's 2D end point is this same shared
        ``wire_position2d``. A single wire there is fine, but a second one arriving
        at that exact point, right at the terminal's pin edge, has nowhere to run
        without overlapping the first wire's mandatory exit stub. So when the wire
        count is about to go from one to two, the shared point is moved further out
        along the direction of the drawn wire stub (see
        :meth:`_junction_push_length`), giving every wire that ends there room to
        fan out and keep its lane spacing. A third or later wire finds it already
        moved and nothing happens.

        It only moves an existing point and has the stub redrawn; the marker at the
        new spot is drawn by ``Terminal.render``'s ``wire_junction`` pass. No new
        object, row or table is made.

        :param existing_wire_count: Number of wires attached before the new one.
        :type existing_wire_count: int
        """

        if existing_wire_count != 1:
            return

        term_schematic = self.objschematic
        cyl_start = term_schematic._cylinder_start  # NOQA
        wire_pos = self.db_obj.wire_position2d

        if cyl_start is None or wire_pos is None:
            return

        dx = float(wire_pos.x) - float(cyl_start.x)
        dz = float(wire_pos.z) - float(cyl_start.z)
        base_length = math.hypot(dx, dz)
        if base_length < 1e-6:
            return

        push_length = self._junction_push_length(base_length)
        ux, uz = dx / base_length, dz / base_length

        with wire_pos:
            wire_pos.x = float(cyl_start.x) + ux * push_length
            wire_pos.z = float(cyl_start.z) + uz * push_length

        # The rendered stub cylinder's own length/angle aren't bound to
        # wire_position2d itself -- only recomputed when this terminal's own
        # housing-relative geometry is (see Terminal._update_position's own
        # docstring) -- so ask for that same recompute now, rather than
        # leaving the cylinder pointing at its old, un-extended length until
        # something else happens to move this terminal next.
        term_schematic._update_position(term_schematic.position)  # NOQA

    @_check_types.do
    def _junction_push_length(self, base_length: float) -> float:
        """
        How far out the schematic wire point of a junction should be.

        Measured from the terminal's ``_cylinder_start`` along the stub direction,
        it is always a whole number multiple of *base_length* (the original stub
        length, the same for every terminal in the housing), starting at
        ``_JUNCTION_PUSH_MULTIPLIER`` and stepped up one multiple at a time only as
        far as needed.

        A static multiplier is not enough: every terminal in a housing shares the
        same stub direction and row pitch
        (``geometry.cavity_layout.compute_stack_geometry``), so it could put this
        junction at the exact depth a neighbouring terminal's wires already bend at,
        landing two wires' 90 degree turns (and their wire layout handles) on top of
        each other.

        Since every terminal starts from the same *base_length*, a neighbour's reach
        sits on the same whole multiple steps. So the terminals seated in the
        immediately adjacent cavity rows (found by row pitch, since the stack order
        is not stored on ``CavityGeometry``) are looked at, and if the starting
        multiplier would not clear past one of them, this one becomes that
        neighbour's multiplier plus one step. Only direct neighbours are considered:
        their reach already accounts for their own neighbours.

        :param base_length: The terminal's original, un-extended stub length.
        :type base_length: float

        :returns: The distance for the junction point.
        :rtype: float
        """

        multiplier = self._JUNCTION_PUSH_MULTIPLIER

        cavity = self.db_obj.cavity
        if cavity is None:
            return base_length * multiplier

        housing = cavity.housing
        if housing is None:
            return base_length * multiplier

        geometry = housing.cavity_geometry.get(cavity.db_id)
        if geometry is None:
            return base_length * multiplier

        pitch = geometry.cavity_height
        this_z = geometry.position[1]

        for other_cavity in housing.cavities:
            if other_cavity.db_id == cavity.db_id:
                continue

            other_geometry = housing.cavity_geometry.get(other_cavity.db_id)
            if other_geometry is None:
                continue

            # Immediate stack neighbour: exactly one row-pitch away, not any
            # other cavity in the housing.
            if abs(abs(other_geometry.position[1] - this_z) - pitch) > 1e-3:
                continue

            neighbor_terminal_row = other_cavity.terminal
            if neighbor_terminal_row is None:
                continue

            neighbor = neighbor_terminal_row.get_object()
            if neighbor is None:
                continue

            n_cyl_start = neighbor.objschematic._cylinder_start  # NOQA
            n_wire_pos = neighbor.db_obj.wire_position2d

            if n_cyl_start is None or n_wire_pos is None:
                continue

            reach = math.hypot(float(n_wire_pos.x) - float(n_cyl_start.x),
                               float(n_wire_pos.z) - float(n_cyl_start.z))

            # Rounded, not floor-divided: float noise from the rotate/
            # translate math that produced n_cyl_start/n_wire_pos (the same
            # accumulation noted in reroute._terminal_exit_stub_point's own
            # docstring) could otherwise knock an exact multiple down by a
            # whole step.
            neighbor_multiplier = round(reach / base_length)

            if neighbor_multiplier >= multiplier:
                multiplier = neighbor_multiplier + 1

        return base_length * multiplier

    @staticmethod
    @_check_types.do
    def _own_or_cloned_point_id(points_table: _Union["_pjt_point3d.PJTPoints3DTable", "_pjt_point_pegboard.PJTPointsPegboardTable"],
                            shared_point_id: bytes, is_first_wire: bool) -> bytes:
        """
        Get the point id one wire uses for a shared terminal or cavity point.

        The first wire on a terminal uses the shared back or cavity point row
        directly, so it keeps tracking the terminal and cavity when the housing
        moves. Every later wire gets a new point cloned at the same location, since
        a point row can only carry one wire's ``wire_id`` / ``idx`` tag at a time.

        The clone's ``parent_point_id`` is set to the shared point, so it still
        follows that point's movement: see ``pjt_housing.PJTHousing``'s
        ``_update_position3d`` / ``_update_angle3d``, which look up every clone of a
        terminal's or cavity's wire side points by this column and move them with
        their parent.

        :param points_table: The points table the shared point belongs to; the 3D
                             and peg board tables have the same shape.
        :type points_table: :class:`~harness_designer.database.project_db.pjt_point3d.PJTPoints3DTable`
                            | :class:`~harness_designer.database.project_db.pjt_point_pegboard.PJTPointsPegboardTable`

        :param shared_point_id: Row id of the shared point.
        :type shared_point_id: bytes

        :param is_first_wire: Whether the wire is the first one on the terminal.
        :type is_first_wire: bool

        :returns: The shared point's id, or the id of the new clone.
        :rtype: bytes
        """

        if is_first_wire:
            return shared_point_id

        shared = points_table[shared_point_id]
        cloned = points_table.insert(shared.x, shared.y, shared.z)
        cloned.parent_point_id = shared_point_id
        return cloned.db_id

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Select the terminal, or its cavity in the 3D and peg board editors.

        All manipulation of a terminal in 3D and on the peg board happens through
        the cavity it sits in. In the schematic a terminal's name is its own click
        target (see ``objects_schematic/terminal.py``), so the terminal itself is
        selected. The editor a click came from is what the mouse handler leaves in
        ``mainframe._selection_source_editor`` just before it selects (see
        ``MouseHandlerBase.on_left_up``).

        :param flag: ``True`` to select, ``False`` to deselect.
        :type flag: bool
        """

        if flag and self.mainframe._selection_source_editor in _CAVITY_SELECTING_EDITORS:  # NOQA
            cavity = self.db_obj.cavity
            cavity_obj = cavity.get_object() if cavity is not None else None
            if cavity_obj is not None:
                cavity_obj.set_selected(True)
                return

        super().set_selected(flag)

    @property
    @_check_types.do
    def wire_position(self) -> _point.Point:
        """
        The terminal's 3D wire side point (the centre of its back face).

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self.db_obj.wire_position3d

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the terminal and its seal, cutting the attached wires free.

        The wires are detached before any view is torn down, which needs the
        terminal's points and cavity link still intact.
        """

        seal = self.db_obj.seal
        if seal is not None:
            seal_obj = seal.get_object()
            if seal_obj is not None:
                seal_obj.delete()

        # Cut attached wires free before anything view-side is torn down --
        # needs the terminal's own points and cavity link still intact.
        self.detach_wires()

        super().delete()
        self.mainframe.project.delete_terminal(self.db_obj.db_id)
        self.db_obj.delete()
