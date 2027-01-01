# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a placed wire.
"""

from typing import TYPE_CHECKING, Union as _Union

import weakref

from . import ObjectBase as _ObjectBase
from . import terminal as _terminal
from . import splice as _splice
from .objects_schematic import wire as _wire_schematic
from .objects_3d import wire as _wire_3d
from .objects_pegboard import wire as _wire_pegboard
from ..geometry import point as _point
from .. import check_types as _check_types
from ..crash_dump import Attr, capturable, dump_property


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_wire as _pjt_wire
    from . import wire_layout as _wire_layout_obj
    from . import wire_service_loop as _wire_service_loop_obj
    from . import cable_conductor as _cable_conductor_obj


@_check_types.do
def _is_collapsed(wire: object) -> bool:
    """
    Whether a wire has no length in the schematic: both its ends are one 2D point.

    :param wire: The wire to read.
    :type wire: object

    :returns: ``True`` when the two 2D end points are the same row.
    :rtype: bool
    """

    return wire.db_obj.start_position2d_id == wire.db_obj.stop_position2d_id


@_check_types.do
def schematic_end(wire: object, sibling: object) -> object:
    """
    What a wire's end leads to in the schematic, where a service loop is not drawn.

    A loop cuts a wire in two. When one of the two pieces has no schematic length
    (see :func:`_is_collapsed`) the other piece draws the whole run, so its loop
    end counts as whatever that short piece ends on. A loop whose two pieces both
    have a length in the schematic is not passed through.

    :param wire: The wire whose end is asked about.
    :type wire: object

    :param sibling: What that end is attached to (``start_sibling`` or
                    ``stop_sibling``), or ``None``.
    :type sibling: object

    :returns: The terminal, splice or other object the end leads to, the loop
              itself when it cannot be passed, or ``None``.
    :rtype: object
    """

    seen = set()

    while sibling is not None and getattr(sibling, 'is_wire_service_loop', False) and sibling not in seen:
        seen.add(sibling)
        other = sibling.stop_sibling if sibling.start_sibling is wire else sibling.start_sibling

        if other is None or not (_is_collapsed(wire) or _is_collapsed(other)):
            break

        wire = other
        sibling = other.stop_sibling if other.start_sibling is sibling else other.start_sibling

    return sibling


@capturable()
class Wire(_ObjectBase):
    """
    A placed wire, its editor views and what its two ends attach to.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The wire's project database row.
    * route_prefix: Interior schematic waypoints ``(x, z)`` the user placed by
                    hand while drawing the wire (see
                    ``add_handlers.editor_schematic.wire``). While set, the auto
                    route that runs when the far end attaches keeps them and
                    routes only from the last one onward (see
                    ``wire_routing.reroute.on_wire_attached``). The add handler
                    sets it just before attaching the end and clears it right
                    after.
    """

    __dump_schema__ = (
        Attr('route_prefix', severity=2),
    )

    objschematic: _wire_schematic.Wire = None
    obj3d: _wire_3d.Wire = None
    objpegboard: _wire_pegboard.Wire = None
    db_obj: "_pjt_wire.PJTWire" = None

    # Interior schematic waypoints ``(x, z)`` the user placed by hand while
    # drawing this wire (see add_handlers.editor_schematic.wire). While set,
    # the auto-route that runs when the wire's far end attaches keeps them and
    # routes only from the last one onward (see wire_routing.reroute.
    # on_wire_attached). The add handler sets it just before attaching the end
    # and clears it right after.
    route_prefix: list[tuple[float, float]] | None = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_wire.PJTWire", project_load: bool = False):
        """
        Build the views of a wire and put it on the canvases.

        The wire also gets its own slack handler, which watches all of its points,
        and starts with neither end attached.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The wire's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _wire_3d.Wire(self, db_obj)
        self.objpegboard = _wire_pegboard.Wire(self, db_obj)
        self.objschematic = _wire_schematic.Wire(self, db_obj)

        # Deferred (not module-level) import: wire_slack_handler
        # transitively imports rope_pull_handler -> wire_routing_handler
        # -> wire_topology, which needs objects.wire.Wire already fully
        # defined -- a module-level import here creates a circular
        # import that fails with "partially initialized module ... has
        # no attribute 'Wire'" the first time anything imports this
        # module (this class statement hasn't run yet while THIS
        # module's own top-level imports are still executing). By
        # __init__ actually running (not just this class being defined)
        # the whole module graph has already settled, so the cycle
        # doesn't apply here -- same pattern as
        # gl.canvas_base.canvas_base.CanvasBase.__init__'s own deferred
        # import.
        from ..handlers import wire_slack_handler as _wire_slack_handler

        # Safety net: binds its own callback onto every one of this
        # wire's points, in both views, so any move re-runs this wire's
        # own slack/rope-pull reconcile regardless of what moved it --
        # see handlers.wire_slack_handler's own module docstring. A
        # plain attribute (not a weakref): this wire facade owns the
        # handler's whole lifetime, and the handler itself holds no
        # Point references back, so there's no cycle that matters here.
        self._slack_handler = _wire_slack_handler.WireSlackHandler(self)

        # Sibling graph: whatever this wire's own start/stop end attaches to
        # -- a Terminal, Splice, or WireServiceLoop, never another Wire (two
        # wires touching are merged into one row instead of staying linked,
        # see handlers.wire_handler's wire-to-wire join). Each end holds at
        # most one sibling; the thing on the other side may hold several
        # (Terminal.wires, Splice.branch_wires) -- see set_sibling.
        self._start_sibling_ref: weakref.ReferenceType | None = None
        self._stop_sibling_ref: weakref.ReferenceType | None = None

        self.mainframe.add_object(self)

    @property
    @dump_property(severity=2)
    @_check_types.do
    def start_sibling(
            self) -> _Union[_terminal.Terminal, _splice.Splice, "_wire_service_loop_obj.WireServiceLoop", "_cable_conductor_obj.CableConductor", None]:
        """
        What the wire's start end attaches to.

        :returns: The terminal, splice, wire service loop or cable conductor, or
                  ``None`` for a dangling, free space end.
        :rtype: :class:`~harness_designer.objects.terminal.Terminal`
                | :class:`~harness_designer.objects.splice.Splice`
                | :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`
                | :class:`~harness_designer.objects.cable_conductor.CableConductor`
                | None
        """

        return None if self._start_sibling_ref is None else self._start_sibling_ref()

    @property
    @dump_property(severity=2)
    @_check_types.do
    def stop_sibling(
            self) -> _Union[_terminal.Terminal, _splice.Splice, "_wire_service_loop_obj.WireServiceLoop", "_cable_conductor_obj.CableConductor", None]:
        """
        What the wire's stop end attaches to.

        :returns: The terminal, splice, wire service loop or cable conductor, or
                  ``None`` for a dangling, free space end.
        :rtype: :class:`~harness_designer.objects.terminal.Terminal`
                | :class:`~harness_designer.objects.splice.Splice`
                | :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`
                | :class:`~harness_designer.objects.cable_conductor.CableConductor`
                | None
        """

        return None if self._stop_sibling_ref is None else self._stop_sibling_ref()

    @property
    @_check_types.do
    def conductor_node(self) -> _Union["_cable_conductor_obj.CableConductor", None]:
        """
        The conductor junction this wire is a lead of.

        A lead's split end (its stop) is attached to that object.

        :returns: The junction object, or ``None`` for an ordinary wire.
        :rtype: :class:`~harness_designer.objects.cable_conductor.CableConductor` | None
        """

        sibling = self.stop_sibling

        if sibling is not None and sibling.is_cable_conductor:
            return sibling

        return None

    @property
    @_check_types.do
    def lead_node(self) -> _Union["_cable_conductor_obj.CableConductor", None]:
        """
        The conductor junction this wire is a lead, or a piece of a lead, of.

        Unlike :attr:`conductor_node` it looks through wire service loops, which cut
        a lead into pieces.

        :returns: The junction object, or ``None`` for an ordinary wire.
        :rtype: :class:`~harness_designer.objects.cable_conductor.CableConductor` | None
        """

        from . import cable_conductor as _cc  # NOQA -- avoid a cycle at import time

        return _cc.lead_node(self)

    @_check_types.do
    def set_sibling(
            self,
            other: _Union[_terminal.Terminal, _splice.Splice, "_wire_service_loop_obj.WireServiceLoop", "_cable_conductor_obj.CableConductor", None],
            end_position: _point.Point) -> None:
        """
        Record what one end of this wire attaches to.

        The end is named by its actual ``Point`` (this wire's own
        ``obj3d.start_position`` / ``stop_position`` or the matching ``objpegboard``
        one), not by a 'start' / 'stop' label.

        The link is one sided: only this wire's own side is stored. The reverse
        direction (``Terminal.add_wire``, ``Splice.set_siblings`` / ``add_wire``,
        ``WireServiceLoop.set_siblings``) is a separate, explicit call made by
        whichever handler wires the two objects together.

        Clearing an end of a conductor's lead also redraws that conductor in the
        schematic, since it is no longer attached at both ends.

        :param other: The object attached at that end, or ``None`` to clear it.
        :type other: :class:`~harness_designer.objects.terminal.Terminal`
                     | :class:`~harness_designer.objects.splice.Splice`
                     | :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`
                     | :class:`~harness_designer.objects.cable_conductor.CableConductor`
                     | None

        :param end_position: This wire's own start or stop point, in whichever of
                             its views (3D or peg board) the caller has.
        :type end_position: :class:`~harness_designer.geometry.point.Point`

        :raises ValueError: *end_position* is none of this wire's end points.
        """

        ref = None if other is None else weakref.ref(other)

        if end_position is self.obj3d.start_position or end_position is self.objpegboard.start_position:
            self._start_sibling_ref = ref
        elif end_position is self.obj3d.stop_position or end_position is self.objpegboard.stop_position:
            self._stop_sibling_ref = ref
        else:
            raise ValueError(
                f'end_position must be this wire\'s own start or stop position, got {end_position!r}')

        # A lead that is cut free of its terminal or splice leaves its conductor with an end that is not attached: the
        # conductor is no longer drawn in the schematic. (Attaching is not hooked here: see on_wire_attached.)
        if other is None:
            node = self.lead_node

            if node is not None:
                node.refresh_schematic(False)

    @property
    @dump_property(severity=2)
    @_check_types.do
    def is_connected(self) -> bool:
        """
        Whether both ends are on a terminal or a splice.

        A dangling end or a conductor junction does not count. A wire service loop
        is passed through (see :func:`schematic_end`), and the piece of a cut wire
        that has no schematic length is left to the other piece, which draws it.
        The schematic editor only shows and picks a wire meeting this, and the auto
        router (``wire_routing/routing.py``) only treats such a wire as an obstacle:
        a wire still being drawn is not really there yet.

        :returns: ``True`` when both ends are connected.
        :rtype: bool
        """

        siblings = (self.start_sibling, self.stop_sibling)

        for sibling in siblings:
            if not isinstance(schematic_end(self, sibling), (_terminal.Terminal, _splice.Splice)):
                return False

        behind_loop = any(sibling.is_wire_service_loop for sibling in siblings)

        return not (behind_loop and _is_collapsed(self))

    @property
    @dump_property(severity=2)
    @_check_types.do
    def layouts(self) -> list["_wire_layout_obj.WireLayout"]:
        """
        Every wire layout marking a point on this wire's 3D path.

        That is its start, its stop and every interior waypoint.

        :returns: The layouts from the project's registry.
        :rtype: list[:class:`~harness_designer.objects.wire_layout.WireLayout`]
        """

        point_ids = {self.db_obj.start_position3d_id, self.db_obj.stop_position3d_id}
        point_ids.update(wp.db_id for wp in self.db_obj.waypoints3d)

        return [
            layout for layout in self.mainframe.project.wire_layouts
            if layout.db_obj.position3d_id in point_ids
        ]

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Select this wire and show its layouts in the selected material.

        The layouts are shown with ``identify()``, not ``set_selected()``: they never
        become the selection, since the main window tracks only one at a time (see
        ``ObjectBase.set_selected``).

        :param flag: ``True`` to select, ``False`` to deselect.
        :type flag: bool
        """

        super().set_selected(flag)

        for layout in self.layouts:
            if layout.obj3d is not None:
                layout.obj3d.identify(layout.obj3d.selected_material if flag else None)
            if layout.objschematic is not None:
                layout.objschematic.identify(layout.objschematic.selected_material if flag else None)

    @_check_types.do
    def trace_run(self) -> tuple[float, float]:
        """
        Total the length and resistance of the electrical run this wire is in.

        The walk goes outward from both ends through splices, wire service loops
        and cable conductors (whose own trunk length and resistance are added too).
        It stops at a dangling end, and does not continue across a mated connector
        interface: there is no housing mating model to walk through. The other
        wires on a terminal are included.

        :returns: ``(total_length_mm, total_resistance)``.
        :rtype: tuple[float, float]
        """

        seen = set()
        total_length = 0.0
        total_resistance = 0.0
        stack = [self]

        while stack:
            wire = stack.pop()
            db_id = wire.db_obj.db_id
            if db_id in seen:
                continue
            seen.add(db_id)

            total_length += wire.db_obj.length_mm
            total_resistance += wire.db_obj.resistance

            for sibling in (wire.start_sibling, wire.stop_sibling):
                if sibling is None:
                    continue

                # Splice (wires: start+stop+branch) and Terminal (wires:
                # open list) both expose every attached wire the same way;
                # WireServiceLoop exposes its fixed pair via start_sibling/
                # stop_sibling instead (same shape as Wire itself).
                if sibling.is_terminal or sibling.is_splice:
                    for w in sibling.wires:
                        if w is not wire and w.db_obj.db_id not in seen:
                            stack.append(w)
                elif sibling.is_wire_service_loop or sibling.is_cable_conductor:
                    # a cable conductor is the junction of its two leads, like the loop's two wires; its own trunk is a piece of
                    # the run too
                    if sibling.is_cable_conductor and sibling.db_obj.db_id not in seen:
                        seen.add(sibling.db_obj.db_id)
                        total_length += sibling.db_obj.length_mm
                        total_resistance += sibling.db_obj.resistance

                    for w in (sibling.start_sibling, sibling.stop_sibling):
                        if w is not None and w is not wire and w.db_obj.db_id not in seen:
                            stack.append(w)

        return total_length, total_resistance

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the wire and leave whatever its ends are attached to.

        The slack handler is released first: the wire object and the handler refer
        to each other, so both live on until garbage collection, and until then the
        handler would reconcile a wire whose row is gone. The wire is then taken out
        of each sibling's wire list, a conductor that lost a lead is redrawn in the
        schematic, and the views, registry entry and row are deleted.
        """

        # TODO: If a wire segment is connected to other wire segments
        #       then the layouts at the ends that are attached shuld also be
        #       deleted.

        # Stop the slack handler answering moves of this wire's points right now. This facade and the handler refer to each other, so
        # both live on until the garbage collector runs, and until then the handler would reconcile a wire whose row is gone (a
        # KeyError when a wire service loop was added: it deletes the piece of wire it replaces, then moves a point that piece was
        # bound to).
        slack_handler = getattr(self, '_slack_handler', None)

        if slack_handler is not None:
            slack_handler.release()

        node = self.lead_node

        super().delete()

        # Leave whatever each end is attached to. Their wire lists hold weak
        # references, which only die at garbage collection, so without this a
        # deleted wire stays in Terminal.wires/Splice.wires until then.
        for sibling in (self.start_sibling, self.stop_sibling):
            if sibling is not None:
                sibling.remove_wire(self)

        # a deleted lead leaves its conductor with an end that is not attached (the conductor is no longer drawn in the schematic)
        if node is not None:
            node.refresh_schematic(False)

        self.mainframe.project.delete_wire(self.db_obj.db_id)
        self.db_obj.delete()
