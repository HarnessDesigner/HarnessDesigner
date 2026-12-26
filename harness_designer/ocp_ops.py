# © 2025-2026 Kevin G. Schlosser

"""
Central home for every function that touches OCP directly.

This is the *only* module allowed to ``import OCP`` (or any ``OCP.*``
submodule) at the top level. Every OCP-driven operation the application
needs lives here as one function, wrapped in
:func:`~harness_designer.ocp_threadworker.ocp_thread` so it always runs
on the single dedicated OCP-access thread regardless of which thread
calls it. (``resource_downloader/model_convert.py`` and ``exporter/exporter.py``
still import OCP themselves.)

Each public function's boundary is plain Python/numpy in, plain
Python/numpy out -- none of them hand a live OCP object back to the
caller. That's deliberate: an OCP object handed back to caller code would
be a live invitation for some other thread to touch it directly later,
which is exactly what the single-thread restriction exists to prevent
(see the module docstring on ``ocp_threadworker`` for the "NOTE" about
this). If a caller needs a follow-up operation performed on a shape
produced here, that operation gets its own ``@ocp_thread`` function in
this file, not a raw shape passed back out. For the same reason a public
function never calls another public function (it would wait on the very
thread it is running on); shared work lives in the ``_`` helpers.

Written against the OCCT 8.0 bindings (OCP 8.0.0.0): a ``TopoDS``
downcast is ``TopoDS.Face(shape)``, the collection classes live in
``OCP.collections`` and the font string class is
``OCP.NCollection.NCollection_String``.
"""

from typing import NamedTuple

import enum
import gc
import math
import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_BooleanOperation, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_Transform,
    BRepBuilderAPI_Transformed,
)
from OCP.BRepLib import BRepLib
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
from OCP.BRepPrimAPI import (
    BRepPrimAPI_MakeBox,
    BRepPrimAPI_MakeCylinder,
    BRepPrimAPI_MakePrism,
    BRepPrimAPI_MakeSphere,
)
from OCP.collections import HArray1_gp_Pnt, IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher, List_TopoDS_Shape
from OCP.Font import (
    Font_FontMgr,
    Font_FA_Regular,
    Font_FA_Bold,
    Font_FA_Italic,
    Font_FA_BoldItalic,
)
from OCP.GC import GC_MakeArcOfCircle
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.Geom import Geom_CylindricalSurface
from OCP.Geom2d import Geom2d_Line, Geom2d_TrimmedCurve
from OCP.GeomAPI import GeomAPI_Interpolate
from OCP.GeomFill import GeomFill_Frenet
from OCP.gp import (
    gp_Ax1,
    gp_Ax2,
    gp_Ax3,
    gp_Circ,
    gp_Dir,
    gp_Dir2d,
    gp_Intrinsic_XYZ,
    gp_Pnt,
    gp_Pnt2d,
    gp_Quaternion,
    gp_Trsf,
    gp_Vec,
)
from OCP.Graphic3d import (
    Graphic3d_HTA_LEFT,
    Graphic3d_HTA_CENTER,
    Graphic3d_HTA_RIGHT,
    Graphic3d_VTA_BOTTOM,
    Graphic3d_VTA_CENTER,
    Graphic3d_VTA_TOP,
    Graphic3d_VTA_TOPFIRSTLINE,
)
from OCP.NCollection import NCollection_String
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.StdPrs import StdPrs_BRepFont, StdPrs_BRepTextBuilder
from OCP.TCollection import TCollection_AsciiString
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp, TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Edge, TopoDS_Face, TopoDS_Shape, TopoDS_Wire

from .ocp_threadworker import ocp_thread as _ocp_thread
from . import check_types as _check_types


class FontStyle(enum.Enum):
    """
    Font styles.

    The values are stored in the database (``pjt_notes.style``),
    so they must not be renumbered.
    """

    REGULAR = 1
    BOLD = 2
    ITALIC = 3
    BOLDITALIC = 4


class TextAlign(enum.Enum):
    """
    Text alignments.

    The values are stored in the database (``pjt_notes.h_align``), so they must
    not be renumbered.
    """

    BOTTOM = 1
    CENTER = 2
    LEFT = 3
    RIGHT = 4
    TOP = 5
    TOPFIRSTLINE = 6


class TransitionBulb(NamedTuple):
    """
    One transition branch's bulb, in the transition's own local space.

    A cylinder plus the sphere(s) capping it, in plain numbers only, see
    :func:`build_transition_bulbs_mesh`.

    Fields:

    * ``diameter``: Diameter of the cylinder and of the cap spheres.
    * ``length``: Length of the cylinder.
    * ``angle``: Branch euler angle in degrees (intrinsic XYZ), which turns the
                 cylinder away from +X.
    * ``origin``: Centre of the cylinder's starting end.
    * ``near_center``: Centre of the cap sphere at the starting end, or ``None``
                       for no sphere there.
    * ``far_center``: Centre of the cap sphere at the far end.
    """

    diameter: float
    length: float
    angle: tuple[float, float, float]
    origin: tuple[float, float, float]
    near_center: tuple[float, float, float] | None
    far_center: tuple[float, float, float]


_FONT_STYLE = {
    FontStyle.REGULAR: Font_FA_Regular,
    FontStyle.BOLD: Font_FA_Bold,
    FontStyle.ITALIC: Font_FA_Italic,
    FontStyle.BOLDITALIC: Font_FA_BoldItalic,
}

_HORIZ_ALIGN = {
    TextAlign.LEFT: Graphic3d_HTA_LEFT,
    TextAlign.CENTER: Graphic3d_HTA_CENTER,
    TextAlign.RIGHT: Graphic3d_HTA_RIGHT,
}

_VERT_ALIGN = {
    TextAlign.BOTTOM: Graphic3d_VTA_BOTTOM,
    TextAlign.CENTER: Graphic3d_VTA_CENTER,
    TextAlign.TOP: Graphic3d_VTA_TOP,
    TextAlign.TOPFIRSTLINE: Graphic3d_VTA_TOPFIRSTLINE,
}

_ORIGIN = (0.0, 0.0, 0.0)
_X_AXIS = (1.0, 0.0, 0.0)
_Y_AXIS = (0.0, 1.0, 0.0)
_Z_AXIS = (0.0, 0.0, 1.0)

# Fuzzy value of the unions that join separately built solids: faces that
# only miss each other by rounding error still merge.
_FUSE_TOLERANCE = 1e-6

# A wire stripe repeats every turn, so a long one is made of copies of one
# swept piece this many to a turn (see build_helix_stripe_mesh).
_STRIPE_PIECES_PER_TURN = 4

# How the service loop is assembled from a lead-in cylinder, one turn of
# helix and a lead-out cylinder. Shared by the body and its stripe, which
# have to land in exactly the same places. Hand fitted: the offsets are
# fractions of the loop's diameter.
_LOOP_TILT_X_DEG = 90.0
_LOOP_TILT_Y_DEG = 9.35
_LEAD_OUT_OFFSET_X = 1.133
_LEAD_OUT_OFFSET_Y = -0.0195
_LEAD_OUT_OFFSET_Z = -0.15

