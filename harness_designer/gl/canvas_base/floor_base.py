# © 2025-2026 Kevin G. Schlosser

"""
Base class of the canvas floors.
"""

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
    """
    Base class of the procedural floor or grid under a canvas.

    A subclass makes the buffers and draws them; this class keeps one vertex array
    per OpenGL context. ``__init__`` takes no program argument: :meth:`render`
    takes the canvas's :class:`~harness_designer.gl.shaders.ShaderProgram` and each
    subclass (the 3D floor or the schematic and peg-board grid) picks the one
    program it always wants (``.floor`` or ``.grid``).

    * canvas: The canvas the floor belongs to.
    * config: The ``floor`` section of the canvas's config.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_base.CanvasBase"):
        """
        Remember the canvas and its floor config; no buffers are made yet.

        :param canvas: The canvas the floor belongs to.
        :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`
        """

        self.canvas = canvas

        # a vertex array means something only in the context that made it, so there is one per context
        self._vaos: dict[int, int] = {}
        self._vbo = None

        self.config = canvas.config.floor

    # ─────────────────────────────────────────────────────────────────────────

    @_check_types.do
    def _initialize_grid(self) -> None:
        """
        Create the floor's GPU buffers. Subclasses must implement this.

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    # ─────────────────────────────────────────────────────────────────────────

    @_check_types.do
    def _describe_vertices(self) -> None:
        """
        Bind the buffers and set the attribute pointers of the bound vertex array.

        Subclasses must implement this.

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @_check_types.do
    def _vertex_array(self) -> int:
        """
        Get the vertex array for the current context.

        It is made the first time that context draws the floor, as a vertex array only
        means something in the context that made it.

        :returns: Vertex array id.
        :rtype: int
        """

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
        """
        Drop every vertex array because the buffers are going away.

        Only the current context's array can be deleted here; the others are just
        forgotten.
        """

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

        Subclasses must implement this.

        :param flag: Whether to have a floor.
        :type flag: bool

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    # ─────────────────────────────────────────────────────────────────────────

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the floor. Subclasses must implement this.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError
