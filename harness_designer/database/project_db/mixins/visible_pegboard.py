# © 2025-2026 Kevin G. Schlosser

"""
The peg board visibility flag of a project row and its checkbox control.

Defines :class:`VisiblePegboardMixin` and :class:`VisiblePegboardControl`.
"""

from typing import TYPE_CHECKING

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ....ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets


class VisiblePegboardMixin(BaseMixin):
    """
    Whether a row is shown in the peg board view (``is_visible_pegboard``).

    It mirrors
    :class:`~harness_designer.database.project_db.mixins.visible3d.Visible3DMixin`:
    every object viewable in the peg board editor has an ``is_visible_pegboard``
    column controlling whether it renders there (e.g. a wire's own bare sections
    versus the sections covered by its bundle's strand).
    """

    @property
    @_check_types.do
    def is_visible_pegboard(self) -> bool:
        """
        Whether this object is shown in the peg board view.

        :returns: The stored flag, ``None`` when the row cannot be found.
        :rtype: bool
        """

        _rows = self._table.select('is_visible_pegboard', id=self._db_id)
        return bool(_rows[0][0]) if _rows else None

    @is_visible_pegboard.setter
    @_check_types.do
    def is_visible_pegboard(self, value: bool) -> None:
        """
        Show or hide this object in the peg board view.

        :param value: The new flag.
        :type value: bool
        """

        self._table.update(self._db_id, is_visible_pegboard=int(value))
        self._populate('is_visible_pegboard')


class VisiblePegboardControl(_prop_ctrls.BoolProperty):
    """
    The "Is Visible Pegboard" checkbox for :attr:`VisiblePegboardMixin.is_visible_pegboard`.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Is Visible Pegboard" editor and connect its change signal.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: VisiblePegboardMixin | None = None

        super().__init__(parent, 'Is Visible Pegboard')

        self.propertyChanged.connect(self._on_visible_pegboard)

    @_check_types.do
    def _on_visible_pegboard(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the checkbox value on the object.

        :param evt: Property event carrying the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.is_visible_pegboard = value

    @_check_types.do
    def set_obj(self, db_obj: VisiblePegboardMixin | None) -> None:
        """
        Show the peg board visibility of an object.

        With no object the checkbox is cleared and disabled.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`VisiblePegboardMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.SetValue(False)
            self.setEnabled(False)
        else:
            self.SetValue(db_obj.is_visible_pegboard)
            self.setEnabled(True)
