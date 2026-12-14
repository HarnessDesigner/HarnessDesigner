# © 2025-2026 Kevin G. Schlosser

"""
A conductor of a placed cable, as the junction between its leads.

A split cable end gives each conductor a lead at that end: an ordinary wire
(``pjt_wires``, ``cable_conductor_id`` set) from the lead's free end (where
a terminal or splice attaches) to the conductor's split point on the trunk's
split plane. The conductor is the middle of the run, the junction the leads'
split ends attach to. It is modelled on
:class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`: two
connection points (``start_split_point3d_id`` / ``stop_split_point3d_id``)
and a wire on each, so it is what
:attr:`~harness_designer.objects.wire.Wire.start_sibling` /
:attr:`~harness_designer.objects.wire.Wire.stop_sibling` return for the
split end of a lead.

It has no view of its own: the trunk is drawn by the cable
(:mod:`~harness_designer.objects.objects_3d.cable`) and the leads by their
own wires, so this is only the sibling graph node. The
:class:`~harness_designer.objects.cable.Cable` makes and owns these (one per
conductor row, made when first asked for), and
``Project._reconcile_wire_sibling_graph`` links the leads on a project load.
See ``TWISTED_WIRE_DESIGN.md``.

In the 3D and peg board editors the run has inert placeholder views
(``objects_3d/conductor_run.py``, ``objects_pegboard/conductor_run.py``) so
that it can be the selected object. In the schematic the conductor is drawn
as one wire between the terminals (or splices) its two leads end on, while
both leads end on one: that is :class:`ConductorRun`, made and dropped by
:meth:`CableConductor.refresh_schematic`.
"""

from typing import TYPE_CHECKING, Union as _Union

import weakref

from PySide6 import QtCore

from . import ObjectBase as _ObjectBase
from .objects_schematic import cable_conductor as _conductor_schematic
from .objects_3d import conductor_run as _run_3d
from .objects_pegboard import conductor_run as _run_pegboard
from .. import check_types as _check_types
from ..crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_cable_conductor as _pjt_cable_conductor
    from . import cable as _cable_obj
    from . import wire as _wire_obj


def follow_lead(wire: "_wire_obj.Wire", came_from) -> tuple["_wire_obj.Wire", object]:
    """
    Follow a conductor's lead to its free end, through wire service loops.

    A wire service loop cuts a lead into pieces
    (``handlers/wire_topology.py``), so the piece next to the conductor does not
    end on the terminal or splice: it ends on a loop, whose other side is the
    next piece. The loop is not a schematic element of a lead, so the run of
    the conductor looks past it. At most 64 pieces are walked.

    :param wire: The first piece of the lead (the one attached to the
                 conductor's junction).
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param came_from: What *wire* was entered from: the conductor's junction
                      object.
    :type came_from: 

    :returns: ``(the last piece, what its far end is attached to)``. The second
              item is a terminal or splice for a lead that is finished, and
              anything else (``None`` for a free end, a conductor and so on)
              for one that is not.
    :rtype: tuple[:class:`~harness_designer.objects.wire.Wire`, object]
    """

    for _ in range(64):
        if wire.stop_sibling is came_from:
            far = wire.start_sibling
        elif wire.start_sibling is came_from:
            far = wire.stop_sibling
        else:
            far = wire.start_sibling

        if far is None or not far.is_wire_service_loop:
            return wire, far

        following = far.start_sibling if far.stop_sibling is wire else far.stop_sibling

        if following is None:
            return wire, None

        came_from, wire = far, following

    return wire, None


def lead_node(wire: "_wire_obj.Wire") -> "CableConductor | None":
    """
    Find the conductor junction that a wire is part of a lead of.

    That is the junction at an end of the wire when it is the lead proper, or
    what the wire reaches through wire service loops when it is another piece of
    the lead.

    :param wire: Any wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :returns: The junction object, or ``None`` for a wire that is not part of a
              lead.
    :rtype: :class:`CableConductor` | None
    """

    for first in (wire.stop_sibling, wire.start_sibling):
        came, sibling = wire, first

        for _ in range(64):
            if sibling is None:
                break

            if sibling.is_cable_conductor:
                return sibling

            if not sibling.is_wire_service_loop:
                break

            following = sibling.start_sibling if sibling.stop_sibling is came else sibling.stop_sibling

            if following is None:
                break

            came, sibling = following, (following.stop_sibling if following.start_sibling is sibling else following.start_sibling)

    return None


def _end_position2d_id(wire: "_wire_obj.Wire", end) -> bytes:
    """
    The 2D point id of the end of a wire that is attached to an object.

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param end: What one end of the wire is attached to. When it is not the
                start sibling, the stop end is taken.
    :type end: 

    :returns: The schematic point id of that end.
    :rtype: bytes
    """

    return wire.db_obj.start_position2d_id if wire.start_sibling is end else wire.db_obj.stop_position2d_id


