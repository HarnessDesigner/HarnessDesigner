# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a transition, an inert placeholder.
"""

from typing import TYPE_CHECKING

from . import base_schematic as _base_schematic
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from ...database.project_db import pjt_transition as _pjt_transition
    from .. import transition as _transition


class Transition(_base_schematic.BaseSchematic):
    """
    Inert schematic view of a transition.

    A transition has no schematic drawing. The view exists so that the part
    has one in every editor.
    """

    _parent: "_transition.Transition" = None
    db_obj: "_pjt_transition.PJTTransition"

    @_check_types.do
    def __init__(self, parent: "_transition.Transition",
                 db_obj: "_pjt_transition.PJTTransition"):
        """
        Create the placeholder with no mesh, transform or material.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.transition.Transition`

        :param db_obj: Project database row of the part.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_transition.PJTTransition`
        """

        super().__init__(parent, db_obj, None, None,
                         None, None, None)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw nothing: a transition has no schematic presence.

        :param shaders: The canvas's compiled shader programs. Not used.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        pass
