# © 2025-2026 Kevin G. Schlosser

"""
The color column of a project row and its editor control.

Defines :class:`ColorMixin` and :class:`ColorControl`.
"""

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtGui

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ...global_db import color as _color
    from ....ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets


class ColorMixin(BaseMixin):
    """
    The color of a project row, held as a ``color_id`` column.
    """

    _stored_color: _Union[DefaultStoredValueType, "_color.Color"] = DefaultStoredValue

    @property
    @_check_types.do
    def color(self) -> "_color.Color":
        """
        The color row of this object, cached after the first read.

        :returns: The color.
        :rtype: :class:`~harness_designer.database.global_db.color.Color`
        """

        if self._stored_color is DefaultStoredValue:
            color_id = self._table.select('color_id', id=self._db_id)
            self._stored_color = self._table.db.global_db.colors_table[color_id[0][0]]

        return self._stored_color

    @property
    @_check_types.do
    def color_id(self) -> bytes:
        """
        Row id of this object's color.

        :returns: The ``color_id`` column, ``None`` when the row cannot be found.
        :rtype: bytes
        """

        _rows = self._table.select('color_id', id=self._db_id)
        return _rows[0][0] if _rows else None

    @color_id.setter
    @_check_types.do
    def color_id(self, value: bytes) -> None:
        """
        Change the color and drop the cached color row.

        :param value: Color row id.
        :type value: bytes
        """

        self._stored_color = DefaultStoredValue

        self._table.update(self._db_id, color_id=value)
        self._populate('color_id')


class ColorControl(_prop_ctrls.ColorProperty):
    """
    Color property editor for :class:`ColorMixin` objects.

    Public attributes:

    * choices: The ``[name, rgb]`` rows of the ``colors`` table offered in the
               drop down.
    * db_obj: The object being edited.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Color" editor and connect its change signal.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.choices: list[list[str, int]] | None = None
        self.db_obj: ColorMixin | None = None
        super().__init__(parent, 'Color')

        self.propertyChanged.connect(self._on_color)

    @_check_types.do
    def set_obj(self, db_obj: ColorMixin | None) -> None:
        """
        Show the color of an object.

        The list of choices is read from the ``colors`` table each time. With no
        object the control is emptied and disabled.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`ColorMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.choices = []

            self.SetItems(self.choices)
            self.SetValue(['', QtGui.QColor(0, 0, 0)])
            self.setEnabled(False)
        else:
            color = db_obj.color

            db_obj.table.execute('SELECT name, rgb from colors;')
            rows = db_obj.table.fetchall()
            self.choices = [list(row) for row in rows]

            self.SetItems(self.choices)
            self.SetValue([color.name, color.ui])
            self.setEnabled(True)

    @_check_types.do
    def _on_color(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Apply the color picked or typed in the control to the object.

        The color is looked up by name in the ``colors`` table and a name that is not
        there is added as a new color.

        :param evt: Property event whose value is ``[name, color]``.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        name, color = evt.GetValue()

        self.db_obj.table.execute('SELECT id, rgb FROM colors WHERE name=?;', (name,))
        rows = self.db_obj.table.fetchall()

        r = color.GetRed()
        g = color.GetGreen()
        b = color.GetBlue()
        a = color.GetAlpha()

        rgba = r << 24 | g << 16 | b << 8 | a

        if rows:
            db_id, stored_rgba = rows[0]

            if rgba != stored_rgba:
                self.db_obj.color_id = db_id
                self.db_obj.color.rgb = (r, g, b, a)
        else:
            db_obj = self.db_obj.table.db.global_db.colors_table.insert(name, rgba)
            db_id = db_obj.db_id

            self.choices.append([name, color])
            self.SetItems(self.choices)
            self.SetValue([name, color])

        self.db_obj.color_id = db_id
