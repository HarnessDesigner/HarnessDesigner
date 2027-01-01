# © 2025-2026 Kevin G. Schlosser

"""
The set of shader programs that a canvas draws with.
"""

from . import program as _program
from ... import check_types as _check_types


class ShaderProgram:
    """
    One set of compiled and linked GL programs, owned by a single canvas.

    Each canvas constructs its own ``ShaderProgram`` from ``initializeGL`` (with
    its context current). A process-wide cache was replaced by this because it
    handed later canvases program ids that were only valid in whichever canvas's
    context compiled them first -- a cross-context ``GL_INVALID_OPERATION`` bug.
    (``app.py`` now sets ``AA_ShareOpenGLContexts``; one instance per canvas is
    still how it is built.)

    Public attributes:

    * grid: :class:`~harness_designer.gl.shaders.program.GridProgram`
    * faces: :class:`~harness_designer.gl.shaders.program.FacesProgram`
    * edges: :class:`~harness_designer.gl.shaders.program.EdgesProgram`
    * vertices: :class:`~harness_designer.gl.shaders.program.VerticesProgram`
    * floor: :class:`~harness_designer.gl.shaders.program.FloorProgram`
    * texture: :class:`~harness_designer.gl.shaders.program.TextureProgram`
    * box: :class:`~harness_designer.gl.shaders.program.BoxProgram`
    * ink: :class:`~harness_designer.gl.shaders.program.InkProgram`
    """

    @_check_types.do
    def __init__(self):
        """
        Compile and link all of the programs.

        A GL context must be current.

        :raises RuntimeError: A shader does not compile or a program does not link.
        """

        self.grid = _program.GridProgram()
        self.faces = _program.FacesProgram()
        self.edges = _program.EdgesProgram()
        self.vertices = _program.VerticesProgram()
        self.floor = _program.FloorProgram()
        self.texture = _program.TextureProgram()
        self.box = _program.BoxProgram()
        self.ink = _program.InkProgram()

    @_check_types.do
    def forget_sent(self) -> None:
        """
        Forget the values last sent to the object programs (see ``Program.forget_sent``).
        """

        self.faces.forget_sent()
        self.edges.forget_sent()
        self.vertices.forget_sent()
