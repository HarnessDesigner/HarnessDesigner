# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a wire service loop.
"""

from typing import TYPE_CHECKING, Union as _Union

import weakref

from . import ObjectBase as _ObjectBase
from .objects_3d import wire_service_loop as _wire_service_loop_3d
from .objects_schematic import wire_service_loop as _wire_service_loop_schematic
from .objects_pegboard import wire_service_loop as _wire_service_loop_pegboard
from .. import check_types as _check_types
from ..crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_wire_service_loop as _pjt_wire_service_loop
    from . import wire as _wire_obj


@capturable()
class WireServiceLoop(_ObjectBase):
    """
    A service loop that sits inline between two pieces of one wire.

    It never branches and never sits directly against a terminal or splice, so
    it has just a start side wire and a stop side wire.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The loop's project database row.
    """

    objschematic: _wire_service_loop_schematic.WireServiceLoop = None
    obj3d: _wire_service_loop_3d.WireServiceLoop = None
    objpegboard: _wire_service_loop_pegboard.WireServiceLoop = None
    db_obj: "_pjt_wire_service_loop.PJTWireServiceLoop" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_wire_service_loop.PJTWireServiceLoop", project_load: bool = False):
        """
        Build the views of a service loop and put it on the canvases.

        The loop starts with no wires linked to it. A loop in a cable conductor's
        lead also gets its two end markers.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The loop's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire_service_loop.PJTWireServiceLoop`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _wire_service_loop_3d.WireServiceLoop(self, db_obj)
        self.objpegboard = _wire_service_loop_pegboard.WireServiceLoop(self, db_obj)
        self.objschematic = _wire_service_loop_schematic.WireServiceLoop(self, db_obj)

        # Sibling graph: a service loop always sits inline between exactly
        # two lengths of the same physical wire -- never a branch, never
        # directly against a terminal or splice -- so this is the same
        # fixed-pair shape as Splice's own through-pair, with no branch
        # list. Set together via set_siblings when this loop is placed
        # into an existing wire.
        self._start_sibling_ref: weakref.ReferenceType | None = None
        self._stop_sibling_ref: weakref.ReferenceType | None = None

        self.mainframe.add_object(self)

        # The drawn-only markers where the loop meets the wire it is in, when that wire is a cable conductor's lead (see
        # :meth:`_make_conductor_markers`).
        self._conductor_markers: list = []

        if db_obj.cable_conductor_id is not None:
            self._make_conductor_markers()

    @_check_types.do
    def _make_conductor_markers(self) -> None:
        """
        Draw the end markers of a loop in a cable conductor's lead.

        There is one at the loop's start point and one at its stop point, sized and
        coloured as the conductor, so that the wire and the loop meet without a gap.
        They are pseudo layouts
        (:class:`~harness_designer.database.project_db.pseudo_wire_layout.PseudoCableSplitLayout`,
        the kind that marks where a conductor's lead meets the cable's trunk): not
        rows, not picked, and they follow the loop's own live points.
        """

        import uuid  # NOQA

        from . import wire_layout as _wire_layout_facade  # NOQA -- avoid a cycle at import time
        from ..database.project_db import pseudo_wire_layout as _pseudo  # NOQA -- avoid a cycle at import time

        self._drop_conductor_markers()

        db_obj = self.db_obj
        part = db_obj.part

        for position in (db_obj.start_position3d, db_obj.stop_position3d):
            pseudo = _pseudo.PseudoCableSplitLayout(None, uuid.uuid4().bytes)
            pseudo.configure_split(part, position3d=position)
            self._conductor_markers.append(_wire_layout_facade.WireLayout(self.mainframe, pseudo))

    @_check_types.do
    def _drop_conductor_markers(self) -> None:
        """
        Take the end markers out of the views (they have no row to delete).
        """

        for marker in self._conductor_markers:
            self.mainframe.remove_object(marker)

        self._conductor_markers = []

    @property
    @dump_property(severity=2)
    @_check_types.do
    def start_sibling(self) -> _Union["_wire_obj.Wire", None]:
        """
        The wire on the loop's start side.

        :returns: The wire, or ``None`` when there is none.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        return None if self._start_sibling_ref is None else self._start_sibling_ref()

    @property
    @dump_property(severity=2)
    @_check_types.do
    def stop_sibling(self) -> _Union["_wire_obj.Wire", None]:
        """
        The wire on the loop's stop side.

        :returns: The wire, or ``None`` when there is none.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        return None if self._stop_sibling_ref is None else self._stop_sibling_ref()

    @_check_types.do
    def set_siblings(self, wire_a: "_wire_obj.Wire", wire_b: "_wire_obj.Wire") -> None:
        """
        Record the two wires on either side of the loop.

        Which wire goes on the start side and which on the stop side is found by
        matching against the loop's ``start_position3d_id`` /
        ``stop_position3d_id``, as in ``objects.splice.Splice.set_siblings``.

        The link is one sided, as in ``Wire.set_sibling``: the caller also calls
        ``wire.set_sibling(loop, end)`` on each wire.

        :param wire_a: One of the two wires.
        :type wire_a: :class:`~harness_designer.objects.wire.Wire`

        :param wire_b: The other wire.
        :type wire_b: :class:`~harness_designer.objects.wire.Wire`

        :raises TypeError: Either argument is not a wire.
        """

        from . import wire as _wire

        for wire in (wire_a, wire_b):
            if not isinstance(wire, _wire.Wire):
                raise TypeError(
                    f'WireServiceLoop can only connect to wires, got {type(wire).__name__}')

        start_id = self.db_obj.start_position3d_id
        stop_id = self.db_obj.stop_position3d_id

        for wire in (wire_a, wire_b):
            w_start = wire.db_obj.start_position3d_id
            w_stop = wire.db_obj.stop_position3d_id

            if start_id in (w_start, w_stop):
                self._start_sibling_ref = weakref.ref(wire)
            elif stop_id in (w_start, w_stop):
                self._stop_sibling_ref = weakref.ref(wire)

    @_check_types.do
    def replace_wire(self, old_wire: "_wire_obj.Wire", new_wire: "_wire_obj.Wire") -> None:
        """
        Swap one wire for another on whichever side it is on.

        Used when a wire attached to the loop is forked or merged elsewhere along
        its length (``handlers.wire_topology``): the loop's end of the relationship
        does not change, only which object represents that end.

        :param old_wire: The wire being replaced.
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
        Forget a wire on whichever side it is on.

        Called when the wire is deleted, so that the sibling properties never return
        a deleted wire (the references are weak and only die once the wire is
        garbage collected).

        :param wire: The deleted wire.
        :type wire: :class:`~harness_designer.objects.wire.Wire`
        """

        if self._start_sibling_ref is not None and self._start_sibling_ref() is wire:
            self._start_sibling_ref = None

        if self._stop_sibling_ref is not None and self._stop_sibling_ref() is wire:
            self._stop_sibling_ref = None

    @_check_types.do
    def delete(self) -> None:
        """
        Take the loop out of its wire and close the wire back up.

        The two wires either side of it are merged into one (see
        ``handlers.wire_topology.merge_wires_in_place``), the two wire layouts that
        ``split_wire_for_loop`` put at the loop's points are deleted, and then the
        loop itself.

        No point row is deleted: the loop's two points and the merged wire's end
        points are shared with other things.
        """

        from ..handlers import wire_topology as _wire_topology
        from ..database.project_db import pjt_wire as _pjt_wire

        self._drop_conductor_markers()

        project = self.mainframe.project
        start_id = self.db_obj.start_position3d_id
        stop_id = self.db_obj.stop_position3d_id

        wire_a = self.start_sibling
        wire_b = self.stop_sibling

        if wire_a is not None and wire_b is not None:
            # start_sibling/stop_sibling name the side of the LOOP each wire is on,
            # not the order along the wire: the wire before the loop ends at one of
            # its points and the one after it starts at the other (the saved
            # projects have the wire before ending at the loop's STOP point, which
            # makes it the stop_sibling). merge_wires_in_place wants them in
            # running order, so go by which one ends at the loop.
            if wire_a.db_obj.stop_position3d_id in (start_id, stop_id):
                wire_before, wire_after = wire_a, wire_b
            else:
                wire_before, wire_after = wire_b, wire_a

            _wire_topology.merge_wires_in_place(project, wire_before, wire_after)

        layouts_table = project.ptables.pjt_wire_layouts_table
        for point_id in (start_id, stop_id):
            _pjt_wire.delete_layouts_at(layouts_table, 'point3d_id', point_id)

        super().delete()
        project.delete_wire_service_loop(self.db_obj.db_id)
        self.db_obj.delete()
