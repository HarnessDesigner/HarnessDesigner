# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a wire service loop, an inert placeholder.
"""

from typing import TYPE_CHECKING

from . import base_schematic as _base_schematic
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from ...database.project_db import pjt_wire_service_loop as _pjt_wire_service_loop
    from .. import wire_service_loop as _wire_service_loop


class WireServiceLoop(_base_schematic.BaseSchematic):
    """
    Inert schematic view of a wire service loop.

    A service loop has no schematic drawing. The view exists so that the part
    has one in every editor.
    """

    _parent: "_wire_service_loop.WireServiceLoop" = None
    db_obj: "_pjt_wire_service_loop.PJTWireServiceLoop"

    @_check_types.do
    def __init__(self, parent: "_wire_service_loop.WireServiceLoop",
                 db_obj: "_pjt_wire_service_loop.PJTWireServiceLoop"):
        """
        Create the placeholder with no mesh, transform or material.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`

        :param db_obj: Project database row of the part.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire_service_loop.PJTWireServiceLoop`
        """

        super().__init__(parent, db_obj, None, None,
                         None, None, None)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw nothing: a wire service loop has no schematic presence.

        :param shaders: The canvas's compiled shader programs. Not used.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        pass
