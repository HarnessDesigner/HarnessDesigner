# © 2025-2026 Kevin G. Schlosser

"""
The five squares on a selected symbol or box: one in each corner, which resizes,
and one in the middle, which moves.

Each is centred on its corner, so part of it lies outside the object; the canvas
asks the selected object for its handles before it picks anything else.
"""

from typing import TYPE_CHECKING

from PySide6 import QtCore

from ...geometry import point as _point
from ...geometry import angle as _angle
from ...gl import materials as _materials
from ...shapes import rectangle as _rectangle
from ... import color as _color
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl import shaders as _shaders


# side of a drawn square, and of the larger square that takes a click
SIZE = 0.375
PICK = 1.5

# index of the middle handle; 0 to 3 are the corners
MIDDLE = 4

# above everything else in a housing
HEIGHT = 2.0


@_check_types.do
def corners(box: tuple[float, float, float, float]) -> list[tuple[float, float]]:
    """
    The corners of a box, in handle order.

    Corner ``i`` is opposite corner ``(i + 2) % 4``.

    :param box: Lowest x, lowest z, highest x, highest z.
    :type box: tuple[float, float, float, float]

    :returns: x, z of each corner.
    :rtype: list[tuple[float, float]]
    """

    min_x, min_z, max_x, max_z = box
    return [(min_x, min_z), (max_x, min_z), (max_x, max_z), (min_x, max_z)]


@_check_types.do
def centres(box: tuple[float, float, float, float]) -> list[tuple[float, float]]:
    """
    The middle of each handle: the four corners, then the middle of the box.

    :param box: Lowest x, lowest z, highest x, highest z.
    :type box: tuple[float, float, float, float]

    :returns: x, z of the five handles.
    :rtype: list[tuple[float, float]]
    """

    min_x, min_z, max_x, max_z = box

    result = corners(box)
    result.append(((min_x + max_x) / 2.0, (min_z + max_z) / 2.0))
    return result


@_check_types.do
def at(x: float, z: float, box: tuple[float, float, float, float]) -> int | None:
    """
    The handle under a position, the nearest one where they overlap on a small object.

    :param x: X coordinate.
    :type x: float

    :param z: Z coordinate.
    :type z: float

    :param box: Bounds of the object the handles are on.
    :type box: tuple[float, float, float, float]

    :returns: 0 to 3 for a corner, :data:`MIDDLE`, or ``None``.
    :rtype: int | None
    """

    half = PICK / 2.0

    nearest = None
    best = 0.0

    for index, (hx, hz) in enumerate(centres(box)):
        if abs(x - hx) <= half and abs(z - hz) <= half:
            distance = (x - hx) ** 2 + (z - hz) ** 2

            if nearest is None or distance < best:
                nearest, best = index, distance

    return nearest


@_check_types.do
def edge_cursor(out_x: float, out_z: float) -> QtCore.Qt.CursorShape:
    """
    The resize arrows for an edge or corner, from the way it faces.

    :param out_x: X of the outward direction, +x being right.
    :type out_x: float

    :param out_z: Z of the outward direction, +z being down.
    :type out_z: float

    :returns: Left/right, up/down or one of the two diagonals.
    :rtype: :class:`~PySide6.QtCore.Qt.CursorShape`
    """

    # both well away from zero: a corner
    if abs(out_x) > 0.5 and abs(out_z) > 0.5:
        if out_x * out_z > 0.0:
            return QtCore.Qt.CursorShape.SizeFDiagCursor

        return QtCore.Qt.CursorShape.SizeBDiagCursor

    if abs(out_x) > abs(out_z):
        return QtCore.Qt.CursorShape.SizeHorCursor

    return QtCore.Qt.CursorShape.SizeVerCursor


@_check_types.do
def cursor(handle: int | None) -> QtCore.Qt.CursorShape:
    """
    The pointer over a handle: resize arrows on a corner, move arrows elsewhere.

    :param handle: What :func:`at` returned.
    :type handle: int | None

    :returns: The pointer.
    :rtype: :class:`~PySide6.QtCore.Qt.CursorShape`
    """

    if handle is None or handle == MIDDLE:
        return QtCore.Qt.CursorShape.SizeAllCursor

    # top left and bottom right share a diagonal
    if handle in (0, 2):
        return QtCore.Qt.CursorShape.SizeFDiagCursor

    return QtCore.Qt.CursorShape.SizeBDiagCursor


@_check_types.do
def render(shaders: "_shaders.ShaderProgram", box: tuple[float, float, float, float]) -> None:
    """
    Draw the five handles as small black squares.

    :param shaders: The canvas's shader programs.
    :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`

    :param box: Bounds of the object the handles are on.
    :type box: tuple[float, float, float, float]
    """

    render_at(shaders, centres(box))


@_check_types.do
def render_at(shaders: "_shaders.ShaderProgram", places: list[tuple[float, float]]) -> None:
    """
    Draw a small black square at each place.

    :param shaders: The canvas's compiled shader programs.
    :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`

    :param places: x, z of each square.
    :type places: list[tuple[float, float]]
    """

    vbo = _rectangle.create_vbo()
    angle = _angle.Angle()

    with shaders.faces:
        _materials.Generic(_color.Color(0, 0, 0, 255)).set(shaders.faces)

        for x, z in places:
            vbo.render(shaders.faces, _point.Point(x, HEIGHT, z), angle, _point.Point(SIZE, 1.0, SIZE), False)