# Every placement of a loop piece also turns it by this many degrees about
# one axis. The shape on screen includes these turns.
_LOOP_PLACEMENT_DEG = 1.0

# Number of stations sampled along the loop for the stripe's twist guide.
_LOOP_GUIDE_SAMPLES = 40

# (font_name, style, size) -> StdPrs_BRepFont. Only ever touched from the
# OCP access thread (every read/write happens inside an @ocp_thread
# function), so this needs no lock of its own -- the single-thread
# restriction that ocp_threadworker enforces already serializes access
# to it for free. NOT safe to read from anywhere else; if a future
# per-style-parallel path gets built, it needs its own dedicated pool,
# not this cache.
_font_cache: dict[tuple[str, FontStyle, float], StdPrs_BRepFont] = {}


@_check_types.do
def _get_font(name: str, style: FontStyle, font_size: float) -> StdPrs_BRepFont:
    """
    Return the OCCT font for a name, style and size, cached.

    The size is built into the OCCT font object, so it is part of the cache key.
    Only call it on the OCP thread.

    :param name: System font family name.
    :type name: str

    :param style: Font style.
    :type style: :class:`FontStyle`

    :param font_size: Font size in model units.
    :type font_size: float

    :returns: The font object.
    :rtype: :class:`~OCP.StdPrs.StdPrs_BRepFont`
    """

    key = (name, style, float(font_size))
    font_i = _font_cache.get(key)
    if font_i is not None:
        return font_i

    aspect = _FONT_STYLE[style]
    mgr = Font_FontMgr.GetInstance_s()
    font_t = mgr.FindFont(TCollection_AsciiString(name), aspect)

    font_i = StdPrs_BRepFont(
        NCollection_String(font_t.FontName().ToCString()),  # NOQA
                           aspect, float(font_size))  # NOQA

    _font_cache[key] = font_i

    return font_i


# -- transforms ---------------------------------------------------------------

@_check_types.do
def _euler(angles: tuple[float, float, float]) -> gp_Trsf:
    """
    Build a rotation about the world origin from euler angles.

    :param angles: Intrinsic XYZ euler angles in degrees.
    :type angles: tuple[float, float, float]

    :returns: The rotation.
    :rtype: :class:`~OCP.gp.gp_Trsf`
    """

    quaternion = gp_Quaternion()
    quaternion.SetEulerAngles(gp_Intrinsic_XYZ, math.radians(angles[0]),  # NOQA
                              math.radians(angles[1]), math.radians(angles[2]))

    trsf = gp_Trsf()
    trsf.SetRotation(quaternion)
    return trsf


@_check_types.do
def _placement(position: tuple[float, float, float],
               angles: tuple[float, float, float] = _ORIGIN) -> gp_Trsf:

    """
    Build a transform that turns about the origin and then moves.

    :param position: Translation applied after the rotation.
    :type position: tuple[float, float, float]

    :param angles: Intrinsic XYZ euler angles in degrees, see :func:`_euler`.
    :type angles: tuple[float, float, float]

    :returns: The transform.
    :rtype: :class:`~OCP.gp.gp_Trsf`
    """

    trsf = _euler(angles)
    trsf.SetTranslationPart(gp_Vec(*position))
    return trsf


@_check_types.do
def _rotation(axis: tuple[float, float, float], degrees: float) -> gp_Trsf:
    """
    Build a rotation about an axis through the origin.

    :param axis: Direction of the axis.
    :type axis: tuple[float, float, float]

    :param degrees: Angle of rotation in degrees.
    :type degrees: float

    :returns: The rotation.
    :rtype: :class:`~OCP.gp.gp_Trsf`
    """

    trsf = gp_Trsf()
    trsf.SetRotation(gp_Ax1(gp_Pnt(*_ORIGIN), gp_Dir(*axis)),
                     math.radians(degrees))  # NOQA
    return trsf


@_check_types.do
def _branch_plane(
    origin: tuple[float, float, float],
    angles: tuple[float, float, float] | None = None
) -> gp_Trsf:

    """
    Build the local to world transform of a plane whose normal is +X.

    Anything built along +Z at the origin ends up along the plane's normal.

    :param origin: Origin of the plane.
    :type origin: tuple[float, float, float]

    :param angles: Euler angles in degrees that turn the plane's own axes, or
                   ``None`` to leave them.
    :type angles: tuple[float, float, float] | None

    :returns: The transform.
    :rtype: :class:`~OCP.gp.gp_Trsf`
    """

    point = gp_Pnt(*origin)
    z_dir = gp_Dir(*_X_AXIS)
    x_dir = gp_Ax3(point, z_dir).XDirection()

    if angles is not None:
        turn = _euler(angles)
        z_dir = z_dir.Transformed(turn)
        x_dir = x_dir.Transformed(turn)

    trsf = gp_Trsf()
    trsf.SetTransformation(gp_Ax3(point, z_dir, x_dir))
    trsf.Invert()

    return trsf


@_check_types.do
def _moved(shape: TopoDS_Shape, trsf: gp_Trsf) -> TopoDS_Shape:
    """
    Relocate a shape. The geometry itself is shared.

    :param shape: Shape to move.
    :type shape: :class:`~OCP.TopoDS.TopoDS_Shape`

    :param trsf: Transform to apply.
    :type trsf: :class:`~OCP.gp.gp_Trsf`

    :returns: The relocated shape.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`
    """

    return shape.Moved(TopLoc_Location(trsf))


@_check_types.do
def _transformed(shape: TopoDS_Shape, trsf: gp_Trsf) -> TopoDS_Shape:
    """
    Copy a shape with a transform applied to its geometry.

    :param shape: Shape to copy.
    :type shape: :class:`~OCP.TopoDS.TopoDS_Shape`

    :param trsf: Transform to apply.
    :type trsf: :class:`~OCP.gp.gp_Trsf`

    :returns: The transformed copy.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`
    """

    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


# -- solids, faces and curves -------------------------------------------------

@_check_types.do
def _cylinder(radius: float, height: float,
              base_z: float = 0.0) -> TopoDS_Shape:

    """
    Make a cylinder along +Z.

    :param radius: Radius.
    :type radius: float

    :param height: Length along Z.
    :type height: float

    :param base_z: Z of the centre of the base, which is on the Z axis.
    :type base_z: float

    :returns: The cylinder solid.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`
    """

    axes = gp_Ax2(gp_Pnt(0.0, 0.0, base_z),  # NOQA
                  gp_Dir(*_Z_AXIS), gp_Dir(*_X_AXIS))

    return BRepPrimAPI_MakeCylinder(axes, radius, height).Shape()  # NOQA


