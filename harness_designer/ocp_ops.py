# © 2025-2026 Kevin G. Schlosser

"""Central home for every function that touches OCP directly.

This is the *only* module allowed to ``import OCP`` (or any ``OCP.*``
submodule) at the top level. Every OCP-driven operation the application
needs lives here as one function, wrapped in
:func:`~harness_designer.ocp_threadworker.ocp_thread` so it always runs
on the single dedicated OCP-access thread regardless of which thread
calls it. (``process/model_process.py`` and ``exporter/exporter.py``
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
    """Font styles. The values are stored in the database
    (``pjt_notes.style``), so they must not be renumbered.
    """
    REGULAR = 1
    BOLD = 2
    ITALIC = 3
    BOLDITALIC = 4


class TextAlign(enum.Enum):
    """Text alignments. The values are stored in the database
    (``pjt_notes.h_align``), so they must not be renumbered.
    """
    BOTTOM = 1
    CENTER = 2
    LEFT = 3
    RIGHT = 4
    TOP = 5
    TOPFIRSTLINE = 6


class TransitionBulb(NamedTuple):
    """One transition branch's bulb, in the transition's own local space:
    a cylinder plus the sphere(s) capping it. Plain numbers only -- see
    :func:`build_transition_bulbs_mesh`.

    :param diameter: Diameter of the cylinder and of the cap spheres.
    :param length: Length of the cylinder.
    :param angle: Branch euler angle in degrees (intrinsic XYZ), which
        turns the cylinder away from +X.
    :param origin: Centre of the cylinder's starting end.
    :param near_center: Centre of the cap sphere at the starting end, or
        ``None`` for no sphere there.
    :param far_center: Centre of the cap sphere at the far end.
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
    key = (name, style, float(font_size))
    font_i = _font_cache.get(key)
    if font_i is not None:
        return font_i

    aspect = _FONT_STYLE[style]
    mgr = Font_FontMgr.GetInstance_s()
    font_t = mgr.FindFont(TCollection_AsciiString(name), aspect)
    font_i = StdPrs_BRepFont(
        NCollection_String(font_t.FontName().ToCString()),
        aspect, float(font_size))
    _font_cache[key] = font_i

    return font_i


# -- transforms ---------------------------------------------------------------

@_check_types.do
def _euler(angles: tuple[float, float, float]) -> gp_Trsf:
    """Rotation about the world origin from intrinsic XYZ euler angles, in
    degrees.
    """
    quaternion = gp_Quaternion()
    quaternion.SetEulerAngles(
        gp_Intrinsic_XYZ, math.radians(angles[0]), math.radians(angles[1]), math.radians(angles[2]))

    trsf = gp_Trsf()
    trsf.SetRotation(quaternion)
    return trsf


@_check_types.do
def _placement(position: tuple[float, float, float], angles: tuple[float, float, float] = _ORIGIN) -> gp_Trsf:
    """Turn by *angles* (see :func:`_euler`) about the origin, then move to
    *position*.
    """
    trsf = _euler(angles)
    trsf.SetTranslationPart(gp_Vec(*position))
    return trsf


@_check_types.do
def _rotation(axis: tuple[float, float, float], degrees: float) -> gp_Trsf:
    """Rotation of *degrees* about the *axis* through the origin."""
    trsf = gp_Trsf()
    trsf.SetRotation(gp_Ax1(gp_Pnt(*_ORIGIN), gp_Dir(*axis)), math.radians(degrees))
    return trsf


