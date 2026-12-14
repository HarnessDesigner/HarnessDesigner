# © 2025-2026 Kevin G. Schlosser

"""
Mouse handling of the 3D view.
"""

from typing import TYPE_CHECKING

from ..canvas_base import mouse_handler_base as _mouse_handler_base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import objects as _objects
    from ...objects.objects_3d import base_3d as _base_3d


class MouseHandler(_mouse_handler_base.MouseHandlerBase):
    """
    The shared mouse handler, working on the objects' 3D views.
    """

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_3d.Base3D":
        """
        Get the 3D view of an object.

        :param obj: The object.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`

        :returns: ``obj.obj3d``.
        :rtype: :class:`~harness_designer.objects.objects_3d.base_3d.Base3D`
        """

        return obj.obj3d
