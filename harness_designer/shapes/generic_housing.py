# © 2025-2026 Kevin G. Schlosser

"""
A stand-in model for a housing that has none, stitched together from piece files.

The pieces in ``models/housing_pieces`` are binary STL files, one set for a
female housing and one for a male made to take it.  A piece sits about the
center of the cavity cell it belongs to, so building a housing is placing copies
of the pieces and joining them with numpy.  No CAD kernel is involved.

+Z is forward (the terminal side) and +Y is up.  Units are millimeters.
"""

import os
import numpy as np

from .. import check_types as _check_types


_PIECES_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', 'models', 'housing_pieces'))

# cavity pitch across and up
_PITCH_X = 5.0
_PITCH_Y = 5.5

# how far the outer pieces reach above the top row of cavity cells
_TOP_WALL_FEMALE = 0.8
_TOP_WALL_MALE = 2.5

# the height the clip and the latch piece files sit on
_CLIP_TOP = 9.05
_LATCH_TOP = 10.75

# the slice of a male's top wall that the latch piece takes the place of
_LATCH_HALF_WIDTH = 7.5
_LATCH_WALL = 1.5
_LATCH_DEPTH = 14.0

# 180 degrees about the Z axis
_HALF_TURN = (-1.0, -1.0, 1.0)

_STL_RECORD = np.dtype([('normal', '<f4', 3), ('corners', '<f4', (3, 3)),
                        ('attribute', '<u2')])


