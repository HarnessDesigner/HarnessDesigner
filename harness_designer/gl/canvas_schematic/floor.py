# © 2025-2026 Kevin G. Schlosser

"""Procedural top-down dot-grid floor for the schematic editor.

Renders entirely inside one fragment shader on a single quad, resized
every frame to exactly cover the current viewport. The dot grid is a
single power-of-2 tier (see :meth:`Floor._current_spacing`) rather than
a major/minor "nice value" (1, 5, 10, 50, ...) pair -- dropped after
visual testing showed the nice-value sequence's uneven jump ratios (5x
then 2x) read as an inconsistent, sometimes near-empty-looking grid, and
the two tiers weren't visually distinguishable enough to tell apart
anyway.
"""

from typing import TYPE_CHECKING

from OpenGL import GL
import numpy as np
import ctypes
import math

from ...geometry.decimal import Decimal as _d
from ..canvas_base import floor_base as _floor_base
from ... import check_types as _check_types
from .. import vbo_lock as _vbo_lock


if TYPE_CHECKING:
    from . import canvas as _canvas
    from .. import shaders as _shaders


# ═══════════════════════════════════════════════════════════════════════════════
#  Geometry
# ═══════════════════════════════════════════════════════════════════════════════
@_check_types.do
def _build_quad(left: float | _d, right: float | _d, bottom: float, top: float | _d) -> np.ndarray:
    """
    Build two triangles covering a world-space rectangle.

    :param left: Smallest horizontal coordinate.
    :type left: float | :class:`~harness_designer.geometry.decimal.Decimal`

    :param right: Largest horizontal coordinate.
    :type right: float | :class:`~harness_designer.geometry.decimal.Decimal`

    :param bottom: Smallest vertical coordinate.
    :type bottom: float

    :param top: Largest vertical coordinate.
    :type top: float | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Flat ``float32`` array of six 2D vertices.
    :rtype: numpy.ndarray
    """

    return np.array([
        float(left), float(bottom), float(right),
        float(bottom), float(right), float(top),
        float(left), float(bottom), float(right),
        float(top), float(left), float(top)], dtype=np.float32)

# ═══════════════════════════════════════════════════════════════════════════════
#  Floor class
# ═══════════════════════════════════════════════════════════════════════════════


class Floor(_floor_base.FloorBase):
    """
    Procedural top-down dot grid.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas"):
        """
        Create the floor with a placeholder grid spacing.

        :param canvas: Canvas the floor is drawn on.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas.Canvas`
        """

        super().__init__(canvas)

        self.grid_spacing = 1.0

    @_check_types.do
    def _initialize_grid(self) -> int:
        """
        Create the vertex buffer that holds the quad.

        The bounds put in it are placeholders; :meth:`render` replaces them.

        :returns: Name of the new GL buffer.
        :rtype: int
        """

        # placeholder bounds, updated every render()
        verts = _build_quad(-1.0, 1.0, -1.0, 1.0)

        vbo = GL.glGenBuffers(1)

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vbo)
        GL.glBufferData(GL.GL_ARRAY_BUFFER, verts.nbytes, verts, GL.GL_DYNAMIC_DRAW)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)

        return vbo

    @_check_types.do
    def _describe_vertices(self) -> None:
        """
        Set the attribute pointer of the bound vertex array to the quad buffer.
        """

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._vbo)
        GL.glEnableVertexAttribArray(0)
        GL.glVertexAttribPointer(0, 2, GL.GL_FLOAT, GL.GL_FALSE, 2 * 4, ctypes.c_void_p(0))
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)

    @_check_types.do
    def set(self, flag: bool) -> None:
        """
        Enable or disable the floor, rebuilding GPU resources as needed.

        :param flag: ``True`` to create the grid, ``False`` to remove it.
        :type flag: bool
        """

        with self.canvas.context, _vbo_lock.VBO_LOCK.write():
            if self._vbo is not None:
                self._forget_vertex_arrays()

                try:
                    GL.glDeleteBuffers(1, [self._vbo])
                except Exception:  # NOQA
                    pass

                self._vbo = None

            if flag:
                self._vbo = self._initialize_grid()

        self.canvas.Refresh(False)

    @_check_types.do
    def _current_spacing(self, world_per_pixel: float) -> float:
        """
        Get the world-space dot spacing for the current zoom.

        The spacing is ``2**n`` for whatever integer *n* (positive, negative or zero)
        keeps this tier's on-screen spacing within ``[target/2, target]`` (see the
        docstring of ``Config.floor.target_dot_pixel_spacing`` for the exact rule and
        why). It is unbounded in both directions, so zooming in past 1.0 keeps
        subdividing (0.5, 0.25, ...) the same way zooming out keeps doubling.

        The spacing that would put dots *exactly* at the target pixel spacing is
        found first; flooring its ``log2`` picks the largest power-of-2 tier at or
        below it, which is what keeps the current tier's on-screen size inside that
        half to full target window instead of jumping past it in either direction.

        :param world_per_pixel: World units covered by one screen pixel.
        :type world_per_pixel: float

        :returns: Dot spacing in world units, 1.0 if the zoom is not positive.
        :rtype: float
        """

        target_px = float(self.config.target_dot_pixel_spacing)
        raw = target_px * world_per_pixel

        if raw <= 0.0:
            return 1.0

        n = math.floor(math.log2(raw))
        return float(2.0 ** n)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the procedural floor in a single pass.

        The quad is resized to cover exactly the visible area, then drawn with the
        grid shader. Nothing is drawn if the floor is disabled or the canvas has no
        size.

        :param shaders: Shader programs of the canvas.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        if not self.config.enable or self._vbo is None:
            return

        program = shaders.grid

        size = self.canvas.size
        if size is None:
            return

        width, height = size
        if width == 0 or height == 0:
            return

        camera = self.canvas.camera

        # Same box the camera's own _set_view() just built (world_per_pixel
        # = distance / 1000.0, centered on focal_position.x/.z) -- read the
        # matrix it already computed rather than independently recomputing
        # a second, possibly-diverging copy of the same box.
        world_per_pixel = camera.distance / 1000.0
        half_width = (width / 2.0) * world_per_pixel
        half_height = (height / 2.0) * world_per_pixel

        focal_x, _, focal_z = camera.focal_position.as_float

        left = focal_x - half_width
        right = focal_x + half_width
        bottom = focal_z - half_height
        top = focal_z + half_height

        self.grid_spacing = self._current_spacing(world_per_pixel)

        with self.canvas.context, _vbo_lock.VBO_LOCK.read(), program:
            if self._vbo is None:
                return

            verts = _build_quad(left, right, bottom, top)

            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._vbo)
            GL.glBufferSubData(GL.GL_ARRAY_BUFFER, 0, verts.nbytes, verts)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)

            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)

            program.projection = camera.projection.T
            program.spacing = self.grid_spacing
            program.world_per_pixel = world_per_pixel
            program.dot_color = self.config.dot_color

            GL.glBindVertexArray(self._vertex_array())
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, 6)
            GL.glBindVertexArray(0)