@_check_types.do
def _branch_plane(origin: tuple[float, float, float], angles: tuple[float, float, float] | None = None) -> gp_Trsf:
    """Local-to-world transform of a plane at *origin* whose normal is +X,
    optionally with that plane's own axes turned by the euler *angles*.
    Anything built along +Z at the origin ends up along the plane's normal.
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
    """*shape* relocated by *trsf* (the geometry itself is shared)."""
    return shape.Moved(TopLoc_Location(trsf))


@_check_types.do
def _transformed(shape: TopoDS_Shape, trsf: gp_Trsf) -> TopoDS_Shape:
    """A copy of *shape* with *trsf* applied to its geometry."""
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


# -- solids, faces and curves -------------------------------------------------

@_check_types.do
def _cylinder(radius: float, height: float, base_z: float = 0.0) -> TopoDS_Shape:
    """Cylinder along +Z with its base centred at ``(0, 0, base_z)``."""
    axes = gp_Ax2(gp_Pnt(0.0, 0.0, base_z), gp_Dir(*_Z_AXIS), gp_Dir(*_X_AXIS))
    return BRepPrimAPI_MakeCylinder(axes, radius, height).Shape()


@_check_types.do
def _sphere(radius: float) -> TopoDS_Shape:
    """Sphere centred on the origin."""
    axes = gp_Ax2(gp_Pnt(*_ORIGIN), gp_Dir(*_Z_AXIS), gp_Dir(*_X_AXIS))
    return BRepPrimAPI_MakeSphere(axes, radius).Shape()


@_check_types.do
def _centered_box(size: tuple[float, float, float]) -> TopoDS_Shape:
    """Box of *size* (X, Y, Z) centred on the origin."""
    corner = gp_Pnt(-size[0] / 2.0, -size[1] / 2.0, -size[2] / 2.0)
    axes = gp_Ax2(corner, gp_Dir(*_Z_AXIS), gp_Dir(*_X_AXIS))
    return BRepPrimAPI_MakeBox(axes, size[0], size[1], size[2]).Shape()


@_check_types.do
def _line(start: tuple[float, float, float], end: tuple[float, float, float]) -> TopoDS_Edge:
    return BRepBuilderAPI_MakeEdge(gp_Pnt(*start), gp_Pnt(*end)).Edge()


@_check_types.do
def _tangent_arc(
    start: tuple[float, float, float], tangent: tuple[float, float, float], end: tuple[float, float, float]
) -> TopoDS_Edge:
    """Circular arc from *start* to *end* leaving *start* along *tangent*."""
    curve = GC_MakeArcOfCircle(gp_Pnt(*start), gp_Vec(*tangent), gp_Pnt(*end)).Value()
    return BRepBuilderAPI_MakeEdge(curve).Edge()


@_check_types.do
def _wire(*edges: TopoDS_Edge) -> TopoDS_Wire:
    """Join connected *edges*, given in order, into one wire."""
    builder = BRepBuilderAPI_MakeWire()
    for edge in edges:
        builder.Add(edge)

    return builder.Wire()


@_check_types.do
def _polygon_face(*points: tuple[float, float]) -> TopoDS_Face:
    """Flat face on the XY plane bounded by the closed polygon *points*."""
    builder = BRepBuilderAPI_MakePolygon()
    for x, y in points:
        builder.Add(gp_Pnt(x, y, 0.0))

    builder.Close()
    return BRepBuilderAPI_MakeFace(builder.Wire()).Face()


@_check_types.do
def _circle(radius: float) -> gp_Circ:
    """Circle on the XY plane, starting on +X and running counter-clockwise."""
    return gp_Circ(gp_Ax2(gp_Pnt(*_ORIGIN), gp_Dir(*_Z_AXIS), gp_Dir(*_X_AXIS)), radius)


@_check_types.do
def _stripe_section(inner_radius: float, thickness: float, arc_angle: float) -> TopoDS_Wire:
    """Cross-section of a twist stripe on the XY plane: the slice of a ring
    from *inner_radius* to ``inner_radius + thickness`` that starts on +X
    and spans *arc_angle* radians counter-clockwise.
    """
    outer_radius = inner_radius + thickness
    cos_end = math.cos(arc_angle)
    sin_end = math.sin(arc_angle)

    inner_arc = BRepBuilderAPI_MakeEdge(_circle(inner_radius), 0.0, arc_angle).Edge()
    far_side = _line(
        (inner_radius * cos_end, inner_radius * sin_end, 0.0),
        (outer_radius * cos_end, outer_radius * sin_end, 0.0))
    outer_arc = BRepBuilderAPI_MakeEdge(_circle(outer_radius), 0.0, arc_angle).Edge()
    near_side = _line((outer_radius, 0.0, 0.0), (inner_radius, 0.0, 0.0))

    return _wire(inner_arc, far_side, outer_arc, near_side)


@_check_types.do
def _helix(pitch: float, height: float, radius: float, direction: tuple[float, float, float]) -> TopoDS_Edge:
    """Right-handed helix around *direction* through the origin: a straight
    line in the (angle, height) space of a cylindrical surface.
    """
    surface = Geom_CylindricalSurface(gp_Ax3(gp_Pnt(*_ORIGIN), gp_Dir(*direction)), radius)

    turn = math.hypot(2.0 * math.pi, pitch)
    dir_u = 2.0 * math.pi / turn
    dir_v = pitch / turn
    line = Geom2d_Line(gp_Pnt2d(0.0, 0.0), gp_Dir2d(dir_u, dir_v))
    segment = Geom2d_TrimmedCurve(line, 0.0, height / dir_v)

    edge = BRepBuilderAPI_MakeEdge(segment, surface).Edge()
    # the edge only has the curve on the surface so far; the sweeps need a
    # 3D curve
    BRepLib.BuildCurves3d_s(edge, 1e-9, MaxSegment=2000)
    return edge


@_check_types.do
def _frenet_frame(edge: TopoDS_Edge, position: float) -> gp_Trsf:
    """Local-to-world transform of the Frenet frame on *edge* at *position*,
    a fraction (0..1) of its length: Z runs along the curve and X along the
    curve's normal.
    """
    curve = BRepAdaptor_Curve(edge)
    length = GCPnts_AbscissaPoint.Length_s(curve)
    parameter = GCPnts_AbscissaPoint(curve, length * position, curve.FirstParameter()).Parameter()

    law = GeomFill_Frenet()
    law.SetCurve(curve)

    tangent = gp_Vec()
    normal = gp_Vec()
    binormal = gp_Vec()
    law.D0(parameter, tangent, normal, binormal)

    trsf = gp_Trsf()
    trsf.SetTransformation(
        gp_Ax3(curve.Value(parameter), gp_Dir(tangent.XYZ()), gp_Dir(normal.XYZ())), gp_Ax3())

    return trsf


@_check_types.do
def _spline(points: list[gp_Pnt]) -> TopoDS_Edge:
    """Interpolated curve through *points*."""
    array = HArray1_gp_Pnt(1, len(points))
    for i, point in enumerate(points):
        array.SetValue(i + 1, point)

    builder = GeomAPI_Interpolate(array, False, 1e-6)
    builder.Perform()
    if not builder.IsDone():
        raise RuntimeError('spline interpolation failed')

    return BRepBuilderAPI_MakeEdge(builder.Curve()).Edge()


# -- operations ---------------------------------------------------------------

@_check_types.do
def _clean(shape: TopoDS_Shape) -> TopoDS_Shape:
    """Merge faces and edges that lie on the same underlying geometry. A
    shape the upgrader cannot process is returned as it came in.
    """
    upgrader = ShapeUpgrade_UnifySameDomain(shape, True, True, True)
    upgrader.AllowInternalEdges(False)
    try:
        upgrader.Build()
        shape = upgrader.Shape()
    except Exception:
        pass

    return shape


@_check_types.do
def _boolean(
    operation: BRepAlgoAPI_BooleanOperation, argument: TopoDS_Shape, tools: list[TopoDS_Shape],
    tolerance: float = 0.0
) -> TopoDS_Shape:
    """Run *operation* on *argument* with *tools* and clean the result.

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
        operation.SetFuzzyValue(tolerance)

    operation.SetRunParallel(True)
    operation.Build()
    if not operation.IsDone():
        raise RuntimeError('boolean operation failed')

    return _clean(operation.Shape())