@_check_types.do
def _sphere(radius: float) -> TopoDS_Shape:
    """
    Make a sphere centred on the origin.

    :param radius: Radius.
    :type radius: float

    :returns: The sphere solid.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`
    """

    axes = gp_Ax2(gp_Pnt(*_ORIGIN), gp_Dir(*_Z_AXIS), gp_Dir(*_X_AXIS))

    return BRepPrimAPI_MakeSphere(axes, radius).Shape()  # NOQA


@_check_types.do
def _centered_box(size: tuple[float, float, float]) -> TopoDS_Shape:
    """
    Make a box centred on the origin.

    :param size: Size along X, Y and Z.
    :type size: tuple[float, float, float]

    :returns: The box solid.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`
    """

    corner = gp_Pnt(-size[0] / 2.0, -size[1] / 2.0, -size[2] / 2.0)  # NOQA
    axes = gp_Ax2(corner, gp_Dir(*_Z_AXIS), gp_Dir(*_X_AXIS))

    return BRepPrimAPI_MakeBox(axes, size[0], size[1], size[2]).Shape()  # NOQA


@_check_types.do
def _line(start: tuple[float, float, float],
          end: tuple[float, float, float]) -> TopoDS_Edge:

    """
    Make a straight edge between two points.

    :param start: Start point.
    :type start: tuple[float, float, float]

    :param end: End point.
    :type end: tuple[float, float, float]

    :returns: The edge.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Edge`
    """

    return BRepBuilderAPI_MakeEdge(gp_Pnt(*start), gp_Pnt(*end)).Edge()


@_check_types.do
def _tangent_arc(start: tuple[float, float, float],
                 tangent: tuple[float, float, float],
                 end: tuple[float, float, float]) -> TopoDS_Edge:

    """
    Make a circular arc that leaves its start along a given tangent.

    :param start: Start point.
    :type start: tuple[float, float, float]

    :param tangent: Direction of the arc at the start.
    :type tangent: tuple[float, float, float]

    :param end: End point.
    :type end: tuple[float, float, float]

    :returns: The edge.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Edge`
    """

    curve = GC_MakeArcOfCircle(
        gp_Pnt(*start), gp_Vec(*tangent), gp_Pnt(*end)).Value()

    return BRepBuilderAPI_MakeEdge(curve).Edge()


@_check_types.do
def _wire(*edges: TopoDS_Edge) -> TopoDS_Wire:
    """
    Join connected edges, given in order, into one wire.

    :param edges: Edges in the order they connect.
    :type edges: :class:`~OCP.TopoDS.TopoDS_Edge`

    :returns: The wire.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Wire`
    """

    builder = BRepBuilderAPI_MakeWire()
    for edge in edges:
        builder.Add(edge)

    return builder.Wire()


@_check_types.do
def _polygon_face(*points: tuple[float, float]) -> TopoDS_Face:
    """
    Make a flat face on the XY plane bounded by a closed polygon.

    :param points: ``(x, y)`` corners in order; the polygon is closed for you.
    :type points: tuple[float, float]

    :returns: The face.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Face`
    """

    builder = BRepBuilderAPI_MakePolygon()
    for x, y in points:
        builder.Add(gp_Pnt(x, y, 0.0))  # NOQA

    builder.Close()
    return BRepBuilderAPI_MakeFace(builder.Wire()).Face()


@_check_types.do
def _circle(radius: float) -> gp_Circ:
    """
    Make a circle on the XY plane.

    It starts on +X and runs counter-clockwise.

    :param radius: Radius.
    :type radius: float

    :returns: The circle.
    :rtype: :class:`~OCP.gp.gp_Circ`
    """

    return gp_Circ(gp_Ax2(gp_Pnt(*_ORIGIN), gp_Dir(*_Z_AXIS),   # NOQA
                          gp_Dir(*_X_AXIS)), radius)  # NOQA


@_check_types.do
def _stripe_section(inner_radius: float, thickness: float,
                    arc_angle: float) -> TopoDS_Wire:

    """
    Make the cross-section of a twist stripe on the XY plane.

    It is the slice of a ring from ``inner_radius`` to
    ``inner_radius + thickness`` that starts on +X and spans ``arc_angle``
    counter-clockwise.

    :param inner_radius: Inner radius of the slice.
    :type inner_radius: float

    :param thickness: Radial thickness of the slice.
    :type thickness: float

    :param arc_angle: Angular width in radians.
    :type arc_angle: float

    :returns: The closed outline.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Wire`
    """

    outer_radius = inner_radius + thickness
    cos_end = math.cos(arc_angle)
    sin_end = math.sin(arc_angle)

    inner_arc = BRepBuilderAPI_MakeEdge(
        _circle(inner_radius), 0.0, arc_angle).Edge()

    far_side = _line(
        (inner_radius * cos_end, inner_radius * sin_end, 0.0),
        (outer_radius * cos_end, outer_radius * sin_end, 0.0))

    outer_arc = BRepBuilderAPI_MakeEdge(
        _circle(outer_radius), 0.0, arc_angle).Edge()

    near_side = _line((outer_radius, 0.0, 0.0), (inner_radius, 0.0, 0.0))

    return _wire(inner_arc, far_side, outer_arc, near_side)


@_check_types.do
def _helix(pitch: float, height: float, radius: float,
           direction: tuple[float, float, float]) -> TopoDS_Edge:

    """
    Make a right-handed helix around an axis through the origin.

    It is a straight line in the (angle, height) space of a cylindrical surface,
    for which a 3D curve is then built, as the sweeps need one.

    :param pitch: Height of one turn.
    :type pitch: float

    :param height: Total height.
    :type height: float

    :param radius: Radius.
    :type radius: float

    :param direction: Direction of the helix axis.
    :type direction: tuple[float, float, float]

    :returns: The edge.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Edge`
    """

    surface = Geom_CylindricalSurface(
        gp_Ax3(gp_Pnt(*_ORIGIN), gp_Dir(*direction)), radius)  # NOQA

    turn = math.hypot(2.0 * math.pi, pitch)
    dir_u = 2.0 * math.pi / turn
    dir_v = pitch / turn
    line = Geom2d_Line(gp_Pnt2d(0.0, 0.0), gp_Dir2d(dir_u, dir_v))  # NOQA
    segment = Geom2d_TrimmedCurve(line, 0.0, height / dir_v)  # NOQA

    edge = BRepBuilderAPI_MakeEdge(segment, surface).Edge()

    # the edge only has the curve on the surface so far; the sweeps need a
    # 3D curve
    BRepLib.BuildCurves3d_s(edge, 1e-9, MaxSegment=2000)  # NOQA

    return edge


