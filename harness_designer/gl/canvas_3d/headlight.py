# © 2025-2026 Kevin G. Schlosser

"""
The camera mounted headlight of the 3D view.
"""

from typing import TYPE_CHECKING

import math
import numpy as np

from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import canvas as _canvas
    from .. import shaders as _shaders
    from ...geometry import point as _point


class Headlight:
    """
    A spotlight at the camera that points at the focal point.

    It always targets ``shaders.faces``, the program that has the headlight
    uniforms.

    * light_direction: Unit vector from the camera to the focal point.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas"):
        """
        Bind to the camera's two points so the direction follows every move.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas.Canvas`
        """

        self.canvas = canvas
        self.camera = canvas.camera
        self.config = self.canvas.config.headlight
        self.light_direction = [0.0, 0.0, 0.0]

        canvas.camera.position.bind(self.__update)
        canvas.camera.focal_position.bind(self.__update)

    @_check_types.do
    def __update(self, _: "_point.Point") -> None:
        """
        Recompute the light direction after the camera moved.

        :param _: The point that changed; ignored.
        :type _: :class:`~harness_designer.geometry.point.Point`
        """

        direction = self.canvas.camera.focal_position - self.canvas.camera.position
        magnitude = math.sqrt(sum(d ** 2 for d in direction))
        self.light_direction = [d / magnitude for d in direction]

    @_check_types.do
    def set(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Push the headlight uniforms onto the faces program.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        program = shaders.faces

        with self.canvas.context:
            with program:
                program.headlight_position = self.canvas.camera.position.as_numpy
                program.headlight_direction = self.light_direction
                program.headlight_diffuse = np.array(self.config.color, dtype=np.float32)
                program.headlight_diameter = math.radians(self.config.cutoff)
                program.headlight_enabled = self.config.enable