@_check_types.do
def _fuse(argument: TopoDS_Shape, tool: TopoDS_Shape) -> TopoDS_Shape:
    """Union of two shapes."""
    return _boolean(BRepAlgoAPI_Fuse(), argument, [tool], _FUSE_TOLERANCE)


@_check_types.do
def _cut(argument: TopoDS_Shape, tool: TopoDS_Shape) -> TopoDS_Shape:
    """*argument* with *tool* removed from it."""
    return _boolean(BRepAlgoAPI_Cut(), argument, [tool])


@_check_types.do
def _sweep(profile: TopoDS_Wire, spine: TopoDS_Edge, binormal: TopoDS_Edge | None = None) -> TopoDS_Shape:
    """Solid made by sweeping the closed *profile*, already in place at the
    start of *spine*, along it.

    :param binormal: Auxiliary curve that controls how the profile twists
        on the way. Without one the profile follows the spine's corrected
        Frenet frame.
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
def _extrude_and_fuse(compound: TopoDS_Shape, depth: float) -> TopoDS_Shape | None:
    """Extrude every face of *compound* by *depth* along +Z and fuse the
    results into one shape. Only meant for flat faces on the XY plane.
    Returns ``None`` if there are no faces.
    """
    direction = gp_Vec(0.0, 0.0, float(depth))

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

    return _boolean(BRepAlgoAPI_Fuse(), solids[0], solids[1:])


@_check_types.do
def _tessellate_shape(
    shape: TopoDS_Shape, lin_deflection: float = 0.001, ang_deflection: float = 0.5,
    is_relative: bool = True
) -> tuple[np.ndarray, np.ndarray]:
    """Triangulate a shape into vertex/face arrays.

    :param lin_deflection: Chordal tolerance passed to OCCT's incremental
        mesher. When *is_relative* is True it is scaled by the shape's own
        size, so it stays coarse relative to large parts and fine relative
        to small ones -- pass ``is_relative=False`` with an absolute value
        when the curvature that matters is much smaller than the shape's
        overall bounding box (a thin helix swept along a long mesh).
    :param ang_deflection: Maximum angle (radians) between tessellation
        segments on a curved surface -- lower is smoother.
    """
    # GC is off while the triangulation is pulled out: a crash in OCCT's
    # meshing used to surface in the cyclic collector at exactly this point
    # (2026-08-11). The theory behind it turned out to be wrong, but this
    # is cheap insurance around a very large burst of allocations.
    gc_was_enabled = gc.isenabled()
    gc.disable()

    try:
        loc = TopLoc_Location()
        BRepMesh_IncrementalMesh(shape, lin_deflection, is_relative, ang_deflection, False)

        # each face once, even when two solids share it
        face_map = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
        TopExp.MapShapes_s(shape, TopAbs_FACE, face_map)

        vertices = []
        faces = []
        offset = 0

        for face_index in range(1, face_map.Extent() + 1):
            facet = TopoDS.Face(face_map.FindKey(face_index))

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
    radius: float, length: float, pitch: float, thickness: float, arc_angle: float,
    lin_deflection: float, ang_deflection: float
) -> tuple[np.ndarray, np.ndarray]:
    """One swept stretch of a wire stripe, triangulated with an absolute
    chordal tolerance. See :func:`build_helix_stripe_mesh`.
    """
    stripe = _sweep(
        _stripe_section(radius, thickness, arc_angle), _line(_ORIGIN, (0.0, 0.0, length)),
        _helix(pitch, length, radius, _Z_AXIS))

    return _tessellate_shape(stripe, lin_deflection, ang_deflection, False)


@_check_types.do
def _without_end_caps(
    vertices: np.ndarray, faces: np.ndarray, length: float, keep_start: bool, keep_end: bool
) -> np.ndarray:
    """The triangles of a stripe piece of *length* without the flat cap
    over either end that is joined to a neighbouring piece.
    """
    heights = vertices[:, 2][faces]
    keep = np.ones(len(faces), dtype=bool)

    if not keep_start:
        keep &= ~np.all(np.abs(heights) < 1e-4, axis=1)

    if not keep_end:
        keep &= ~np.all(np.abs(heights - length) < 1e-4, axis=1)

    return faces[keep]


@_check_types.do
def _advanced(vertices: np.ndarray, distance: float, pitch: float) -> np.ndarray:
    """A stripe piece's vertices moved *distance* along the wire, turned as
    far as the stripe winds over that distance.
    """
    turn = 2.0 * math.pi * (distance / pitch)
    cos_turn = math.cos(turn)
    sin_turn = math.sin(turn)
    rotation = np.array(
        [[cos_turn, sin_turn, 0.0], [-sin_turn, cos_turn, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)

    placed = vertices.astype(np.float64) @ rotation
    placed[:, 2] += distance

    return placed.astype(np.float32)


# -- service loop pieces ------------------------------------------------------

@_check_types.do
def _loop_helix(diameter: float, loop_pitch: float) -> TopoDS_Edge:
    """The service loop's single turn, still around the X axis."""
    return _helix(loop_pitch, loop_pitch, diameter, _X_AXIS)