@_check_types.do
def _frenet_frame(edge: TopoDS_Edge, position: float) -> gp_Trsf:
    """
    Return the local to world transform of the Frenet frame on an edge.

    In that frame Z runs along the curve and X along the curve's normal.

    :param edge: Curve to take the frame from.
    :type edge: :class:`~OCP.TopoDS.TopoDS_Edge`

    :param position: Fraction (0 to 1) of the length of the edge.
    :type position: float

    :returns: The transform.
    :rtype: :class:`~OCP.gp.gp_Trsf`
    """

    curve = BRepAdaptor_Curve(edge)
    length = GCPnts_AbscissaPoint.Length_s(curve)

    parameter = GCPnts_AbscissaPoint(
        curve, length * position, curve.FirstParameter()).Parameter()  # NOQA

    law = GeomFill_Frenet()
    law.SetCurve(curve)

    tangent = gp_Vec()
    normal = gp_Vec()
    binormal = gp_Vec()
    law.D0(parameter, tangent, normal, binormal)  # NOQA

    trsf = gp_Trsf()
    trsf.SetTransformation(gp_Ax3(curve.Value(parameter), gp_Dir(tangent.XYZ()),  # NOQA
                                  gp_Dir(normal.XYZ())), gp_Ax3())

    return trsf


@_check_types.do
def _spline(points: list[gp_Pnt]) -> TopoDS_Edge:
    """
    Make a curve interpolated through the given points.

    :param points: Points the curve passes through, in order.
    :type points: list[:class:`~OCP.gp.gp_Pnt`]

    :returns: The edge.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Edge`

    :raises RuntimeError: If the interpolation fails.
    """

    array = HArray1_gp_Pnt(1, len(points))  # NOQA
    for i, point in enumerate(points):
        array.SetValue(i + 1, point)  # NOQA

    builder = GeomAPI_Interpolate(array, False, 1e-6)  # NOQA

    builder.Perform()
    if not builder.IsDone():
        raise RuntimeError('spline interpolation failed')

    return BRepBuilderAPI_MakeEdge(builder.Curve()).Edge()


# -- operations ---------------------------------------------------------------

@_check_types.do
def _clean(shape: TopoDS_Shape) -> TopoDS_Shape:
    """
    Merge faces and edges that lie on the same underlying geometry.

    :param shape: Shape to clean.
    :type shape: :class:`~OCP.TopoDS.TopoDS_Shape`

    :returns: The cleaned shape, or the shape as it came in if the upgrader
              cannot process it.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`
    """

    upgrader = ShapeUpgrade_UnifySameDomain(shape, True, True, True)
    upgrader.AllowInternalEdges(False)
    try:
        upgrader.Build()
        shape = upgrader.Shape()
    except Exception:  # NOQA
        pass

    return shape


@_check_types.do
def _boolean(
    operation: BRepAlgoAPI_BooleanOperation,
    argument: TopoDS_Shape,
    tools: list[TopoDS_Shape],
    tolerance: float = 0.0
) -> TopoDS_Shape:

    """
    Run a boolean operation and clean the result.

    :param operation: Operation object, such as a fuse or a cut.
    :type operation: :class:`~OCP.BRepAlgoAPI.BRepAlgoAPI_BooleanOperation`

    :param argument: Shape operated on.
    :type argument: :class:`~OCP.TopoDS.TopoDS_Shape`

    :param tools: Shapes applied to it.
    :type tools: list[:class:`~OCP.TopoDS.TopoDS_Shape`]

    :param tolerance: Fuzzy value, 0 for none.
    :type tolerance: float

    :returns: The resulting shape.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`

    :raises RuntimeError: If OCCT could not complete the operation.
    """

    arguments = List_TopoDS_Shape()
    arguments.Append(argument)
    tool_list = List_TopoDS_Shape()
    for tool in tools:
        tool_list.Append(tool)

    operation.SetArguments(arguments)
    operation.SetTools(tool_list)

    if tolerance:
        operation.SetFuzzyValue(tolerance)  # NOQA

    operation.SetRunParallel(True)
    operation.Build()
    if not operation.IsDone():
        raise RuntimeError('boolean operation failed')

    return _clean(operation.Shape())


@_check_types.do
def _fuse(argument: TopoDS_Shape, tool: TopoDS_Shape) -> TopoDS_Shape:
    """
    Unite two shapes, using the module's fuzzy tolerance.

    :param argument: First shape.
    :type argument: :class:`~OCP.TopoDS.TopoDS_Shape`

    :param tool: Second shape.
    :type tool: :class:`~OCP.TopoDS.TopoDS_Shape`

    :returns: The union.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`

    :raises RuntimeError: If OCCT could not complete the operation.
    """

    return _boolean(BRepAlgoAPI_Fuse(), argument, [tool], _FUSE_TOLERANCE)


@_check_types.do
def _cut(argument: TopoDS_Shape, tool: TopoDS_Shape) -> TopoDS_Shape:
    """
    Remove one shape from another.

    :param argument: Shape to cut from.
    :type argument: :class:`~OCP.TopoDS.TopoDS_Shape`

    :param tool: Shape to remove.
    :type tool: :class:`~OCP.TopoDS.TopoDS_Shape`

    :returns: The remainder.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`

    :raises RuntimeError: If OCCT could not complete the operation.
    """

    return _boolean(BRepAlgoAPI_Cut(), argument, [tool])  # NOQA


@_check_types.do
def _sweep(profile: TopoDS_Wire, spine: TopoDS_Edge,
           binormal: TopoDS_Edge | None = None) -> TopoDS_Shape:

    """
    Make a solid by sweeping a closed profile along a spine.

    :param profile: Profile, already in place at the start of the spine.
    :type profile: :class:`~OCP.TopoDS.TopoDS_Wire`

    :param spine: Path to sweep along.
    :type spine: :class:`~OCP.TopoDS.TopoDS_Edge`

    :param binormal: Auxiliary curve that controls how the profile twists on the
                     way. Without one the profile follows the spine's corrected
                     Frenet frame.
    :type binormal: :class:`~OCP.TopoDS.TopoDS_Edge` | None

    :returns: The swept solid.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`

    :raises RuntimeError: If OCCT could not build the sweep.
    """

    builder = BRepOffsetAPI_MakePipeShell(_wire(spine))

    if binormal is None:
        builder.SetMode(False)
    else:
        builder.SetMode(_wire(binormal), True)

    builder.SetTransitionMode(BRepBuilderAPI_Transformed)
    builder.Add(profile, False, False)
    builder.Build()
    if not builder.IsDone():
        raise RuntimeError('sweep failed')

    builder.MakeSolid()

    return _clean(builder.Shape())


@_check_types.do
def _extrude_and_fuse(compound: TopoDS_Shape,
                      depth: float) -> TopoDS_Shape | None:

    """
    Extrude every face of a shape along +Z and fuse the results.

    Only meant for flat faces on the XY plane.

    :param compound: Shape holding the faces.
    :type compound: :class:`~OCP.TopoDS.TopoDS_Shape`

    :param depth: Extrusion depth.
    :type depth: float

    :returns: One shape, or ``None`` if there are no faces.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape` | None

    :raises RuntimeError: If OCCT could not fuse the extrusions.
    """

    direction = gp_Vec(0.0, 0.0, float(depth))  # NOQA

    exp = TopExp_Explorer(compound, TopAbs_FACE)
    solids = []
    while exp.More():
        prism = BRepPrimAPI_MakePrism(exp.Current(), direction)
        solids.append(prism.Shape())
        exp.Next()

    if not solids:
        return None

    if len(solids) == 1:
        return _clean(solids[0])

    return _boolean(BRepAlgoAPI_Fuse(), solids[0], solids[1:])  # NOQA


