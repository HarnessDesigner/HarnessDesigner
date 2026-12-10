# © 2025-2026 Kevin G. Schlosser

"""
Base class of the global database column mixins and the nil id they test for.

:class:`BaseMixin` declares what a column mixin expects from the row class it is
mixed into, and ``NIL_ID`` is the "not set" value of a lookup reference. The
cached-value sentinels of
:mod:`~harness_designer.database.global_db.bases` are re-exported here for the
mixin modules.
"""

from typing import TYPE_CHECKING

from ..bases import (TableBase, EntryBase,
                     DefaultStoredValue as _DefaultStoredValue,
                     DefaultStoredValueType as _DefaultStoredValueType)
from .... import check_types as _check_types
from ... import id_generator as _id_generator


if TYPE_CHECKING:
    from .. import bases as _glb_bases


DefaultStoredValue = _DefaultStoredValue
DefaultStoredValueType = _DefaultStoredValueType

# A NOT NULL foreign key column that has no real value stored (a lookup the
# part's source data never supplied) holds this all-zero id instead of NULL,
# and there is no row for it in the referenced table. Mixins return None for
# it rather than trying to build an entry for a row that doesn't exist.
NIL_ID: bytes = _id_generator.NIL_UUID.bytes


class BaseMixin:
    """
    Base class of the column mixins used by the catalog row classes.

    A column mixin adds the properties of one or more columns to an
    :class:`~harness_designer.database.global_db.bases.EntryBase` subclass. The
    row class supplies the two attributes below.

    * _table: Table the row belongs to.
    * _db_id: Row id.
    """

    _table: TableBase = None
    _db_id: int | bytes | None = None

    @property
    @_check_types.do
    def table(self) -> "_glb_bases.TableBase":
        """
        The table this row belongs to.

        :returns: The owning table.
        :rtype: :class:`~harness_designer.database.global_db.bases.TableBase`
        """

        return self._table

    @_check_types.do
    def _populate(self, tag: str) -> None:
        """
        Notify the callbacks bound to a tag that something about the row changed.

        :param tag: Name of what changed, as given to ``bind``.
        :type tag: str
        """

        EntryBase._populate(self, tag)  # NOQA
