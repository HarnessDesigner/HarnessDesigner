# © 2025-2026 Kevin G. Schlosser

"""
2D camera for the Schematic Editor.

Manages camera position, zoom and viewport transformations for the
orthographic top-down view. Zoom works through distance, like the 3D camera:
changing the distance between the camera and the focal plane.
"""

from typing import TYPE_CHECKING

import numpy as np

from ...geometry import point as _point
from ... import check_types as _check_types
from .. import events as _events
from .. import scene_gate as _scene_gate
from ..canvas_base import camera_base as _camera_base

if TYPE_CHECKING:
    from . import canvas as _canvas
    from ... import objects as _objects


# Default distance in "units" -- used both at construction and by Reset().
_DEFAULT_DISTANCE = 1000.0


class Camera(_camera_base.CameraBase):
    """
    Locked top-down orthographic camera of the Schematic Editor.

    Similar to the 3D camera but adapted to a 2D orthographic projection:

    * Focal position: Center point in world coordinates (what is looked at).
    * Distance: Height of the camera above the focal plane, which controls zoom.
    * Pan: Moves the focal position.
    * Zoom: Changes the distance (closer is more zoomed in, farther is more
            zoomed out).

    The view lies in the world X/Z plane.

    Public attributes:

    * is_top_down: Always ``True`` for this camera.
    """

    is_top_down: bool = True

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas"):
        """
        Create the camera with its zoom limits and default distance.

        :param canvas: Canvas this camera views.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas.Canvas`
        """

        super().__init__(canvas)

        # Distance limits (controls zoom range)
        self._min_distance = 10.0    # Max zoom in
        self._max_distance = 100000.0  # Max zoom out

        # position is the real cache (same attribute the 3D camera uses,
        # bound to _update_camera in CameraBase.__init__ -- mutating it
        # marks the camera dirty and schedules a repaint automatically, no
        # manual bookkeeping needed). For this permanently top-down-locked
        # camera, .y IS the distance (see the distance property below) and
        # .x/.z always mirror focal_position -- every method below that
        # pans writes the same delta to both position and focal_position
        # directly, rather than one point reactively watching the other
        # (which would fire the shared callback twice for one logical
        # change instead of once).
        with self._position:
            self._position.x = self._focal_position.x
            self._position.y = 300.0  # Default distance in "units"

        self._position.z = self._focal_position.z

    @_scene_gate.changes_canvas
    @_check_types.do
    def CenterOn(self, world_position: _point.Point) -> None:
        """
        Pan to bring a world position into view without changing zoom.

        Overrides ``CameraBase.CenterOn``. See the docstring of
        ``canvas_pegboard.camera.Camera.CenterOn`` for why the base version quietly
        changes zoom on this permanently top-down-locked camera (its distance/zoom is
        ``position.y`` directly, not a focal relative norm). Only X and Z are panned,
        exactly like every other panning method on this class.

        :param world_position: World position to center the view on.
        :type world_position: :class:`~harness_designer.geometry.point.Point`
        """

        move_x = world_position.x - self._focal_position.x
        move_z = world_position.z - self._focal_position.z

        with self._position:
            self._position.x += move_x
            self._position.z += move_z

        self._focal_position.x += move_x
        self._focal_position.z += move_z

        self._send_event(_events.EVT_GL_CAMERA_WALK)

    @property
    @_check_types.do
    def projection(self) -> np.ndarray | None:
        """
        The projection matrix last stored on the camera.

        :returns: The projection matrix, ``None`` before the first one is set.
        :rtype: numpy.ndarray | None
        """

        return self._projection

    @property
    @_check_types.do
    def focal_position(self) -> _point.Point:
        """
        The focal position (what the camera is looking at).

        :returns: The live focal position point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._focal_position

    @property
    @_check_types.do
    def distance(self) -> float:
        """
        Camera distance from the focal plane.

        Identical to ``position.y`` for this permanently top-down-locked camera.

        :returns: The distance in world units.
        :rtype: float
        """

        return float(self._position.y)

    @distance.setter
    @_check_types.do
    def distance(self, value: float) -> None:
        """
        Set the camera distance, clamped to the minimum and maximum.

        This is a single-axis write, so no batching is needed and it fires
        immediately. ``focal_position.y`` is not touched here.

        :param value: New distance in world units.
        :type value: float
        """

        self._position.y = max(self._min_distance, min(self._max_distance, float(value)))

    @_scene_gate.changes_canvas
    @_check_types.do
    def Dolly(self, delta: float) -> None:
        """
        Zoom by changing the distance between the camera and the focal plane.

        Similar to the 3D camera's zoom: a positive *delta* zooms in (decreases the
        distance), a negative one zooms out. The :attr:`distance` setter clamps the
        result and marks the camera dirty, which schedules a repaint.

        :param delta: Signed amount subtracted from the distance.
        :type delta: float
        """

        # Apply delta to distance (positive delta = zoom in = decrease distance)
        # Use sensitivity to control how much distance changes per delta unit

        # Calculate new distance (negative delta to zoom in, like 3D camera)
        # -- the setter clamps and updates position.y, which marks the
        # camera dirty and schedules a repaint on its own.
        self.distance = self.distance - delta

        self._send_event(_events.EVT_GL_CAMERA_DOLLY)

    @_scene_gate.changes_canvas
    @_check_types.do
    def Zoom(self, delta: float, *_) -> None:
        """
        Zoom in or out for a mouse wheel tick.

        The wheel dispatch in ``mouse_handler_base.py`` calls ``camera.Zoom()`` for
        every canvas type. Without this override ``CameraBase.Zoom()`` would run: it
        moves ``focal_position`` along ``forward`` inside the free 3D camera's own
        hardcoded ``[0.1, 500]`` 3D distance clamp, which has nothing to do with this
        camera's ``[_min_distance, _max_distance]`` range (backed by ``position.y``,
        not ``focal_distance``, see :attr:`distance`). Driving ``focal_distance`` down
        toward that unrelated clamp's near-zero floor is what leaves the ``forward``
        vector normalization in ``_calculate_camera`` degenerate (NaN) after a few
        zoom-in ticks. :meth:`Dolly` already implements the distance based zoom, so
        it is reused.

        :param delta: Amount subtracted from the distance; positive zooms in.
        :type delta: float

        :param _: Extra positional arguments, ignored.
        """

        self.distance = self.distance - delta

        self._send_event(_events.EVT_GL_CAMERA_ZOOM)

    @_scene_gate.changes_canvas
    @_check_types.do
    def zoom_at_point(self, screen_pos: _point.Point, delta: float) -> None:
        """
        Zoom in or out while keeping the point under the cursor fixed.

        *delta* is the already sensitivity-scaled step, the same convention every
        other camera move method takes (``Dolly``, :meth:`Zoom`): the caller (the
        wheel dispatch in ``gl/canvas_base/mouse_handler_base.py``) applies
        ``config.input.zoom.sensitivity`` itself.

        This method used to read ``self.canvas.config.zoom.sensitivity`` itself,
        which both applied the sensitivity twice and was the wrong path:
        ``canvas.config`` is the whole editor config, which has no ``zoom`` of its
        own (that lives under ``canvas.config.input.zoom``), so it raised
        ``AttributeError: zoom`` the moment it was actually called.

        :param screen_pos: Cursor position in canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`

        :param delta: Amount subtracted from the distance; positive zooms in.
        :type delta: float
        """

        # Get world position before zoom
        world_pos_before = self.screen_to_world(screen_pos)

        self.distance = self.distance - delta

        # Get world position after zoom
        world_pos_after = self.screen_to_world(screen_pos)

        # Adjust focal position (and mirror position.x/z to match) to keep
        # the point under cursor fixed.
        # NOTE: intentionally NOT reusing the `delta` name here -- `delta` is
        # annotated `float` on the function signature, and Cython statically
        # types it as a C double from that annotation; reassigning it to a
        # Point (as this used to do) compiles fine under plain Python
        # (dynamic typing) but raises "must be real number, not Point" once
        # compiled, because Cython tries to coerce the Point into the
        # double-typed slot. Keep numeric and Point-typed values in
        # separate variables to avoid this class of bug.
        #
        # focal_delta.y is always 0.0 -- screen_to_world always returns
        # y=0.0 -- so adding it to position leaves position.y (the
        # distance just set above) untouched.
        focal_delta = world_pos_before - world_pos_after

        with self._position:
            self._position += focal_delta

        self._focal_position += focal_delta

        self._send_event(_events.EVT_GL_CAMERA_ZOOM)

    @_check_types.do
    def screen_to_world(self, screen_pos: _point.Point) -> _point.Point:
        """
        Convert screen coordinates to world coordinates.

        World ``+Z`` is toward the bottom of the screen for this locked top-down
        view. The world origin is returned while the canvas has no size.

        :param screen_pos: Position in canvas pixels, origin in the upper left.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: World position with ``y`` set to 0.0.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        size = self.canvas.size

        if size is None:
            return _point.Point(0.0, 0.0, 0.0)

        width, height = size

        # Screen center
        center_x = width / 2.0
        center_y = height / 2.0

        # Offset from center in pixels
        offset_x = screen_pos.x - center_x
        offset_y = center_y - screen_pos.y  # Invert Y (screen Y goes down, world Y goes up)

        # Convert to world units based on distance
        world_per_pixel = self._position.y / 1000.0

        # World coordinates -- world_y lands in the returned Point's .z
        # (schematic-plane vertical axis, matching position2d/position_pegboard).
        # Subtracted (not added) -- this locked top-down camera renders
        # -Z toward screen-up/+Z toward screen-down (see canvas.py's own
        # _set_view), the opposite of offset_y's own screen-up-is-positive
        # sense, so mouse-up has to map to -Z. Confirmed 2026-09-11 (Kevin).
        world_x = self._focal_position.x + (offset_x * world_per_pixel)
        world_y = self._focal_position.z - (offset_y * world_per_pixel)

        return _point.Point(world_x, 0.0, world_y)

    @_check_types.do
    def world_to_screen(self, world_pos: _point.Point) -> _point.Point:
        """
        Convert world coordinates to screen coordinates.

        The inverse of :meth:`screen_to_world`. ``(0, 0)`` is returned while the
        canvas has no size.

        :param world_pos: Position in world coordinates; X and Z are used.
        :type world_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: Position in canvas pixels, truncated to whole numbers.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        size = self.canvas.size

        if size is None:
            return _point.Point(0, 0)

        width, height = size

        offset = world_pos - self._focal_position

        # Convert to pixels based on distance
        pixels_per_world = 1000.0 / self._position.y

        # Screen coordinates -- added (not subtracted) for the same reason
        # as screen_to_world's own world_y: +Z renders toward screen-
        # bottom here, not screen-top.
        screen_x = (width / 2.0) + (offset.x * pixels_per_world)
        screen_y = (height / 2.0) + (offset.z * pixels_per_world)

        return _point.Point(int(screen_x), int(screen_y))

    @_check_types.do
    def zoom_to_fit(self, objects: list["_objects.ObjectBase"]) -> None:
        """
        Pan and zoom so that all of the given objects are in view.

        The combined bounds of the objects' schematic views are centered and 10%
        padding is added around them. The camera is reset when no objects are given
        or none of them has bounds. Nothing changes while the canvas has no size.

        :param objects: Objects to fit; only those with an ``objschematic`` view that
                        reports bounds are counted.
        :type objects: list[:class:`~harness_designer.objects.ObjectBase`]
        """

        if not objects:
            self.Reset()
            return

        # Calculate bounding box of all objects
        min_x = float('inf')
        min_y = float('inf')
        max_x = float('-inf')
        max_y = float('-inf')

        for obj in objects:
            schematic = obj.objschematic
            if schematic is not None:
                bounds = schematic.get_bounds()
                if bounds is not None:
                    min_x = min(min_x, bounds[0])
                    min_y = min(min_y, bounds[1])
                    max_x = max(max_x, bounds[2])
                    max_y = max(max_y, bounds[3])

        if min_x == float('inf'):
            self.Reset()
            return

        # Calculate center and required distance
        center_x = (min_x + max_x) / 2.0
        center_y = (min_y + max_y) / 2.0
        width_obj = max_x - min_x
        height_obj = max_y - min_y

        size = self.canvas.size
        if size:
            canvas_width, canvas_height = size

            # Calculate required distance to fit objects
            # Distance needed for width
            distance_for_width = (width_obj * 1000.0 / canvas_width) if width_obj > 0 else 1000.0
            # Distance needed for height
            distance_for_height = (height_obj * 1000.0 / canvas_height) if height_obj > 0 else 1000.0

            # Use the larger distance to fit both dimensions, then add padding
            required_distance = max(distance_for_width, distance_for_height) * 1.1  # 10% padding

            focal_delta = _point.Point(center_x, 0.0, center_y) - self._focal_position

            with self._position:
                self._position += focal_delta
                self._position.y = max(self._min_distance, min(self._max_distance, required_distance))

            self._focal_position += focal_delta

        self._send_event(_events.EVT_GL_CAMERA_ZOOM)
