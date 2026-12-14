# © 2025-2026 Kevin G. Schlosser

"""
The 3D view's floor.
"""

from typing import TYPE_CHECKING

from OpenGL import GL
import numpy as np
import ctypes

from ... import check_types as _check_types
from .. import vbo_lock as _vbo_lock
from .. canvas_base import floor_base as _floor_base

if TYPE_CHECKING:
    from . import canvas as _canvas
    from .. import shaders as _shaders


# ═══════════════════════════════════════════════════════════════════════════════
#  Geometry
# ═══════════════════════════════════════════════════════════════════════════════

@_check_types.do
def _build_floor_quad(floor_size: float, floor_height: float) -> tuple[np.ndarray, np.ndarray]:
    """
    Make the one quad that covers the whole floor.

    The fragment shader computes every visual detail (tiles, major lines, minor
    dashed lines) from world coordinates, so position is the only attribute.

    :param floor_size: Side length of the floor.
    :type floor_size: float

    :param floor_height: World Y of the floor.
    :type floor_height: float

    :returns: The 4 vertices (12 floats) and the 6 indices of two triangles.
    :rtype: tuple[numpy.ndarray, numpy.ndarray]
    """

    h = floor_size / 2.0
    y = float(floor_height)

    verts = np.array([
        -h, y, -h,   # front-left
        h, y, -h,   # front-right
        h, y, h,   # back-right
        -h, y, h,   # back-left
    ], dtype=np.float32)

    idx = np.array([0, 1, 2,  0, 2, 3], dtype=np.uint32)

    return verts, idx


# ═══════════════════════════════════════════════════════════════════════════════
#  Floor class
# ═══════════════════════════════════════════════════════════════════════════════

class Floor(_floor_base.FloorBase):
    """
    The procedural floor grid of the 3D view.

    Checkerboard tiles, major solid lines and minor dashed lines are all drawn by
    one fragment shader on a single large quad. This eliminates the
    orientation-dependent moire that occurs when thin geometry quads are
    rasterised at sub-pixel widths, because the shader computes every line
    analytically using screen-space derivatives (``fwidth``) instead of relying on
    the rasteriser to hit thin geometry.

    It always renders with the ``floor`` program of the
    :class:`~harness_designer.gl.shaders.ShaderProgram` handed to :meth:`render`.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas"):
        """
        Set up an empty floor; the buffers are made by :meth:`set`.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas.Canvas`
        """

        super().__init__(canvas)

        self._ebo = None
        self._n = None

    # ─────────────────────────────────────────────────────────────────────────

    @_check_types.do
    def _initialize_grid(self) -> tuple[int, int, int]:
        """
        Upload the floor quad's vertex and index buffers.

        :returns: ``(vertex buffer id, index buffer id, index count)``.
        :rtype: tuple[int, int, int]
        """

        verts, idx = _build_floor_quad(
            self.config.size, self.config.ground_height)

        vbo, ebo = GL.glGenBuffers(2)

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vbo)
        GL.glBufferData(
            GL.GL_ARRAY_BUFFER, verts.nbytes, verts, GL.GL_STATIC_DRAW)

        # the indices are uploaded through GL_ARRAY_BUFFER: GL_ELEMENT_ARRAY_BUFFER belongs to a vertex array
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, ebo)
        GL.glBufferData(
            GL.GL_ARRAY_BUFFER, idx.nbytes, idx, GL.GL_STATIC_DRAW)

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)

        return vbo, ebo, len(idx)

    @_check_types.do
    def _describe_vertices(self) -> None:
        """
        Bind the floor's buffers into the vertex array that is bound.
        """

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._vbo)
        GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, self._ebo)

        # Position only — stride = 3 floats × 4 bytes
        GL.glEnableVertexAttribArray(0)
        GL.glVertexAttribPointer(
            0, 3, GL.GL_FLOAT, GL.GL_FALSE, 3 * 4, ctypes.c_void_p(0))

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)

    # ─────────────────────────────────────────────────────────────────────────

    @_check_types.do
    def set(self, flag: bool) -> None:
        """
        Enable or disable the floor, rebuilding the GPU buffers as needed.

        :param flag: Whether to have a floor.
        :type flag: bool
        """

        with self.canvas.context, _vbo_lock.VBO_LOCK.write():
            if self._vbo is not None:
                self._forget_vertex_arrays()

                try:
                    GL.glDeleteBuffers(2, [self._vbo, self._ebo])
                except Exception:  # NOQA
                    pass

                self._vbo = None
                self._ebo = None
                self._n = None

            if flag:
                self._vbo, self._ebo, self._n = self._initialize_grid()

        self.canvas.Refresh(False)

    # ─────────────────────────────────────────────────────────────────────────

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the procedural floor.

        It takes two draws: the opaque fragments with depth writes, then the
        transparent ones without, so they blend without corrupting the depth buffer.

        :param shaders: The canvas's shader programs; ``floor`` is used.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        if not self.config.enable or self._vbo is None:
            return

        program = shaders.floor

        with self.canvas.context, _vbo_lock.VBO_LOCK.read(), program:
            if self._vbo is None:
                return

            vao = self._vertex_array()

            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glEnable(GL.GL_MULTISAMPLE)

            # MVP ─────────────────────────────────────────────────────────────────
            program.mvp = self.canvas.camera.clip

            # Grid dimensions ─────────────────────────────────────────────────────
            cfg = self.config.grid
            has_minor = 1 if cfg.enable else 0
            tile_size = cfg.size
            minor_sz = tile_size / (cfg.secondary_lines_per_tile + 1)

            program.tile_size = tile_size
            program.minor_spacing = minor_sz
            program.has_minor_grid = has_minor

            # Tile colours ────────────────────────────────────────────────────────
            program.color_a = cfg.primary_color
            program.color_b = cfg.secondary_color

            # Line colours ────────────────────────────────────────────────────────
            program.major_color = cfg.primary_line_color
            program.minor_color = cfg.secondary_line_color

            # Line widths ─────────────────────────────────────────────────────────
            program.major_width = cfg.primary_line_width
            program.minor_width = cfg.secondary_line_width

            # Dash parameters ─────────────────────────────────────────────────────
            program.stipple_pattern = int(cfg.secondary_line_pattern)
            program.stipple_phase = int(cfg.secondary_line_shift)

            # Pass 1 — opaque fragments only, depth writes enabled.
            # The shader discards any fragment whose final alpha < 0.999 so only
            # fully-opaque tiles and lines write to the depth buffer.
            GL.glDepthMask(GL.GL_TRUE)
            program.opaque_pass = 1
            GL.glBindVertexArray(vao)
            GL.glDrawElements(GL.GL_TRIANGLES, self._n, GL.GL_UNSIGNED_INT, None)
            GL.glBindVertexArray(0)

            # Pass 2 — transparent fragments only, depth writes disabled so they
            # blend correctly without corrupting the depth buffer.
            GL.glDepthMask(GL.GL_FALSE)
            program.opaque_pass = 0
            GL.glBindVertexArray(vao)
            GL.glDrawElements(GL.GL_TRIANGLES, self._n, GL.GL_UNSIGNED_INT, None)
            GL.glBindVertexArray(0)

            GL.glDepthMask(GL.GL_TRUE)
            GL.glDisable(GL.GL_MULTISAMPLE)
