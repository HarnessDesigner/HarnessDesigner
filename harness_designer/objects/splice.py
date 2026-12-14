# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a placed splice.
"""

from typing import TYPE_CHECKING, Union as _Union

import weakref

from . import ObjectBase as _ObjectBase
from .objects_schematic import splice as _splice_schematic
from .objects_3d import splice as _splice_3d
from .objects_pegboard import splice as _splice_pegboard
from .. import check_types as _check_types
from ..crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_splice as _pjt_splice
    from . import wire as _wire_obj


@capturable()
class Splice(_ObjectBase):
    """
    A placed splice, its editor views and the wires joined at it.

    A splice has a fixed through pair (one wire on its start side and one on its
    stop side) and an open list of branch wires on its branch point.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The splice's project database row.
    """

    objschematic: _splice_schematic.Splice = None
    obj3d: _splice_3d.Splice = None
    objpegboard: _splice_pegboard.Splice = None
    db_obj: "_pjt_splice.PJTSplice" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_splice.PJTSplice", project_load: bool = False):
        """
        Build the views of a splice and put it on the canvases.

        The splice starts with no wires linked to it.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The splice's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_splice.PJTSplice`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _splice_3d.Splice(self, db_obj)
        self.objpegboard = _splice_pegboard.Splice(self, db_obj)
        self.objschematic = _splice_schematic.Splice(self, db_obj)

        # Sibling graph: the fixed through-pair (start/stop -- exactly one
        # wire each, set together via set_siblings when this splice is
        # placed into an existing wire) plus the open-ended branch list
        # (add_wire, any number of wires up to whatever the part's
        # diameter allows -- no limit enforced yet, see the "bus vs.
        # crimped" TODO at the top of database.project_db.pjt_splice).
        self._start_sibling_ref: weakref.ReferenceType | None = None
        self._stop_sibling_ref: weakref.ReferenceType | None = None
        self._branch_wire_refs: list[weakref.ReferenceType] = []

        self.mainframe.add_object(self)

    @property
    @dump_property(severity=2)
    @_check_types.do
    def start_sibling(self) -> _Union["_wire_obj.Wire", None]:
        """
        The through pair wire on the splice's start side.

        :returns: The wire, or ``None`` when there is none.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        return None if self._start_sibling_ref is None else self._start_sibling_ref()

    @property
    @dump_property(severity=2)
    @_check_types.do
    def stop_sibling(self) -> _Union["_wire_obj.Wire", None]:
        """
        The through pair wire on the splice's stop side.

        :returns: The wire, or ``None`` when there is none.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        return None if self._stop_sibling_ref is None else self._stop_sibling_ref()

    @property
    @dump_property(severity=2)
    @_check_types.do
    def branch_wires(self) -> list["_wire_obj.Wire"]:
        """
        Every wire attached to the splice's branch point.

        References to wires that no longer exist are dropped on the way.

        :returns: A new list of the branch wires.
        :rtype: list[:class:`~harness_designer.objects.wire.Wire`]
        """

        alive = []
        result = []

        for ref in self._branch_wire_refs:
            obj = ref()
            if obj is not None:
                alive.append(ref)
                result.append(obj)

        self._branch_wire_refs = alive
        return result

    @property
    @_check_types.do
    def wires(self) -> list["_wire_obj.Wire"]:
        """
        Every wire attached to the splice: the through pair and the branches.

        :returns: The start wire, the stop wire and then the branch wires, leaving
                  out the sides that have no wire.
        :rtype: list[:class:`~harness_designer.objects.wire.Wire`]
        """

        result = []
        if self.start_sibling is not None:
            result.append(self.start_sibling)
        if self.stop_sibling is not None:
            result.append(self.stop_sibling)
        result.extend(self.branch_wires)
        return result

    @_check_types.do
    def set_siblings(self, wire_a: "_wire_obj.Wire", wire_b: "_wire_obj.Wire") -> None:
        """
        Record two wires as the splice's through pair.

        Which wire goes on the start side and which on the stop side is found by
        matching each wire's start and stop point ids against this splice's
        ``start_position3d_id`` / ``stop_position3d_id``. That is reliable because
        the fork that creates the two wires (``handlers.splice_handler``) always
        builds them with ends set to those exact shared point ids.

        The link is one sided, as in ``Wire.set_sibling``: the caller also calls
        ``wire.set_sibling(splice, end)`` on each wire.

        :param wire_a: One of the two wires.
        :type wire_a: :class:`~harness_designer.objects.wire.Wire`

        :param wire_b: The other wire.
        :type wire_b: :class:`~harness_designer.objects.wire.Wire`
        """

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
    def add_wire(self, wire: "_wire_obj.Wire") -> None:
        """
        Attach a wire to the splice's branch point.

        No stub geometry or wire layout is made: the wire's end lands exactly on the
        branch point, and the splice's own mesh already marks the junction.

        :param wire: The branch wire.
        :type wire: :class:`~harness_designer.objects.wire.Wire`
        """

        self._branch_wire_refs.append(weakref.ref(wire))

    @_check_types.do
    def replace_wire(self, old_wire: "_wire_obj.Wire", new_wire: "_wire_obj.Wire") -> None:
        """
        Swap one wire for another wherever it sits (start, stop or branch).

        Used when a wire attached to the splice is forked or merged elsewhere along
        its length (``handlers.wire_topology``): the splice's end of the
        relationship does not change, only which object represents that end.

        :param old_wire: The wire being replaced.
        :type old_wire: :class:`~harness_designer.objects.wire.Wire`

        :param new_wire: Its replacement.
        :type new_wire: :class:`~harness_designer.objects.wire.Wire`
        """

        if self._start_sibling_ref is not None and self._start_sibling_ref() is old_wire:
            self._start_sibling_ref = weakref.ref(new_wire)
            return

        if self._stop_sibling_ref is not None and self._stop_sibling_ref() is old_wire:
            self._stop_sibling_ref = weakref.ref(new_wire)
            return

        for i, ref in enumerate(self._branch_wire_refs):
            if ref() is old_wire:
                self._branch_wire_refs[i] = weakref.ref(new_wire)
                return

    @_check_types.do
    def remove_wire(self, wire: "_wire_obj.Wire") -> None:
        """
        Forget a wire wherever it sits (start, stop or branch).

        Called when the wire is deleted, so that the wire properties never return a
        deleted wire (the references are weak and only die once the wire is garbage
        collected).

        :param wire: The deleted wire.
        :type wire: :class:`~harness_designer.objects.wire.Wire`
        """

        if self._start_sibling_ref is not None and self._start_sibling_ref() is wire:
            self._start_sibling_ref = None

        if self._stop_sibling_ref is not None and self._stop_sibling_ref() is wire:
            self._stop_sibling_ref = None

        self._branch_wire_refs = [ref for ref in self._branch_wire_refs if ref() is not wire]

    @_check_types.do
    def delete(self, keep_branch: bool = False) -> None:
        """
        Delete the splice, rejoining the wire it was placed in.

        The through pair is merged back into a single wire (undoing the fork made
        when the splice was placed). Each branch wire is given its own new point at
        the branch location: a branch is a dead end, not a through path, so those
        wires are left dangling. The views, the registry entry and the row are then
        deleted.

        :param keep_branch: Leave the branch wires on the branch point, because the
                            caller makes a splice on that same point right away (a
                            solder sleeve put in its new place,
                            ``Cable._sync_shield_sleeve``).
        :type keep_branch: bool
        """

        from ..handlers import wire_topology as _wire_topology

        project = self.mainframe.project
        ptables = project.ptables

        wire_a = self.start_sibling
        wire_b = self.stop_sibling
        if wire_a is not None and wire_b is not None:
            _wire_topology.merge_wires(project, wire_a, wire_b)

        branch_point_id = self.db_obj.branch_position3d_id
        branch_pos = self.db_obj.branch_position3d

        for branch_wire in [] if keep_branch else self.branch_wires:
            is_start = branch_wire.obj3d.start_position.db_id[:-2] == branch_point_id

            new_point = ptables.pjt_points3d_table.insert(
                branch_pos.x, branch_pos.y, branch_pos.z)

            if is_start:
                branch_wire.db_obj.start_position3d_id = new_point.db_id
                branch_wire.obj3d.set_start_position(new_point.point)
            else:
                branch_wire.db_obj.stop_position3d_id = new_point.db_id
                branch_wire.obj3d.set_stop_position(new_point.point)

        super().delete()
        project.delete_splice(self.db_obj.db_id)
        self.db_obj.delete()
