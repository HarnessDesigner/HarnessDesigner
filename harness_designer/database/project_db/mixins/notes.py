# © 2025-2026 Kevin G. Schlosser

"""
The notes column of a project row and its editor control.

Defines :class:`NotesMixin` and :class:`NotesControl`.
"""

from typing import TYPE_CHECKING

from .base import BaseMixin
from ....ui import prop_ctrls as _prop_ctrls
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ....ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets


class NotesMixin(BaseMixin):
    """
    The free text ``notes`` column of a project row.
    """
    
    @property
    @_check_types.do
    def notes(self) -> str:
        """
        The notes of this object.

        :returns: The ``notes`` column, ``None`` when the row cannot be found.
        :rtype: str
        """

        _rows = self._table.select('notes', id=self._db_id)
        return _rows[0][0] if _rows else None

    @notes.setter
    @_check_types.do
    def notes(self, value: str) -> None:
        """
        Set the notes of this object.

        :param value: The new text.
        :type value: str
        """

        self._table.update(self._db_id, notes=value)
        self._populate('notes')


class NotesControl(_prop_ctrls.LongStringProperty):
    """
    A multi line text editor for :attr:`NotesMixin.notes`.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Notes" editor and connect its change signal.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: NotesMixin | None = None

        super().__init__(parent, 'Notes')

        self.propertyChanged.connect(self._on_notes)

    @_check_types.do
    def _on_notes(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the text entered in the control on the object.

        :param evt: Property event carrying the new text.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.notes = value

    @_check_types.do
    def set_obj(self, db_obj: NotesMixin | None) -> None:
        """
        Show the notes of an object.

        With no object the control is emptied and disabled.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`NotesMixin` | None
        """

        self.db_obj = db_obj
        if db_obj is None:
            self.SetValue('')
            self.setEnabled(False)
        else:
            self.SetValue(db_obj.notes)
            self.setEnabled(True)