@_check_types.do
def cavity_grid(pins: int, rows: int) -> tuple[int, int, set]:
    """
    Lay a housing's terminals out in columns and rows of cavities.

    Rows fill from the top and a short row is centered.  There are never fewer
    than three columns, as the clip has nothing to sit on otherwise; places with
    no terminal get a blank.

    :param pins: Number of terminals the housing takes.
    :type pins: int

    :param rows: Number of rows the part records, ``0`` to have them chosen.
    :type rows: int

    :returns: The column count, the row count and the ``(column, row)`` places
              that hold a terminal.  Column 0 is at -X and row 0 is the bottom.
    :rtype: tuple[int, int, set]
    """

    if not rows:
        rows = _choose_rows(pins)

    per_row = -(-pins // rows)
    columns = max(3, per_row)
    places = set()

    for number in range(rows):
        count = min(per_row, pins - number * per_row)
        if count <= 0:
            continue

        spare = columns - count

        if spare % 2 and not count % 2:
            used = list(range(count // 2))
            used += list(range(columns - count // 2, columns))
        else:
            used = list(range(spare // 2, spare // 2 + count))

        places.update((column, rows - 1 - number) for column in used)

    return columns, rows, places


@_check_types.do
def _choose_rows(pins: int) -> int:
    """
    Pick a row count for a part that records none.

    Up to four terminals go in one row.  Above that the grid with the fewest
    blanks is taken, then the one closest to 1.6 columns per row.

    :param pins: Number of terminals the housing takes.
    :type pins: int

    :returns: The row count.
    :rtype: int
    """

    if pins <= 4:
        return 1

    shapes = []
    for rows in range(2, pins):
        columns = -(-pins // rows)

        if max(3, rows) <= columns <= 2.5 * rows:
            shapes.append((columns * rows - pins, abs(columns / rows - 1.6), rows))

    return min(shapes)[2]


@_check_types.do
def create(is_male: bool, pins: int, rows: int) -> tuple[np.ndarray, np.ndarray]:
    """
    Build the stand-in model of a housing.

    A female carries the latch clip on its top center.  A male is its mate: the
    same cavity grid mirrored left to right, a shroud that takes the female and
    a latch loop on top.

    :param is_male: ``True`` for a male housing, ``False`` for a female.
    :type is_male: bool

    :param pins: Number of terminals the housing takes.
    :type pins: int

    :param rows: Number of rows the part records, ``0`` to have them chosen.
    :type rows: int

    :returns: Vertex and triangle index arrays, as
              :func:`~harness_designer.resource_downloader.model_convert.load_model`
              gives them.
    :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
    """

    columns, rows, places = cavity_grid(pins, rows)

    if is_male:
        prefix = 'male'
        top_wall = _TOP_WALL_MALE
        places = {(columns - 1 - column, row) for column, row in places}
    else:
        prefix = 'female'
        top_wall = _TOP_WALL_FEMALE

    xs = (np.arange(columns) - (columns - 1) / 2.0) * _PITCH_X
    ys = (np.arange(rows) - (rows - 1) / 2.0) * _PITCH_Y

    cavity = _load(f'{prefix} cavity')
    blank = _load(f'{prefix} cavity blank')
    bottom_left = _load(f'{prefix} corner bottom left')
    bottom_right = _load(f'{prefix} corner bottom right')
    bottom = _load(f'{prefix} top bottom')
    side = _load(f'{prefix} side')
    side_one_row = _load(f'{prefix} side one row')

    placed = []
    for column in range(columns):
        for row in range(rows):
            if (column, row) in places:
                piece = cavity
            else:
                piece = blank

            placed.append(piece + (xs[column], ys[row], 0.0))

    # a half turn makes the top right corner from the bottom left one, the top
    # left from the bottom right, the top from the bottom and one side from the other
    placed.append(bottom_left + (xs[0], ys[0], 0.0))
    placed.append(bottom_left * _HALF_TURN + (xs[-1], ys[-1], 0.0))
    placed.append(bottom_right + (xs[-1], ys[0], 0.0))
    placed.append(bottom_right * _HALF_TURN + (xs[0], ys[-1], 0.0))

    for x in xs[1:-1]:
        placed.append(bottom + (x, ys[0], 0.0))
        placed.append(bottom * _HALF_TURN + (x, ys[-1], 0.0))

    # the corners reach the middle of the first and last row; two row sides fill
    # between them and an even row count leaves one row's height over
    row = 0
    while row + 2 <= rows - 1:
        placed.append(side + (xs[0], ys[row + 1], 0.0))
        placed.append(side * _HALF_TURN + (xs[-1], ys[row + 1], 0.0))
        row += 2

    if row < rows - 1:
        placed.append(side_one_row + (xs[0], ys[row], 0.0))
        placed.append(side_one_row * _HALF_TURN + (xs[-1], ys[row + 1], 0.0))

    mesh = np.concatenate(placed)
    top = ys[-1] + _PITCH_Y / 2.0 + top_wall

    if is_male:
        mesh = _cut_out(mesh, (-_LATCH_HALF_WIDTH, top - _LATCH_WALL, -_LATCH_DEPTH),
                        (_LATCH_HALF_WIDTH, top, 0.0))
        latch = _load('male latch') + (0.0, top - _LATCH_TOP, 0.0)

        return _indexed(_weld(np.concatenate([mesh, latch])))

    vertices, faces = _indexed(_weld(mesh))

    # the clip keeps its own vertices so none of its faces join the housing's
    clip = _load('female clip') + (0.0, top - _CLIP_TOP, 0.0)
    clip_vertices, clip_faces = _indexed(clip)

    return (np.concatenate([vertices, clip_vertices]),
            np.concatenate([faces, clip_faces + len(vertices)]))


@_check_types.do
def _load(name: str) -> np.ndarray:
    """
    Read one piece file.

    :param name: File name without the ``.stl`` extension.
    :type name: str

    :returns: The triangle corners, shaped ``(F, 3, 3)``.
    :rtype: :class:`numpy.ndarray`
    """

    path = os.path.join(_PIECES_PATH, f'{name}.stl')
    records = np.fromfile(path, dtype=_STL_RECORD, offset=84)

    return records['corners'].astype(np.float64)


@_check_types.do
def _split(polygon: list, axis: int, value: float) -> tuple[list, list] | None:
    """
    Split a flat polygon by a plane.

    :param polygon: Corners of the polygon in order.
    :type polygon: list

    :param axis: Axis the plane is square to: 0, 1 or 2.
    :type axis: int

    :param value: Where on that axis the plane is.
    :type value: float

    :returns: The parts below and above the plane, or ``None`` when the whole
              polygon lies on it.
    :rtype: tuple[list, list] | None
    """

    far = [corner[axis] - value for corner in polygon]

    if max(map(abs, far)) < 1e-6:
        return None

    below = []
    above = []

    for i, corner in enumerate(polygon):
        j = (i + 1) % len(polygon)

        if far[i] <= 1e-6:
            below.append(corner)

        if far[i] >= -1e-6:
            above.append(corner)

        if far[i] * far[j] < 0 and abs(far[i]) > 1e-6 and abs(far[j]) > 1e-6:
            crossing = corner + (polygon[j] - corner) * (far[i] / (far[i] - far[j]))
            below.append(crossing)
            above.append(crossing)

    return below, above


@_check_types.do
def _cut_out(triangles: np.ndarray, low: tuple, high: tuple) -> np.ndarray:
    """
    Remove whatever lies inside a box, including what lies on its faces.

    :param triangles: Triangle corners, shaped ``(F, 3, 3)``.
    :type triangles: :class:`numpy.ndarray`

    :param low: Smallest ``(x, y, z)`` corner of the box.
    :type low: tuple

    :param high: Largest ``(x, y, z)`` corner of the box.
    :type high: tuple

    :returns: The triangles that are left.
    :rtype: :class:`numpy.ndarray`
    """

    kept = []

    for triangle in triangles:
        if (triangle.max(0) < np.array(low) - 1e-6).any():
            kept.append(triangle)
            continue

        if (triangle.min(0) > np.array(high) + 1e-6).any():
            kept.append(triangle)
            continue

        inside = list(triangle)

        for axis in range(3):
            for value, keep_below in ((low[axis], True), (high[axis], False)):
                if len(inside) < 3:
                    break

                parts = _split(inside, axis, value)
                if parts is None:
                    continue

                if keep_below:
                    outside, inside = parts
                else:
                    inside, outside = parts

                for i in range(1, len(outside) - 1):
                    kept.append(np.array((outside[0], outside[i], outside[i + 1])))

    return np.array(kept)


@_check_types.do
def _weld(triangles: np.ndarray) -> np.ndarray:
    """
    Close the joints between pieces.

    A triangle is given a corner wherever a neighbor's corner touches one of its
    edges, so that every edge is shared by the two triangles beside it.

    :param triangles: Triangle corners, shaped ``(F, 3, 3)``.
    :type triangles: :class:`numpy.ndarray`

    :returns: The triangles with the joints closed.
    :rtype: :class:`numpy.ndarray`
    """

    while True:
        points, ids = _index_corners(triangles)

        count = {}
        for a, b, c in ids.tolist():
            for edge in ((a, b), (b, c), (c, a)):
                count[edge] = count.get(edge, 0) + 1

        # edges no neighbor runs back along
        loose = []
        for t, corners in enumerate(ids.tolist()):
            for k in range(3):
                a = corners[k]
                b = corners[(k + 1) % 3]
                if count[(a, b)] != count.get((b, a), 0):
                    loose.append((t, k))

        if not loose:
            return triangles

        ends = np.unique([ids[t, m % 3] for t, k in loose for m in (k, k + 1)])
        split = set()
        added = []

        for t, k in loose:
            if t in split:
                continue

            a = triangles[t, k]
            b = triangles[t, (k + 1) % 3]
            c = triangles[t, (k + 2) % 3]
            along = b - a

            position = (points[ends] - a) @ along / (along @ along)
            distance = np.linalg.norm(points[ends] - a - position[:, None] * along, axis=1)
            hit = (position > 1e-4) & (position < 1 - 1e-4) & (distance < 2e-3)

            if hit.any():
                chain = [a] + [a + along * v for v in np.sort(position[hit])] + [b]
                added.extend(np.array((p, q, c)) for p, q in zip(chain, chain[1:]))
                split.add(t)

        if not split:
            return triangles

        triangles = np.concatenate(
            [np.delete(triangles, list(split), axis=0), np.array(added)])


@_check_types.do
def _index_corners(triangles: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """
    Give corners that are in the same place the same number.

    :param triangles: Triangle corners, shaped ``(F, 3, 3)``.
    :type triangles: :class:`numpy.ndarray`

    :returns: The distinct points, and the three point numbers of each triangle.
    :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
    """

    points, ids = np.unique(np.round(triangles.reshape(-1, 3), 3), axis=0,
                            return_inverse=True)

    return points, ids.reshape(-1, 3)


@_check_types.do
def _indexed(triangles: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """
    Turn loose triangles into vertex and face arrays.

    A vertex is shared only by triangles that face the same way, so that smooth
    shading leaves the edges sharp. Triangles with two corners in one place have
    no area and are dropped.

    :param triangles: Triangle corners, shaped ``(F, 3, 3)``.
    :type triangles: :class:`numpy.ndarray`

    :returns: Vertex and triangle index arrays.
    :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
    """

    points, faces = _index_corners(triangles)

    flat = (faces[:, 0] == faces[:, 1]) | (faces[:, 1] == faces[:, 2])
    flat |= faces[:, 2] == faces[:, 0]
    faces = faces[~flat]

    a = points[faces[:, 0]]
    normals = np.cross(points[faces[:, 1]] - a, points[faces[:, 2]] - a)
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-9)

    # -0.0 and 0.0 have to count as the same direction
    normals = np.round(normals, 2) + 0.0

    corners = np.column_stack([faces.ravel(), np.repeat(normals, 3, axis=0)])
    corners, faces = np.unique(corners, axis=0, return_inverse=True)
    vertices = points[corners[:, 0].astype(np.int64)]

    return vertices.astype(np.float32), faces.reshape(-1, 3).astype(np.int32)
