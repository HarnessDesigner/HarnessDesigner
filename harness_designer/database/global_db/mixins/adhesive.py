# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's list of adhesives.
"""

from typing import TYPE_CHECKING

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import adhesive as _adhesive  # NOQA
    from ....ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets


class AdhesiveMixin(BaseMixin):
    """
    Add the ``adhesive_ids`` column and the adhesives it refers to.

    The column holds the text of a Python list of ``adhesives`` row ids.
    """

    _stored_adhesives: list["_adhesive.Adhesive"] | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def adhesives(self) -> list["_adhesive.Adhesive"]:
        """
        The adhesive rows named by :attr:`adhesive_ids`.

        All ids are checked with one query; an id with no row is left out. The result
        keeps the order of the ids and is cached.

        :returns: A new list of the adhesives.
        :rtype: list[:class:`~harness_designer.database.global_db.adhesive.Adhesive`]
        """

        if self._stored_adhesives is DefaultStoredValue:
            ids = self.adhesive_ids

            if not ids:
                self._stored_adhesives = []
            else:
                from .. import adhesive as _adhesive_module

                adhesives_table = self._table.db.adhesives_table
                placeholders = ', '.join('?' * len(ids))
                adhesives_table.execute(
                    f'SELECT id FROM adhesives WHERE id IN ({placeholders});', ids)
                found_ids = {row[0] for row in adhesives_table.fetchall()}

                self._stored_adhesives = [
                    _adhesive_module.Adhesive(adhesives_table, db_id)
                    for db_id in ids if db_id in found_ids
                ]

        return list(self._stored_adhesives)

    _stored_adhesive_ids: list | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def adhesive_ids(self) -> list[str]:
        """
        The ids of the part's adhesives.

        :returns: A new list holding the ids.
        :rtype: list
        """

        if self._stored_adhesive_ids is DefaultStoredValue:
            value = self._table.select('adhesive_ids', id=self._db_id)[0][0]
            self._stored_adhesive_ids = eval(value)

        return list(self._stored_adhesive_ids)

    @adhesive_ids.setter
    @_check_types.do
    def adhesive_ids(self, value: list[str]) -> None:
        """
        Set the adhesive ids, write them to the database and notify the callbacks.

        :param value: Ids of the part's adhesives.
        :type value: list[str]
        """

        self._stored_adhesive_ids = value
        self._stored_adhesives = DefaultStoredValue
        self._table.update(self._db_id, adhesive_ids=str(value))
        self._populate('adhesive_ids')


class AdhesiveControl(_prop_ctrls.ArrayStringProperty):
    """
    Array property editor for the adhesive ids of a part.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Adhesives" array property.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: AdhesiveMixin = None

        super().__init__(parent, 'Adhesives')

    @_check_types.do
    def _on_adhesives(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited adhesive id list on the row.

        :param evt: Property change event carrying the new list.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.adhesive_ids = value

    @_check_types.do
    def set_obj(self, db_obj: AdhesiveMixin) -> None:
        """
        Show the adhesive ids of a row.

        :param db_obj: Row to edit.
        :type db_obj: :class:`AdhesiveMixin`
        """

        self.db_obj = db_obj
        self.SetValue(db_obj.adhesive_ids)
