# © 2025-2026 Kevin G. Schlosser

"""
The boxes and plain lines of the schematic (``pjt_electrical_shapes``).

Each lies in a housing's box and runs from a start point to a stop point: the two
ends of a line, or two opposite corners of a box. They connect nothing.
"""

import weakref
from typing import TYPE_CHECKING, Iterable as _Iterable

from .pjt_bases import PJTEntryBase, PJTTableBase
from .mixins import HousingMixin, StartStopPosition2DMixin
from ... import check_types as _check_types
from ...crash_dump import capturable


if TYPE_CHECKING:
    from ...objects import electrical_shape as _electrical_shape_obj


KIND_LINE = 0
KIND_BOX = 1

OUTLINE_NONE = 0
OUTLINE_DOTTED = 1
OUTLINE_DASHED = 2
OUTLINE_SOLID = 3

# arrow heads of a line, as bits: at its start and at its end
ARROW_NONE = 0
ARROW_START = 1
ARROW_END = 2
ARROW_BOTH = 3

# how a box's edge looks
RELIEF_FLAT = 0
RELIEF_RAISED = 1
RELIEF_RECESSED = 2


class PJTElectricalShapesTable(PJTTableBase):
    """
    Table of the shapes of the project (``pjt_electrical_shapes``).
    """

    __table_name__ = 'pjt_electrical_shapes'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import electrical_shapes

        return electrical_shapes.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_electrical_shapes`` table in the database.
        """

        from ..create_database import electrical_shapes

        electrical_shapes.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the existing table's fields up to the current schema.
        """

        from ..create_database import electrical_shapes

        electrical_shapes.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTElectricalShape"]:
        """
        Iterate over the shapes of the open project.

        :returns: Yields one :class:`PJTElectricalShape` per row.
        :rtype: Iterable[PJTElectricalShape]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTElectricalShape(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTElectricalShape":
        """
        Return the shape with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTElectricalShape`

        :raises IndexError: There is no row with that id.
        :raises KeyError: *item* is a ``str``.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTElectricalShape or item in self:
                return PJTElectricalShape(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def for_housing(self, housing_id: bytes) -> list["PJTElectricalShape"]:
        """
        Return the shapes in one housing's box.

        :param housing_id: The project housing's row id.
        :type housing_id: bytes

        :returns: The rows.
        :rtype: list[PJTElectricalShape]
        """

        return [PJTElectricalShape(self, row[0]) for row in self.select('id', housing_id=housing_id)]

    @_check_types.do
    def insert(self, housing_id: bytes, start_point2d_id: bytes, stop_point2d_id: bytes,
               kind: int, outline: int, width: int = 2, fill: int = 25,
               arrows: int = 0, relief: int = 0) -> "PJTElectricalShape":
        """
        Add a shape.

        :param housing_id: The project housing whose box it is in.
        :type housing_id: bytes

        :param start_point2d_id: One end or corner.
        :type start_point2d_id: bytes

        :param stop_point2d_id: The other end or corner.
        :type stop_point2d_id: bytes

        :param kind: :data:`KIND_LINE` or :data:`KIND_BOX`.
        :type kind: int

        :param outline: One of the ``OUTLINE_*`` styles.
        :type outline: int

        :param width: Width of the line or outline, in width steps of the drawing.
        :type width: int

        :param fill: How opaque a box's fill is, in percent.
        :type fill: int

        :param arrows: One of the ``ARROW_*`` values.
        :type arrows: int

        :param relief: One of the ``RELIEF_*`` values.
        :type relief: int

        :returns: The new row.
        :rtype: :class:`PJTElectricalShape`
        """

        db_id = PJTTableBase.insert(self, housing_id=housing_id, start_point2d_id=start_point2d_id,
                                    stop_point2d_id=stop_point2d_id, kind=kind, outline=outline,
                                    width=width, fill=fill, arrows=arrows,
                                    relief=relief)

        return PJTElectricalShape(self, db_id)


@capturable()
class PJTElectricalShape(PJTEntryBase, HousingMixin, StartStopPosition2DMixin):
    """
    One row.
    """

    _table: PJTElectricalShapesTable = None

    @_check_types.do
    def get_object(self) -> "_electrical_shape_obj.ElectricalTrace | None":
        """
        Return the live scene object of this shape.

        :returns: The object, or ``None`` when none is registered.
        :rtype: :class:`~harness_designer.objects.electrical_shape.ElectricalShape` | None
        """

        if self._obj is not None:
            return self._obj()

        return self._obj

    @_check_types.do
    def __release_obj_ref(self, _: weakref.ref) -> None:
        """
        Forget the scene object once it has been garbage collected.

        :param _: The dead weak reference (unused).
        :type _: weakref.ref
        """

        self._obj = None

    @_check_types.do
    def set_object(self, obj: "_electrical_shape_obj.ElectricalTrace | None") -> None:
        """
        Register the live scene object of this shape. Only a weak reference is kept.

        :param obj: Scene object, or ``None`` to clear it.
        :type obj: :class:`~harness_designer.objects.electrical_shape.ElectricalShape` | None
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @_check_types.do
    def table(self) -> PJTElectricalShapesTable:
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTElectricalShapesTable`
        """

        return self._table

    @property
    @_check_types.do
    def kind(self) -> int:
        """
        Whether this is a line or a box.

        :returns: :data:`KIND_LINE` or :data:`KIND_BOX`.
        :rtype: int
        """

        return self._table.select('kind', id=self._db_id)[0][0]

    @property
    @_check_types.do
    def width(self) -> int:
        """
        The width of the line or outline.

        :returns: Width steps of the drawing.
        :rtype: int
        """

        return self._table.select('width', id=self._db_id)[0][0]

    @property
    @_check_types.do
    def relief(self) -> int:
        """
        How a box's edge looks.

        :returns: One of the ``RELIEF_*`` values.
        :rtype: int
        """

        return self._table.select('relief', id=self._db_id)[0][0]

    @property
    @_check_types.do
    def arrows(self) -> int:
        """
        Which ends of a line have an arrow head.

        :returns: One of the ``ARROW_*`` values.
        :rtype: int
        """

        return self._table.select('arrows', id=self._db_id)[0][0]

    @property
    @_check_types.do
    def fill(self) -> int:
        """
        How opaque a box's fill is.

        :returns: Percent, 0 to 100.
        :rtype: int
        """

        return self._table.select('fill', id=self._db_id)[0][0]

    @property
    @_check_types.do
    def outline(self) -> int:
        """
        How a box's outline is drawn.

        :returns: One of the ``OUTLINE_*`` styles.
        :rtype: int
        """

        return self._table.select('outline', id=self._db_id)[0][0]

    @outline.setter
    @_check_types.do
    def outline(self, value: int) -> None:
        """
        Store the outline style.

        :param value: One of the ``OUTLINE_*`` styles.
        :type value: int
        """

        self._table.update(self._db_id, outline=value)
        self._populate('outline')
