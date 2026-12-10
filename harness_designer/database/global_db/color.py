# © 2025-2026 Kevin G. Schlosser

"""
The ``colors`` lookup table and its row class.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

import uuid

from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import NameMixin
from ... import color as _color
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class ColorsTable(TableBase):
    """
    Lookup table of colors.
    """

    __table_name__ = 'colors'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``colors`` table is missing any fields.

        :returns: ``True`` when fields have to be added.
        :rtype: bool
        """

        from ..create_database import colors

        return colors.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``colors`` table.

        :param splash: Splash screen. Not used here.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import colors

        colors.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add any missing fields to the ``colors`` table.
        """

        from ..create_database import colors

        colors.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Color"]:
        """
        Iterate over every color in the table.

        :returns: A generator that yields each color.
        :rtype: Iterable[:class:`Color`]
        """

        for db_id in TableBase.__iter__(self):
            yield Color(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Color":
        """
        Return one color, looked up by row id or name.

        :param item: The row id (int or bytes), or the name (str).
        :type item: int | bytes | str

        :returns: The color.
        :rtype: :class:`Color`

        :raises IndexError: When there is no row with that id.

        :raises KeyError: When no row has that name.
        """

        if isinstance(item, (int, bytes)):
            if item in Color or item in self:
                return Color(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', name=item)
        if db_id:
            return Color(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, name: str, rgb: int) -> "Color":
        """
        Add a color to the table.

        :param name: Color name.
        :type name: str

        :param rgb: Color packed as ``0xRRGGBBAA``.
        :type rgb: int

        :returns: The new entry.
        :rtype: :class:`Color`
        """

        db_id = TableBase.insert(self, name=name, rgb=rgb)
        return Color(self, db_id)


class Color(EntryBase, NameMixin):
    """
    One named color.
    """

    _table: ColorsTable = None
    _color_id: bytes | None = None

    @_check_types.do
    def _update_color(self, c: _color.Color) -> None:
        """
        Save a change made to the color object returned by :attr:`ui`.

        :param c: The changed color.
        :type c: :class:`~harness_designer.color.Color`
        """

        self._stored_rgb = (c.GetRed(), c.GetGreen(), c.GetBlue(), c.GetAlpha())
        self._table.update(self._db_id, rgb=c.GetRGBA())

    _stored_ui: DefaultStoredValueType | _color.Color = DefaultStoredValue

    @property
    @_check_types.do
    def ui(self) -> _color.Color:
        """
        The color as an object the user interface can use.

        Changing the returned object saves it.

        :returns: The color object.
        :rtype: :class:`~harness_designer.color.Color`
        """

        if self._stored_ui is DefaultStoredValue:
            if self._color_id is None:
                self._color_id = uuid.uuid4().bytes

            color = _color.Color(*self.rgb, db_id=self._color_id)
            color.bind(self._update_color)

            self._stored_ui = color

        return self._stored_ui

    _stored_rgb: DefaultStoredValueType | tuple[int, int, int, int] = DefaultStoredValue

    @property
    @_check_types.do
    def rgb(self) -> tuple[int, int, int, int]:
        """
        The color as red, green, blue and alpha.

        :returns: The four channel values, 0 to 255.
        :rtype: tuple[int, int, int, int]
        """

        if self._stored_rgb is DefaultStoredValue:
            rgba = self._table.select('rgb', id=self._db_id)[0][0]

            r = rgba >> 24
            g = (rgba >> 16) & 0xFF
            b = (rgba >> 8) & 0xFF
            a = rgba & 0xFF
            self._stored_rgb = (r, g, b, a)

        return self._stored_rgb

    @rgb.setter
    @_check_types.do
    def rgb(self, value: tuple[int, int, int, int]) -> None:
        """
        Set the color and save it.

        :param value: Red, green, blue and alpha, 0 to 255 each.
        :type value: tuple[int, int, int, int]
        """

        r, g, b, a = value

        rgba = r << 24 | g << 16 | b << 8 | a

        self._stored_rgb = value
        self._stored_ui = DefaultStoredValue

        self._table.update(self._db_id, rgb=rgba)
        self._populate('rgb')
