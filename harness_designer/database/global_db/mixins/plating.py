# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's plating.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING, Union as _Union

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import plating as _plating
    from PySide6 import QtWidgets


class PlatingMixin(BaseMixin):
    """
    Add the ``plating_id`` column and the plating it refers to.
    """

    _stored_plating: _Union[DefaultStoredValueType, "_plating.Plating"] = DefaultStoredValue

    @property
    @_check_types.do
    def plating(self) -> "_plating.Plating":
        """
        The plating of the part, read once and cached.

        :returns: The ``platings`` row.
        :rtype: :class:`~harness_designer.database.global_db.plating.Plating`
        """

        if self._stored_plating is DefaultStoredValue:
            self._stored_plating = self._table.db.platings_table[self.plating_id]

        return self._stored_plating

    _stored_plating_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def plating_id(self) -> bytes:
        """
        Row id of the part's plating.

        :returns: The stored id.
        :rtype: bytes
        """

        if self._stored_plating_id is DefaultStoredValue:
            self._stored_plating_id = self._table.select('plating_id', id=self._db_id)[0][0]

        return self._stored_plating_id

    @plating_id.setter
    @_check_types.do
    def plating_id(self, value: bytes) -> None:
        """
        Set the plating id, write it to the database and notify the callbacks.

        :param value: Row id in ``platings``.
        :type value: bytes
        """

        self._stored_plating_id = value
        self._stored_plating = DefaultStoredValue
        self._table.update(self._db_id, plating_id=value)
        self._populate('plating_id')


@_check_types.do
def _plating_of(db_obj: "PlatingMixin") -> _Union["_plating.Plating", None]:
    """
    Return the plating of a db object; the default getter of
    :class:`PlatingControl`.

    :param db_obj: Object that has a plating.
    :type db_obj: :class:`PlatingMixin`

    :returns: The plating row.
    :rtype: :class:`~harness_designer.database.global_db.plating.Plating` | None
    """

    return db_obj.plating


@_check_types.do
def _set_plating_id(db_obj: "PlatingMixin", db_id: bytes) -> None:
    """
    Set the plating of a db object; the default setter of :class:`PlatingControl`.

    :param db_obj: Object to change.
    :type db_obj: :class:`PlatingMixin`

    :param db_id: Row id in ``platings``.
    :type db_id: bytes
    """

    db_obj.plating_id = db_id


class PlatingControl(_prop_ctrls.Category):
    """
    Property category that picks a plating symbol and edits its description.

    By default it edits ``plating``; :meth:`SetTarget` points it at another plating
    of the object.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the symbol and description controls.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        super().__init__(parent, 'Plating')

        self._get_target: Callable[[PlatingMixin], _Union["_plating.Plating", None]] = _plating_of
        self._set_target_id: Callable[[PlatingMixin, bytes], None] = _set_plating_id

        self.choices: list[str] = []
        self.db_obj: PlatingMixin | None = None

        self.symbol_ctrl = _prop_ctrls.ComboBoxProperty(self, 'Symbol')
        self.desc_ctrl = _prop_ctrls.LongStringProperty(self, 'Description')

        self.addWidget(self.symbol_ctrl)
        self.addWidget(self.desc_ctrl)

        self.symbol_ctrl.propertyChanged.connect(self._on_symbol)
        self.desc_ctrl.propertyChanged.connect(self._on_desc)

    @_check_types.do
    def set_obj(self, db_obj: PlatingMixin | None) -> None:
        """
        Show the targeted plating of a row.

        The symbol choices are read from the ``platings`` table. With no row the
        controls are emptied and disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`PlatingMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.choices = []

            self.symbol_ctrl.SetItems(self.choices)
            self.symbol_ctrl.SetValue('')
            self.desc_ctrl.SetValue('')

            self.symbol_ctrl.setEnabled(False)
            self.desc_ctrl.setEnabled(False)
        else:
            plating = self._get_target(db_obj)

            db_obj.table.execute(f'SELECT symbol FROM platings;')

            rows = db_obj.table.fetchall()

            self.choices = sorted([row[0] for row in rows])

            self.symbol_ctrl.SetItems(self.choices)
            self.symbol_ctrl.SetValue(plating.symbol)
            self.desc_ctrl.SetValue(plating.description)

            self.symbol_ctrl.setEnabled(True)
            self.desc_ctrl.setEnabled(True)

    @_check_types.do
    def _on_symbol(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Assign the plating with the chosen symbol to the row.

        A symbol that no plating has yet is added to the table, with an empty
        description, and to the choices.

        :param evt: Property change event carrying the symbol.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        symbol = evt.GetValue()

        self.db_obj.table.execute(f'SELECT id, description FROM platings WHERE symbol="{symbol}";')
        rows = self.db_obj.table.fetchall()

        if rows:
            db_id, desc = rows[0]
        else:
            db_obj = self.db_obj.table.db.platings_table.insert(symbol, '')
            db_id = db_obj.db_id
            desc = ''

            self.choices.append(symbol)
            self.choices.sort()

            self.symbol_ctrl.SetItems(self.choices)
            self.symbol_ctrl.SetValue(symbol)

        self.desc_ctrl.SetValue(desc)

        self._set_target_id(self.db_obj, db_id)

    @_check_types.do
    def SetTarget(self, get_target: Callable[[PlatingMixin], _Union["_plating.Plating", None]],
                  set_target_id: Callable[[PlatingMixin, bytes], None]) -> None:
        """
        Choose which plating of the db object this control edits.

        :param get_target: Returns the plating object on the db object.
        :type get_target: Callable

        :param set_target_id: Stores the id of a plating on the db object.
        :type set_target_id: Callable
        """

        self._get_target = get_target
        self._set_target_id = set_target_id

    @_check_types.do
    def _on_desc(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Store a new description on the targeted plating.

        The description belongs to the ``platings`` row, so it changes for every part
        with that plating.

        :param evt: Property change event carrying the description.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        desc = evt.GetValue()
        self._get_target(self.db_obj).description = desc
