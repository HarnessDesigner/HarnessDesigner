# © 2025-2026 Kevin G. Schlosser

"""Pseudo ``PJTWireLayout`` row backing an invisible wire-snap probe.

Background -- why this exists
------------------------------
Wire snapping (onto a terminal's own attach point, a splice's own branch
point, or another wire's open/dangling end of the same part) used to be
unreliable: it only ever worked when ``gl.object_picker.find_object``'s
ray happened to intersect the target's own real, exact mesh geometry -- a
terminal's/splice's connection point is small, and a plain dangling wire
end with no bend on it has no mesh there at all to hit. That's what made
snapping feel "hit or miss".

The fix: reuse ``objects.wire_layout.WireLayout`` itself as the pickable
hit-test target instead of inventing a new pickable object type. A real
``WireLayout`` already renders as a sphere sized to its wire's own
``od_mm`` (see ``objects.objects_3d.wire_layout.WireLayout.__init__``), and
is already recognized by every hover/click branch that places or drags a
wire. Handlers.wire_snap.SnapProbeSet builds one of these invisible
probes at every location a wire is allowed to snap onto -- every
terminal's own attach point, every splice's own branch point, and every
OTHER open/dangling wire end that shares the same part being
placed/dragged -- each sized to that same part's own ``od_mm``, so the
effective "hit region" is a generous sphere matching the wire's real
diameter instead of a pixel-precise mesh hit. Both consumers build a
fresh probe set at the start of their session:

- ``handlers.wire_handler.AddWireHandler`` (the two-click wire placement
  flow) builds one via ``_ensure_snap_probes()``, called from every
  ``hover()`` -- the existing pick calls in that file already recognize a
  hit on any ``WireLayout`` (real or a probe); ``wire_snap.resolve_picked``
  additionally unwraps a terminal probe back to the real ``Terminal`` so
  every existing ``isinstance(picked, Terminal)`` branch runs unchanged.
- ``gl.canvas3d.dragging.EndpointDragObject`` (dragging an existing wire's
  already-placed, freely-draggable end) builds one at drag-start and
  hit-tests against it on every mouse-move via the same picker, using
  ``wire_snap.get_snap_info`` to decide whether to commit the connection
  on mouse-up (``terminal.add_wire`` for a terminal hit, or sharing the
  other wire's own live endpoint ``Point`` for a wire-end hit).

This module supplies the one new piece both of those needed: something
that satisfies ``PJTWireLayout``'s type contract (see class docstring
below for why that has to be a real subclass) while never touching a
real database row.
"""

from typing import TYPE_CHECKING, Union as _Union

from .pjt_wire_layout import PJTWireLayout
from ...geometry import point as _point
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import pjt_wire as _pjt_wire
    from ...database.global_db import wire as _global_wire
    from ...objects import terminal as _terminal
    from ...objects import wire as _wire
    from ...objects import splice as _splice


class _PseudoAttachedWire:
    """
    Stand-in for a ``PJTWire`` row on a wire snap probe.

    It exposes only what a caller of ``attached_wires[0]`` actually reads:

    * part: The wire part. The ``WireLayout`` constructors in ``objects_3d`` and
            ``objects_schematic`` use ``part.od_mm`` and ``part.color.ui`` to
            size and colour the marker sphere.
    * part_id: Row id of the part. ``wire_handler.py``'s ``_handle_first_click``
               reads it to inherit the part being started from when a new wire
               begins on an existing ``WireLayout``.
    """

    __slots__ = ('part', 'part_id')

    @_check_types.do
    def __init__(self, part: "_global_wire.Wire"):
        """
        Record the wire part the probe stands for.

        :param part: The wire part.
        :type part: :class:`~harness_designer.database.global_db.wire.Wire`
        """

        self.part = part
        self.part_id = part.db_id


class _SplitAttachedWire:
    """
    Stand-in for the wire a cable split marker sits on.

    It holds only what the layout views read to size and colour the marker
    (``part.od_mm`` and ``part.color.ui``), and ``part_id``. The part is the
    cable's CONDUCTOR (its own diameter and its own colour, never the stripe
    colour), which is what the lead is made of.
    """

    __slots__ = ('part', 'part_id')

    def __init__(self, part):
        """
        Record the conductor part the marker is drawn as.

        :param part: The conductor's catalog part (``PJTCableConductor.part``).
        :type part: :class:`~harness_designer.database.global_db.wire_conductor.WireConductor` | :class:`~harness_designer.database.global_db.wire_conductor.ShieldConductor`
        """

        self.part = part
        self.part_id = getattr(part, 'db_id', None)


