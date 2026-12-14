# © 2025-2026 Kevin G. Schlosser

"""
The dialog that edits one row of the parts database.
"""

from typing import TYPE_CHECKING


from PySide6 import QtWidgets

from ..dialogs import dialog_base as _dialog_base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui


class EditDialog(_dialog_base.BaseDialog):
    """
    Edit one catalog record with its table's editing control.

    The control belongs to the record's table and is reused: the dialog borrows it,
    points it at the record, and :meth:`Destroy` gives it back to the main window.
    It has only an OK button.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame", title: str, db_obj):
        """
        Put the table's control in the dialog and point it at the record.

        :param parent: Main application window.
        :type parent: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param title: Dialog title.
        :type title: str

        :param db_obj: The catalog record to edit.
        :type db_obj: :class:`~harness_designer.database.global_db.bases.EntryBase`
        """

        super().__init__(parent, title=title, button_ids=QtWidgets.QDialogButtonBox.Ok)

        control = db_obj.table.control
        control.setParent(self.panel)

        hsizer = QtWidgets.QHBoxLayout()
        vsizer = QtWidgets.QVBoxLayout()
        hsizer.addWidget(control, 1)
        vsizer.addLayout(hsizer, 1)

        self.panel.setLayout(vsizer)

        control.set_obj(db_obj)
        self.control = control
        self.db_obj = db_obj
        self.mainframe = parent

    @_check_types.do
    def Destroy(self) -> None:
        """
        Give the control back to the main window and delete the dialog.
        """

        self.control.set_obj(None)
        self.control.setParent(self.mainframe)
        self.control.hide()
        super().deleteLater()
