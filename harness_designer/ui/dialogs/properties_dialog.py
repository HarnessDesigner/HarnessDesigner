# © 2025-2026 Kevin G. Schlosser

"""
Dialog that shows the property control of one object.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets

from . import dialog_base as _dialog_base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui
    from ...database.global_db import bases as _global_bases


class PropertiesDialog(_dialog_base.BaseDialog):
    """
    Dialog that holds the property control of one database object.

    The control is bound to the object when the dialog is built. The caller is
    responsible for unbinding it (``set_obj(None)``) when the dialog finishes; see
    ``objects.objects_3d.menu_ops.show_properties_for_object``.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame", title: str,
                 tab_widget: QtWidgets.QWidget, db_obj: "_global_bases.EntryBase"):
        """
        Put the property control in the dialog and bind it to the object.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`

        :param title: Dialog title.
        :type title: str

        :param tab_widget: The property control, which is reparented to the dialog.
        :type tab_widget: QtWidgets.QWidget

        :param db_obj: The database object to show.
        :type db_obj: :class:`~harness_designer.database.global_db.bases.EntryBase`
        """

        super().__init__(parent, title, (500, 500),
                         button_ids=QtWidgets.QDialogButtonBox.StandardButton.Ok)

        tab_widget.setParent(self.panel)
        tab_widget.set_obj(db_obj)
        tab_widget.show()

        vsizer = QtWidgets.QVBoxLayout()
        hsizer = QtWidgets.QHBoxLayout()
        hsizer.addWidget(tab_widget, 1)
        vsizer.addLayout(hsizer, 1)
        self.panel.setLayout(vsizer)
