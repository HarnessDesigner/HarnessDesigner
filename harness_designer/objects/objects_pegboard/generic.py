# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a generic object, which is never drawn.
"""

from typing import TYPE_CHECKING, Union as _Union

from . import base_pegboard as _base_pegboard
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from .. import generic as _generic
    from ...gl.canvas_3d import focal_target as _focal_target


class Generic(_base_pegboard.BasePegboard):
    """
    Peg board view of a generic object with no rendering presence.
    """

    _parent: "_generic.Generic" = None

    @_check_types.do
    def __init__(self, parent: _Union["_generic.Generic", "_focal_target.FocalTarget"]):
        """
        Build the placeholder view with no database row or geometry.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.generic.Generic` | :class:`~harness_designer.gl.canvas_3d.focal_target.FocalTarget`
        """

        super().__init__(parent, None, None, None,
                         None, None, None)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw nothing.

        :param shaders: Shader program, not used.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        pass
