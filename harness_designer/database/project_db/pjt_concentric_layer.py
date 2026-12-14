# © 2025-2026 Kevin G. Schlosser

"""
Database layer for the layers of the concentric-twist groups of a project.

:class:`PJTConcentricLayersTable` wraps ``pjt_concentric_layers`` and
:class:`PJTConcentricLayer` is one layer. Layer index 0 is the core cluster,
followed by the rings outward.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable, Union as _Union

from ...ui import prop_ctrls as _prop_ctrls
from .pjt_bases import PJTEntryBase, PJTTableBase
from .mixins import NotesMixin
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_concentric as _pjt_concentric
    from . import pjt_concentric_wire as _pjt_concentric_wire


class PJTConcentricLayersTable(PJTTableBase):
    """
    The ``pjt_concentric_layers`` table: the layers of every concentric group.
    """

    __table_name__ = 'pjt_concentric_layers'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``pjt_concentric_layers`` table lacks any field of its schema.

        :returns: ``True`` when the table has to be updated.
        :rtype: bool
        """

        from ..create_database import concentric_layers

        return concentric_layers.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_concentric_layers`` table.
        """

        from ..create_database import concentric_layers

        concentric_layers.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the missing fields to the ``pjt_concentric_layers`` table.
        """

        from ..create_database import concentric_layers

        concentric_layers.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTConcentricLayer"]:
        """
        Iterate over the project's concentric layers.

        :returns: A generator that yields one :class:`PJTConcentricLayer` per row.
        :rtype: Iterable[PJTConcentricLayer]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTConcentricLayer(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTConcentricLayer":
        """
        Return the concentric layer with a given row id.

        :param item: Row id.
        :type item: int | bytes | str

        :returns: The row.
        :rtype: :class:`PJTConcentricLayer`

        :raises IndexError: There is no row with that id.

        :raises KeyError: ``item`` is a string.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTConcentricLayer or item in self:
                return PJTConcentricLayer(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, idx: int, num_wires: int, num_fillers: int,
               concentric_id: bytes, diameter: float) -> "PJTConcentricLayer":
        """
        Add a layer to a concentric group, with empty notes.

        :param idx: Position of the layer, 0 being the core.
        :type idx: int

        :param num_wires: Number of wires in the layer.
        :type num_wires: int

        :param num_fillers: Number of filler wires in the layer.
        :type num_fillers: int

        :param concentric_id: Concentric group the layer belongs to.
        :type concentric_id: bytes

        :param diameter: Diameter of the layer in millimetres.
        :type diameter: float

        :returns: The new row.
        :rtype: :class:`PJTConcentricLayer`
        """

        db_id = PJTTableBase.insert(
            self, idx=idx, num_wires=num_wires, num_fillers=num_fillers,
            concentric_id=concentric_id, diameter=diameter, notes='')

        return PJTConcentricLayer(self, db_id)