@_check_types.do
def _place_loop(shape: TopoDS_Shape, diameter: float) -> TopoDS_Shape:
    """Move a solid built on :func:`_loop_helix` into the assembled part."""
    shape = _transformed(shape, _rotation(_X_AXIS, _LOOP_TILT_X_DEG))
    shape = _transformed(shape, _rotation(_Y_AXIS, _LOOP_TILT_Y_DEG))
    return _moved(shape, _placement((0.0, diameter, 0.0), (0.0, _LOOP_PLACEMENT_DEG, 0.0)))


@_check_types.do
def _lead_out_moves(diameter: float) -> list[gp_Trsf]:
    """Transforms, applied in order after the half turn about Y, that put
    the lead-out piece at the far end of the loop.
    """
    return [
        _placement((diameter * _LEAD_OUT_OFFSET_X, 0.0, 0.0), (_LOOP_PLACEMENT_DEG, 0.0, 0.0)),
        _placement((0.0, diameter * _LEAD_OUT_OFFSET_Y, 0.0), (0.0, _LOOP_PLACEMENT_DEG, 0.0)),
        _placement((0.0, 0.0, diameter * _LEAD_OUT_OFFSET_Z), (0.0, 0.0, _LOOP_PLACEMENT_DEG))
    ]


@_check_types.do
def _place_lead_out(shape: TopoDS_Shape, diameter: float) -> TopoDS_Shape:
    shape = _transformed(shape, _rotation(_Y_AXIS, 180.0))
    for trsf in _lead_out_moves(diameter):
        shape = _moved(shape, trsf)

    return shape


