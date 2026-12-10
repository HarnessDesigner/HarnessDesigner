# © 2025-2026 Kevin G. Schlosser

"""The pointer drawn into a canvas's picture while an object is dragged or turned.

Windows moves the system pointer the moment the mouse moves; the picture follows once the object has been moved and drawn, so the two
never quite agree. During a drag or a turn the system pointer is hidden and this one is drawn instead, into the same picture as the
object, at the mouse position the object was moved to.

A drag shows a cross hair the whole width and height of the canvas. A turn shows a small protractor with the angle beside it.

A :class:`Pointer` is made on the main thread and drawn by whichever thread draws the canvas, so it takes what it needs from the widget
when it is made and does not change afterwards.
"""

import math

import numpy as np
from OpenGL import GL
from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from .. import shaders as _shaders
from ... import check_types as _check_types


# one unit square in the XZ plane, the layout shaders.texture takes: x is across, z is down, both give the texture coordinate
_CORNERS = np.array([
    0.0, 0.0, -0.5, 1.0, 0.0, -0.5, 1.0, 0.0, 0.5,
    0.0, 0.0, -0.5, 1.0, 0.0, 0.5, 0.0, 0.0, 0.5], dtype=np.float32)

_LINE_RGBA = bytes((255, 255, 255, 235))
# either side of the line, so that it shows on a light background as well as on a dark one
_EDGE_RGBA = bytes((0, 0, 0, 150))

_RADIUS = 22
_MARGIN = 4
_GAP = 6
_TEXT_PIXELS = 14
_TEXT_HEIGHT = 22
_TEXT_PADDING = 7


