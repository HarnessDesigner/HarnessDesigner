# © 2025-2026 Kevin G. Schlosser

"""
Database layer for the wires placed in the layers of concentric-twist groups.

:class:`PJTConcentricWiresTable` wraps ``pjt_concentric_wires`` and
:class:`PJTConcentricWire` is the membership of one wire (or filler) in one
layer, with the schematic point that places it.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable, Union as _Union

from ...ui import prop_ctrls as _prop_ctrls
from .pjt_bases import PJTEntryBase, PJTTableBase
from .mixins import NotesMixin, Position2DMixin
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_point2d as _pjt_point2d
    from . import pjt_wire as _pjt_wire
    from . import pjt_concentric_layer as _pjt_concentric_layer
    from ...objects import boot as _boot_obj


class PJTConcentricWiresTable(PJTTableBase):
    """
    The ``pjt_concentric_wires`` table: which wire sits where in each concentric layer.
    """

    __table_name__ = 'pjt_concentric_wires'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``pjt_concentric_wires`` table lacks any field of its schema.

        :returns: ``True`` when the table has to be updated.
        :rtype: bool
        """

        from ..create_database import concentric_wires

        return concentric_wires.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_concentric_wires`` table.
        """

        from ..create_database import concentric_wires

        concentric_wires.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the missing fields to the ``pjt_concentric_wires`` table.
        """

        from ..create_database import concentric_wires

        concentric_wires.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTConcentricWire"]:
        """
        Iterate over the project's concentric layer wires.

        :returns: A generator that yields one :class:`PJTConcentricWire` per row.
        :rtype: Iterable[PJTConcentricWire]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTConcentricWire(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTConcentricWire":
        """
        Return the concentric layer wire with a given row id.

        :param item: Row id.
        :type item: int | bytes | str

        :returns: The row.
        :rtype: :class:`PJTConcentricWire`

        :raises IndexError: There is no row with that id.

        :raises KeyError: ``item`` is a string.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTConcentricWire or item in self:
                return PJTConcentricWire(self, item)
            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, layer_id: bytes, idx: int, wire_id: bytes, point2d_id: bytes,
               is_filler: bool) -> "PJTConcentricWire":
        """
        Add a wire to a concentric layer, with empty notes.

        :param layer_id: Layer the wire belongs to.
        :type layer_id: bytes

        :param idx: Position of the wire within the layer.
        :type idx: int

        :param wire_id: Row id of the placed wire.
        :type wire_id: bytes

        :param point2d_id: Row id of the schematic point that places the wire.
        :type point2d_id: bytes

        :param is_filler: ``True`` for a filler wire.
        :type is_filler: bool

        :returns: The new row.
        :rtype: :class:`PJTConcentricWire`
        """

        db_id = PJTTableBase.insert(self, layer_id=layer_id, idx=idx, wire_id=wire_id,
                                    point2d_id=point2d_id, is_filler=int(is_filler),
                                    notes='')

        return PJTConcentricWire(self, db_id)


@capturable()
class PJTConcentricWire(PJTEntryBase, NotesMixin, Position2DMixin):
    """
    One wire's membership in a concentric-twist layer.
    """

    _table: PJTConcentricWiresTable = None

    #
    # def get_object(self) -> "_boot_obj.Boot":
    #     if self._obj is not None:
    #         return self._obj()
    #
    #     return self._obj

    # def __release_obj_ref(self, _):
    #     self._obj = None
    #
    # def set_object(self, obj: "_boot_obj.Boot"):
    #     if obj is not None:
    #         self._obj = weakref.ref(obj, self.__release_obj_ref)
    #     else:
    #         self._obj = obj
    #
    # def get_object(self) -> "_boot_obj.Boot":
    #     return self._obj
    #
    # def set_object(self, obj: "_boot_obj.Boot"):
    #     self._obj = obj

    @property
    @_check_types.do
    def table(self) -> PJTConcentricWiresTable:
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTConcentricWiresTable`
        """

        return self._table

    @property
    @dump_property(severity=2)
    @_check_types.do
    def layer(self) -> "_pjt_concentric_layer.PJTConcentricLayer":
        """
        The layer this wire belongs to.

        :returns: The layer row.
        :rtype: :class:`~harness_designer.database.project_db.pjt_concentric_layer.PJTConcentricLayer`
        """

        return self._table.db.pjt_concentric_layers_table[self.layer_id]

    @property
    @_check_types.do
    def layer_id(self) -> bytes:
        """
        Row id of the layer this wire belongs to.

        :returns: The id.
        :rtype: bytes
        """

        return self._table.select('layer_id', id=self._db_id)[0][0]

    @layer_id.setter
    @_check_types.do
    def layer_id(self, value: bytes) -> None:
        """
        Move the wire to another layer.

        :param value: The new value.
        :type value: bytes
        """

        self._table.update(self._db_id, layer_id=value)
        self._populate('layer_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def idx(self) -> int:
        """
        Position of the wire within its layer.

        :returns: The index.
        :rtype: int
        """

        return self._table.select('idx', id=self._db_id)[0][0]

    @idx.setter
    @_check_types.do
    def idx(self, value: int) -> None:
        """
        Set the position of the wire within its layer.

        :param value: The new value.
        :type value: int
        """

        self._table.update(self._db_id, idx=value)
        self._populate('idx')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def is_filler(self) -> bool:
        """
        Whether this entry is a filler wire.

        :returns: ``True`` for a filler.
        :rtype: bool
        """

        return bool(self._table.select('is_filler', id=self._db_id)[0][0])

    @is_filler.setter
    @_check_types.do
    def is_filler(self, value: bool) -> None:
        """
        Set whether this entry is a filler wire.

        :param value: The new value.
        :type value: bool
        """

        self._table.update(self._db_id, is_filler=int(value))
        self._populate('is_filler')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def wire(self) -> "_pjt_wire.PJTWire":
        """
        The placed wire this entry stands for.

        :returns: The wire row.
        :rtype: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`
        """

        return self.table.db.pjt_wires_table[self.wire_id]

    @property
    @_check_types.do
    def wire_id(self) -> bytes:
        """
        Row id of the placed wire.

        :returns: The id.
        :rtype: bytes
        """

        return self._table.select('wire_id', id=self._db_id)[0][0]

    @wire_id.setter
    @_check_types.do
    def wire_id(self, value: bytes) -> None:
        """
        Point the entry at another placed wire.

        :param value: The new value.
        :type value: bytes
        """

        self._table.update(self._db_id, wire_id=value)
        self._populate('wire_id')

    @property
    @_check_types.do
    def propgrid(self) -> _prop_ctrls.Property:
        """
        Build a property-grid group describing this wire.

        It is meant to hold the notes, the filler flag and the schematic position.

        :returns: The group.
        :rtype: :class:`~harness_designer.ui.prop_ctrls.prop_base.Property`
        """

        group = _prop_ctrls.Property(f'Wire {self.idx}')

        notes_prop = self._notes_propgrid
        position_prop = self._position2d_propgrid

        is_filler_prop = _prop_ctrls.BoolProperty('Is Filler Wire', 'is_filler', self.is_filler)

        group.Append(notes_prop)
        group.Append(is_filler_prop)
        group.Append(position_prop)

        return group
