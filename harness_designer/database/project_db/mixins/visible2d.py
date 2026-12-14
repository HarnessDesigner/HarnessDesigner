# © 2025-2026 Kevin G. Schlosser

"""
The schematic visibility flag of a project row and its checkbox control.

Defines :class:`Visible2DMixin` and :class:`Visible2DControl`.
"""

from typing import TYPE_CHECKING

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ....ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets


class Visible2DMixin(BaseMixin):
    """
    Whether a row is shown in the schematic view (``is_visible2d``).
    """
    
    @property
    @_check_types.do
    def is_visible2d(self) -> bool:
        """
        Whether this object is shown in the schematic view.

        :returns: The stored flag, ``None`` when the row cannot be found.
        :rtype: bool
        """

        _rows = self._table.select('is_visible2d', id=self._db_id)
        return bool(_rows[0][0]) if _rows else None


    @is_visible2d.setter
    @_check_types.do
    def is_visible2d(self, value: bool) -> None:
        """
        Show or hide this object in the schematic view.

        :param value: The new flag.
        :type value: bool
        """
        
        self._table.update(self._db_id, is_visible2d=int(value))
        self._populate('is_visible2d')


class Visible2DControl(_prop_ctrls.BoolProperty):
    """
    The "Is Visible 2D" checkbox for :attr:`Visible2DMixin.is_visible2d`.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Is Visible 2D" editor and connect its change signal.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Visible2DMixin | None = None

        super().__init__(parent, 'Is Visible 2D')

        self.propertyChanged.connect(self._on_visible2d)

    @_check_types.do
    def _on_visible2d(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the checkbox value on the object.

        :param evt: Property event carrying the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.is_visible2d = value

    @_check_types.do
    def set_obj(self, db_obj: Visible2DMixin | None) -> None:
        """
        Show the schematic visibility of an object.

        With no object the checkbox is cleared and disabled.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`Visible2DMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.SetValue(False)
            self.setEnabled(False)
        else:
            self.SetValue(db_obj.is_visible2d)
            self.setEnabled(True)
