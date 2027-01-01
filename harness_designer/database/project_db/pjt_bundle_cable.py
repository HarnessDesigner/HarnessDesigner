# © 2025-2026 Kevin G. Schlosser

"""
Database layer for the cables that run through bundles.

:class:`PJTBundleCablesTable` wraps ``pjt_bundle_cables`` and
:class:`PJTBundleCable` is one cable in one bundle: its membership of the bundle
and its place in the bundle's concentric layout.

A row is the cable's equivalent of a ``pjt_concentric_wires`` row and answers
the same names (``member``, ``member_id``, ``layer_id``, ``idx``,
``position2d``), so the layout code treats the two alike. Unlike a wire row it
exists for as long as the cable is in the bundle: ``layer_id`` is ``None`` while
the cable is in no layer.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable

from .pjt_bases import PJTEntryBase, PJTTableBase
from .mixins import Position2DMixin
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_cable as _pjt_cable


class PJTBundleCablesTable(PJTTableBase):
    """
    The ``pjt_bundle_cables`` table: which cable runs through which bundle.
    """

    __table_name__ = 'pjt_bundle_cables'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``pjt_bundle_cables`` table lacks any field of its schema.

        :returns: ``True`` when the table has to be updated.
        :rtype: bool
        """

        from ..create_database import bundle_cables

        return bundle_cables.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_bundle_cables`` table.
        """

        from ..create_database import bundle_cables

        bundle_cables.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the missing fields to the ``pjt_bundle_cables`` table.
        """

        from ..create_database import bundle_cables

        bundle_cables.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTBundleCable"]:
        """
        Iterate over the project's cables in bundles.

        :returns: A generator that yields one :class:`PJTBundleCable` per row.
        :rtype: Iterable[PJTBundleCable]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTBundleCable(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTBundleCable":
        """
        Return the row with a given row id.

        :param item: Row id.
        :type item: int | bytes | str

        :returns: The row.
        :rtype: :class:`PJTBundleCable`

        :raises IndexError: There is no row with that id.

        :raises KeyError: ``item`` is a string.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTBundleCable or item in self:
                return PJTBundleCable(self, item)
            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, bundle_id: bytes, cable_id: bytes, point2d_id: bytes) -> "PJTBundleCable":
        """
        Put a cable in a bundle, in no layer yet.

        :param bundle_id: The bundle.
        :type bundle_id: bytes

        :param cable_id: The cable.
        :type cable_id: bytes

        :param point2d_id: Row id of the point that places the cable in the section.
        :type point2d_id: bytes

        :returns: The new row.
        :rtype: :class:`PJTBundleCable`
        """

        db_id = PJTTableBase.insert(self, bundle_id=bundle_id, cable_id=cable_id, layer_id=None,
                                    point2d_id=point2d_id, idx=0)

        return PJTBundleCable(self, db_id)

    @_check_types.do
    def for_bundle(self, bundle_id: bytes) -> list["PJTBundleCable"]:
        """
        Get the rows of the cables that run through a bundle.

        :param bundle_id: The bundle.
        :type bundle_id: bytes

        :returns: The rows.
        :rtype: list[PJTBundleCable]
        """

        return [self[row[0]] for row in self.select('id', bundle_id=bundle_id)]

    @_check_types.do
    def for_layer(self, layer_id: bytes) -> list["PJTBundleCable"]:
        """
        Get the rows of the cables that sit in a concentric layer.

        :param layer_id: The layer.
        :type layer_id: bytes

        :returns: The rows.
        :rtype: list[PJTBundleCable]
        """

        return [self[row[0]] for row in self.select('id', layer_id=layer_id)]

    @_check_types.do
    def find(self, bundle_id: bytes, cable_id: bytes) -> "PJTBundleCable | None":
        """
        Get the row of one cable in one bundle.

        :param bundle_id: The bundle.
        :type bundle_id: bytes

        :param cable_id: The cable.
        :type cable_id: bytes

        :returns: The row, or ``None`` when the cable is not in the bundle.
        :rtype: PJTBundleCable | None
        """

        rows = self.select('id', bundle_id=bundle_id, cable_id=cable_id)

        if not rows:
            return None

        return self[rows[0][0]]

    @_check_types.do
    def bundle_ids_for_cable(self, cable_id: bytes) -> list[bytes]:
        """
        Get the bundles a cable runs through.

        :param cable_id: The cable.
        :type cable_id: bytes

        :returns: The bundle ids.
        :rtype: list[bytes]
        """

        return [row[0] for row in self.select('bundle_id', cable_id=cable_id)]


@capturable()
class PJTBundleCable(PJTEntryBase, Position2DMixin):
    """
    One cable in one bundle.
    """

    _table: PJTBundleCablesTable = None

    # the layout code asks every member of a layer these two, a wire row or a cable row
    is_cable = True
    is_filler = False

    @property
    @_check_types.do
    def table(self) -> PJTBundleCablesTable:
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTBundleCablesTable`
        """

        return self._table

    @property
    @dump_property(severity=2)
    @_check_types.do
    def bundle_id(self) -> bytes:
        """
        Row id of the bundle.

        :returns: The id.
        :rtype: bytes
        """

        return self._table.select('bundle_id', id=self._db_id)[0][0]

    @bundle_id.setter
    @_check_types.do
    def bundle_id(self, value: bytes) -> None:
        """
        Hand the cable over to another bundle.

        :param value: Row id of the bundle.
        :type value: bytes
        """

        self._table.update(self._db_id, bundle_id=value)
        self._populate('bundle_id')

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the row, then the point that held the cable's place in the section.
        """

        points = self._table.db.pjt_points2d_table
        point_id = self.position2d_id
        super().delete()
        points[point_id].delete()

    @property
    @dump_property(severity=2)
    @_check_types.do
    def cable_id(self) -> bytes:
        """
        Row id of the cable.

        :returns: The id.
        :rtype: bytes
        """

        return self._table.select('cable_id', id=self._db_id)[0][0]

    @property
    @_check_types.do
    def member_id(self) -> bytes:
        """
        Row id of what sits in the layout, here the cable.

        :returns: The id.
        :rtype: bytes
        """

        return self.cable_id

    @property
    @_check_types.do
    def member(self) -> "_pjt_cable.PJTCable":
        """
        What sits in the layout, here the cable.

        :returns: The cable row.
        :rtype: :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`
        """

        return self._table.db.pjt_cables_table[self.cable_id]

    @property
    @dump_property(severity=2)
    @_check_types.do
    def layer_id(self) -> bytes | None:
        """
        Row id of the concentric layer the cable sits in.

        :returns: The id, ``None`` while the cable is in no layer.
        :rtype: bytes | None
        """

        return self._table.select('layer_id', id=self._db_id)[0][0]

    @layer_id.setter
    @_check_types.do
    def layer_id(self, value: bytes | None) -> None:
        """
        Move the cable to another layer, or out of the layers.

        :param value: The layer, or ``None``.
        :type value: bytes | None
        """

        self._table.update(self._db_id, layer_id=value)
        self._populate('layer_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def idx(self) -> int:
        """
        Position of the cable within its layer.

        :returns: The index.
        :rtype: int
        """

        return self._table.select('idx', id=self._db_id)[0][0]

    @idx.setter
    @_check_types.do
    def idx(self, value: int) -> None:
        """
        Set the position of the cable within its layer.

        :param value: The new value.
        :type value: int
        """

        self._table.update(self._db_id, idx=value)
        self._populate('idx')