@capturable()
class PJTConcentricLayer(PJTEntryBase, NotesMixin):
    """
    One layer of a concentric-twist group.
    """

    _table: PJTConcentricLayersTable = None

    # def get_object(self) -> "_boot_obj.Boot":
    #     if self._obj is not None:
    #         return self._obj()
    #
    #     return self._obj
    #
    # def __release_obj_ref(self, _):
    #     self._obj = None
    #
    # def set_object(self, obj: "_boot_obj.Boot"):
    #     if obj is not None:
    #         self._obj = weakref.ref(obj, self.__release_obj_ref)
    #     else:
    #         self._obj = obj
    #

    @property
    @_check_types.do
    def table(self) -> PJTConcentricLayersTable:
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTConcentricLayersTable`
        """

        return self._table

    @property
    @dump_property(severity=2)
    @_check_types.do
    def wires(self) -> list["_pjt_concentric_wire.PJTConcentricWire"]:
        """
        The wire membership rows of this layer.

        :returns: The rows, in the order the table returns them.
        :rtype: list[PJTConcentricWire]
        """

        res = []
        db_ids = self._table.db.pjt_concentric_wires_table.select('id', layer_id=self.db_id)
        for db_id in db_ids:
            res.append(self._table.db.pjt_concentric_wires_table[db_id[0]])

        return res

    @property
    @dump_property(severity=2)
    @_check_types.do
    def concentric(self) -> "_pjt_concentric.PJTConcentric":
        """
        The concentric group this layer belongs to.

        :returns: The group row.
        :rtype: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`
        """

        return self._table.db.pjt_concentrics_table[self.concentric_id]

    @property
    @_check_types.do
    def concentric_id(self) -> bytes:
        """
        Row id of the concentric group this layer belongs to.

        :returns: The id.
        :rtype: bytes
        """

        return self._table.select('concentric_id', id=self._db_id)[0][0]

    @concentric_id.setter
    @_check_types.do
    def concentric_id(self, value: bytes) -> None:
        """
        Move the layer to another concentric group.

        :param value: The new value.
        :type value: bytes
        """

        self._table.update(self._db_id, concentric_id=value)
        self._populate('concentric_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def idx(self) -> int:
        """
        Position of the layer in its group, 0 being the core.

        :returns: The index.
        :rtype: int
        """

        return self._table.select('idx', id=self._db_id)[0][0]

    @idx.setter
    @_check_types.do
    def idx(self, value: int) -> None:
        """
        Set the position of the layer in its group.

        :param value: The new value.
        :type value: int
        """

        self._table.update(self._db_id, idx=value)
        self._populate('idx')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def num_wires(self) -> int:
        """
        Number of wires in the layer.

        :returns: The count.
        :rtype: int
        """

        return self._table.select('num_wires', id=self._db_id)[0][0]

    @num_wires.setter
    @_check_types.do
    def num_wires(self, value: int) -> None:
        """
        Set the number of wires in the layer.

        :param value: The new value.
        :type value: int
        """

        self._table.update(self._db_id, num_wires=value)
        self._populate('num_wires')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def num_fillers(self) -> int:
        """
        Number of filler wires in the layer.

        :returns: The count.
        :rtype: int
        """

        return self._table.select('num_fillers', id=self._db_id)[0][0]

    @num_fillers.setter
    @_check_types.do
    def num_fillers(self, value: int) -> None:
        """
        Set the number of filler wires in the layer.

        :param value: The new value.
        :type value: int
        """

        self._table.update(self._db_id, num_fillers=value)
        self._populate('num_fillers')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def diameter(self) -> float:
        """
        Diameter of the layer in millimetres.

        :returns: The diameter.
        :rtype: float
        """

        return self._table.select('diameter', id=self._db_id)[0][0]

    @diameter.setter
    @_check_types.do
    def diameter(self, value: float) -> None:
        """
        Set the diameter of the layer in millimetres.

        :param value: The new value.
        :type value: float
        """

        self._table.update(self._db_id, diameter=value)
        self._populate('diameter')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def lay_ratio(self) -> float:
        """
        Lay length over the layer diameter.

        :returns: 8 to 12 in the standard; 0 until the layer solver ran.
        :rtype: float
        """

        return self._table.select('lay_ratio', id=self._db_id)[0][0]

    @lay_ratio.setter
    @_check_types.do
    def lay_ratio(self, value: float) -> None:
        """
        Set the lay ratio.

        :param value: The new value.
        :type value: float
        """

        self._table.update(self._db_id, lay_ratio=value)
        self._populate('lay_ratio')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def lay_length(self) -> float:
        """
        Axial distance of one full turn of a wire of this layer.

        :returns: The length; 0 until the layer solver ran.
        :rtype: float
        """

        return self._table.select('lay_length', id=self._db_id)[0][0]

    @lay_length.setter
    @_check_types.do
    def lay_length(self, value: float) -> None:
        """
        Set the lay length.

        :param value: The new value.
        :type value: float
        """

        self._table.update(self._db_id, lay_length=value)
        self._populate('lay_length')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def lay_direction(self) -> str:
        """
        Hand of the lay of this layer.

        :returns: ``'left'`` or ``'right'``; empty until the layer solver ran.
        :rtype: str
        """

        return self._table.select('lay_direction', id=self._db_id)[0][0]

    @lay_direction.setter
    @_check_types.do
    def lay_direction(self, value: str) -> None:
        """
        Set the hand of the lay.

        :param value: The new value.
        :type value: str
        """

        self._table.update(self._db_id, lay_direction=value)
        self._populate('lay_direction')

    @property
    @_check_types.do
    def propgrid(self) -> _prop_ctrls.Property:
        """
        Build a property-grid group describing this layer.

        It is meant to hold the notes, the filler and wire counts, the diameter and one
        entry per wire.

        :returns: The group.
        :rtype: :class:`~harness_designer.ui.prop_ctrls.prop_base.Property`
        """

        group = _prop_ctrls.Property(f'Layer {self.idx}')

        notes_prop = self._notes_propgrid

        num_fillers_prop = _prop_ctrls.IntProperty(
            'Filler Count', 'num_fillders',
            self.num_fillers, min_value=0, max_value=999)

        num_wires = _prop_ctrls.IntProperty(
            'Wire Count', 'num_wires',
            self.num_wires, min_value=0, max_value=999)

        diameter = _prop_ctrls.FloatProperty(
            'Diameter', 'diameter', self.diameter,
            min_value=0.0, max_value=999.0, increment=0.1, units='mm')

        wire_prop = _prop_ctrls.Property(f'Wires')

        for wire in self.wires:
            wire_prop.Append(wire.propgrid)

        group.Append(notes_prop)
        group.Append(num_fillers_prop)
        group.Append(num_wires)
        group.Append(diameter)
        group.Append(wire_prop)

        return group
