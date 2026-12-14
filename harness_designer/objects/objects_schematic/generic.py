# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a generic object, an inert placeholder.
"""

from typing import TYPE_CHECKING, Union as _Union


# from ...widgets.context_menus import RotateMenu, MirrorMenu
from . import base_schematic as _base_schematic
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from .. import generic as _generic
    from ...gl.canvas_3d import focal_target as _focal_target


class Generic(_base_schematic.BaseSchematic):
    """
    Inert schematic view of an object that has no database row.

    It is used for scene helpers such as the camera focal target (``FocalTarget2D``
    subclasses it).
    """

    _parent: "_generic.Generic" = None

    @_check_types.do
    def __init__(self, parent: _Union["_generic.Generic", "_focal_target.FocalTarget"], ):
        """
        Create the placeholder with no mesh, transform or material.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.generic.Generic` |
                      :class:`~harness_designer.gl.canvas_3d.focal_target.FocalTarget`
        """

        super().__init__(parent, None, None, None,
                         None, None, None)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw nothing: a generic object has no schematic presence.

        :param shaders: The canvas's compiled shader programs. Not used.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        pass