@_check_types.do
def _assembly_move(diameter: float) -> gp_Trsf:
    """Last move of the whole assembled loop part."""
    return _placement((0.0, 0.0, -diameter), (0.0, 0.0, _LOOP_PLACEMENT_DEG))


@_check_types.do
def _straight_stripe(
    wire_radius: float, length: float, start_deg: float, pitch: float, thickness: float, arc_angle: float
) -> TopoDS_Shape:
    """Twist stripe for a straight piece of wire running along +Z from the
    origin. It rides half sunk into the wire's surface.
    """
    ride_radius = wire_radius - thickness / 2.0
    profile = _moved(_stripe_section(ride_radius, thickness, arc_angle), _rotation(_Z_AXIS, start_deg))

    return _sweep(
        TopoDS.Wire(profile), _line(_ORIGIN, (0.0, 0.0, length)),
        _helix(pitch, length, ride_radius, _Z_AXIS))


@_check_types.do
def _loop_stripe(
    path: TopoDS_Edge, wire_radius: float, start_deg: float, pitch: float, thickness: float, arc_angle: float
) -> TopoDS_Shape:
    """Twist stripe following the loop's own helical *path*.

    A straight stripe takes its twist from a helix around its axis, but a
    helix cannot be wound around a curve, so the guide here is a spline
    through the points such a helix would pass, sampled along *path*.
    """
    path_length = GCPnts_AbscissaPoint.Length_s(BRepAdaptor_Curve(path))
    points = []

    for i in range(_LOOP_GUIDE_SAMPLES + 1):
        position = i / _LOOP_GUIDE_SAMPLES
        twist_deg = start_deg + (position * path_length / pitch) * 360.0

        station = _frenet_frame(path, position)
        station.Multiply(_rotation(_Z_AXIS, twist_deg))
        station.Multiply(_placement((wire_radius, 0.0, 0.0)))
        points.append(gp_Pnt(station.TranslationPart()))

    start = _frenet_frame(path, 0.0)
    start.Multiply(_rotation(_Z_AXIS, start_deg))
    profile = _moved(_stripe_section(wire_radius - thickness / 2.0, thickness, arc_angle), start)

    return _sweep(TopoDS.Wire(profile), path, _spline(points))


