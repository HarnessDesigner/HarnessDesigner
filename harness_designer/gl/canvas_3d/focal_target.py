# © 2025-2026 Kevin G. Schlosser

"""
The marker at the 3D camera's focal point.
"""

from typing import TYPE_CHECKING

from ...objects.objects_3d import generic as _generic_3d
from ...objects.objects_schematic import generic as _generic_schematic
from ...objects.objects_pegboard import generic as _generic_pegboard
from ...objects import ObjectBase as _ObjectBase
from ...gl import materials as _materials
from ...geometry import angle as _angle
from ...geometry import point as _point
from ... import color as _color
from ... import config as _config
from ...shapes import sphere as _sphere
from ... import check_types as _check_types

if TYPE_CHECKING:
    from . import canvas as _canvas


Config = _config.Config.editor_3d


class FocalTarget(_ObjectBase):
    """
    The camera's look-at point as a real scene object.

    It subclasses
    :class:`~harness_designer.objects.object_base.ObjectBase` directly (not
    ``objects.generic.Generic``) and builds its own view object for each of the
    three views.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas"):
        """
        Create the object and its three views.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas.Canvas`
        """

        # Subclasses _ObjectBase directly (not objects.generic.Generic --
        # that class's own __init__ unconditionally builds a placeholder
        # objects_3d.generic.Generic(self) with no vbo/angle/position/
        # scale/material, which that class requires with no defaults, so
        # it can never actually succeed as written). Same shape as
        # objects.housing.Housing: real mainframe + no db_obj, then this
        # class builds its own real objschematic/obj3d/objpegboard.
        super().__init__(canvas.mainframe, None)

        self.canvas = canvas
        self.objschematic = FocalTarget2D(self)
        self.obj3d = FocalTarget3D(self)
        self.objpegboard = FocalTargetPeg(self)


class FocalTargetPeg(_generic_pegboard.Generic):
    """
    Peg-board view of the focal target; it draws nothing.
    """

    pass


class FocalTarget2D(_generic_schematic.Generic):
    """
    Schematic view of the focal target; it draws nothing.
    """

    pass


class FocalTarget3D(_generic_3d.Generic):
    """
    The sphere drawn at the camera's focal point.

    Its pick priority is negative, so it can never be picked.
    """

    _pick_priority = -1

    @_check_types.do
    def __init__(self, parent: FocalTarget):
        """
        Create the sphere, placed on the camera's focal position point.

        The camera's own point is used as the position, so the sphere follows it.
        Color and radius come from the ``focal_target`` config.

        :param parent: The focal target facade.
        :type parent: :class:`FocalTarget`
        """

        self.canvas = parent.canvas

        color = _color.Color(*parent.canvas.config.focal_target.color)

        material = _materials.Metallic(color)
        angle = _angle.Angle()
        radius = Config.focal_target.radius

        scale = _point.Point(radius, radius, radius)
        position = parent.canvas.camera.focal_position
        vbo = _sphere.create_vbo()

        super().__init__(parent, vbo, angle, position, scale, material)