class PseudoPJTWireLayout(PJTWireLayout):
    """
    Pseudo ``PJTWireLayout`` row for an invisible wire snap probe.

    One of these backs every probe ``handlers.wire_snap.SnapProbeSet`` creates,
    see this module's docstring for the full picture. It is never a real
    ``pjt_wire_layouts`` row: it is constructed directly, with ``table=None``
    and a throwaway, never persisted ``db_id`` (see
    ``handlers.wire_snap._make_probe``), rather than through
    ``PJTWireLayoutsTable``. Every property is overridden to return in-memory
    state set by :meth:`configure` instead of touching a (nonexistent) real row,
    and the setters write nothing, because nothing here is ever meant to be
    written back to the database.

    Subclassing the real row type (instead of a duck typed stand-in) is
    deliberate: ``_check_types.do`` checks the declared ``PJTWireLayout``
    annotations everywhere a wire layout's ``db_obj`` is passed around, and
    something that is not a genuine ``PJTWireLayout`` would fail those checks.

    :meth:`configure` records which real thing a probe stands in for, read back
    through these attributes (exactly one group is set for a given probe, the
    rest stay ``None``):

    * snap_terminal: The real ``Terminal`` object, for a probe placed at a
                     terminal's own attach point
                     (``PJTTerminal.attach_position3d``, the point
                     ``Terminal.add_wire`` connects a wire's end to; NOT
                     ``wire_point3d``, a separate interior back-routing waypoint
                     that ``add_wire`` extends through afterwards).
                     ``wire_snap.resolve_picked`` unwraps a hit back to this
                     terminal so every ``isinstance(picked, Terminal)`` branch
                     in ``wire_handler.py`` runs unchanged, and
                     ``wire_snap.get_snap_info`` returns it as
                     ``('terminal', terminal)`` for
                     ``dragging.EndpointDragObject`` to call
                     ``terminal.add_wire()`` with on drop.
    * snap_wire, snap_point: The real ``Wire`` object and the actual point (its
                             own start or stop, not a 'start' / 'stop' label)
                             that is open and dangling there, for a probe placed
                             at another wire's free end. ``wire_handler.py``
                             needs no unwrapping: ``position3d_id`` matches the
                             real endpoint's, so a hit is treated exactly like a
                             hit on a real ``WireLayout`` marker.
    * snap_splice: The real ``Splice`` object, for a probe placed at a splice's
                   branch point (``PJTSplice.branch_position3d``). It is
                   unwrapped like a terminal probe, since ``wire_handler.py``'s
                   splice branch is ``isinstance(picked, Splice)``.
    """

    _table = None
    is_snap_probe = True

    snap_terminal: _Union["_terminal.Terminal", None] = None
    snap_wire: _Union["_wire.Wire", None] = None
    snap_point: _point.Point | None = None
    snap_splice: _Union["_splice.Splice", None] = None

    _position: _point.Point | None = None
    _position_pegboard: _point.Point | None = None
    _wire_part: _Union["_global_wire.Wire", None] = None

    @_check_types.do
    def configure(
        self,
        wire_part: "_global_wire.Wire",
        terminal: _Union["_terminal.Terminal", None] = None,
        wire: _Union["_wire.Wire", None] = None,
        end_position: _point.Point | None = None,
        splice: _Union["_splice.Splice", None] = None,
        position3d: _point.Point | None = None,
        position2d: _point.Point | None = None,
        position_pegboard: _point.Point | None = None,

    ) -> None:
        """
        Set what the probe stands for and where it is.

        :param wire_part: Part of the wire being placed or dragged; sizes the probe.
        :type wire_part: :class:`~harness_designer.database.global_db.wire.Wire`

        :param terminal: Terminal whose attach point this probe marks.
        :type terminal: :class:`~harness_designer.objects.terminal.Terminal` | None

        :param wire: Wire whose open end this probe marks.
        :type wire: :class:`~harness_designer.objects.wire.Wire` | None

        :param end_position: The open end point of *wire*.
        :type end_position: :class:`~harness_designer.geometry.point.Point` | None

        :param splice: Splice whose branch point this probe marks.
        :type splice: :class:`~harness_designer.objects.splice.Splice` | None

        :param position3d: 3D position of the probe.
        :type position3d: :class:`~harness_designer.geometry.point.Point` | None

        :param position2d: Schematic position of the probe.
        :type position2d: :class:`~harness_designer.geometry.point.Point` | None

        :param position_pegboard: Peg board position of the probe.
        :type position_pegboard: :class:`~harness_designer.geometry.point.Point` | None
        """

        self._position3d = position3d
        self._position2d = position2d
        self._position_pegboard = position_pegboard
        self._wire_part = wire_part
        self.snap_terminal = terminal
        self.snap_wire = wire
        self.snap_point = end_position
        self.snap_splice = splice

    @property
    @_check_types.do
    def attached_wires(self) -> list[_PseudoAttachedWire]:
        """
        The wire the probe is sized as.

        :returns: One stand-in wire, or an empty list before a part was configured.
        :rtype: list[:class:`_PseudoAttachedWire`]
        """

        if self._wire_part is None:
            return []

        return [_PseudoAttachedWire(self._wire_part)]

    @property
    @_check_types.do
    def table(self) -> None:
        """
        A probe has no table.

        :returns: Always ``None``.
        :rtype: None
        """

        return None

    @_check_types.do
    def delete(self) -> None:
        """
        Do nothing.

        No real row backs this instance; ``wire_snap.SnapProbeSet.close`` tears
        probes down directly instead of ever calling this.
        """

        # No real row backs this instance -- see wire_snap.SnapProbeSet.close,
        # which tears probes down directly instead of ever calling this.
        pass

    @property
    @_check_types.do
    def smooth(self) -> bool | None:
        """
        Smooth flag of the probe.

        :returns: Always ``True``.
        :rtype: bool | None
        """

        return True

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        """
        Ignore the value.

        :param value: Unused.
        :type value: bool | None
        """

        pass

    @property
    @_check_types.do
    def is_visible2d(self) -> bool:
        """
        A probe is invisible in the schematic view.

        :returns: Always ``False``.
        :rtype: bool
        """

        return False

    @is_visible2d.setter
    @_check_types.do
    def is_visible2d(self, value: bool) -> None:
        """
        Ignore the value.

        :param value: Unused.
        :type value: bool
        """

        pass

    @property
    @_check_types.do
    def is_visible3d(self) -> bool:
        """
        A probe is invisible in the 3D view.

        :returns: Always ``False``.
        :rtype: bool
        """

        return False

    @is_visible3d.setter
    @_check_types.do
    def is_visible3d(self, value: bool) -> None:
        """
        Ignore the value.

        :param value: Unused.
        :type value: bool
        """

        pass

    @property
    @_check_types.do
    def is_visible_pegboard(self) -> bool:
        """
        A probe is invisible on the peg board.

        :returns: Always ``False``.
        :rtype: bool
        """

        # False (invisible, same as is_visible3d/is_visible2d) unless a
        # real peg-board position was actually configured -- a probe
        # built for a 3D-only session (position_pegboard never passed to
        # configure()) still has no business existing in the peg-board
        # view at all, same as it never existed in 2D.
        return False

    @is_visible_pegboard.setter
    @_check_types.do
    def is_visible_pegboard(self, value: bool) -> None:
        """
        Ignore the value.

        :param value: Unused.
        :type value: bool
        """

        pass

    @property
    @_check_types.do
    def position_pegboard(self) -> _point.Point | None:
        """
        The configured peg board position of the probe.

        ``None`` is a real, already handled state for a layout view (it means the
        same as a ``NULL`` ``position_pegboard_id``), so no dummy point is needed.

        :returns: The point, or ``None`` when the probe was not built for a peg
                  board session.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        # Real, configured position now (mirrors position3d) when this
        # probe was built for a peg-board session -- see configure()'s
        # own position_pegboard parameter. Still None otherwise: a real,
        # already-handled state (see objects_pegboard.wire_layout.
        # WireLayout.__init__'s own comment -- "position=None whenever
        # position_pegboard_id is NULL... handled gracefully by
        # BaseVar"), unlike position2d, nothing downstream needs a fresh
        # dummy Point for this one.
        return self._position_pegboard

    @position_pegboard.setter
    @_check_types.do
    def position_pegboard(self, value: _point.Point | None) -> None:
        """
        Ignore the value.

        :param value: Unused.
        :type value: :class:`~harness_designer.geometry.point.Point` | None
        """

        pass

    @property
    @_check_types.do
    def position_pegboard_id(self) -> bytes | None:
        """
        Row id behind the configured peg board point.

        :returns: The point's ``db_id`` without its two byte view suffix, or
                  ``None``.
        :rtype: bytes | None
        """

        if self._position_pegboard is None:
            return None

        db_id = self._position_pegboard.db_id
        return db_id[:-2] if db_id is not None else None

    @position_pegboard_id.setter
    @_check_types.do
    def position_pegboard_id(self, value: bytes) -> None:
        """
        Ignore the value.

        :param value: Unused.
        :type value: bytes
        """

        pass

    _position2d: _point.Point | None = None

    @property
    @_check_types.do
    def position2d(self) -> _point.Point | None:
        """
        The configured schematic position of the probe.

        :returns: The point, or ``None``.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        return self._position2d

    @property
    @_check_types.do
    def position2d_id(self) -> bytes | None:
        """
        Row id behind the configured schematic point.

        :returns: The point's ``db_id`` without its two byte view suffix, or
                  ``None``.
        :rtype: bytes | None
        """

        if self._position2d is None:
            return None

        db_id = self._position2d.db_id
        return db_id[:-2] if db_id is not None else None

    @position2d_id.setter
    @_check_types.do
    def position2d_id(self, value: bytes) -> None:
        """
        Ignore the value.

        :param value: Unused.
        :type value: bytes
        """

        pass

    _position3d: _point.Point | None = None

    @property
    @_check_types.do
    def position3d(self) -> _point.Point | None:
        """
        The configured 3D position of the probe.

        :returns: The point, or ``None``.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        return self._position3d

    @property
    @_check_types.do
    def position3d_id(self) -> bytes | None:
        """
        Row id behind the configured 3D point.

        :returns: The point's ``db_id`` without its two byte view suffix, or
                  ``None``.
        :rtype: bytes | None
        """

        if self._position3d is None:
            return None

        db_id = self._position3d.db_id
        return db_id[:-2] if db_id is not None else None

    @position3d_id.setter
    @_check_types.do
    def position3d_id(self, value: bytes) -> None:
        """
        Ignore the value.

        :param value: Unused.
        :type value: bytes
        """

        pass



class PseudoCableSplitLayout(PseudoPJTWireLayout):
    """
    Pseudo layout for the marker where a split cable lead meets the trunk.

    It is never a ``pjt_wire_layouts`` row: the point it sits on is already
    stored (the conductor's split point, which is the lead's stop end). The
    marker only closes the joint visually, and nothing can be done with it (it
    is not picked, dragged or given a menu, see ``is_cable_split_point`` in the
    layout views). ``objects.cable.Cable`` builds them when it splits an end or
    loads a split cable, and drops them when the end is joined or the cable is
    deleted.

    Unlike a snap probe it is drawn, in whichever view it was given a position
    for (one marker per view, as a stored layout is exclusive to one view), and
    is sized and coloured as the conductor: its ``od_mm`` and its own colour,
    not the stripe's.
    """

    is_snap_probe = False
    is_cable_split_point = True

    _conductor_part = None

    @_check_types.do
    def configure_split(self, conductor_part: object, position3d: _point.Point | None = None,
                        position_pegboard: _point.Point | None = None) -> None:
        """
        Set what the marker stands on.

        :param conductor_part: The conductor's catalog part
                               (``PJTCableConductor.part``).
        :type conductor_part: object

        :param position3d: The lead's stop point in 3D, or ``None`` for a peg board
                           marker.
        :type position3d: :class:`~harness_designer.geometry.point.Point` | None

        :param position_pegboard: The lead's stop point on the peg board, or
                                  ``None`` for a 3D marker.
        :type position_pegboard: :class:`~harness_designer.geometry.point.Point` | None
        """

        self._position3d = position3d
        self._position2d = None
        self._position_pegboard = position_pegboard
        self._wire_part = None
        self._conductor_part = conductor_part

    @property
    @_check_types.do
    def attached_wires(self) -> list[_SplitAttachedWire]:
        """
        The conductor the marker is sized and coloured as.

        :returns: One stand-in wire, or an empty list before
                  :meth:`configure_split` was called.
        :rtype: list[:class:`_SplitAttachedWire`]
        """

        if self._conductor_part is None:
            return []

        return [_SplitAttachedWire(self._conductor_part)]

    @property
    @_check_types.do
    def is_visible3d(self) -> bool:
        """
        Whether the marker is drawn in the 3D view.

        :returns: ``True`` when it was given a 3D position.
        :rtype: bool
        """

        return self._position3d is not None

    @is_visible3d.setter
    @_check_types.do
    def is_visible3d(self, value: bool) -> None:
        """
        Ignore the value.

        :param value: Unused.
        :type value: bool
        """

        pass

    @property
    @_check_types.do
    def is_visible_pegboard(self) -> bool:
        """
        Whether the marker is drawn on the peg board.

        :returns: ``True`` when it was given a peg board position.
        :rtype: bool
        """

        return self._position_pegboard is not None

    @is_visible_pegboard.setter
    @_check_types.do
    def is_visible_pegboard(self, value: bool) -> None:
        """
        Ignore the value.

        :param value: Unused.
        :type value: bool
        """

        pass
