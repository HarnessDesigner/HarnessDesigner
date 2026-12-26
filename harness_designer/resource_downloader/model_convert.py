# © 2025-2026 Kevin G. Schlosser

"""
Reading a 3D model file (STEP, IGES, VRML, or anything pyassimp reads) and turning it into a mesh: tessellate, centre and
simplify. Nothing here touches the database or a pool thread.
"""

from typing import TYPE_CHECKING

import re
import numpy as np
import pyfqmr
from OCP.TopAbs import TopAbs_REVERSED
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopLoc import TopLoc_Location
from OCP.VrmlAPI import VrmlAPI_CafReader
from OCP.Message import Message_ProgressRange
from OCP.TCollection import TCollection_AsciiString
from OCP.STEPControl import STEPControl_Reader
from OCP.IGESControl import IGESControl_Reader
from OCP.IFSelect import IFSelect_RetDone
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE
from OCP.TopoDS import TopoDS
import pyassimp  # NOQA

from .. import config as _config

if TYPE_CHECKING:
    from OCP.TopoDS import TopoDS_Shape


class ModelException(Exception):
    """
    Base class of the model conversion errors.
    """

    pass


class ModelLoadError(ModelException):
    """
    A model file could not be read or gave no geometry.
    """

    pass


def _ocp_read_shape(
    shape: "TopoDS_Shape",
    lin_deflection: float = 0.001,
    is_relative: bool = True,
    ang_deflection: float = 0.1
) -> tuple[np.ndarray, np.ndarray]:
    """
    Tessellate an OpenCascade shape into vertex and triangle arrays.

    Every face is meshed on its own, so vertices on an edge shared by two faces
    are not welded. Faces that have no triangulation are skipped, and the
    winding of reversed faces is flipped.

    :param shape: The shape to tessellate.
    :type shape: :class:`~OCP.TopoDS.TopoDS_Shape`

    :param lin_deflection: Linear deflection of the mesher.
    :type lin_deflection: float

    :param is_relative: Whether *lin_deflection* is relative to the size of the
                        edges.
    :type is_relative: bool

    :param ang_deflection: Angular deflection of the mesher.
    :type ang_deflection: float

    :returns: ``(vertices, faces)``: float32 vertex positions and int32 vertex
              indices per triangle.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]
    """

    BRepMesh_IncrementalMesh(theShape=shape, theLinDeflection=lin_deflection,
                             isRelative=is_relative, theAngDeflection=ang_deflection,
                             isInParallel=True)
    vertices = []
    faces = []
    offset = 0

    anExpSF = TopExp_Explorer(shape, TopAbs_FACE)
    while anExpSF.More():
        aLoc = TopLoc_Location()
        poly_triangulation = BRep_Tool.Triangulation_s(
            TopoDS.Face(anExpSF.Current()), aLoc)  # NOQA

        if not poly_triangulation:
            anExpSF.Next()   # ← must advance before skipping
            continue

        trsf = aLoc.Transformation()
        node_count = poly_triangulation.NbNodes()

        for i in range(1, node_count + 1):
            gp_pnt = poly_triangulation.Node(i).Transformed(trsf)
            vertices.append((gp_pnt.X(), gp_pnt.Y(), gp_pnt.Z()))

        facet_reversed = anExpSF.Current().Orientation() == TopAbs_REVERSED
        order = [1, 3, 2] if facet_reversed else [1, 2, 3]

        # Use index access instead of Triangles() iterator
        # — more reliable across OCP versions
        for i in range(1, poly_triangulation.NbTriangles() + 1):
            tri = poly_triangulation.Triangle(i)
            faces.append([tri.Value(j) + offset - 1 for j in order])

        offset += node_count
        anExpSF.Next()

    vertices = np.array(vertices, dtype=np.float32)
    faces = np.array(faces, dtype=np.int32)

    return vertices, faces