@_check_types.do
def _tessellate_shape(
    shape: TopoDS_Shape,
    lin_deflection: float = 0.001,
    ang_deflection: float = 0.5,
    is_relative: bool = True
) -> tuple[np.ndarray, np.ndarray]:

    """
    Triangulate a shape into vertex and face arrays.

    The garbage collector is off while the triangulation is read
    (see the comment in the code).

    :param shape: Shape to mesh.
    :type shape: :class:`~OCP.TopoDS.TopoDS_Shape`

    :param lin_deflection: Chordal tolerance passed to OCCT's incremental mesher.
                           When ``is_relative`` is True it is scaled by the
                           shape's own size, so it stays coarse relative to large
                           parts and fine relative to small ones. Pass
                           ``is_relative=False`` with an absolute value when the
                           curvature that matters is much smaller than the shape's
                           bounding box (a thin helix swept along a long mesh).
    :type lin_deflection: float

    :param ang_deflection: Maximum angle in radians between tessellation segments
                           on a curved surface; lower is smoother.
    :type ang_deflection: float

    :param is_relative: Whether ``lin_deflection`` is relative to the shape size.
    :type is_relative: bool

    :returns: ``(vertices, faces)``: float32 positions and int32 vertex indices.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]
    """

    # GC is off while the triangulation is pulled out: a crash in OCCT's
    # meshing used to surface in the cyclic collector at exactly this point
    # (2026-08-11). The theory behind it turned out to be wrong, but this
    # is cheap insurance around a very large burst of allocations.
    gc_was_enabled = gc.isenabled()
    gc.disable()

    try:
        loc = TopLoc_Location()
        BRepMesh_IncrementalMesh(  # NOQA
            shape, lin_deflection, is_relative, ang_deflection, False)

        # each face once, even when two solids share it
        face_map = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
        TopExp.MapShapes_s(shape, TopAbs_FACE, face_map)

        vertices = []
        faces = []
        offset = 0

        for face_index in range(1, face_map.Extent() + 1):
            facet = TopoDS.Face(face_map.FindKey(face_index))  # NOQA

            poly_triangulation = BRep_Tool.Triangulation_s(facet, loc)  # NOQA
            if not poly_triangulation:
                continue

            trsf = loc.Transformation()

            node_count = poly_triangulation.NbNodes()
            for i in range(1, node_count + 1):
                gp_pnt = poly_triangulation.Node(i).Transformed(trsf)
                vertices.append((gp_pnt.X(), gp_pnt.Y(), gp_pnt.Z()))

            facet_reversed = facet.Orientation() == TopAbs_REVERSED

            if facet_reversed:
                order = (1, 3, 2)
            else:
                order = (1, 2, 3)

            for i in range(1, poly_triangulation.NbTriangles() + 1):
                tri = poly_triangulation.Triangle(i)
                idx0 = tri.Value(order[0]) + offset - 1
                idx1 = tri.Value(order[1]) + offset - 1
                idx2 = tri.Value(order[2]) + offset - 1
                faces.append([idx0, idx1, idx2])

            offset += node_count

        vertex_array = np.array(vertices, dtype=np.float32)
        face_array = np.array(faces, dtype=np.int32)
    finally:
        if gc_was_enabled:
            gc.enable()

    return vertex_array, face_array


# -- wire stripe pieces -------------------------------------------------------

@_check_types.do
def _stripe_piece(
    radius: float,
    length: float,
    pitch: float,
    thickness: float,
    arc_angle: float,
    lin_deflection: float,
    ang_deflection: float
) -> tuple[np.ndarray, np.ndarray]:

    """
    Sweep and triangulate one stretch of a wire stripe.

    The tessellation tolerance is absolute. See :func:`build_helix_stripe_mesh`.

    :param radius: Inner radius of the stripe.
    :type radius: float

    :param length: Length of the stretch along +Z.
    :type length: float

    :param pitch: Distance along the wire of one full turn.
    :type pitch: float

    :param thickness: Radial thickness of the stripe.
    :type thickness: float

    :param arc_angle: Width of the stripe around the wire, in radians.
    :type arc_angle: float

    :param lin_deflection: Chordal tessellation tolerance, absolute.
    :type lin_deflection: float

    :param ang_deflection: Angular tessellation tolerance in radians.
    :type ang_deflection: float

    :returns: ``(vertices, faces)``.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]
    """

    stripe = _sweep(_stripe_section(radius, thickness, arc_angle),
                    _line(_ORIGIN, (0.0, 0.0, length)),
                    _helix(pitch, length, radius, _Z_AXIS))

    return _tessellate_shape(stripe, lin_deflection, ang_deflection, False)


@_check_types.do
def _without_end_caps(vertices: np.ndarray, faces: np.ndarray, length: float,
                      keep_start: bool, keep_end: bool) -> np.ndarray:

    """
    Drop the end cap triangles of a stripe piece that joins a neighbour.

    :param vertices: Vertex positions of the piece.
    :type vertices: :class:`~numpy.ndarray`

    :param faces: Triangle vertex indices of the piece.
    :type faces: :class:`~numpy.ndarray`

    :param length: Length of the piece along Z.
    :type length: float

    :param keep_start: Keep the cap at ``z = 0``.
    :type keep_start: bool

    :param keep_end: Keep the cap at ``z = length``.
    :type keep_end: bool

    :returns: The triangles that remain.
    :rtype: :class:`~numpy.ndarray`
    """

    heights = vertices[:, 2][faces]
    keep = np.ones(len(faces), dtype=bool)

    if not keep_start:
        keep &= ~np.all(np.abs(heights) < 1e-4, axis=1)

    if not keep_end:
        keep &= ~np.all(np.abs(heights - length) < 1e-4, axis=1)

    return faces[keep]


@_check_types.do
def _advanced(vertices: np.ndarray, distance: float,
              pitch: float) -> np.ndarray:

    """
    Move a stripe piece along the wire and turn it as the stripe winds.

    :param vertices: Vertex positions of the piece.
    :type vertices: :class:`~numpy.ndarray`

    :param distance: Distance to move along +Z.
    :type distance: float

    :param pitch: Distance of one full stripe turn.
    :type pitch: float

    :returns: New float32 vertex array.
    :rtype: :class:`~numpy.ndarray`
    """

    turn = 2.0 * math.pi * (distance / pitch)
    cos_turn = math.cos(turn)
    sin_turn = math.sin(turn)
    rotation = np.array([[cos_turn, sin_turn, 0.0],
                         [-sin_turn, cos_turn, 0.0],
                         [0.0, 0.0, 1.0]], dtype=np.float64)

    placed = vertices.astype(np.float64) @ rotation
    placed[:, 2] += distance

    return placed.astype(np.float32)


