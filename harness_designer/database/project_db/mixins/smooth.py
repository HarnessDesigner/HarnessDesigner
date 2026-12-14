# © 2025-2026 Kevin G. Schlosser

"""
The smooth shading option of a project row and its checkbox control.

Defines :class:`SmoothMixin` and :class:`SmoothControl`.
"""

from typing import TYPE_CHECKING

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ....ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets


class SmoothMixin(BaseMixin):
    """
    The per object smooth shading option (``smooth``).

    The option has three states: on, off, or ``None`` for "use the global
    setting".
    """
    
    @property
    @_check_types.do
    def smooth(self) -> bool | None:
        """
        Whether to use smooth shading for this object.

        :returns: The stored option; ``None`` means the global smoothing option is
                  used.
        :rtype: bool | None
        """

        _rows = self._table.select('smooth', id=self._db_id)
        value = _rows[0][0] if _rows else None
        if value is not None:
            value = bool(value)

        return value

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        """
        Set whether to use smooth shading for this object.

        :param value: The new option, ``None`` to use the global shading setting if
                      available.
        :type value: bool | None
        """

        if value is None:
            db_value = None
        else:
            db_value = int(value)

        self._table.update(self._db_id, smooth=db_value)
        self._populate('smooth')


class SmoothControl(_prop_ctrls.TriStateCheckboxProperty):
    """
    The "Smooth" three state checkbox for :attr:`SmoothMixin.smooth`.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Smooth" editor and connect its change signal.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: SmoothMixin | None = None

        super().__init__(parent, 'Smooth')

        self.propertyChanged.connect(self._on_smooth)

    @_check_types.do
    def _on_smooth(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the checkbox state on the object.

        :param evt: Property event carrying the new state.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.smooth = value

    @_check_types.do
    def set_obj(self, db_obj: SmoothMixin | None) -> None:
        """
        Show the smooth option of an object.

        With no object the checkbox is cleared and disabled.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`SmoothMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.SetValue(False)
            self.setEnabled(False)
        else:
            self.SetValue(db_obj.smooth)
            self.setEnabled(True)