def _load_with_assimp(path: str) -> tuple[np.ndarray, np.ndarray]:
    """
    Load a model file with pyassimp.

    All meshes of the file are joined into one.

    :param path: Path to the model file.
    :type path: str

    :returns: ``(vertices, faces)``: float32 vertex positions and int32 vertex
              indices per triangle.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]
    """

    flags = (pyassimp.postprocess.aiProcess_Triangulate |
             pyassimp.postprocess.aiProcess_JoinIdenticalVertices)

    vertices = []
    faces = []
    offset = 0

    with pyassimp.load(path, processing=flags) as scene:
        for mesh in scene.meshes:
            v = mesh.vertices.copy()
            vertices.append(v)
            faces.append(mesh.faces.copy() + offset)
            offset += len(v)

    # np.array(vertices) would only work if every mesh in the file has the
    # same vertex count -- a multi-object file (e.g. a 3MF with several
    # build items) has meshes of differing sizes, which np.array() can't
    # stack into a regular array ("inhomogeneous shape" ValueError).
    # np.concatenate stacks the per-mesh (N, 3) arrays along axis 0
    # regardless of each mesh's own N.
    vertices = np.concatenate(vertices, axis=0).astype(np.float32).reshape(-1, 3)
    faces = np.concatenate(faces, axis=0).astype(np.int32).reshape(-1, 3)

    return vertices, faces


def _load_vrml(file: str) -> tuple[np.ndarray, np.ndarray]:
    """
    Load a VRML 2.0 file.

    :param file: Path to the VRML file.
    :type file: str

    :returns: Vertex and face arrays, in the numbers written in the file.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]

    :raises ModelLoadError: If the file cannot be read or holds no geometry.
    """

    reader = VrmlAPI_CafReader()

    # both units have to be given, left unset the reader negates every
    # coordinate. Equal values mean the coordinates are not rescaled.
    reader.SetFileLengthUnit(1.0)
    reader.SetSystemLengthUnit(1.0)

    if not reader.Perform(TCollection_AsciiString(file), Message_ProgressRange()):
        raise ModelLoadError('could not be read')

    shape = reader.SingleShape()
    if shape.IsNull():
        raise ModelLoadError(
            'was read but no geometry could be transferred from it')

    vertices, faces = _ocp_read_shape(shape)

    return vertices, faces


_ASSEMBLY_MARKERS = (
    'NEXT_ASSEMBLY_USAGE_OCCURRENCE',
    'CONTEXT_DEPENDENT_SHAPE_REPRESENTATION',
    'OVER_RIDING_STYLED_ITEM',
)


def find_assembly_markers(file: str) -> list[str]:
    """
    Return which of ``_ASSEMBLY_MARKERS`` appear in a STEP file.

    STEP files are plain text, one entity definition per line
    (``#123=ENTITY_NAME(...);``), so this is a straightforward text scan -- no
    need to actually parse the file through OCP just to answer this.

    :param file: Path to the STEP file.
    :type file: str

    :returns: The marker names found.
    :rtype: list[str]
    """

    with open(file, 'r', errors='ignore') as f:
        text = f.read()

    return [marker for marker in _ASSEMBLY_MARKERS
            if re.search(rf'=\s*{marker}\s*\(', text)]


def _read_cad_shape(reader: STEPControl_Reader | IGESControl_Reader,
                    file: str) -> "TopoDS_Shape":

    """
    Read a file with a CAD reader and return everything in it as one shape.

    ``Shape()`` only returns the first transferred root. A STEP part is normally
    a single solid root, but an IGES part is one root per surface and per curve,
    so its first root can be a lone edge with nothing to tessellate (TE
    2399667-3: 71 roots, the first an edge, 69 faces). ``OneShape()`` returns
    all of the roots combined into one compound.

    :param reader: A fresh STEP or IGES reader.
    :type reader: :class:`~OCP.STEPControl.STEPControl_Reader` | :class:`~OCP.IGESControl.IGESControl_Reader`

    :param file: Path to the file to read.
    :type file: str

    :returns: The whole file's geometry as a single shape.
    :rtype: :class:`~OCP.TopoDS.TopoDS_Shape`

    :raises ModelLoadError: If the file cannot be read or holds no geometry.
    """

    status = reader.ReadFile(file)
    if status != IFSelect_RetDone:
        raise ModelLoadError(f'could not be read (reader status: {status})')

    reader.TransferRoots()  # NOQA
    shape = reader.OneShape()

    if shape.IsNull():
        raise ModelLoadError(
            'was read but no geometry could be transferred from it')

    return shape