class Pointer:
    """One drag step's pointer: where it is, how big the canvas is, and for a turn the angle to show."""

    @_check_types.do
    def __init__(self, canvas: QtWidgets.QWidget, view_obj: object, handler: object, x: float, y: float,
                 reading: tuple | None = None):
        """Main thread.

        :param canvas: The widget the pointer is for.
        :param view_obj: The view object being dragged or turned.
        :param handler: The handler it has armed; once it is no longer armed the pointer is not drawn.
        :param x: Mouse position in the widget.
        :param y: Mouse position in the widget.
        :param reading: ``(degrees, direction, rgba)`` for a turn, see ``drag_reading`` on the rotation gizmos; ``None`` for a drag.
        """
        self._view_obj = view_obj
        self._handler = handler
        self._x = float(math.floor(x))
        self._y = float(math.floor(y))
        self._reading = reading

        self._width = canvas.width()
        self._height = canvas.height()
        self._ratio = float(canvas.devicePixelRatioF())

        visible = canvas.visibleRegion().boundingRect()
        self._visible_right = visible.x() + visible.width()
        self._over_canvas = visible.contains(int(x), int(y))

    @property
    @_check_types.do
    def over_canvas(self) -> bool:
        """Whether the mouse is over the part of the canvas that can be seen."""
        return self._over_canvas

    @_check_types.do
    def draw(self, program: "_shaders.program.TextureProgram") -> None:
        """Draw on top of the picture in the bound framebuffer, whose viewport covers the whole canvas."""
        # deselecting or cancelling can end the drag without a mouse event to take the pointer away
        if self._view_obj._active_handler is not self._handler:  # NOQA
            return

        if self._width <= 0 or self._height <= 0:
            return

        depth = bool(GL.glIsEnabled(GL.GL_DEPTH_TEST))
        cull = bool(GL.glIsEnabled(GL.GL_CULL_FACE))
        blend = bool(GL.glIsEnabled(GL.GL_BLEND))
        source = int(GL.glGetIntegerv(GL.GL_BLEND_SRC_RGB))
        destination = int(GL.glGetIntegerv(GL.GL_BLEND_DST_RGB))
        source_alpha = int(GL.glGetIntegerv(GL.GL_BLEND_SRC_ALPHA))
        destination_alpha = int(GL.glGetIntegerv(GL.GL_BLEND_DST_ALPHA))

        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_CULL_FACE)
        GL.glEnable(GL.GL_BLEND)
        # the picture's own alpha is left as it is, or the widget would show through where the pointer is see-through
        GL.glBlendFuncSeparate(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA, GL.GL_ZERO, GL.GL_ONE)

        # made for this one picture: only drawn while dragging, and a vertex array belongs to the context it was made in
        vao = GL.glGenVertexArrays(1)
        vbo = GL.glGenBuffers(1)
        textures = []

        try:
            GL.glBindVertexArray(vao)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vbo)
            GL.glBufferData(GL.GL_ARRAY_BUFFER, _CORNERS.nbytes, _CORNERS, GL.GL_STATIC_DRAW)
            GL.glEnableVertexAttribArray(0)
            GL.glVertexAttribPointer(0, 3, GL.GL_FLOAT, GL.GL_FALSE, 0, None)
            GL.glActiveTexture(GL.GL_TEXTURE0)

            with program:
                program.projection = self._screen_projection()
                program.view = np.identity(4, dtype=np.float32)
                program.corner_radius_px = (0.0, 0.0, 0.0, 0.0)
                program.ring_thickness_px = 0.0
                program.bottom_corner_trim_px = 0.0

                if self._reading is None:
                    self._draw_cross(program, textures)
                else:
                    self._draw_protractor(program, textures)
        finally:
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            GL.glBindVertexArray(0)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)

            for texture in textures:
                GL.glDeleteTextures(1, [texture])

            GL.glDeleteBuffers(1, [vbo])
            GL.glDeleteVertexArrays(1, [vao])

            GL.glBlendFuncSeparate(source, destination, source_alpha, destination_alpha)

            if depth:
                GL.glEnable(GL.GL_DEPTH_TEST)
            if cull:
                GL.glEnable(GL.GL_CULL_FACE)
            if not blend:
                GL.glDisable(GL.GL_BLEND)

    @_check_types.do
    def _screen_projection(self) -> np.ndarray:
        """Widget pixels (x across, z down) to the whole viewport."""
        return np.array([
            [2.0 / self._width, 0.0, 0.0, -1.0],
            [0.0, 0.0, -2.0 / self._height, 1.0],
            [0.0, 0.0, 0.0, 0.0],
            [0.0, 0.0, 0.0, 1.0]], dtype=np.float32)

    @_check_types.do
    def _draw_cross(self, program: "_shaders.program.TextureProgram", textures: list) -> None:
        line = _texture(1, 1, _LINE_RGBA, textures)
        edge = _texture(1, 1, _EDGE_RGBA, textures)

        width = float(self._width)
        height = float(self._height)

        _quad(program, edge, 0.0, self._y - 1.0, width, 3.0)
        _quad(program, edge, self._x - 1.0, 0.0, 3.0, height)
        _quad(program, line, 0.0, self._y, width, 1.0)
        _quad(program, line, self._x, 0.0, 1.0, height)

    @_check_types.do
    def _draw_protractor(self, program: "_shaders.program.TextureProgram", textures: list) -> None:
        degrees, direction, rgba = self._reading
        # + 0.0 turns -0.0 into 0.0
        text = f'{round(degrees, 1) + 0.0:.1f}°'

        font = QtGui.QFont()
        font.setPixelSize(_TEXT_PIXELS)
        font.setBold(True)

        dial = (_RADIUS + _MARGIN) * 2
        box = QtGui.QFontMetrics(font).horizontalAdvance(text) + _TEXT_PADDING * 2
        width = dial + _GAP + box

        # the angle goes to the right of the dial, or to its left at the right hand edge
        left_of = self._x + _RADIUS + _MARGIN + _GAP + box > self._visible_right

        if left_of:
            dial_left = box + _GAP
            box_left = 0
        else:
            dial_left = 0
            box_left = dial + _GAP

        image = QtGui.QImage(max(1, round(width * self._ratio)), max(1, round(dial * self._ratio)),
                             QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)

        painter = QtGui.QPainter(image)
        try:
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            painter.scale(self._ratio, self._ratio)

            center = QtCore.QPointF(dial_left + _RADIUS + _MARGIN, _RADIUS + _MARGIN)
            _paint_dial(painter, center, degrees, direction, rgba)

            rect = QtCore.QRectF(box_left, center.y() - _TEXT_HEIGHT / 2.0, box, _TEXT_HEIGHT)
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(0, 0, 0, 200))
            painter.drawRoundedRect(rect, 5.0, 5.0)
            painter.setPen(QtGui.QColor(255, 255, 255))
            painter.setFont(font)
            painter.drawText(rect, int(QtCore.Qt.AlignmentFlag.AlignCenter), text)
        finally:
            painter.end()

        image = image.convertToFormat(QtGui.QImage.Format.Format_RGBA8888)
        texture = _texture(image.width(), image.height(), bytes(image.constBits()), textures)

        # the middle of the dial is on the mouse
        _quad(program, texture, self._x - dial_left - _RADIUS - _MARGIN, self._y - _RADIUS - _MARGIN, float(width), float(dial))


