"""
The wire side or terminal side surface of a cavity, as an object of its cavity.

A cavity has a face on the wire side of its housing and one on the terminal side:
pieces of the housing mesh, or a marker where the mesh has no face. Each cavity
view makes a :class:`CavitySurface` for each of the two when it is created and
keeps them. They are not canvas objects: they are not registered with the
mainframe or culled, their cavity and housing drive them.

A surface draws its own highlight on the housing and is picked by itself. It
gives :func:`harness_designer.gl.object_picker.find_object_in_list` what that reads
from a view object (``obb``, ``aabb``, ``hit_distance`` and ``_pick_priority``).
For picking it holds a solid: the face extruded a little along Z, away from the
housing, so that a ray reaches it just before the housing's mesh under it.

The mesh arrives from the housing, once it has matched its cavities to its model
(``Housing._build_overlay_vbos`` in ``objects_3d/housing.py``); until then a
surface has no boxes, is never picked and draws nothing.
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np
from OpenGL import GL

from ...gl import materials as _materials
from ...geometry import point as _point
from ...utils import mesh_surface as _mesh_surface
from ... import utils as _utils
from ... import color as _color
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import cavity as _cavity3d
    from . import housing as _housing3d
    from ...gl import vbo as _vbo
    from ...gl import shaders as _shaders


# how far the pick solid stands out from the surface along Z
_SURFACE_DEPTH = 0.01


@_check_types.do
def begin_overlay() -> None:
    """
    Set the GL state surfaces are drawn with: no depth writes, and a polygon offset
    that keeps a surface above the one under it. :func:`end_overlay` puts it back.
    """

    GL.glDepthMask(GL.GL_FALSE)
    GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
    GL.glPolygonOffset(-1.0, -1.0)


@_check_types.do
def end_overlay() -> None:
    """
    Undo :func:`begin_overlay`.
    """

    GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
    GL.glPolygonOffset(0.0, 0.0)
    GL.glDepthMask(GL.GL_TRUE)


class CavitySurface:
    """
    One side of one cavity.

    Public attributes:

    * cavity: The cavity view the surface belongs to.
    * z_direction: ``1.0`` when the surface faces out toward +Z, ``-1.0`` toward
      -Z.
    * color: RGBA the surface is drawn in unless :meth:`render` is given another.
    * is_marker: ``True`` when the side is a marker, which is always drawn.
    * obb: The eight corners of the solid's box in world space, ``None`` while the
      surface has no mesh.
    * aabb: Minimum and maximum corner of the box around ``obb``, or ``None``.
    """

    _pick_priority: int = 0

    @_check_types.do
    def __init__(self, cavity_3d: "_cavity3d.Cavity", z_direction: float,
                 color: tuple[float, float, float, float]):
        """
        Make an empty surface for one side of a cavity.

        :param cavity_3d: Cavity view the surface belongs to.
        :type cavity_3d: :class:`~harness_designer.objects.objects_3d.cavity.Cavity`

        :param z_direction: Way along the housing's Z axis that leads away from the
                            housing at this side, ``1.0`` or ``-1.0``. The pick
                            solid is extruded that way.
        :type z_direction: float

        :param color: RGBA, components from 0.0 to 1.0, to draw the surface in.
        :type color: tuple[float, float, float, float]
        """

        self.cavity = cavity_3d
        self.z_direction = z_direction
        self.color = color
        self.is_marker = False

        self._housing: _Union["_housing3d.Housing", None] = None
        self._vbo: _Union["_vbo.PooledVBOHandler", None] = None
        self._pick_vertices: _Union[np.ndarray, None] = None
        self._local_obb: _Union[np.ndarray, None] = None

        # the material of the colour drawn last, made again only when the colour changes
        self._material: _Union["_materials.Generic", None] = None
        self._material_color: _Union[tuple[float, float, float, float], None] = None

        self.obb: _Union[np.ndarray, None] = None
        self.aabb: _Union[tuple[np.ndarray, np.ndarray], None] = None

    @property
    @_check_types.do
    def has_mesh(self) -> bool:
        """
        Whether the housing has given this side a mesh.

        :type: bool
        """

        return self._vbo is not None

    @_check_types.do
    def set_mesh(self, housing_3d: "_housing3d.Housing",
                 vbo: _Union["_vbo.PooledVBOHandler", None], is_marker: bool) -> None:
        """
        Take this side's mesh, make its pick solid and boxes, and place them.

        :param housing_3d: Housing view the cavity is in; its transform places the
                           surface.
        :type housing_3d: :class:`~harness_designer.objects.objects_3d.housing.Housing`

        :param vbo: Buffer holding the surface in the housing's local space, shared
                    by every housing of the part; ``None`` when the side has no
                    geometry.
        :type vbo: :class:`~harness_designer.gl.vbo.PooledVBOHandler` | None

        :param is_marker: ``True`` when the side is a marker.
        :type is_marker: bool
        """

        if vbo is None:
            self.clear()
            return

        self._housing = housing_3d
        self._vbo = vbo
        self.is_marker = is_marker

        vertices = vbo.vertices.reshape(-1, 3)
        if self.z_direction > 0.0:
            outermost = float(vertices[:, 2].max())
        else:
            outermost = float(vertices[:, 2].min())

        self._pick_vertices = _mesh_surface.extrude_to_z(
            vertices, outermost + self.z_direction * _SURFACE_DEPTH)

        low = _point.Point(*[float(value) for value in self._pick_vertices.min(axis=0)])
        high = _point.Point(*[float(value) for value in self._pick_vertices.max(axis=0)])
        self._local_obb = _utils.compute_obb(low, high)

        self.place()

    @_check_types.do
    def clear(self) -> None:
        """
        Drop the mesh and boxes, leaving the surface as it was made.
        """

        self.is_marker = False
        self._housing = None
        self._vbo = None
        self._pick_vertices = None
        self._local_obb = None
        self.obb = None
        self.aabb = None

    @_check_types.do
    def place(self) -> None:
        """
        Move copies of the local box to where the housing is now.

        The housing calls this whenever its position, angle or scale changes. A
        surface with no mesh has nothing to place.
        """

        if self._local_obb is None:
            return

        corners = self._local_obb * self._housing.scale.as_numpy
        corners @= self._housing.angle
        corners += self._housing.position.as_numpy

        self.obb = corners
        self.aabb = (corners.min(axis=0), corners.max(axis=0))

    @_check_types.do
    def hit_distance(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> float:
        """
        Find how far along a ray the surface's solid is hit.

        The ray is moved into the housing's local space, so the solid is not
        transformed.

        :param ray_origin: Start of the ray in world space.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: Unit direction of the ray in world space.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: Distance to the nearest hit, or ``inf`` when the ray misses.
        :rtype: float
        """

        if self._pick_vertices is None:
            return float('inf')

        return self._housing._picker.hit_distance(  # NOQA
            ray_origin, ray_dir, self._pick_vertices)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram",
               color: tuple[float, float, float, float] | None = None) -> None:
        """
        Draw the surface on the housing, setting up and undoing the overlay state.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`

        :param color: RGBA to draw in instead of :attr:`color`, components from 0.0
                      to 1.0.
        :type color: tuple[float, float, float, float] | None
        """

        if self._vbo is None:
            return

        faces_program = shaders.faces

        with faces_program:
            begin_overlay()
            self.draw(faces_program, color)
            end_overlay()

    @_check_types.do
    def draw(self, faces_program: "_shaders.FacesProgram",
             color: tuple[float, float, float, float] | None = None) -> None:
        """
        Draw the surface while the faces program is bound and :func:`begin_overlay`
        is in effect, so a housing sets both once for all of its surfaces.

        The buffer holds the geometry in the housing's local space; only the colour
        and the housing's position, angle and scale are passed to the shader, as
        for the model. The pick solid is not drawn. A surface with no mesh draws
        nothing.

        :param faces_program: The bound faces program.
        :type faces_program: :class:`~harness_designer.gl.shaders.program.FacesProgram`

        :param color: RGBA to draw in instead of :attr:`color`, components from 0.0
                      to 1.0.
        :type color: tuple[float, float, float, float] | None
        """

        if self._vbo is None:
            return

        if color is None:
            color = self.color

        if color != self._material_color:
            self._material = _materials.Generic(_color.Color(*color))
            self._material_color = color

        self._material.set(faces_program)
        self._vbo.render(faces_program, self._housing.position, self._housing.angle,
                         self._housing.scale, False)