def _load_step(
    file: str,
    use_loose_tessellation: bool = False
) -> tuple[np.ndarray, np.ndarray]:

    """
    Load a STEP file and tessellate it.

    The default tessellation is used first; if it gives more triangles than
    ``Config.model_processing.max_triangle_count`` the file is read again and
    tessellated with the coarser settings.

    :param file: Path to the STEP file.
    :type file: str

    :param use_loose_tessellation: Skip the default (tight and relative)
                                   tessellation pass entirely and go straight to
                                   the coarser settings -- for a retry after the
                                   default pass hung the model watchdog on a
                                   first attempt (see :meth:`ModelHandler.run`).
    :type use_loose_tessellation: bool

    :returns: Vertex and face arrays.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]

    :raises ModelLoadError: If the file cannot be read or holds no geometry.
    """

    cfg = _config.Config.model_processing

    def _read_loose() -> tuple[np.ndarray, np.ndarray]:
        """
        Read the file again and tessellate it with the coarse settings.

        A fresh reader and shape are used, not a second
        ``BRepMesh_IncrementalMesh`` call against a shape already meshed --
        confirmed by direct test that re-meshing the same shape object a second
        time segfaults (OCP/OCCT does not support re-triangulating a shape in
        place like this). STEP parsing itself is cheap relative to meshing, so
        re-reading the file is the safe option, not a real cost.

        :returns: Vertex and face arrays.
        :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]
        """

        # A fresh STEPControl_Reader/shape, not a second
        # BRepMesh_IncrementalMesh call against the shape already meshed
        # below -- confirmed by direct test that re-meshing the same
        # shape object a second time segfaults (OCP/OCCT does not support
        # re-triangulating a shape in place like this). STEP parsing
        # itself is cheap relative to meshing, so re-reading the file is
        # the safe option, not a real cost.
        loose_shape = _read_cad_shape(STEPControl_Reader(), file)

        return _ocp_read_shape(
            loose_shape, lin_deflection=cfg.loose_lin_deflection,
            is_relative=cfg.loose_is_relative,
            ang_deflection=cfg.loose_ang_deflection)

    if use_loose_tessellation:
        return _read_loose()

    shape = _read_cad_shape(STEPControl_Reader(), file)

    vertices, faces = _ocp_read_shape(shape)

    if len(faces) > cfg.max_triangle_count:
        # The default (tight/relative) tessellation is real BREP geometry
        # tessellated more finely than needed -- re-tessellate the same
        # BREP from scratch at a coarser tolerance rather than decimating
        # the already-tessellated mesh (pyfqmr edge-collapse on a mesh
        # like this visibly destroys the shape instead of simplifying it;
        # re-tessellating the original surfaces coarsely does not).
        vertices, faces = _read_loose()

    return vertices, faces


def _load_iges(file: str) -> tuple[np.ndarray, np.ndarray]:
    """
    Load an IGES file and tessellate it.

    :param file: Path to the IGES file.
    :type file: str

    :returns: Vertex and face arrays.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]

    :raises ModelLoadError: If the file cannot be read or holds no geometry.
    """

    shape = _read_cad_shape(IGESControl_Reader(), file)

    vertices, faces = _ocp_read_shape(shape)

    return vertices, faces


def load_model(
    file: str,
    use_loose_tessellation: bool = False
) -> tuple[np.ndarray, np.ndarray]:

    """
    Load a model file with the reader its extension calls for.

    VRML, IGES and STEP files are read with OpenCascade, everything else with
    pyassimp.

    :param file: Path to the model file.
    :type file: str

    :param use_loose_tessellation: Forwarded to :func:`_load_step` -- only
                                   meaningful for STEP files, ignored for every
                                   other format.
    :type use_loose_tessellation: bool

    :returns: Vertex and face arrays.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]

    :raises ModelLoadError: If the file cannot be read or gives no vertices or
                            faces.
    """

    if file.endswith('.vrml') or file.endswith('wrl'):
        vertices, faces = _load_vrml(file)
    elif file.endswith('.iges') or file.endswith('.igs'):
        vertices, faces = _load_iges(file)
    elif file.endswith('.step') or file.endswith('stp'):
        vertices, faces = _load_step(
            file, use_loose_tessellation=use_loose_tessellation)
    else:
        try:
            vertices, faces = _load_with_assimp(file)
        except Exception as err:
            raise ModelLoadError(f'could not be read by assimp ({err})') from err

    # A file that reads cleanly but tessellates to nothing would otherwise
    # fail much later, inside the normals step, with an unrelated IndexError.
    if len(vertices) == 0 or len(faces) == 0:
        raise ModelLoadError(
            'was read but no faces could be tessellated from it, so there '
            'is no model to build')

    return vertices, faces


