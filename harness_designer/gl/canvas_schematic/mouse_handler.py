# © 2025-2026 Kevin G. Schlosser

"""
Mouse handling for the Schematic Editor canvas.
"""

from typing import TYPE_CHECKING

from ..canvas_base import mouse_handler_base as _mouse_handler_base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import objects as _objects
    from ...objects.objectsvar import base_var as _base_var


class MouseHandler(_mouse_handler_base.MouseHandlerBase):
    """
    Schematic version of the shared mouse handler.

    Only selects which view of an object is picked and dragged.
    """

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_var.BaseVar":
        """
        Get the view of an object that mouse interaction works on.

        :param obj: Project object.
        :type obj: :class:`~harness_designer.objects.ObjectBase`

        :returns: The object's schematic view.
        :rtype: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`
        """

        return obj.objschematic
