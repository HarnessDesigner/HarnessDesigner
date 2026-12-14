# © 2025-2026 Kevin G. Schlosser

"""
The 3D visibility flag of a project row and its checkbox control.

Defines :class:`Visible3DMixin` and :class:`Visible3DControl`.
"""

from typing import TYPE_CHECKING

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ....ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets


class Visible3DMixin(BaseMixin):
    """
    Whether a row is shown in the 3D view (``is_visible3d``).
    """
    
    @property
    @_check_types.do
    def is_visible3d(self) -> bool:
        """
        Whether this object is shown in the 3D view.

        :returns: The stored flag, ``None`` when the row cannot be found.
        :rtype: bool
        """

        _rows = self._table.select('is_visible3d', id=self._db_id)
        return bool(_rows[0][0]) if _rows else None

    @is_visible3d.setter
    @_check_types.do
    def is_visible3d(self, value: bool) -> None:
        """
        Show or hide this object in the 3D view.

        :param value: The new flag.
        :type value: bool
        """

        self._table.update(self._db_id, is_visible3d=int(value))
        self._populate('is_visible3d')


class Visible3DControl(_prop_ctrls.BoolProperty):
    """
    The "Is Visible 3D" checkbox for :attr:`Visible3DMixin.is_visible3d`.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Is Visible 3D" editor and connect its change signal.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Visible3DMixin | None = None

        super().__init__(parent, 'Is Visible 3D')

        self.propertyChanged.connect(self._on_visible3d)

    @_check_types.do
    def _on_visible3d(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the checkbox value on the object.

        :param evt: Property event carrying the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.is_visible3d = value

    @_check_types.do
    def set_obj(self, db_obj: Visible3DMixin | None) -> None:
        """
        Show the 3D visibility of an object.

        With no object the checkbox is cleared and disabled.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`Visible3DMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.SetValue(False)
            self.setEnabled(False)
        else:
            self.SetValue(db_obj.is_visible3d)
            self.setEnabled(True)