def center_model(vertices: np.ndarray) -> np.ndarray:
    """
    Move a model so that the mean of its vertices is at the origin.

    The models loaded from the manufacturers do not always have 0, 0 as their
    center, and aligning objects needs the centers to be used. The array passed
    in may be changed in place.

    :param vertices: Vertex positions.
    :type vertices: :class:`~numpy.ndarray`

    :returns: The centred positions, shaped ``(N, 3)``.
    :rtype: :class:`~numpy.ndarray`
    """

    # this code block makes sure the model has 0, 0 as the center of
    # the model. I have found that the models that are loaded from
    # the manufacturers don't always have 0, 0 as the center of the model
    # and for alignment of objects we need to make sure that the centers are
    # used.
    vertices_reshaped = vertices.reshape(-1, 3)
    centroid = vertices_reshaped.mean(axis=0)
    vertices_reshaped -= centroid
    vertices_reshaped = vertices_reshaped.ravel()

    return vertices_reshaped.reshape(-1, 3)


def reduce_triangles(
    verts: np.ndarray,
    faces: np.ndarray,
    target_count: int,
    aggressiveness: float = 7.0,
    update_rate: int = 1,
    max_iterations: int = 150,
    lossless: bool = False,
    threshold_lossless: float = 1e-3,
    alpha: float = 1e-9,
    K: int = 3,
    preserve_border: bool = False
) -> tuple[np.ndarray, np.ndarray]:

    """
    Simplify a mesh with pyfqmr.

    This lets a user whose GPU has little memory or processing power lower the
    quality of the models, which shrinks the memory used on the GPU and speeds
    up rendering.

    *preserve_border* is left ``False`` on purpose: ``BRepMesh_IncrementalMesh``
    (see :func:`_ocp_read_shape`) triangulates each BREP face independently, so
    vertices along a shared edge between two faces are not welded into one
    index. pyfqmr treats every edge used by only one triangle as an open border,
    so with its default of ``True`` almost every face seam vertex in a STEP
    derived mesh reads as a protected border and barely gets simplified
    regardless of the target count, aggressiveness and iterations (confirmed: a
    real 8.5M triangle housing mesh plateaued around 1.4M triangles no matter
    how those three were tuned, then hit the target count exactly, in about 8s,
    once this was set to ``False``). Solid housing and part meshes have no real
    open borders to protect anyway.

    :param verts: Vertex positions.
    :type verts: :class:`~numpy.ndarray`

    :param faces: Vertex indices per triangle.
    :type faces: :class:`~numpy.ndarray`

    :param target_count: Target number of triangles, not used if *lossless* is
                         ``True``.
    :type target_count: int

    :param aggressiveness: Controls the growth rate of the threshold at each
                           iteration when *lossless* is ``False``.
    :type aggressiveness: float

    :param update_rate: Number of iterations between updates; ``1`` if
                        *lossless* is ``True``.
    :type update_rate: int

    :param max_iterations: Maximum number of iterations.
    :type max_iterations: int

    :param lossless: Use the lossless simplification method.
    :type lossless: bool

    :param threshold_lossless: Error above which a vertex is not deleted, for
                               the lossless method only.
    :type threshold_lossless: float

    :param alpha: Parameter controlling the threshold growth.
    :type alpha: float

    :param K: Parameter controlling the threshold growth.
    :type K: int

    :param preserve_border: Keep vertices on open borders.
    :type preserve_border: bool

    :returns: The simplified ``(vertices, faces)``.
    :rtype: tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]
    """

    mesh_simplifier = pyfqmr.Simplify()
    mesh_simplifier.setMesh(verts, faces)
    mesh_simplifier.simplify_mesh(
        target_count=target_count,
        update_rate=update_rate,
        max_iterations=max_iterations,
        aggressiveness=aggressiveness,
        lossless=lossless,
        threshold_lossless=threshold_lossless,
        alpha=alpha,
        K=K,
        preserve_border=preserve_border,
        verbose=False
    )

    vertices, faces, _ = mesh_simplifier.getMesh()

    vertices = vertices.reshape(-1, 3)
    faces = faces.reshape(-1, 3)

    return vertices, faces