@capturable()
class ConductorRun(_ObjectBase):
    """
    A cable conductor as the schematic draws it, as one wire.

    The wire runs from the terminal or splice at the end of the conductor's lead
    at the cable's start to the one at the end of its lead at the cable's stop.

    It is not a :class:`~harness_designer.objects.wire.Wire` (it is not a wire
    row's object, and the editors do not treat it as one), but it answers what
    the schematic's router and canvas ask of a wire: ``db_obj`` (the
    conductor's row, which is a wire row), ``start_sibling`` and
    ``stop_sibling`` (the terminals or splices at its two ends, not the leads),
    ``is_connected``, ``route_prefix`` and ``objschematic``. The row's 2D end
    points are the leads' own, so the line follows the terminals; its 2D route
    is the row's own list of waypoints (``pjt_wire_paths`` by the conductor's
    id). Deleting it only takes it out of the schematic: the conductor belongs
    to the cable.

    ``route_prefix`` is always ``None``: a run is never drawn by hand, so there
    is no hand placed start of its path.
    """

    objschematic: "_conductor_schematic.CableConductor" = None
    obj3d: "_run_3d.ConductorRun" = None
    objpegboard: "_run_pegboard.ConductorRun" = None
    db_obj: "_pjt_cable_conductor.PJTCableConductor" = None

    # a run is never drawn by hand, so there is no hand-placed start of its path (the router asks)
    route_prefix: list | None = None

    @_check_types.do
    def __init__(self, node: "CableConductor"):
        """
        Build a run for a conductor junction, with its placeholder views.

        The run can be the selected object, and every canvas needs a view of it to
        hold it, so inert 3D and peg board views are made. The schematic view is
        made later by :meth:`attach`.

        :param node: The conductor's junction object.
        :type node: :class:`CableConductor`
        """

        super().__init__(node.mainframe, node.db_obj)

        self._node_ref = weakref.ref(node)

        # the run can be the selected object, and every canvas needs a view of it to hold it: inert placeholders (nothing to draw in them)
        self.obj3d = _run_3d.ConductorRun(self, node.db_obj)
        self.objpegboard = _run_pegboard.ConductorRun(self, node.db_obj)

    @property
    @_check_types.do
    def node(self) -> "CableConductor":
        """
        The conductor's junction object.

        :returns: The junction object, held by weak reference.
        :rtype: :class:`CableConductor`
        """

        return self._node_ref()

    @property
    @_check_types.do
    def start_sibling(self) -> _Union[_ObjectBase, None]:
        """
        What the conductor ends on at the cable's start.

        :returns: Whatever the free end of the start lead is attached to (a terminal
                  or splice for a finished lead), ``None`` while that end is not
                  split or not attached.
        :rtype: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        lead = self.node.start_sibling

        return None if lead is None else follow_lead(lead, self.node)[1]

    @property
    @_check_types.do
    def stop_sibling(self) -> _Union[_ObjectBase, None]:
        """
        What the conductor ends on at the cable's stop.

        :returns: Whatever the free end of the stop lead is attached to, ``None``
                  while that end is not split or not attached.
        :rtype: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        lead = self.node.stop_sibling

        return None if lead is None else follow_lead(lead, self.node)[1]

    @property
    @_check_types.do
    def is_connected(self) -> bool:
        """
        Whether both ends are on a terminal or a splice.

        That is when the schematic draws the conductor.

        :returns: ``True`` when both ends are connected.
        :rtype: bool
        """

        return all(sibling is not None and (sibling.is_terminal or sibling.is_splice)
                   for sibling in (self.start_sibling, self.stop_sibling))

    @_check_types.do
    def attach(self, route: bool) -> None:
        """
        Draw the conductor in the schematic and put it on the canvas.

        The 2D end points of the leads' free ends (past any wire service loop in
        them) become the run's end points. The schematic view is made on the first
        call; later calls move its ends when an end was attached to another
        terminal.

        :param route: Whether to route the path now (a conductor that has just been
                      attached), or leave the waypoints it has (a project being
                      loaded, whose path is already stored).
        :type route: bool
        """

        node = self.node
        row = self.db_obj

        # the leads' free ends (past any wire service loop in them)
        start_wire, start_end = follow_lead(node.start_sibling, node)
        stop_wire, stop_end = follow_lead(node.stop_sibling, node)

        start_id = _end_position2d_id(start_wire, start_end)
        stop_id = _end_position2d_id(stop_wire, stop_end)

        if self.objschematic is None:
            row.start_position2d_id = start_id
            row.stop_position2d_id = stop_id
            row.is_visible2d = True

            self.objschematic = _conductor_schematic.CableConductor(self, row)
        elif row.start_position2d_id != start_id or row.stop_position2d_id != stop_id:
            # an end was attached to another terminal: the line has new ends
            row.start_position2d_id = start_id
            row.stop_position2d_id = stop_id

            self.objschematic.set_start_position(row.start_position2d)
            self.objschematic.set_stop_position(row.stop_position2d)

        if route:
            from ..wire_routing import reroute as _reroute  # NOQA -- avoid a cycle at import time

            _reroute.on_wire_attached(self.mainframe.project, self)
        else:
            self.mainframe.editor2d.add_object(self)

    @_check_types.do
    def detach(self) -> None:
        """
        Take the conductor out of the schematic.

        Its waypoints (and their handles) and its view go; the row stays and is
        marked not visible. Does nothing when it is not drawn.
        """

        if self.objschematic is None:
            return

        from ..wire_routing import reroute as _reroute  # NOQA -- avoid a cycle at import time

        _reroute.set_waypoints(self.mainframe.project, self, [])

        self.mainframe.editor2d.remove_object(self)
        self.objschematic._delete()  # NOQA
        self.objschematic = None

        self.db_obj.is_visible2d = False

    @_check_types.do
    def get_treeitem(self) -> _Union["_objectbrowser.TreeItem", None]:  # NOQA
        """
        The conductor's item in the object browser.

        It is the junction object's item: this is the same conductor.

        :returns: The tree item, or ``None``.
        :rtype: :class:`~harness_designer.ui.object_browser.objectbrowser.TreeItem` | None
        """

        node = self.node

        return None if node is None else node.get_treeitem()

    @_check_types.do
    def delete(self) -> None:
        """
        Take the conductor out of the schematic.

        The conductor itself is not deleted: it is part of its cable.
        """

        node = self.node

        self.detach()
        self._deleted = True

        if node is not None and node._run is self:  # NOQA
            node._run = None  # NOQA


