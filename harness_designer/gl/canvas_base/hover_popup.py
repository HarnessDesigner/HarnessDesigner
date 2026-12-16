"""
The small popup shown beside a resting pointer.

A view's mouse handler decides when it appears and what it says
(``MouseHandlerBase._create_popup_timer``).
"""

from PySide6 import QtCore, QtWidgets

from ... import check_types as _check_types


# gap between the pointer and the popup, in pixels
_OFFSET = 14

_STYLE = 'background-color: rgba(40, 40, 40, 230); color: white; padding: 4px 6px; border-radius: 3px;'


class HoverPopup(QtWidgets.QLabel):
    """
    A label beside the pointer that lets the mouse pass through it.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Create the popup, hidden.

        :param parent: The window the canvas sits in.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        super().__init__(parent)

        self.setStyleSheet(_STYLE)
        self.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()

    @_check_types.do
    def show_text(self, text: str, pointer: QtCore.QPoint) -> None:
        """
        Show text beside the pointer, inside the parent.

        :param text: What the popup says.
        :type text: str

        :param pointer: The pointer, in the parent's coordinates.
        :type pointer: :class:`~PySide6.QtCore.QPoint`
        """

        self.setText(text)
        self.adjustSize()

        parent = self.parentWidget()

        x = pointer.x() + _OFFSET
        if x + self.width() > parent.width():
            x = pointer.x() - _OFFSET - self.width()

        y = pointer.y() + _OFFSET
        if y + self.height() > parent.height():
            y = pointer.y() - _OFFSET - self.height()

        self.move(max(x, 0), max(y, 0))
        self.show()
        self.raise_()
