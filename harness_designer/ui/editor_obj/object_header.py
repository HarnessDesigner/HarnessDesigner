# © 2025-2026 Kevin G. Schlosser

"""
The header across the top of the object editor.

It is the compact form of the dialogs' header
(:class:`~harness_designer.ui.dialogs.header.Header`): the same italic title over
a strip of the 1200 wide header image (``header_1200x80.png``; the dialogs draw
``header.png``), with the type of the selected object and its name under it.
"""

import re
import sys
from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from ... import image as _image
from ... import app as _app
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import objects as _objects
    from ...database.common_db import callback as _callback
    from ...database.project_db.mixins import name as _name_mixin


_HEIGHT = 46
_MARGIN = 10

# the widest the name is drawn; past this the picture gets busy, so a longer name
# scrolls inside it
_NAME_WIDTH = 180

# the ticker: a step of one pixel every _TICK_MS, a rest of _HOLD_TICKS steps each
# time the start of the name comes round, and this much space before it does
_TICK_MS = 30
_HOLD_TICKS = 60
_TICKER_GAP = 40

# the pixel of the header image shown in the header's top left corner
_PICTURE_X = 480
_PICTURE_Y = 0

# where one word of a class name ends and the next starts: WireServiceLoop,
# CPALock
_WORD_BOUNDARY = re.compile(r'(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])')


class ObjectHeader(QtWidgets.QFrame):
    """
    Shows what the object editor is editing.

    The name follows the object's database row: a callback is bound to the row's
    ``name`` and unbound when the header is given another object. A row with no
    name column shows only the type. The header is hidden while there is no object.
    A name too wide for its space scrolls through it as a ticker tape.

    Public attributes:

    * type_name: The type of the object shown, ``''`` when there is none.
    * name: The name shown, ``''`` when there is none.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None):
        """
        Create an empty, hidden header.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget | None
        """

        super().__init__(parent)

        self.type_name = ''
        self.name = ''

        self._row: _Union["_name_mixin.NameMixin", None] = None
        self._callback: _Union["_callback.Callback", None] = None
        self._picture = QtGui.QPixmap(_image.images.header_1200x80.pixmap)

        self._name_width = 0
        self._offset = 0
        self._hold = 0
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(_TICK_MS)
        self._timer.timeout.connect(self._tick)

        self.setFixedHeight(_HEIGHT)

        if sys.platform.startswith('win'):
            self.setFrameShape(QtWidgets.QFrame.Shape.WinPanel)
        else:
            self.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)

        self.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)
        self.setLineWidth(2)
        self.hide()

    @_check_types.do
    def set_object(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Show an object, letting go of the one shown before.

        :param obj: The object the editor now shows, or ``None`` for none.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        # imported here: this module is loaded while the main window is being
        # imported, before the database packages
        from ...database.project_db.mixins import name as _name_mixin

        if self._callback is not None:
            self._callback.unbind()
            self._callback = None

        self._row = None
        self.name = ''

        if obj is None:
            self.type_name = ''
            self.setToolTip('')
            self.hide()
            self._restart_ticker()
            return

        self.type_name = _WORD_BOUNDARY.sub(' ', type(obj).__name__)

        row = obj.db_obj
        if isinstance(row, _name_mixin.NameMixin):
            self._row = row
            self._callback = row.bind(self._on_name, 'name')
            self.name = row.name

        self.setToolTip(self.name)
        self.show()
        self._restart_ticker()

    @_app.call_on_main_now
    @_check_types.do
    def _on_name(self, _: "_name_mixin.NameMixin") -> None:
        """
        Show the new name after the row's name changed.

        The name may be set from any thread; this runs on the main thread.

        :param _: The row that changed (unused: the row shown now is read, which
                  is another one if the selection moved on in between).
        :type _: :class:`~harness_designer.database.project_db.mixins.name.NameMixin`
        """

        if self._row is None:
            return

        self.name = self._row.name
        self.setToolTip(self.name)
        self._restart_ticker()

    @_check_types.do
    def _name_font(self) -> QtGui.QFont:
        """
        Give the font the name is drawn in.

        :returns: The font.
        :rtype: QtGui.QFont
        """

        font = QtGui.QFont(self.font())
        font.setItalic(True)
        font.setPointSize(8)

        return font

    @_check_types.do
    def _name_space(self) -> int:
        """
        Give the width the name is drawn in.

        :returns: Width in pixels.
        :rtype: int
        """

        return min(self.width() - 2 * _MARGIN, _NAME_WIDTH)

    @_check_types.do
    def _restart_ticker(self) -> None:
        """
        Put the name back at its start and scroll it if it does not fit.

        Nothing runs while the header is not on screen.
        """

        metrics = QtGui.QFontMetrics(self._name_font())
        self._name_width = metrics.horizontalAdvance(self.name)
        self._offset = 0
        self._hold = _HOLD_TICKS

        if self.isVisible() and self._name_width > self._name_space():
            self._timer.start()
        else:
            self._timer.stop()

        self.update()

    @_check_types.do
    def _tick(self) -> None:
        """
        Move a scrolling name on by one step, or stop once off screen.
        """

        if not self.isVisible():
            self._timer.stop()
            return

        if self._hold:
            self._hold -= 1
            return

        self._offset += 1

        # the second copy has arrived where the first one started
        if self._offset >= self._name_width + _TICKER_GAP:
            self._offset = 0
            self._hold = _HOLD_TICKS

        self.update()

    @_check_types.do
    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        """
        Start the name again for the new width.

        :param event: The resize event.
        :type event: QtGui.QResizeEvent
        """

        QtWidgets.QFrame.resizeEvent(self, event)
        self._restart_ticker()

    @_check_types.do
    def showEvent(self, event: QtGui.QShowEvent) -> None:
        """
        Start the ticker again when the header comes back on screen.

        :param event: The show event.
        :type event: QtGui.QShowEvent
        """

        QtWidgets.QFrame.showEvent(self, event)
        self._restart_ticker()

    @_check_types.do
    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        """
        Draw the header image, the type, the name and then the frame.

        The image keeps its size; the header shows the part of it that starts at
        (``_PICTURE_X``, ``_PICTURE_Y``), as it is. A name wider than its space
        is drawn twice, a gap apart, and clipped to it, so it comes round again as
        it scrolls.

        :param event: The paint event.
        :type event: QtGui.QPaintEvent
        """

        font = QtGui.QFont(self.font())
        font.setItalic(True)

        painter = QtGui.QPainter(self)
        painter.drawPixmap(-_PICTURE_X, -_PICTURE_Y, self._picture)

        painter.setPen(QtGui.QColor(0, 0, 0))

        width = self.width() - 2 * _MARGIN
        align = (QtCore.Qt.AlignmentFlag.AlignLeft |
                 QtCore.Qt.AlignmentFlag.AlignVCenter)

        font.setPointSize(11)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QtCore.QRect(_MARGIN, 3, width, 19), align, self.type_name)

        space = self._name_space()
        left = _MARGIN - self._offset
        # an italic letter leans out past its advance width
        drawn = self._name_width + 4

        painter.setFont(self._name_font())
        painter.setClipRect(QtCore.QRect(_MARGIN, 20, space, 15))
        painter.drawText(QtCore.QRect(left, 20, drawn, 15), align, self.name)

        if self._name_width > space:
            painter.drawText(QtCore.QRect(left + self._name_width + _TICKER_GAP, 20, drawn, 15),
                             align, self.name)

        painter.end()

        QtWidgets.QFrame.paintEvent(self, event)
