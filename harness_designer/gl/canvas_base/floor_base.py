# © 2025-2026 Kevin G. Schlosser

from typing import TYPE_CHECKING

from OpenGL import GL
from PySide6 import QtGui

from ... import check_types as _check_types

if TYPE_CHECKING:
    from . import canvas_base as _canvas_base
    from .. import shaders as _shaders


# ═══════════════════════════════════════════════════════════════════════════════
#  Floor class
# ═══════════════════════════════════════════════════════════════════════════════

class FloorBase:
    """Procedural floor grid.

    Renders checkerboard tiles, major solid lines, and minor dashed lines
    entirely inside one fragment shader on a single large quad.

    This approach eliminates the orientation-dependent moiré that occurs
    when thin geometry quads are rasterised at sub-pixel widths, because
    the shader computes every line analytically using screen-space
    derivatives (fwidth) rather than relying on the rasteriser to hit
    thin geometry.

    __init__ takes no program argument. render() takes the `ShaderProgram()`
    singleton itself (handed down from the canvas) and each concrete
    subclass (3D `Floor` vs. schematic/pegboard `Floor`) picks out the one
    fixed program it always wants (`.floor` vs. `.grid`).
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_base.CanvasBase"):
        self.canvas = canvas

        # a vertex array means something only in the context that made it, so there is one per context
        self._vaos: dict[int, int] = {}
        self._vbo = None

        self.config = canvas.config.floor

    # ─────────────────────────────────────────────────────────────────────────

    @_check_types.do
    def _initialize_grid(self) -> None:
        raise NotImplementedError

    # ─────────────────────────────────────────────────────────────────────────

    @_check_types.do
    def _describe_vertices(self) -> None:
        """Bind the buffers and set the attribute pointers of the vertex array that is bound."""
        raise NotImplementedError

    @_check_types.do
    def _vertex_array(self) -> int:
        """The vertex array for the current context, made the first time that context draws the floor."""
        key = id(QtGui.QOpenGLContext.currentContext())

        if key not in self._vaos:
            vao = GL.glGenVertexArrays(1)
            GL.glBindVertexArray(vao)
            self._describe_vertices()
            GL.glBindVertexArray(0)
            self._vaos[key] = vao

        return self._vaos[key]

    @_check_types.do
    def _forget_vertex_arrays(self) -> None:
        """The buffers are going away. Only the current context's array can be deleted here; the others are dropped."""
        vao = self._vaos.get(id(QtGui.QOpenGLContext.currentContext()))

        if vao is not None:
            try:
                GL.glDeleteVertexArrays(1, [vao])
            except Exception:  # NOQA
                pass

        self._vaos.clear()

    # ─────────────────────────────────────────────────────────────────────────

    @_check_types.do
    def set(self, flag: bool) -> None:
        """
        Enable or disable the floor, rebuilding GPU resources as needed.
        """
        raise NotImplementedError

    # ─────────────────────────────────────────────────────────────────────────

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the procedural floor in a single pass.
        """
        raise NotImplementedError
