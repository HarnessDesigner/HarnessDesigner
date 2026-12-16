# © 2025-2026 Kevin G. Schlosser

"""
The header across the top of the object editor.

It is the compact form of the dialogs' header
(:class:`~harness_designer.ui.dialogs.header.Header`): the same image and italic
title, with the type of the selected object and its name under it.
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

# where one word of a class name ends and the next starts: WireServiceLoop,
# CPALock
_WORD_BOUNDARY = re.compile(r'(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])')


class ObjectHeader(QtWidgets.QFrame):
    """
    Shows what the object editor is editing.

    The name follows the object's database row: a callback is bound to the row's
    ``name`` and unbound when the header is given another object. A row with no
    name column shows only the type. The header is hidden while there is no object.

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
        self._picture = QtGui.QPixmap(_image.images.header.pixmap)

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
            return

        self.type_name = _WORD_BOUNDARY.sub(' ', type(obj).__name__)

        row = obj.db_obj
        if isinstance(row, _name_mixin.NameMixin):
            self._row = row
            self._callback = row.bind(self._on_name, 'name')
            self.name = row.name

        self.setToolTip(self.name)
        self.show()
        self.update()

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
        self.update()

    @_check_types.do
    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        """
        Draw the header image, the type, the name and then the frame.

        The image keeps its size, is clipped to the header and is washed out toward
        white behind the text. A name too long for the width ends in an
        ellipsis.

        :param event: The paint event.
        :type event: QtGui.QPaintEvent
        """

        font = QtGui.QFont(self.font())
        font.setItalic(True)

        painter = QtGui.QPainter(self)
        painter.drawPixmap(0, 0, self._picture)

        # wash the image out, most where the text is, so that dark parts of the
        # picture do not hide it
        wash = QtGui.QLinearGradient(0.0, 0.0, float(self.width()), 0.0)
        wash.setColorAt(0.0, QtGui.QColor(255, 255, 255, 180))
        wash.setColorAt(1.0, QtGui.QColor(255, 255, 255, 100))
        painter.fillRect(self.rect(), wash)
        painter.setPen(QtGui.QColor(0, 0, 0))

        width = self.width() - 2 * _MARGIN
        align = (QtCore.Qt.AlignmentFlag.AlignLeft |
                 QtCore.Qt.AlignmentFlag.AlignVCenter)

        font.setPointSize(12)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QtCore.QRect(_MARGIN, 3, width, 22), align, self.type_name)

        font.setPointSize(10)
        font.setBold(False)
        painter.setFont(font)
        name = QtGui.QFontMetrics(font).elidedText(
            self.name, QtCore.Qt.TextElideMode.ElideRight, width)
        painter.drawText(QtCore.QRect(_MARGIN, 24, width, 19), align, name)
        painter.end()

        QtWidgets.QFrame.paintEvent(self, event)