@capturable()
class CableConductor(_ObjectBase):
    """
    The junction of a cable conductor's two leads.

    Public attributes:

    * db_obj: The conductor's project database row.
    """

    db_obj: "_pjt_cable_conductor.PJTCableConductor" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", db_obj: "_pjt_cable_conductor.PJTCableConductor",
                 cable: "_cable_obj.Cable"):
        """
        Build the junction object of a conductor, with no leads attached yet.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The conductor's row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_cable_conductor.PJTCableConductor`

        :param cable: The cable the conductor is in. Held by weak reference.
        :type cable: :class:`~harness_designer.objects.cable.Cable`
        """

        super().__init__(mainframe, db_obj)

        self._cable_ref = weakref.ref(cable)

        # The lead at the cable's start end (its stop point is this conductor's start split point) and at the cable's stop end.
        self._start_sibling_ref: weakref.ReferenceType | None = None
        self._stop_sibling_ref: weakref.ReferenceType | None = None

        # How the schematic draws this conductor, while both its leads end on a terminal or splice (see refresh_schematic).
        self._run: ConductorRun | None = None

    @property
    def objschematic(self) -> "_conductor_schematic.CableConductor | None":
        """
        The conductor's view in the schematic.

        The conductor's row is a wire row, and code that finds a wire's object from
        its row (a waypoint handle, for one) asks for this.

        :returns: The run's view, or ``None`` while the conductor is not drawn.
        :rtype: :class:`~harness_designer.objects.objects_schematic.cable_conductor.CableConductor` | None
        """

        return None if self._run is None else self._run.objschematic

    @property
    @_check_types.do
    def run(self) -> _Union[ConductorRun, None]:
        """
        The conductor as the schematic draws it.

        :returns: The run, or ``None`` while the conductor is not drawn there.
        :rtype: :class:`ConductorRun` | None
        """

        return self._run

    @_check_types.do
    def refresh_schematic(self, route: bool) -> None:
        """
        Draw the conductor in the schematic, or take it out, as its leads say.

        It is drawn when both of its leads end on a terminal or splice. Called when
        a lead is attached (``wire_routing.reroute.on_wire_attached``), when one is
        cut free or deleted, and for every conductor as a project loads.

        :param route: Whether a conductor that has just become drawn is routed now.
                      A project being loaded passes ``False``: the path it stored is
                      kept.
        :type route: bool
        """

        start = self.start_sibling
        stop = self.stop_sibling

        if start is None or stop is None:
            connected = False
        else:
            connected = all(sibling is not None and (sibling.is_terminal or sibling.is_splice)
                            for sibling in (follow_lead(start, self)[1], follow_lead(stop, self)[1]))

        if connected:
            if self._run is None:
                self._run = ConductorRun(self)

            self._run.attach(route)
        elif self._run is not None:
            self._run.delete()

    @property
    @_check_types.do
    def cable(self) -> "_cable_obj.Cable":
        """
        The cable this conductor is in.

        :returns: The cable object.
        :rtype: :class:`~harness_designer.objects.cable.Cable`
        """

        return self._cable_ref()

    @property
    @dump_property(severity=2)
    @_check_types.do
    def start_sibling(self) -> _Union["_wire_obj.Wire", None]:
        """
        The lead at the cable's start end.

        :returns: The lead wire, or ``None`` while that end is not split.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        return None if self._start_sibling_ref is None else self._start_sibling_ref()

    @property
    @dump_property(severity=2)
    @_check_types.do
    def stop_sibling(self) -> _Union["_wire_obj.Wire", None]:
        """
        The lead at the cable's stop end.

        :returns: The lead wire, or ``None`` while that end is not split.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        return None if self._stop_sibling_ref is None else self._stop_sibling_ref()

    @property
    @_check_types.do
    def wires(self) -> list["_wire_obj.Wire"]:
        """
        The leads attached to this conductor.

        :returns: Zero, one or two lead wires, start end first.
        :rtype: list[:class:`~harness_designer.objects.wire.Wire`]
        """

        return [wire for wire in (self.start_sibling, self.stop_sibling) if wire is not None]

    @_check_types.do
    def set_lead(self, start: bool, wire: _Union["_wire_obj.Wire", None]) -> None:
        """
        Record a wire as the lead at one end of the cable.

        The link is one sided, like
        :meth:`~harness_designer.objects.wire_service_loop.WireServiceLoop.set_siblings`:
        the caller also calls
        ``wire.set_sibling(conductor, wire.obj3d.stop_position)`` so that the wire
        knows this end.

        :param start: ``True`` for the lead at the cable's start end, ``False`` for
                      the stop end.
        :type start: bool

        :param wire: The lead, or ``None`` to clear it.
        :type wire: :class:`~harness_designer.objects.wire.Wire` | None
        """

        ref = None if wire is None else weakref.ref(wire)

        if start:
            self._start_sibling_ref = ref
        else:
            self._stop_sibling_ref = ref

    @_check_types.do
    def replace_wire(self, old_wire: "_wire_obj.Wire", new_wire: "_wire_obj.Wire") -> None:
        """
        Swap one lead for another on whichever side it is on.

        Used when a lead was split or merged elsewhere along its length.

        :param old_wire: The lead being replaced.
        :type old_wire: :class:`~harness_designer.objects.wire.Wire`

        :param new_wire: Its replacement.
        :type new_wire: :class:`~harness_designer.objects.wire.Wire`
        """

        if self._start_sibling_ref is not None and self._start_sibling_ref() is old_wire:
            self._start_sibling_ref = weakref.ref(new_wire)
        elif self._stop_sibling_ref is not None and self._stop_sibling_ref() is old_wire:
            self._stop_sibling_ref = weakref.ref(new_wire)

    @_check_types.do
    def remove_wire(self, wire: "_wire_obj.Wire") -> None:
        """
        Forget a lead on whichever side it is on.

        Called when the lead is deleted.

        :param wire: The lead.
        :type wire: :class:`~harness_designer.objects.wire.Wire`
        """

        if self._start_sibling_ref is not None and self._start_sibling_ref() is wire:
            self._start_sibling_ref = None

        if self._stop_sibling_ref is not None and self._stop_sibling_ref() is wire:
            self._stop_sibling_ref = None

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Select or deselect the conductor.

        It has no view in any editor, so nothing is drawn selected and the editors
        are not told (their canvases hold objects that have views). Selecting it
        shows its property control in the object editor and its entry in the object
        browser; the object editor is updated one event loop turn later.

        :param flag: Whether it is selected.
        :type flag: bool
        """

        self._is_selected = flag
        mainframe = self.mainframe

        if flag:
            mainframe._selected_obj = self  # NOQA
            mainframe.object_browser.set_selected(self)
            QtCore.QTimer.singleShot(0, lambda: mainframe.editor_obj.set_selected(self))
        else:
            if mainframe._selected_obj is self:  # NOQA
                mainframe._selected_obj = None  # NOQA

            # queued before whatever is selected next, so that the next selection's own update comes after it
            QtCore.QTimer.singleShot(0, lambda: mainframe.editor_obj.set_selected(None))

    @_check_types.do
    def delete(self) -> None:
        """
        Let go of the leads and take the conductor out of the schematic.

        The conductor is not deleted on its own: its row goes with the cable, and it
        has no view, tree item or registry entry to remove.
        """

        if self._run is not None:
            self._run.delete()

        self._run = None
        self._deleted = True
        self._start_sibling_ref = None
        self._stop_sibling_ref = None
