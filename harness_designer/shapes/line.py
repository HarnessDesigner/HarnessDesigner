# © 2025-2026 Kevin G. Schlosser

"""2D line drawing helper for the editor canvas.

This module renders wire-like lines, optionally with stripe markers, using a
cached :class:`~PySide6.QtGui.QPixmap`.
"""

from typing import TYPE_CHECKING

from PySide6 import QtCore, QtGui

from ..geometry import point as _point
from ..geometry import line as _line
from ..geometry.decimal import Decimal as _decimal
from .. import color as _color
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import Editor2D


class Line:
    """
    A drawable 2D line segment for the editor.

    The line binds to both endpoints and redraws its artist when they change.
    Changing its width or a colour drops the cached pixmap.

    Public attributes:

    * artist: The object returned by the editor's ``add_line``, or ``None`` until
              :meth:`add_to_plot` is called.
    """

    @_check_types.do
    def __init__(self, p1: _point.Point, p2: _point.Point, width: _decimal,
                 color: _color.Color, stripe_color: _color.Color | None):
        """
        Store the line's geometry and colours and bind to its endpoints.

        :param p1: Start point of the line.
        :type p1: :class:`~harness_designer.geometry.point.Point`

        :param p2: End point of the line.
        :type p2: :class:`~harness_designer.geometry.point.Point`

        :param width: Drawn line width.
        :type width: :class:`~harness_designer.geometry.decimal.Decimal`

        :param color: Primary wire colour.
        :type color: :class:`~harness_designer.color.Color`

        :param stripe_color: Colour of the stripes drawn across the wire, or ``None``
                             for none.
        :type stripe_color: :class:`~harness_designer.color.Color` or None
        """

        self._p1 = p1
        self._p2 = p2
        self._width = width
        self._color = color
        self._stripe_color = stripe_color
        self._pixmap: QtGui.QPixmap | None = None
        self.artist = None

        p1.bind(self._update_artist)
        p2.bind(self._update_artist)

    @property
    @_check_types.do
    def width(self) -> _decimal:
        """
        The line width.

        :returns: Width in editor units.
        :rtype: :class:`~harness_designer.geometry.decimal.Decimal`
        """

        return self._width

    @width.setter
    @_check_types.do
    def width(self, value: _decimal) -> None:
        """
        Set the line width and refresh the artist.

        :param value: Replacement line width.
        :type value: :class:`~harness_designer.geometry.decimal.Decimal`
        """

        self._width = value
        self._pixmap = None
        self._update_artist()

    @property
    @_check_types.do
    def color(self) -> _color.Color:
        """
        The primary line colour.

        :returns: The RGBA colour.
        :rtype: :class:`~harness_designer.color.Color`
        """

        return self._color

    @color.setter
    @_check_types.do
    def color(self, value: _color.Color) -> None:
        """
        Set the primary line colour and refresh the artist.

        :param value: Replacement wire colour.
        :type value: :class:`~harness_designer.color.Color`
        """

        self._color = value
        self._pixmap = None
        self._update_artist()

    @property
    @_check_types.do
    def stripe_color(self) -> _color.Color:
        """
        The stripe colour.

        :returns: Stripe colour, or ``None`` when stripes are disabled.
        :rtype: :class:`~harness_designer.color.Color` or None
        """

        return self._stripe_color

    @stripe_color.setter
    @_check_types.do
    def stripe_color(self, value: _color.Color) -> None:
        """
        Set the stripe colour and refresh the artist.

        :param value: Replacement stripe colour.
        :type value: :class:`~harness_designer.color.Color`
        """

        self._stripe_color = value
        self._pixmap = None
        self._update_artist()

    @property
    @_check_types.do
    def p1(self) -> _point.Point:
        """
        The start point of the line.

        :returns: Current start point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._p1

    @p1.setter
    @_check_types.do
    def p1(self, value: _point.Point) -> None:
        """
        Replace the start point, move the change callback and refresh the artist.

        :param value: New start point.
        :type value: :class:`~harness_designer.geometry.point.Point`
        """

        self._p1.unbind(self._update_artist)
        value.bind(self._update_artist)
        self._p1 = value

        self._pixmap = None
        self._update_artist()

    @property
    @_check_types.do
    def p2(self) -> _point.Point:
        """
        The end point of the line.

        :returns: Current end point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._p2

    @p2.setter
    @_check_types.do
    def p2(self, value: _point.Point) -> None:
        """
        Replace the end point, move the change callback and refresh the artist.

        :param value: New end point.
        :type value: :class:`~harness_designer.geometry.point.Point`
        """

        self._p2.unbind(self._update_artist)
        value.bind(self._update_artist)
        self._p2 = value

        self._pixmap = None
        self._update_artist()

    @staticmethod
    @_check_types.do
    def _make_qcolor(c: _color.Color) -> QtGui.QColor:
        """
        Convert a colour with 0.0 - 1.0 channels into a Qt colour.

        :param c: RGBA colour that unpacks into four channels.
        :type c: :class:`~harness_designer.color.Color`

        :returns: Colour for painting.
        :rtype: :class:`~PySide6.QtGui.QColor`
        """

        r, g, b, a = c
        return QtGui.QColor(int(r * 255), int(g * 255), int(b * 255), int(a * 255))

    @_check_types.do
    def _get_pixmap(self) -> "QtGui.QPixmap":
        """
        Return the cached pixmap for the line, painting it first if needed.

        The pixmap holds the base line and, when a stripe colour is set, short angled
        stripe strokes spaced along it.

        :returns: Pixmap for the current line state.
        :rtype: :class:`~PySide6.QtGui.QPixmap`
        """

        if self._pixmap is None:
            p2 = self._p2 - self._p1
            p2 = p2.as_int[:-1]

            width = p2[0] + 11
            height = p2[1] + 11
            p2[0] += 5
            p2[1] += 5
            p1 = [5, 5]

            pixmap = QtGui.QPixmap(int(width), int(height))
            pixmap.fill(QtCore.Qt.transparent)

            painter = QtGui.QPainter(pixmap)
            painter.setRenderHint(QtGui.QPainter.Antialiasing)
            painter.setBrush(QtGui.QBrush(QtCore.Qt.NoBrush))

            line = _line.Line(self._p1, self._p2)
            line_angle = line.get_z_angle()

            stripe_line = _line.Line(
                _point.Point(_decimal(68), _decimal(0), _decimal(0)),
                _point.Point(_decimal(68 - 32), _decimal(24), _decimal(0))
            )

            stripe_angle = line_angle + stripe_line.get_z_angle()
            line_len = line.length()
            step = 25

            wire_size = self._width

            pen = QtGui.QPen(self._make_qcolor(self._color), float(self._width))
            pen.setCapStyle(QtCore.Qt.FlatCap)
            painter.setPen(pen)

            p1f = line.p1.as_float[:-1]
            p2f = line.p2.as_float[:-1]
            painter.drawLine(int(p1f[0]), int(p1f[1]), int(p2f[0]), int(p2f[1]))

            if self._stripe_color is not None:
                curr_dist = 3

                stripe_pen = QtGui.QPen(self._make_qcolor(self._stripe_color), 3)
                stripe_pen.setCapStyle(QtCore.Qt.FlatCap)
                painter.setPen(stripe_pen)

                while curr_dist < line_len - step - 10:
                    curr_dist += step

                    p = line.point_from_start(curr_dist)
                    s1 = _line.Line(p, None, max(wire_size - 2, 1), _decimal(0.0),
                                    _decimal(0.0), stripe_angle)
                    s2 = _line.Line(p, None, max(wire_size - 2, 1), _decimal(0.0),
                                    _decimal(0.0), stripe_angle + _decimal(180.0))

                    s1f = s1.p2.as_float[:-1]
                    s2f = s2.p2.as_float[:-1]
                    painter.drawLine(int(s1f[0]), int(s1f[1]),
                                     int(s2f[0]), int(s2f[1]))

            painter.end()

            self._pixmap = pixmap

        return self._pixmap

    @property
    @_check_types.do
    def is_added(self) -> bool:
        """
        Whether the line has an artist, i.e. has been added to a plot.

        :returns: ``True`` once :meth:`add_to_plot` has been called.
        :rtype: bool
        """

        return self.artist is not None

    @_check_types.do
    def _update_artist(self, p: _point.Point | None = None) -> None:
        """
        Push the current pixmap to the artist, if there is one.

        :param p: Point that changed, passed by the point's change callback. When
                  given, the cached pixmap is repainted.
        :type p: :class:`~harness_designer.geometry.point.Point` or None
        """

        if not self.is_added:
            return

        if p is not None:
            self._pixmap = None

        pixmap = self._get_pixmap()
        self.artist.update((5, 5), pixmap)

    @_check_types.do
    def add_to_plot(self, axes: "Editor2D") -> None:
        """
        Add the line to an editor plot.

        :param axes: Editor surface whose ``add_line`` creates an artist for this
                     line.
        :type axes: :class:`Editor2D`
        """

        self.artist = axes.add_line(self)
        self._update_artist()


