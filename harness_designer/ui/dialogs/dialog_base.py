# © 2025-2026 Kevin G. Schlosser

"""
The base class of the application's dialogs.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui

from . import header as _header
from ... import check_types as _check_types

if TYPE_CHECKING:
    from ... import ui as _ui


class BaseDialog(QtWidgets.QDialog):
    """
    A dialog with its own draggable header instead of the native title bar.

    Dialogs intentionally have no native close button and Escape does not close
    them. They are dismissed with the buttons of the button box at the bottom, so
    close-time cleanup should override ``done`` or hook the ``finished``,
    ``accepted`` or ``rejected`` signals.

    Public attributes:

    * mainframe: The parent main window.
    * panel: Widget that subclasses lay their controls out on.
    * header: The :class:`~harness_designer.ui.dialogs.header.Header` across the
              top.
    * button_box: The dialog button box at the bottom.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame", title: str, size: tuple[int, int] = (-1, -1),
                 style: QtCore.Qt.WindowType | None = None, button_ids: QtWidgets.QDialogButtonBox.StandardButton | None = None):
        """
        Build the header, content panel and button box.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`

        :param title: Text shown in the header.
        :type title: str

        :param size: Width and height of the dialog. A negative value uses the size
                     hint for that dimension.
        :type size: tuple[int, int]

        :param style: Window flags added to the default ones.
        :type style: QtCore.Qt.WindowType | None

        :param button_ids: Buttons of the button box, OK and Cancel when ``None``.
        :type button_ids: QtWidgets.QDialogButtonBox.StandardButton | None
        """

        self.mainframe = parent
        self._drag_pos = None

        flags = (QtCore.Qt.WindowType.Dialog |
                 QtCore.Qt.WindowType.WindowStaysOnTopHint |
                 QtCore.Qt.WindowType.CustomizeWindowHint)

        if style is not None:
            flags |= style

        super().__init__(parent, flags)

        self.setMaximumWidth(1920)
        self.setMouseTracking(True)

        w, h = size

        if w < 0:
            w = self.sizeHint().width()
        if h < 0:
            h = self.sizeHint().height()

        self.panel = QtWidgets.QWidget(self)
        self.header = _header.Header(self, title, size=(w, h))

        if button_ids is None:
            button_ids = (QtWidgets.QDialogButtonBox.StandardButton.Ok |
                          QtWidgets.QDialogButtonBox.StandardButton.Cancel)

        self.button_box = QtWidgets.QDialogButtonBox(button_ids, parent=self)
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)

        sep = QtWidgets.QFrame(self)
        sep.setFrameShape(QtWidgets.QFrame.Shape.HLine)
        sep.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)

        root = QtWidgets.QVBoxLayout(self)

        root.setContentsMargins(5, 0, 5, 10)
        root.setSpacing(0)
        root.addWidget(self.header)
        root.addSpacing(5)
        root.addWidget(self.panel, 1)
        root.addSpacing(5)
        root.addWidget(sep)
        root.addSpacing(5)
        root.addWidget(self.button_box)

        self.resize(w, h)
        self._center_on_parent()

    @_check_types.do
    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        """
        Ignore Escape, so it does not dismiss the dialog; other keys work as usual.

        :param event: Key event.
        :type event: QtGui.QKeyEvent
        """

        if event.key() == QtCore.Qt.Key.Key_Escape:
            event.accept()
            return

        super().keyPressEvent(event)

    @_check_types.do
    def _center_on_parent(self) -> None:
        """
        Center this dialog on its parent window.

        Multi-monitor-safe: if centering on the parent would push any part of the
        dialog outside the union of every connected display's own available area (e.g.
        the main window was dragged mostly off-screen, or moved to a monitor since
        disconnected, before the app was closed), centers on whichever single display
        holds the most of the parent's own rectangle instead -- otherwise the dialog
        itself would open off-screen, and since it's modal there would be no way to
        move it or the parent back into view without editing the saved window position
        directly in the database. See ``utils/window_geometry.py``'s ``safe_center``
        (shared with
        :class:`~harness_designer.ui.dialogs.closing_dialog.ClosingDialog` and the
        startup splash screen, which all center themselves the same way).

        Does nothing when the dialog has no parent.
        """

        if self.parent() is None:
            return

        from ... import utils as _utils

        parent_geo = self.parent().frameGeometry()
        geo = self.frameGeometry()

        center = _utils.safe_center(
            parent_geo, (geo.width(), geo.height()))
        geo.moveCenter(center)

        self.move(geo.topLeft())

    @_check_types.do
    def _in_drag_zone(self, pos: QtCore.QPoint) -> bool:  # NOQA
        """
        Test whether a position is where the dialog can be dragged from.

        :param pos: Mouse position in the dialog's coordinates.
        :type pos: QtCore.QPoint

        :returns: ``True`` when it is in the top 10 pixels.
        :rtype: bool
        """

        return pos.y() < 10

    @_check_types.do
    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Move the dialog while it is dragged, else update the cursor.

        :param event: The mouse move event.
        :type event: QtGui.QMouseEvent
        """

        if self._drag_pos is not None:
            delta = event.globalPosition().toPoint() - self._drag_pos
            self.move(self.pos() + delta)
            self._drag_pos = event.globalPosition().toPoint()
        elif self._in_drag_zone(event.position().toPoint()):
            self.setCursor(QtCore.Qt.CursorShape.SizeAllCursor)
        else:
            self.unsetCursor()

        super().mouseMoveEvent(event)

    @_check_types.do
    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Start dragging on a left press in the drag zone.

        :param event: The mouse press event.
        :type event: QtGui.QMouseEvent
        """

        if (event.button() == QtCore.Qt.MouseButton.LeftButton and
                self._in_drag_zone(event.position().toPoint())):
            self._drag_pos = event.globalPosition().toPoint()
            self.setCursor(QtCore.Qt.CursorShape.SizeAllCursor)

        super().mousePressEvent(event)

    @_check_types.do
    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        End a drag and restore the cursor.

        :param event: The mouse release event.
        :type event: QtGui.QMouseEvent
        """

        if self._drag_pos is not None:
            self._drag_pos = None
            self.unsetCursor()

        super().mouseReleaseEvent(event)

    @_check_types.do
    def GetValue(self) -> None:
        """
        Get the values entered in the dialog, to be overridden by subclasses.

        :raises NotImplementedError: Always, in the base class.
        """

        raise NotImplementedError