# -- service loop pieces ------------------------------------------------------

@_check_types.do
def _loop_helix(diameter: float, loop_pitch: float) -> TopoDS_Edge:
    """
    Make the service loop's single turn, still around the X axis.

    :param diameter: Radius of the loop (the loop is built with this
                     value as its radius).
    :type diameter: float

    :param loop_pitch: Pitch of the loop, which is also its height.
    :type loop_pitch: float

    :returns: The helix edge.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Edge`
    """

    return _helix(loop_pitch, loop_pitch, diameter, _X_AXIS)


@_check_types.do
def _place_loop(shape: TopoDS_Shape, diameter: float) -> TopoDS_Shape:
    """
    Move a solid built on :func:`_loop_helix` into the assembled part.

    :param shape: Solid to place.
    :type shape: :class:`~OCP.TopoDS.TopoDS_Shape`

    :param diameter: Loop size, as given to :func:`_loop_helix`.
    :type diameter: float

    :returns: The placed shape.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`
    """

    shape = _transformed(shape, _rotation(_X_AXIS, _LOOP_TILT_X_DEG))
    shape = _transformed(shape, _rotation(_Y_AXIS, _LOOP_TILT_Y_DEG))

    return _moved(
        shape, _placement((0.0, diameter, 0.0), (0.0, _LOOP_PLACEMENT_DEG, 0.0)))


@_check_types.do
def _lead_out_moves(diameter: float) -> list[gp_Trsf]:
    """
    Return the transforms that put the lead-out at the far end of the loop.

    They are applied in order, after the half turn about Y.

    :param diameter: Loop size.
    :type diameter: float

    :returns: The transforms.
    :rtype: list[:class:`~OCP.gp.gp_Trsf`]
    """

    return [
        _placement((diameter * _LEAD_OUT_OFFSET_X, 0.0, 0.0),
                   (_LOOP_PLACEMENT_DEG, 0.0, 0.0)),
        _placement((0.0, diameter * _LEAD_OUT_OFFSET_Y, 0.0),
                   (0.0, _LOOP_PLACEMENT_DEG, 0.0)),
        _placement((0.0, 0.0, diameter * _LEAD_OUT_OFFSET_Z),
                   (0.0, 0.0, _LOOP_PLACEMENT_DEG))
    ]


@_check_types.do
def _place_lead_out(shape: TopoDS_Shape, diameter: float) -> TopoDS_Shape:
    """
    Move a lead-out piece built along +Z to the far end of the loop.

    :param shape: Lead-out solid.
    :type shape: :class:`~OCP.TopoDS.TopoDS_Shape`

    :param diameter: Loop size.
    :type diameter: float

    :returns: The placed shape.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`
    """

    shape = _transformed(shape, _rotation(_Y_AXIS, 180.0))
    for trsf in _lead_out_moves(diameter):
        shape = _moved(shape, trsf)

    return shape


@_check_types.do
def _assembly_move(diameter: float) -> gp_Trsf:
    """
    Return the last move of the whole assembled loop part.

    :param diameter: Loop size.
    :type diameter: float

    :returns: The transform.
    :rtype: :class:`~OCP.gp.gp_Trsf`
    """

    return _placement((0.0, 0.0, -diameter), (0.0, 0.0, _LOOP_PLACEMENT_DEG))


@_check_types.do
def _straight_stripe(wire_radius: float, length: float,
                     start_deg: float, pitch: float, thickness: float,
                     arc_angle: float) -> TopoDS_Shape:

    """
    Make the twist stripe of a straight piece of wire along +Z.

    The stripe rides half sunk into the wire's surface.

    :param wire_radius: Radius of the wire.
    :type wire_radius: float

    :param length: Length of the piece.
    :type length: float

    :param start_deg: Angle the stripe starts at, in degrees.
    :type start_deg: float

    :param pitch: Distance along the wire of one full turn.
    :type pitch: float

    :param thickness: Radial thickness of the stripe.
    :type thickness: float

    :param arc_angle: Width of the stripe around the wire, in radians.
    :type arc_angle: float

    :returns: The stripe solid.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`

    :raises RuntimeError: If OCCT could not build the sweep.
    """

    ride_radius = wire_radius - thickness / 2.0

    profile = _moved(_stripe_section(ride_radius, thickness, arc_angle),
                     _rotation(_Z_AXIS, start_deg))

    return _sweep(
        TopoDS.Wire(profile), _line(_ORIGIN, (0.0, 0.0, length)),
        _helix(pitch, length, ride_radius, _Z_AXIS))


@_check_types.do
def _loop_stripe(path: TopoDS_Edge, wire_radius: float,
                 start_deg: float, pitch: float, thickness: float,
                 arc_angle: float) -> TopoDS_Shape:

    """
    Make the twist stripe that follows the loop's helical path.

    A straight stripe takes its twist from a helix around its axis, but a helix
    cannot be wound around a curve, so the guide here is a spline through the
    points such a helix would pass, sampled along ``path``.

    :param path: The loop's own path.
    :type path: :class:`~OCP.TopoDS.TopoDS_Edge`

    :param wire_radius: Radius of the wire.
    :type wire_radius: float

    :param start_deg: Angle the stripe starts at, in degrees.
    :type start_deg: float

    :param pitch: Distance along the wire of one full turn.
    :type pitch: float

    :param thickness: Radial thickness of the stripe.
    :type thickness: float

    :param arc_angle: Width of the stripe around the wire, in radians.
    :type arc_angle: float

    :returns: The stripe solid.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`

    :raises RuntimeError: If OCCT could not build the spline or the sweep.
    """

    path_length = GCPnts_AbscissaPoint.Length_s(BRepAdaptor_Curve(path))
    points = []

    for i in range(_LOOP_GUIDE_SAMPLES + 1):
        position = i / _LOOP_GUIDE_SAMPLES
        twist_deg = start_deg + (position * path_length / pitch) * 360.0

        station = _frenet_frame(path, position)
        station.Multiply(_rotation(_Z_AXIS, twist_deg))
        station.Multiply(_placement((wire_radius, 0.0, 0.0)))  # NOQA
        points.append(gp_Pnt(station.TranslationPart()))

    start = _frenet_frame(path, 0.0)
    start.Multiply(_rotation(_Z_AXIS, start_deg))

    profile = _moved(
        _stripe_section(wire_radius - thickness / 2.0, thickness, arc_angle), start)

    return _sweep(TopoDS.Wire(profile), path, _spline(points))


# -- public builders ----------------------------------------------------------

