# © 2025-2026 Kevin G. Schlosser

"""
The 3D view of a generic object whose geometry is supplied by its owner.

See :class:`Generic`.
"""

from typing import TYPE_CHECKING, Union as _Union

# from ...widgets.context_menus import RotateMenu, MirrorMenu
from ...geometry import point as _point
from ...geometry import angle as _angle
from . import base_3d as _base_3d
from ...gl import vbo as _vbo
from ...gl import materials as _materials
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import generic as _generic
    from ...gl.canvas_3d import focal_target as _focal_target


class Generic(_base_3d.Base3D):
    """
    A 3D view built from ready-made geometry, with no database row.

    The catch-all for things without dedicated geometry handling: the owner
    passes in the mesh, angle, position, scale and material, and everything else
    (drawing, picking, updates) is inherited from
    :class:`~harness_designer.objects.objects_3d.base_3d.Base3D`.
    """

    parent: "_generic.Generic" = None

    @_check_types.do
    def __init__(self, parent: _Union["_generic.Generic", "_focal_target.FocalTarget"], vbo: _vbo.PooledVBOHandler | None,
                 angle: _angle.Angle, position: _point.Point, scale: _point.Point,
                 material: _materials.GLMaterial):
        """
        Build the view inside the 3D editor's GL context.

        :param parent: The wrapper object this view belongs to.
        :type parent: :class:`~harness_designer.objects.generic.Generic` |
                      :class:`~harness_designer.gl.canvas_3d.focal_target.FocalTarget`

        :param vbo: Pooled vertex buffer holding the mesh, or ``None`` for nothing to
                    draw.
        :type vbo: :class:`~harness_designer.gl.vbo.PooledVBOHandler` | None

        :param angle: Orientation of the object.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`

        :param position: World position of the object.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param scale: Scale applied to the mesh along each axis.
        :type scale: :class:`~harness_designer.geometry.point.Point`

        :param material: Material the mesh is drawn with.
        :type material: :class:`~harness_designer.gl.materials.GLMaterial`
        """

        with parent.mainframe.editor3d.context:
            super().__init__(parent, None, vbo, angle, position, scale, material)