@_check_types.do
def _paint_dial(painter: QtGui.QPainter, center: QtCore.QPointF, degrees: float, direction: float, rgba: tuple) -> None:
    """The protractor: ticks every 15 degrees, a wedge from zero (to the right) to the angle and a needle on it.

    *direction* is the way round the angle grows on the screen, so that the needle turns the way the mouse does.
    """
    color = QtGui.QColor.fromRgbF(float(rgba[0]), float(rgba[1]), float(rgba[2]))
    shown = degrees * direction

    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(QtGui.QColor(0, 0, 0, 120))
    painter.drawEllipse(center, _RADIUS + 2.0, _RADIUS + 2.0)

    wedge = QtGui.QColor(color)
    wedge.setAlpha(130)
    painter.setBrush(wedge)
    bounds = QtCore.QRectF(center.x() - _RADIUS, center.y() - _RADIUS, _RADIUS * 2.0, _RADIUS * 2.0)
    # Qt counts in sixteenths of a degree, counter clockwise from three o'clock
    painter.drawPie(bounds, 0, int(round(shown * 16.0)))

    painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 220), 1.0))
    painter.drawEllipse(center, float(_RADIUS), float(_RADIUS))

    for tick in range(0, 360, 15):
        if tick % 90:
            length = 3.0
        else:
            length = 7.0

        painter.drawLine(_on_circle(center, tick, _RADIUS - length), _on_circle(center, tick, float(_RADIUS)))

    painter.setPen(QtGui.QPen(color.lighter(150), 2.0))
    painter.drawLine(center, _on_circle(center, shown, float(_RADIUS)))

    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(QtGui.QColor(255, 255, 255))
    painter.drawEllipse(center, 2.0, 2.0)


@_check_types.do
def _on_circle(center: QtCore.QPointF, degrees: float | int, radius: float) -> QtCore.QPointF:
    radians = math.radians(degrees)
    return QtCore.QPointF(center.x() + radius * math.cos(radians), center.y() - radius * math.sin(radians))


@_check_types.do
def _texture(width: int, height: int, pixels: bytes, textures: list) -> int:
    """A texture of *pixels* (RGBA, top row first), added to *textures* so that it is deleted after the draw."""
    texture = int(GL.glGenTextures(1))
    textures.append(texture)

    GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_NEAREST)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_NEAREST)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, width, height, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, pixels)

    return texture


@_check_types.do
def _quad(program: "_shaders.program.TextureProgram", texture: int, left: float, top: float, width: float, height: float) -> None:
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
    program.position = (float(left), 0.0, float(top + height / 2.0))
    program.scale = (float(width), 1.0, float(height))
    program.quad_size_px = (float(width), float(height))
    GL.glDrawArrays(GL.GL_TRIANGLES, 0, 6)