@_ocp_thread
@_check_types.do
def font_file_path(style: FontStyle, name: str = 'Arial') -> str:
    """
    Return the path of the font file OCCT uses for a font name and style.

    :param style: Font style.
    :type style: :class:`FontStyle`

    :param name: System font family name.
    :type name: str

    :returns: Path of the installed font file.
    :rtype: str
    """

    aspect = _FONT_STYLE[style]

    system_font = Font_FontMgr.GetInstance_s().FindFont(
        TCollection_AsciiString(name), aspect)

    return system_font.FontPath(aspect).ToCString()


@_ocp_thread
@_check_types.do
def build_text_mesh(
    text: str,
    font_size: float,
    depth: float,
    font: str = 'Arial',
    font_style: FontStyle = FontStyle.REGULAR,
    text_align: tuple[TextAlign, TextAlign] = (TextAlign.LEFT, TextAlign.BOTTOM),
    lin_deflection: float = 0.001,
    ang_deflection: float = 0.5,
) -> tuple[np.ndarray, np.ndarray]:

    """
    Build extruded text and tessellate it.

    :param text: Text to render, a single character or a short string.
    :type text: str

    :param font_size: Font size in model units.
    :type font_size: float

    :param depth: Extrusion depth along +Z.
    :type depth: float

    :param font: System font family name.
    :type font: str

    :param font_style: Font style.
    :type font_style: :class:`FontStyle`

    :param text_align: ``(horizontal, vertical)`` alignment.
    :type text_align: tuple[:class:`TextAlign`, :class:`TextAlign`]

    :param lin_deflection: Chordal tessellation tolerance, relative to the
                           shape's own size.
    :type lin_deflection: float

    :param ang_deflection: Angular tessellation tolerance in radians.
    :type ang_deflection: float

    :returns: ``(vertices, faces)``, both empty for text with nothing to
              draw (a space).
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]
    """

    horiz_align = _HORIZ_ALIGN[text_align[0]]
    vert_align = _VERT_ALIGN[text_align[1]]

    font_i = _get_font(font, font_style, font_size)
    builder = StdPrs_BRepTextBuilder()

    text_flat = builder.Perform(
        font_i, NCollection_String(text), gp_Ax3(), horiz_align, vert_align)

    solid = _extrude_and_fuse(text_flat, depth)
    if solid is None:
        return (np.zeros((0, 3), dtype=np.float32),
                np.zeros((0, 3), dtype=np.int32))

    return _tessellate_shape(solid, lin_deflection, ang_deflection)  # NOQA


@_ocp_thread
@_check_types.do
def build_arrow_mesh() -> tuple[np.ndarray, np.ndarray]:
    """
    Build the move arrow.

    A curved head, a shaft and a barb, drawn flat on the XY plane, extruded 0.25
    along +Z and running from about x 5.5 to 11.

    :returns: ``(vertices, faces)``.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]
    """

    # head, drawn with its tip at the origin pointing along +X
    upper = _tangent_arc(
        _ORIGIN, (-2.0, 1.0 / 3.0, 0.0), (-2.0, 2.0 / 3.0, 0.0))

    upper_back = _line((-2.0, 2.0 / 3.0, 0.0), (-1.75, 0.0, 0.0))
    lower_back = _line((-1.75, 0.0, 0.0), (-2.0, -2.0 / 3.0, 0.0))

    lower = _tangent_arc(
        _ORIGIN, (-2.0, -1.0 / 3.0, 0.0), (-2.0, -2.0 / 3.0, 0.0))

    head = BRepBuilderAPI_MakeFace(
        _wire(upper, upper_back, lower_back, lower)).Face()

    head = _moved(head, _rotation(_Z_AXIS, -20.0))
    head = _moved(head, _placement((8.5, -0.125, 0.0)))  # NOQA

    shaft = _polygon_face(
        (3.0, -0.125), (8.0, -0.125), (8.0, 0.125), (3.0, 0.125))

    barb = _polygon_face((7.5, 0.20), (6.5, -0.125), (8.5, -0.125))

    outline = _fuse(_fuse(head, shaft), barb)

    solid = _moved(_extrude_and_fuse(outline, 0.25),
                   _placement((2.5, 0.0, 0.0)))  # NOQA

    return _tessellate_shape(solid)  # NOQA


@_ocp_thread
@_check_types.do
def build_box_frame_mesh(
    outer_size: tuple[float, float, float],
    inner_size: tuple[float, float, float]
) -> tuple[np.ndarray, np.ndarray]:

    """
    Build a box with a second box cut out of it, both centred on the origin.

    :param outer_size: X, Y, Z size of the box that remains.
    :type outer_size: tuple[float, float, float]

    :param inner_size: X, Y, Z size of the box removed from it.
    :type inner_size: tuple[float, float, float]

    :returns: ``(vertices, faces)``.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]
    """

    frame = _cut(_centered_box(outer_size), _centered_box(inner_size))

    return _tessellate_shape(frame)  # NOQA