# -- public builders ----------------------------------------------------------

@_ocp_thread
@_check_types.do
def font_file_path(style: FontStyle, name: str = 'Arial') -> str:
    """Path of the installed font file OCCT uses for *name* in *style*."""
    aspect = _FONT_STYLE[style]
    system_font = Font_FontMgr.GetInstance_s().FindFont(TCollection_AsciiString(name), aspect)

    return system_font.FontPath(aspect).ToCString()


@_ocp_thread
@_check_types.do
def build_text_mesh(
    text: str, font_size: float, depth: float, font: str = 'Arial',
    font_style: FontStyle = FontStyle.REGULAR,
    text_align: tuple[TextAlign, TextAlign] = (TextAlign.LEFT, TextAlign.BOTTOM),
    lin_deflection: float = 0.001, ang_deflection: float = 0.5,
) -> tuple[np.ndarray, np.ndarray]:
    """Build extruded text and tessellate it in one call.

    :param text: Text to render -- a single character or a short string.
    :param font_size: Font size in model units.
    :param depth: Extrusion depth along +Z.
    :param font: System font family name.
    :param font_style: One of :class:`FontStyle`.
    :param text_align: ``(horizontal, vertical)`` alignment.
    :param lin_deflection: Chordal tessellation tolerance (relative to
        the shape's own size).
    :param ang_deflection: Angular tessellation tolerance, in radians.
    :returns: ``(vertices, faces)`` numpy arrays, both empty for text with
        nothing to draw (a space).
    """
    horiz_align = _HORIZ_ALIGN[text_align[0]]
    vert_align = _VERT_ALIGN[text_align[1]]

    font_i = _get_font(font, font_style, font_size)
    builder = StdPrs_BRepTextBuilder()
    text_flat = builder.Perform(
        font_i, NCollection_String(text), gp_Ax3(), horiz_align, vert_align)

    solid = _extrude_and_fuse(text_flat, depth)
    if solid is None:
        return np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.int32)

    return _tessellate_shape(solid, lin_deflection, ang_deflection)


@_ocp_thread
@_check_types.do
def build_arrow_mesh() -> tuple[np.ndarray, np.ndarray]:
    """The move arrow: a curved head, a shaft and a barb, drawn flat on the
    XY plane, extruded 0.25 along +Z and running from about x 5.5 to 11.
    """
    # head, drawn with its tip at the origin pointing along +X
    upper = _tangent_arc(_ORIGIN, (-2.0, 1.0 / 3.0, 0.0), (-2.0, 2.0 / 3.0, 0.0))
    upper_back = _line((-2.0, 2.0 / 3.0, 0.0), (-1.75, 0.0, 0.0))
    lower_back = _line((-1.75, 0.0, 0.0), (-2.0, -2.0 / 3.0, 0.0))
    lower = _tangent_arc(_ORIGIN, (-2.0, -1.0 / 3.0, 0.0), (-2.0, -2.0 / 3.0, 0.0))

    head = BRepBuilderAPI_MakeFace(_wire(upper, upper_back, lower_back, lower)).Face()
    head = _moved(head, _rotation(_Z_AXIS, -20.0))
    head = _moved(head, _placement((8.5, -0.125, 0.0)))

    shaft = _polygon_face((3.0, -0.125), (8.0, -0.125), (8.0, 0.125), (3.0, 0.125))
    barb = _polygon_face((7.5, 0.20), (6.5, -0.125), (8.5, -0.125))

    outline = _fuse(_fuse(head, shaft), barb)
    solid = _moved(_extrude_and_fuse(outline, 0.25), _placement((2.5, 0.0, 0.0)))

    return _tessellate_shape(solid)


