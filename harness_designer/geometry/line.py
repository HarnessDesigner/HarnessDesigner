# © 2025-2026 Kevin G. Schlosser

"""
Line primitives built from :class:`harness_designer.geometry.point.Point`.
"""

from typing import TYPE_CHECKING
from typing import Any, Union as _Union
from collections.abc import Iterable

import math
import numpy as np

from . import point as _point
from . import angle as _angle
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .angle import quaternion as _quaternion


ZERO_5 = 0.5


class Line:
    """
    A line segment between two :class:`~harness_designer.geometry.point.Point`
    objects.

    The line holds the two points themselves, not copies, so the in-place operators
    move the very points that were passed in. ``+``, ``-`` and ``*`` work on both
    endpoints, ``@`` rotates them, :meth:`length` gives the length and ``in`` tests
    whether a point lies on the segment.
    """

    @_check_types.do
    def __array_ufunc__(self, func: np.ufunc, _: str, inputs: _Union["_point.Point", "_angle.Angle", "Line", "_quaternion.Quaternion", np.ndarray, tuple, list, float, int, None], instance: _Union["_point.Point", "_angle.Angle", "Line", "_quaternion.Quaternion", np.ndarray, tuple, list, float, int, None],
                         **__: dict[str, Any]) -> _Union["Line", np.ndarray]:
        """
        Handle the NumPy ``matmul``, ``add`` and ``subtract`` ufuncs.

        When the second operand is an array the line's own points are changed to the
        result and the line is returned. Otherwise a plain NumPy result computed from
        :attr:`as_numpy` is returned.

        :param func: The ufunc being invoked.
        :type func: :class:`numpy.ufunc`

        :param _: Name of the ufunc method being used. Not used.
        :type _: str

        :param inputs: The ufunc's first input.
        :type inputs: :class:`~harness_designer.geometry.point.Point` | :class:`~harness_designer.geometry.angle.angle.Angle` | :class:`Line` | :class:`~harness_designer.geometry.angle.quaternion.Quaternion` | :class:`numpy.ndarray` | tuple | list | float | int | None

        :param instance: The ufunc's second input.
        :type instance: :class:`~harness_designer.geometry.point.Point` | :class:`~harness_designer.geometry.angle.angle.Angle` | :class:`Line` | :class:`~harness_designer.geometry.angle.quaternion.Quaternion` | :class:`numpy.ndarray` | tuple | list | float | int | None

        :param __: Keyword arguments of the ufunc call. Not used.
        :type __: dict[str, Any]

        :returns: This line, or the NumPy result.
        :rtype: :class:`Line` | :class:`numpy.ndarray`

        :raises RuntimeError: The ufunc is not one of the three handled.
        """

        if func == np.matmul:
            if isinstance(instance, np.ndarray):
                arr = self.as_numpy
                arr @= instance
                p1, p2 = [[float(str(item)) for item in row] for row in arr.tolist()]

                self._p1.x = p1[0]
                self._p1.y = p1[1]
                self._p1.z = p1[2]

                self._p2.x = p2[0]
                self._p2.y = p2[1]
                self._p2.z = p2[2]

                return self
            else:
                return inputs @ self.as_numpy

        if func == np.add:
            if isinstance(instance, np.ndarray):
                arr = self.as_numpy
                arr += instance
                p1, p2 = [[float(str(item)) for item in row] for row in arr.tolist()]

                self._p1.x = p1[0]
                self._p1.y = p1[1]
                self._p1.z = p1[2]

                self._p2.x = p2[0]
                self._p2.y = p2[1]
                self._p2.z = p2[2]
                return self
            else:
                return inputs + self.as_numpy

        if func == np.subtract:
            if isinstance(instance, np.ndarray):
                arr = self.as_numpy
                arr -= instance
                p1, p2 = [[float(str(item)) for item in row] for row in arr.tolist()]

                self._p1.x = p1[0]
                self._p1.y = p1[1]
                self._p1.z = p1[2]

                self._p2.x = p2[0]
                self._p2.y = p2[1]
                self._p2.z = p2[2]
                return self
            else:
                return inputs - self.as_numpy

        raise RuntimeError

    @_check_types.do
    def __init__(self, p1: _point.Point,
                 p2: _point.Point | None = None,
                 length: float | None = None,
                 angle: _angle.Angle | None = None):
        """
        Create a line segment.

        Either an end point is given, or it is built from a length along +Z rotated by an
        angle and moved to the start point.

        :param p1: Start point.
        :type p1: :class:`~harness_designer.geometry.point.Point`

        :param p2: End point. When omitted, ``length`` and ``angle`` are used to derive
                   it.
        :type p2: :class:`~harness_designer.geometry.point.Point` | None

        :param length: Length used when ``p2`` is not supplied.
        :type length: float | None

        :param angle: Rotation applied to the generated end point when ``p2`` is omitted.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle` | None

        :raises ValueError: ``p2`` is omitted without both ``length`` and ``angle``.
        """

        self._p1 = p1

        if p2 is None:
            if length is None or angle is None:
                raise ValueError('If an end point is not supplied then the '
                                 '"length", "x_angle", "y_angle" and "z_angle" '
                                 'parameters need to be supplied')

            p2 = _point.Point(0.0, 0.0, length)
            p2 @= angle
            p2 += p1

        self._p2 = p2

    @property
    @_check_types.do
    def as_numpy(self) -> np.ndarray:
        """
        The endpoints as a ``2 x 3`` float32 array.

        :returns: A new array, start point first.
        :rtype: :class:`numpy.ndarray`
        """

        p1 = self._p1.as_float
        p2 = self._p2.as_float

        return np.array([p1, p2], dtype=np.float32)

    @property
    @_check_types.do
    def as_float(self) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        """
        The endpoints as float tuples.

        :returns: Start and end coordinates.
        :rtype: tuple[tuple[float, float, float], tuple[float, float, float]]
        """

        p1 = self._p1.as_float
        p2 = self._p2.as_float

        return p1, p2

    @_check_types.do
    def copy(self) -> "Line":
        """
        Return a detached copy of the line.

        :returns: A line built from copies of :attr:`p1` and :attr:`p2`.
        :rtype: :class:`Line`
        """

        p1 = self._p1.copy()
        p2 = self._p2.copy()
        return Line(p1, p2)

    @property
    @_check_types.do
    def p1(self) -> _point.Point:
        """
        The start point (the point object itself).

        :returns: Start point of the line.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._p1

    @property
    @_check_types.do
    def p2(self) -> _point.Point:
        """
        The end point (the point object itself).

        :returns: End point of the line.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._p2

    @_check_types.do
    def __len__(self) -> int:
        """
        Return the segment length rounded to an integer.

        :returns: Length rounded to the nearest integer.
        :rtype: int
        """

        x = self._p2.x - self._p1.x
        y = self._p2.y - self._p1.y
        z = self._p2.z - self._p1.z
        res = math.sqrt(x * x + y * y + z * z)
        return int(round(res))

    @_check_types.do
    def length(self) -> float:
        """
        Return the length of the segment.

        :returns: Distance between :attr:`p1` and :attr:`p2`.
        :rtype: float
        """

        x = self._p2.x - self._p1.x
        y = self._p2.y - self._p1.y
        z = self._p2.z - self._p1.z

        return math.sqrt(x * x + y * y + z * z)

    @_check_types.do
    def get_angle(self, origin: _point.Point) -> _angle.Angle:
        """
        Return the line's direction as an angle, measured relative to a point.

        Copies of the endpoints are translated so that ``origin`` is at zero and the
        angle from the first to the second is returned. The line is not changed.

        :param origin: Point the endpoints are measured from.
        :type origin: :class:`~harness_designer.geometry.point.Point`

        :returns: Angle derived from the translated endpoints.
        :rtype: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        temp_p1 = self._p1.copy()
        temp_p2 = self._p2.copy()

        if origin == self._p1:
            temp_p2 -= temp_p1
            temp_p1 = _point.ZERO_POINT
        elif origin == self._p2:
            temp_p1 -= temp_p2
            temp_p2 = _point.ZERO_POINT
        else:
            temp_p1 -= origin
            temp_p2 -= origin

        return _angle.Angle.from_points(temp_p1, temp_p2)

    @_check_types.do
    def set_angle(self, angle: _angle.Angle, origin: _point.Point) -> None:
        """
        Rotate the line around a pivot, in place.

        When the pivot is one of the endpoints only the other end moves; otherwise both
        do. The points are moved by adding the difference, so they stay the same objects.

        :param angle: Rotation to apply.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`

        :param origin: Pivot of the rotation.
        :type origin: :class:`~harness_designer.geometry.point.Point`
        """

        if origin == self._p1:
            temp_p2 = self._p2.copy()
            temp_p2 -= origin
            temp_p2 @= angle
            temp_p2 += origin
            diff = temp_p2 - self._p2
            self._p2 += diff

        elif origin == self._p2:
            temp_p1 = self._p1.copy()
            temp_p1 -= origin
            temp_p1 @= angle
            temp_p1 += origin
            diff = temp_p1 - self._p1
            self._p1 += diff
        else:
            temp_p1 = self._p1.copy()
            temp_p2 = self._p2.copy()

            temp_p1 -= origin
            temp_p2 -= origin

            temp_p1 @= angle
            temp_p2 @= angle

            temp_p1 += origin
            temp_p2 += origin

            diff_p1 = temp_p1 - self._p1
            diff_p2 = temp_p2 - self._p2

            self._p1 += diff_p1
            self._p2 += diff_p2

    @_check_types.do
    def point_from_start(self, distance: float | int) -> _point.Point:
        """
        Return the point on the line at a distance from the start point.

        :param distance: Distance from :attr:`p1`.
        :type distance: float | int

        :returns: A new point at that distance.
        :rtype: :class:`~harness_designer.geometry.point.Point`

        :raises ValueError: The distance is longer than the segment.
        """

        # Convert points to numpy arrays
        p1 = self._p1.as_numpy
        p2 = self._p2.as_numpy

        # Compute the vector from p1 to p2
        vector = p2 - p1

        # Compute the total distance between p1 and p2
        total_distance = np.linalg.norm(vector)

        # Check if the specified distance is valid
        if distance > total_distance:
            raise ValueError("calculated point is not on the line")

        # Normalize the vector to get the unit direction vector
        unit_vector = vector / total_distance

        # Calculate the third point
        p3 = p1 + distance * unit_vector

        return _point.Point(p3[0], p3[1], p3[2])

    @_check_types.do
    def __isub__(self, other: _point.Point | np.ndarray) -> "Line":
        """
        Translate the line in place by subtracting an offset from both endpoints.

        :param other: Offset to subtract.
        :type other: :class:`~harness_designer.geometry.point.Point` | :class:`numpy.ndarray`

        :returns: This line.
        :rtype: :class:`Line`
        """

        self._p1 -= other
        self._p2 -= other

        return self

    @_check_types.do
    def __sub__(self, other: _point.Point | np.ndarray) -> "Line":
        """
        Return a copy of the line translated by subtracting an offset.

        :param other: Offset to subtract.
        :type other: :class:`~harness_designer.geometry.point.Point` | :class:`numpy.ndarray`

        :returns: A new line.
        :rtype: :class:`Line`
        """

        p1 = self._p1 - other
        p2 = self._p2 - other

        return Line(p1, p2)

    @_check_types.do
    def __iadd__(self, other: _point.Point | np.ndarray) -> "Line":
        """
        Translate the line in place by adding an offset to both endpoints.

        :param other: Offset to add.
        :type other: :class:`~harness_designer.geometry.point.Point` | :class:`numpy.ndarray`

        :returns: This line.
        :rtype: :class:`Line`
        """

        self._p1 += other
        self._p2 += other

        return self

    @_check_types.do
    def __add__(self, other: _point.Point | np.ndarray) -> "Line":
        """
        Return a copy of the line translated by adding an offset.

        :param other: Offset to add.
        :type other: :class:`~harness_designer.geometry.point.Point` | :class:`numpy.ndarray`

        :returns: A new line.
        :rtype: :class:`Line`
        """

        p1 = self._p1 + other
        p2 = self._p2 + other

        return Line(p1, p2)

    @_check_types.do
    def __imul__(self, other: _point.Point | np.ndarray) -> "Line":
        """
        Scale both endpoints component-wise, in place.

        :param other: Scale factors.
        :type other: :class:`~harness_designer.geometry.point.Point` | :class:`numpy.ndarray`

        :returns: This line.
        :rtype: :class:`Line`
        """

        self._p1 *= other
        self._p2 *= other

        return self

    @_check_types.do
    def __mul__(self, other: _point.Point | np.ndarray) -> "Line":
        """
        Return a component-wise scaled copy of the line.

        :param other: Scale factors.
        :type other: :class:`~harness_designer.geometry.point.Point` | :class:`numpy.ndarray`

        :returns: A new line.
        :rtype: :class:`Line`
        """

        p1 = self._p1 * other
        p2 = self._p2 * other

        return Line(p1, p2)

    @_check_types.do
    def __imatmul__(self, other: _angle.Angle | np.ndarray) -> "Line":
        """
        Rotate the line about the world origin, in place.

        :param other: Rotation to apply.
        :type other: :class:`~harness_designer.geometry.angle.angle.Angle` | :class:`numpy.ndarray`

        :returns: This line.
        :rtype: :class:`Line`
        """

        self._p1 @= other
        self._p2 @= other

        return self

    @_check_types.do
    def __matmul__(self, other: _angle.Angle | np.ndarray) -> "Line":
        """
        Return a copy of the line rotated about the world origin.

        :param other: Rotation to apply.
        :type other: :class:`~harness_designer.geometry.angle.angle.Angle` | :class:`numpy.ndarray`

        :returns: A new line.
        :rtype: :class:`Line`
        """

        p1 = self._p1 @ other
        p2 = self._p2 @ other

        return Line(p1, p2)

    @property
    @_check_types.do
    def center(self) -> _point.Point:
        """
        The midpoint of the segment.

        :returns: A new point halfway between :attr:`p1` and :attr:`p2`.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        x = (self._p1.x + self._p2.x) * ZERO_5
        y = (self._p1.y + self._p2.y) * ZERO_5
        z = (self._p1.z + self._p2.z) * ZERO_5
        return _point.Point(x, y, z)

    @_check_types.do
    def __iter__(self) -> Iterable[_point.Point]:
        """
        Iterate over the two endpoints.

        :returns: Iterator giving :attr:`p1` and then :attr:`p2`.
        :rtype: collections.abc.Iterable[:class:`~harness_designer.geometry.point.Point`]
        """

        return iter([self._p1, self._p2])

    @_check_types.do
    def get_rotated_line(self, angle: _angle.Angle, pivot: _point.Point | None) -> "Line":
        """
        Return a copy of the line rotated around a pivot.

        :param angle: Rotation to apply.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`

        :param pivot: Rotation origin. ``None`` means :attr:`center`.
        :type pivot: :class:`~harness_designer.geometry.point.Point` | None

        :returns: A new line.
        :rtype: :class:`Line`
        """

        if pivot is None:
            pivot = self.center

        p1 = self._p1.copy()
        p2 = self._p2.copy()

        p1 -= pivot
        p2 -= pivot
        p1 @= angle
        p2 @= angle
        p1 += pivot
        p2 += pivot

        return Line(p1, p2)

    @_check_types.do
    def get_parallel_line(
        self,
        offset: float,
        offset_dir: _point.Point | None = None,
        plane: str | None = 'x'
    ) -> "Line":

        """
        Return a line parallel to this one at a given offset.

        The offset direction is ``offset_dir`` normalised, or else the world axis named
        by ``plane``. When both endpoints are 2D the two arguments are ignored and the
        offset is along X.

        :param offset: Distance to move the line.
        :type offset: float

        :param offset_dir: Direction of the offset. A zero vector falls back to
                           ``plane``.
        :type offset_dir: :class:`~harness_designer.geometry.point.Point` | None

        :param plane: World axis, ``'x'``, ``'y'`` or ``'z'``, used when there is no
                      usable ``offset_dir``.
        :type plane: str | None

        :returns: A new line.
        :rtype: :class:`Line`

        :raises ValueError: Neither ``offset_dir`` nor ``plane`` is given, ``offset_dir``
                            is zero with no ``plane``, or ``plane`` is not a valid axis.
        """

        if self._p1.is2d and self._p2.is2d:
            offset_dir = None
            plane = 'x'
        else:
            if offset_dir is None and plane is None:
                raise ValueError("offset_dir or plane MUST be supplied")

        # Convert inputs to NumPy arrays
        p1 = self._p1.as_numpy
        p2 = self._p2.as_numpy

        # Determine offset direction
        if offset_dir is not None:
            offset_dir_np = offset_dir.as_numpy

            if np.linalg.norm(offset_dir_np) == 0:
                if plane is None:
                    raise ValueError("Offset direction vector must be non-zero.")

                offset_dir_np = None
            else:
                # Normalize the offset direction vector
                offset_dir_np = offset_dir_np / np.linalg.norm(offset_dir_np)
        else:
            offset_dir_np = None

        if offset_dir_np is None:
            # Set the offset direction based on the specified plane
            if plane == 'x':
                offset_dir_np = np.array([1, 0, 0], dtype=float)
            elif plane == 'y':
                offset_dir_np = np.array([0, 1, 0], dtype=float)
            elif plane == 'z':
                offset_dir_np = np.array([0, 0, 1], dtype=float)
            else:
                raise ValueError(f"Invalid plane specified: {plane}. "
                                 f"Valid options are 'x', 'y', or 'z'.")

        # Scale the offset direction by the given distance
        offset_vector = offset_dir_np * float(offset)

        # Compute the points on the parallel line
        p1 = p1 + offset_vector
        p2 = p2 + offset_vector

        p1 = _point.Point(p1[0], p1[1], p1[2])
        p2 = _point.Point(p2[0], p2[1], p2[2])

        return Line(p1, p2)

    @_check_types.do
    def __contains__(self, test_point: _point.Point) -> bool:
        """
        Test whether a point lies on the line segment.

        :param test_point: Point to test.
        :type test_point: :class:`~harness_designer.geometry.point.Point`

        :returns: ``True`` when the point is collinear with the segment and between its
                  ends, within a tolerance of ``1e-10``.
        :rtype: bool
        """

        p1 = self._p1.as_numpy
        p2 = self._p2.as_numpy

        tolerance = 1e-10  # NOQA

        # Vector from p1 to p2
        line_vec = p2 - p1

        # Vector from p1 to test_point
        point_vec = test_point.as_numpy - p1

        # Calculate cross product to check collinearity
        cross = np.cross(line_vec, point_vec)  # NOQA

        # If cross product magnitude is not zero, point is not on the line
        if np.linalg.norm(cross) > tolerance:
            return False

        # Check if point is within the segment bounds
        # Calculate dot products
        dot_product = np.dot(point_vec, line_vec)
        line_length_squared = np.dot(line_vec, line_vec)

        # Point is on segment if 0 <= dot_product <= line_length_squared
        return -tolerance <= dot_product <= line_length_squared + tolerance

    @_check_types.do
    def bow_midpoint(self, target_length: float) -> _point.Point | None:
        """
        Return a waypoint that lengthens this line into a two-segment bow.

        The waypoint sits on the perpendicular bisector, offset just far enough that the
        path ``p1 -> waypoint -> p2`` totals ``target_length``. It is used to add slack
        to a wire when its straight-line distance alone falls short of a length it has to
        match (see ``handlers.wire_slack``: the peg board's real length is locked to what
        the 3D view's real path comes out to, and the other way round when the peg board
        still has slack left after that).

        The waypoint is the apex of an isosceles triangle with this line as its base:
        both new segments are ``target_length / 2`` long, so the offset is
        ``sqrt((target_length / 2) ** 2 - (base / 2) ** 2)``. The perpendicular direction
        is ``cross(world_up, direction)``. World Y as up keeps the bow flat for a flat
        peg-board line (both ends share Y), with no separate flat and 3D cases. A line
        parallel to world Y, where that cross product is degenerate, falls back to world
        X.

        :param target_length: Total length the bowed path should have.
        :type target_length: float

        :returns: The waypoint, or ``None`` when ``target_length`` is not longer than the
                  straight line.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        base = self.length()
        if target_length <= base:
            return None

        half_target = target_length / 2.0
        h_squared = (half_target * half_target) - ((base / 2.0) * (base / 2.0))
        h = math.sqrt(max(h_squared, 0.0))

        p1 = self._p1.as_numpy
        p2 = self._p2.as_numpy

        direction = p2 - p1
        dn = float(np.linalg.norm(direction))
        if dn < 1e-9:
            direction = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        else:
            direction = direction / dn

        world_up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        perp = np.cross(world_up, direction)  # NOQA
        pn = float(np.linalg.norm(perp))

        if pn < 1e-6:
            # direction is parallel to world up -- cross product is
            # degenerate, fall back to world X.
            fallback = np.array([1.0, 0.0, 0.0], dtype=np.float32)
            perp = np.cross(fallback, direction)  # NOQA
            pn = float(np.linalg.norm(perp))

            if pn < 1e-6:
                fallback = np.array([0.0, 0.0, 1.0], dtype=np.float32)
                perp = np.cross(fallback, direction)  # NOQA
                pn = float(np.linalg.norm(perp))

        perp = perp / pn

        center = self.center
        offset = perp * h

        return _point.Point(
            float(center.x) + float(offset[0]),
            float(center.y) + float(offset[1]),
            float(center.z) + float(offset[2]))

    @_check_types.do
    def project_to_line(self, world_point: _point.Point) -> _point.Point:
        """
        Return the point of the segment closest to a world point.

        The projection is clamped to the segment. A zero-length line gives a copy of its
        start point.

        :param world_point: Point to project.
        :type world_point: :class:`~harness_designer.geometry.point.Point`

        :returns: A point on the segment.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        line_start = self._p1.as_numpy
        line_end = self._p2.as_numpy

        # Point.__sub__ always returns a Point, never a plain array -- doing
        # this subtraction against a Point (instead of its .as_numpy) would
        # poison every numpy call below (np.dot, np.clip) with a non-numeric
        # object dtype instead of float64.
        world_point_np = (
            world_point.as_numpy if isinstance(world_point, _point.Point)
            else np.asarray(world_point, dtype=np.float32))

        # Vector from line_start to line_end
        line_vec = line_end - line_start

        # Vector from line_start to world_point
        point_vec = world_point_np - line_start

        # Length squared of the line segment
        line_length_squared = np.dot(line_vec, line_vec)

        # Handle degenerate case where start and end are the same
        if line_length_squared == 0:
            return self._p1.copy()

        # Calculate the parameter t (0 to 1) along the line
        # This is the projection of point_vec onto line_vec
        t = np.dot(point_vec, line_vec) / line_length_squared

        # Clamp t to [0, 1] to stay within the line segment
        t = np.clip(t, 0.0, 1.0)

        # Calculate the projected point
        projected_point = line_start + t * line_vec
        projected_point = _point.Point(*[float(item) for item in projected_point])

        return projected_point