@_ocp_thread
@_check_types.do
def build_helix_stripe_mesh(
    radius: float,
    length: float,
    pitch: float,
    thickness: float,
    arc_angle: float,
    lin_deflection: float,
    ang_deflection: float
) -> tuple[np.ndarray, np.ndarray]:

    """
    Build a stripe wound around a wire running along +Z from the origin.

    One quarter turn is swept and then copied along the wire, each copy turned
    and moved on from the one before, with a last, shorter sweep for what is
    left over. OCCT 8.0 cannot sweep more than about half a turn in one go with
    its default approximation budget, and with a budget large enough for a long
    wire the sweep takes from tens of seconds to minutes.

    :param radius: Radius of the wire.
    :type radius: float

    :param length: Length of wire covered.
    :type length: float

    :param pitch: Distance along the wire of one full turn.
    :type pitch: float

    :param thickness: How far the stripe stands out from the wire.
    :type thickness: float

    :param arc_angle: Width of the stripe around the wire, in radians.
    :type arc_angle: float

    :param lin_deflection: Chordal tessellation tolerance, absolute.
    :type lin_deflection: float

    :param ang_deflection: Angular tessellation tolerance in radians.
    :type ang_deflection: float

    :returns: ``(vertices, faces)``.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]
    """

    piece_length = pitch / _STRIPE_PIECES_PER_TURN
    count = int(length // piece_length)
    rest = length - count * piece_length
    # a sliver left over by rounding is not worth a sweep of its own
    has_rest = rest > 1e-3

    # a length that is nothing but sliver still needs a mesh: sweep one piece
    if not count and not has_rest:
        rest = piece_length
        has_rest = True

    vertex_parts = []
    face_parts = []
    offset = 0

    if count:
        vertices, faces = _stripe_piece(radius, piece_length, pitch, thickness,
                                        arc_angle, lin_deflection, ang_deflection)

    for i in range(count):
        kept = _without_end_caps(vertices, faces, piece_length, i == 0,  # NOQA
                                 i == count - 1 and not has_rest)

        vertex_parts.append(_advanced(vertices, i * piece_length, pitch))
        face_parts.append(kept + offset)
        offset += len(vertices)

    if has_rest:
        rest_vertices, rest_faces = _stripe_piece(
            radius, rest, pitch, thickness,
            arc_angle, lin_deflection, ang_deflection)

        kept = _without_end_caps(
            rest_vertices, rest_faces, rest, count == 0, True)

        vertex_parts.append(_advanced(
            rest_vertices, count * piece_length, pitch))

        face_parts.append(kept + offset)

    return (np.concatenate(vertex_parts),
            np.concatenate(face_parts).astype(np.int32))


@_ocp_thread
@_check_types.do
def build_service_loop_mesh(
    wire_radius: float, diameter: float, loop_pitch: float
) -> tuple[np.ndarray, np.ndarray, tuple[float, float, float]]:
    """
    Build a wire service loop.

    It is a lead-in cylinder, one turn of helix and a lead-out cylinder.
    The first connection point is at the origin.

    :param wire_radius: Radius of the wire.
    :type wire_radius: float

    :param diameter: Length of each straight lead and radius of the loop.
    :type diameter: float

    :param loop_pitch: Pitch of the loop, which is also its height.
    :type loop_pitch: float

    :returns: ``(vertices, faces, second connection point)``.
    :rtype: tuple[:class:`~numpy.ndarray`,
            :class:`~numpy.ndarray`, tuple[float, float, float]]
    """

    path = _loop_helix(diameter, loop_pitch)
    profile = _wire(BRepBuilderAPI_MakeEdge(_circle(wire_radius)).Edge())
    profile = TopoDS.Wire(_moved(profile, _frenet_frame(path, 0.0)))
    loop = _place_loop(_sweep(profile, path), diameter)  # NOQA

    body = _fuse(_cylinder(wire_radius, diameter), loop)  # NOQA

    body = _fuse(body, _place_lead_out(
        _cylinder(wire_radius, diameter), diameter))  # NOQA

    body = _moved(body, _assembly_move(diameter))

    # the far end of the lead-out, carried through the same moves as it
    end = gp_Pnt(0.0, 0.0, diameter)  # NOQA
    end.Transform(_rotation(_Y_AXIS, 180.0))
    for trsf in _lead_out_moves(diameter):
        end.Transform(trsf)

    end.Transform(_assembly_move(diameter))

    vertices, faces = _tessellate_shape(body)  # NOQA

    return vertices, faces, (end.X(), end.Y(), end.Z())


@_ocp_thread
@_check_types.do
def build_service_loop_stripe_mesh(
    wire_radius: float,
    diameter: float,
    loop_pitch: float,
    stripe_pitch: float,
    thickness: float,
    arc_angle: float,
    lead_in_deg: float,
    loop_deg: float,
    lead_out_deg: float
) -> tuple[np.ndarray, np.ndarray]:

    """
    Build the twist stripe that overlays :func:`build_service_loop_mesh`.

    :param wire_radius: Radius of the wire.
    :type wire_radius: float

    :param diameter: Length of each straight lead and radius of the loop.
    :type diameter: float

    :param loop_pitch: Pitch of the loop, which is also its height.
    :type loop_pitch: float

    :param stripe_pitch: Distance along the wire of one full stripe turn.
    :type stripe_pitch: float

    :param thickness: Radial thickness of the stripe.
    :type thickness: float

    :param arc_angle: Width of the stripe around the wire, in radians.
    :type arc_angle: float

    :param lead_in_deg: Starting angle of the stripe on the lead-in.
    :type lead_in_deg: float

    :param loop_deg: Starting angle of the stripe on the loop.
    :type loop_deg: float

    :param lead_out_deg: Starting angle of the stripe on the lead-out.
    :type lead_out_deg: float

    :returns: ``(vertices, faces)``.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]
    """

    lead_in = _straight_stripe(wire_radius, diameter, lead_in_deg,
                               stripe_pitch, thickness, arc_angle)

    loop = _loop_stripe(
        _loop_helix(diameter, loop_pitch), wire_radius, loop_deg,
        stripe_pitch, thickness, arc_angle)

    loop = _place_loop(loop, diameter)

    lead_out = _straight_stripe(wire_radius, diameter, lead_out_deg,
                                stripe_pitch, thickness, arc_angle)

    lead_out = _place_lead_out(lead_out, diameter)

    stripe = _fuse(_fuse(lead_in, loop), lead_out)
    stripe = _moved(stripe, _assembly_move(diameter))

    return _tessellate_shape(stripe)  # NOQA


@_ocp_thread
@_check_types.do
def build_sws_seal_mesh(length: float, o_dia: float,
                        i_dia: float) -> tuple[np.ndarray, np.ndarray]:

    """
    Build a single wire seal along Z, centred on the origin.

    It has the full outer diameter over the half toward -Z and 66% of
    it over the other half, with the wire's hole through the middle.

    :param length: Overall length.
    :type length: float

    :param o_dia: Outer diameter.
    :type o_dia: float

    :param i_dia: Diameter of the hole.
    :type i_dia: float

    :returns: ``(vertices, faces)``.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]
    """

    o_radius = round(o_dia / 2.0, 6)
    i_radius = round(i_dia / 2.0, 6)
    base_z = -length * 0.5

    seal = _fuse(_cylinder(o_radius, length * 0.5, base_z),
                 _cylinder(o_radius * 0.66, length, base_z))

    seal = _cut(seal, _cylinder(i_radius, length, base_z))

    return _tessellate_shape(seal)  # NOQA


@_ocp_thread
@_check_types.do
def build_transition_bulbs_mesh(
    bulbs: list[TransitionBulb]
) -> tuple[np.ndarray, np.ndarray]:

    """
    Unite every branch bulb of one transition into one mesh.

    :param bulbs: At least one bulb.
    :type bulbs: list[:class:`TransitionBulb`]

    :returns: ``(vertices, faces)``.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]

    :raises RuntimeError: If OCCT cannot unite them.
    """

    body = None

    for bulb in bulbs:
        radius = bulb.diameter / 2.0

        disc = BRepBuilderAPI_MakeFace(_wire(
            BRepBuilderAPI_MakeEdge(_circle(radius)).Edge())).Face()

        tube = _clean(BRepPrimAPI_MakePrism(
            disc, gp_Vec(0.0, 0.0, bulb.length)).Shape())  # NOQA

        model = _moved(tube, _branch_plane(bulb.origin, bulb.angle))

        if bulb.near_center is not None:
            model = _fuse(model, _moved(
                _sphere(radius), _branch_plane(bulb.near_center)))  # NOQA

        # the far sphere is rolled about X before it is placed: the shape is
        # the same but its seam, and so its triangles, are not
        cap = _transformed(_sphere(radius), _rotation(_X_AXIS, bulb.angle[2]))
        model = _fuse(model, _moved(cap, _branch_plane(bulb.far_center)))  # NOQA

        if body is None:
            body = model
        else:
            body = _fuse(body, model)

    return _tessellate_shape(body)  # NOQA