@_ocp_thread
@_check_types.do
def build_box_frame_mesh(
    outer_size: tuple[float, float, float], inner_size: tuple[float, float, float]
) -> tuple[np.ndarray, np.ndarray]:
    """A box with a second box cut out of it, both centred on the origin.

    :param outer_size: X, Y, Z size of the box that remains.
    :param inner_size: X, Y, Z size of the box removed from it.
    """
    frame = _cut(_centered_box(outer_size), _centered_box(inner_size))

    return _tessellate_shape(frame)


@_ocp_thread
@_check_types.do
def build_helix_stripe_mesh(
    radius: float, length: float, pitch: float, thickness: float, arc_angle: float,
    lin_deflection: float, ang_deflection: float
) -> tuple[np.ndarray, np.ndarray]:
    """A stripe wound around a wire of *radius* running along +Z from the
    origin.

    One quarter turn is swept and then copied along the wire, each copy
    turned and moved on from the one before, with a last, shorter sweep for
    what is left over. OCCT 8.0 cannot sweep more than about half a turn in
    one go with its default approximation budget, and with a budget large
    enough for a long wire the sweep takes from tens of seconds to minutes.

    :param length: Length of wire covered.
    :param pitch: Distance along the wire of one full turn.
    :param thickness: How far the stripe stands out from the wire.
    :param arc_angle: Width of the stripe around the wire, in radians.
    :param lin_deflection: Chordal tessellation tolerance, absolute.
    :param ang_deflection: Angular tessellation tolerance, in radians.
    """
    piece_length = pitch / _STRIPE_PIECES_PER_TURN
    count = int(length // piece_length)
    rest = length - count * piece_length
    # a sliver left over by rounding is not worth a sweep of its own
    has_rest = rest > 1e-3

    vertex_parts = []
    face_parts = []
    offset = 0

    if count:
        vertices, faces = _stripe_piece(
            radius, piece_length, pitch, thickness, arc_angle, lin_deflection, ang_deflection)

    for i in range(count):
        kept = _without_end_caps(vertices, faces, piece_length, i == 0, i == count - 1 and not has_rest)

        vertex_parts.append(_advanced(vertices, i * piece_length, pitch))
        face_parts.append(kept + offset)
        offset += len(vertices)

    if has_rest:
        rest_vertices, rest_faces = _stripe_piece(
            radius, rest, pitch, thickness, arc_angle, lin_deflection, ang_deflection)

        kept = _without_end_caps(rest_vertices, rest_faces, rest, count == 0, True)

        vertex_parts.append(_advanced(rest_vertices, count * piece_length, pitch))
        face_parts.append(kept + offset)

    return np.concatenate(vertex_parts), np.concatenate(face_parts).astype(np.int32)


@_ocp_thread
@_check_types.do
def build_service_loop_mesh(
    wire_radius: float, diameter: float, loop_pitch: float
) -> tuple[np.ndarray, np.ndarray, tuple[float, float, float]]:
    """A wire service loop: a lead-in cylinder, one turn of helix and a
    lead-out cylinder. The first connection point is at the origin.

    :param wire_radius: Radius of the wire.
    :param diameter: Length of each straight lead and radius of the loop.
    :param loop_pitch: Pitch of the loop, which is also its height.
    :returns: ``(vertices, faces, second connection point)``.
    """
    path = _loop_helix(diameter, loop_pitch)
    profile = _wire(BRepBuilderAPI_MakeEdge(_circle(wire_radius)).Edge())
    profile = TopoDS.Wire(_moved(profile, _frenet_frame(path, 0.0)))
    loop = _place_loop(_sweep(profile, path), diameter)

    body = _fuse(_cylinder(wire_radius, diameter), loop)
    body = _fuse(body, _place_lead_out(_cylinder(wire_radius, diameter), diameter))
    body = _moved(body, _assembly_move(diameter))

    # the far end of the lead-out, carried through the same moves as it
    end = gp_Pnt(0.0, 0.0, diameter)
    end.Transform(_rotation(_Y_AXIS, 180.0))
    for trsf in _lead_out_moves(diameter):
        end.Transform(trsf)

    end.Transform(_assembly_move(diameter))

    vertices, faces = _tessellate_shape(body)

    return vertices, faces, (end.X(), end.Y(), end.Z())


@_ocp_thread
@_check_types.do
def build_service_loop_stripe_mesh(
    wire_radius: float, diameter: float, loop_pitch: float, stripe_pitch: float, thickness: float,
    arc_angle: float, lead_in_deg: float, loop_deg: float, lead_out_deg: float
) -> tuple[np.ndarray, np.ndarray]:
    """The twist stripe that overlays :func:`build_service_loop_mesh`.

    :param wire_radius: Radius of the wire.
    :param diameter: Length of each straight lead and radius of the loop.
    :param loop_pitch: Pitch of the loop, which is also its height.
    :param stripe_pitch: Distance along the wire of one full stripe turn.
    :param thickness: Radial thickness of the stripe.
    :param arc_angle: Width of the stripe around the wire, in radians.
    :param lead_in_deg: Starting angle of the stripe on the lead-in.
    :param loop_deg: Starting angle of the stripe on the loop.
    :param lead_out_deg: Starting angle of the stripe on the lead-out.
    """
    lead_in = _straight_stripe(wire_radius, diameter, lead_in_deg, stripe_pitch, thickness, arc_angle)

    loop = _loop_stripe(
        _loop_helix(diameter, loop_pitch), wire_radius, loop_deg, stripe_pitch, thickness, arc_angle)
    loop = _place_loop(loop, diameter)

    lead_out = _straight_stripe(wire_radius, diameter, lead_out_deg, stripe_pitch, thickness, arc_angle)
    lead_out = _place_lead_out(lead_out, diameter)

    stripe = _fuse(_fuse(lead_in, loop), lead_out)
    stripe = _moved(stripe, _assembly_move(diameter))

    return _tessellate_shape(stripe)


@_ocp_thread
@_check_types.do
def build_sws_seal_mesh(length: float, o_dia: float, i_dia: float) -> tuple[np.ndarray, np.ndarray]:
    """A single wire seal along Z, centred on the origin: the full outer
    diameter over the half toward -Z, 66% of it over the other half, with
    the wire's hole through the middle.

    :param length: Overall length.
    :param o_dia: Outer diameter.
    :param i_dia: Diameter of the hole.
    """
    o_radius = round(o_dia / 2.0, 6)
    i_radius = round(i_dia / 2.0, 6)
    base_z = -length * 0.5

    seal = _fuse(_cylinder(o_radius, length * 0.5, base_z), _cylinder(o_radius * 0.66, length, base_z))
    seal = _cut(seal, _cylinder(i_radius, length, base_z))

    return _tessellate_shape(seal)


@_ocp_thread
@_check_types.do
def build_transition_bulbs_mesh(bulbs: list[TransitionBulb]) -> tuple[np.ndarray, np.ndarray]:
    """Union of every branch bulb of one transition, as one mesh.

    :param bulbs: At least one :class:`TransitionBulb`.
    :raises RuntimeError: If OCCT cannot unite them.
    """
    body = None

    for bulb in bulbs:
        radius = bulb.diameter / 2.0

        disc = BRepBuilderAPI_MakeFace(_wire(BRepBuilderAPI_MakeEdge(_circle(radius)).Edge())).Face()
        tube = _clean(BRepPrimAPI_MakePrism(disc, gp_Vec(0.0, 0.0, bulb.length)).Shape())
        model = _moved(tube, _branch_plane(bulb.origin, bulb.angle))

        if bulb.near_center is not None:
            model = _fuse(model, _moved(_sphere(radius), _branch_plane(bulb.near_center)))

        # the far sphere is rolled about X before it is placed: the shape is
        # the same but its seam, and so its triangles, are not
        cap = _transformed(_sphere(radius), _rotation(_X_AXIS, bulb.angle[2]))
        model = _fuse(model, _moved(cap, _branch_plane(bulb.far_center)))

        if body is None:
            body = model
        else:
            body = _fuse(body, model)

    return _tessellate_shape(body)
