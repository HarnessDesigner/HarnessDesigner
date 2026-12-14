# © 2025-2026 Kevin G. Schlosser

"""
Upload of the main scene light's uniforms.

The light's position comes from the canvas and its colours from the canvas's
``lighting`` configuration.
"""

from typing import TYPE_CHECKING

import numpy as np

from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import canvas_base as _canvas_base
    from .. import shaders as _shaders


class SceneLight:
    """
    Manages the main scene lighting uniforms.

    Always targets ``shaders.faces``.

    Public attributes:

    * canvas: The canvas whose light is uploaded.
    * config: The canvas's lighting configuration (ambient, diffuse and specular
              colours).
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_base.CanvasBase"):
        """
        Store the canvas and its lighting configuration.

        :param canvas: Canvas that is lit.
        :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`
        """

        self.canvas = canvas
        self.config = self.canvas.config.lighting

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:  # NOQA
        """
        Set the light uniforms in the faces shader.

        Reads the position and colours each time, so changes to either take effect
        on the next frame.

        :param shaders: Shader programs of the canvas being drawn.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        position = self.canvas.light_position
        ambient = np.array(self.config.ambient, dtype=np.float32)
        diffuse = np.array(self.config.diffuse, dtype=np.float32)
        specular = np.array(self.config.specular, dtype=np.float32)

        program = shaders.faces

        with program:
            program.light_position = position
            program.light_ambient = ambient
            program.light_diffuse = diffuse
            program.light_specular = specular
