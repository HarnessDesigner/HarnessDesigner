# © 2025-2026 Kevin G. Schlosser

"""
A generic, reusable error dialog.

Usage::

    dlg = ErrorDialog(parent, 'Failed to load file.', 'File Error')
    dlg.exec()

    # parentless widgets passed after the title are shown below the message
    retry_cb = QtWidgets.QCheckBox('Retry automatically')
    dlg = ErrorDialog(parent, 'Export failed.', 'Error', retry_cb)
    dlg.exec()
"""

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets
from ... import check_types as _check_types


class ErrorDialog(QtWidgets.QDialog):
    """
    A generic, reusable error dialog.

    It shows an error icon and the message, any widgets the caller passed in, and
    an OK button. It is a plain ``QDialog``, not a
    :class:`~harness_designer.ui.dialogs.dialog_base.BaseDialog`.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None, message: str, title: str,
                 *widgets: QtWidgets.QWidget):
        """
        Build the dialog.

        :param parent: Parent widget, typically the main window.
        :type parent: QtWidgets.QWidget | None

        :param message: The error message shown to the user. It can be selected with
                        the mouse.
        :type message: str

        :param title: Window title.
        :type title: str

        :param widgets: Optional widgets to show below the message. Adding them to the
                        layout reparents them to this dialog, so they may be created
                        without a parent.
        :type widgets: QtWidgets.QWidget
        """

        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        self.setWindowFlags(
            self.windowFlags() & ~QtCore.Qt.WindowType.WindowContextHelpButtonHint)

        self._widgets = widgets

        root = QtWidgets.QVBoxLayout(self)
        root.setSpacing(12)
        root.setContentsMargins(20, 20, 20, 20)

        # ── Icon + message row ──────────────────────────────────────────
        top_row = QtWidgets.QHBoxLayout()
        top_row.setSpacing(14)

        icon_label = QtWidgets.QLabel()
        icon_enum = self.style().StandardPixmap.SP_MessageBoxCritical
        icon_pixmap = self.style().standardIcon(icon_enum).pixmap(40, 40)
        icon_label.setPixmap(icon_pixmap)
        icon_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)

        icon_label.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed,
                                 QtWidgets.QSizePolicy.Policy.Fixed)

        top_row.addWidget(icon_label)

        msg_label = QtWidgets.QLabel(message)
        msg_label.setWordWrap(True)
        msg_label.setTextInteractionFlags(
            QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)

        font = QtGui.QFont()
        font.setPointSize(10)
        msg_label.setFont(font)
        top_row.addWidget(msg_label, stretch=1)

        root.addLayout(top_row)

        # ── caller-supplied widgets ─────────────────────────────────────
        # Adding a widget to a layout reparents it to the layout's parent
        # widget (this dialog), so callers can pass in parentless widgets.
        for widget in widgets:
            root.addWidget(widget)

        # ── Button row ──────────────────────────────────────────────────
        btn_row = QtWidgets.QHBoxLayout()

        btn_row.addSpacerItem(
            QtWidgets.QSpacerItem(
                0, 0, QtWidgets.QSizePolicy.Policy.Expanding,
                QtWidgets.QSizePolicy.Policy.Minimum))

        ok_btn = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok)

        ok_btn.accepted.connect(self.accept)
        btn_row.addWidget(ok_btn)

        root.addLayout(btn_row)
