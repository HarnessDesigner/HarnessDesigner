# © 2025-2026 Kevin G. Schlosser

"""
The name column of a project row and its editor control.

Defines :class:`NameMixin` and :class:`NameControl`.
"""

from typing import TYPE_CHECKING

from .base import BaseMixin
from ....ui import prop_ctrls as _prop_ctrls
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ....ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets


class NameMixin(BaseMixin):
    """
    The free text ``name`` column of a project row.
    """
    
    @property
    @_check_types.do
    def name(self) -> str:
        """
        The name of this object.

        :returns: The ``name`` column, ``None`` when the row cannot be found.
        :rtype: str
        """

        _rows = self._table.select('name', id=self._db_id)
        return _rows[0][0] if _rows else None

    @name.setter
    @_check_types.do
    def name(self, value: str) -> None:
        """
        Set the name of this object.

        :param value: The new text.
        :type value: str
        """

        self._table.update(self._db_id, name=value)
        self._populate('name')


class NameControl(_prop_ctrls.StringProperty):
    """
    A single line text editor for :attr:`NameMixin.name`.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Name" editor and connect its change signal.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: NameMixin | None = None

        super().__init__(parent, 'Name')

        self.propertyChanged.connect(self._on_name)

    @_check_types.do
    def _on_name(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the text entered in the control on the object.

        :param evt: Property event carrying the new text.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.name = value

    @_check_types.do
    def set_obj(self, db_obj: NameMixin | None) -> None:
        """
        Show the name of an object.

        With no object the control is emptied and disabled.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`NameMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.SetValue('')
            self.setEnabled(False)
        else:
            self.SetValue(db_obj.name)
            self.setEnabled(True)
