# © 2025-2026 Kevin G. Schlosser

"""
Downloading and converting of 3D models on pool threads.

A source file (STEP, IGES, VRML or anything pyassimp reads) is tessellated,
centred, optionally simplified, given normals and saved as an ``.hdm`` file;
only its metadata goes into the database. Each conversion runs on a thread of
its own so that a watchdog can give up on it.
"""

from typing import TYPE_CHECKING, Any

import os
import re
import threading
import numpy as np
import pyfqmr
import traceback
import uuid as _uuid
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

from . import pool as _pool
from .. import utils as _utils
from .. import resources as _resources
from .. import config as _config
from .. import logger as _logger


if TYPE_CHECKING:
    from . import manager as _manager
    from . import db_broker as _db_broker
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


# STEP entities that only ever appear when a file is an ASSEMBLY (multiple
# placed part instances, each with its own transform/style override) rather
# than a single part. Confirmed empirically against the Bosch STP pool: the
# two files that could never be simplified down to a sane triangle count no
# matter what pyfqmr settings were thrown at them (1 928 405 765/782) are
# the only two of 97 files carrying these entities alongside two other,
# unrelated single-part files that just have very fine curved geometry
# (over-tessellated by the tight/relative deflection settings, not actually
# multi-body -- those are a separate problem, fixed by _ocp_read_shape's own
# deflection choice, not this check). A part file has no legitimate reason
# to reference an assembly-usage occurrence or an item-defined
# transformation; if it does, pyfqmr's per-vertex edge-collapse has no way
# to simplify across bodies it doesn't know are related, so anything that
# tries to auto-simplify one of these silently produces a mesh far above
# target instead of failing loudly -- catching it here, before the (slow)
# tessellation step even runs, turns that into an immediate, actionable
# error instead.
_ASSEMBLY_MARKERS = (
    'NEXT_ASSEMBLY_USAGE_OCCURRENCE',
    'CONTEXT_DEPENDENT_SHAPE_REPRESENTATION',
    'OVER_RIDING_STYLED_ITEM',
)


def _find_assembly_markers(file: str) -> list[str]:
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


def _load(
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


def _center_model(vertices: np.ndarray) -> np.ndarray:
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


# If the user has a GPU that doesn't have a large amount of
# memory available or the GPU doesn't have a lot of processing power
# the user has the ability to reduce the quality by reducing the number
# of vertices a model has. This will shrink the amount of memory used
# on the GPU as well as increasing the speed in which the GPU renders
# a model
def _reduce_triangles(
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


# Titles of the dialogs that report a failed conversion.
MODEL_ERROR_TITLE = '3D Model Conversion Error'
MODEL_WATCHDOG_TITLE = '3D Model Conversion Watchdog timeout'


class _Cancelled(Exception):
    """
    Raised inside a conversion the watchdog gave up on.

    It is raised at the conversion's next step, so that it stops without saving
    anything.
    """


class _Conversion(threading.Thread):
    """
    Download and convert one model on a thread of its own.

    It has its own database connection, so that its thread in the pool can give
    up on it when it takes too long: a thread cannot be stopped from outside, so
    a conversion that is given up on is left to finish, and ``cancelled`` stops
    it from saving anything once it does.

    * handler: The :class:`ModelHandler` that started it.
    * job: The download being converted.
    * use_loose_tessellation: Whether STEP files get the coarse tessellation.
    * cancelled: Set when the conversion is given up on.
    * exception: The unexpected exception that ended it, or ``None``.
    """

    def __init__(self, handler: "ModelHandler", job: _pool.Job,
                 use_loose_tessellation: bool, cancelled: threading.Event):
        """
        Set up the thread; it is not started.

        :param handler: Handler that opens the connection and owns the manager.
        :type handler: :class:`ModelHandler`

        :param job: The download to convert.
        :type job: :class:`~harness_designer.process.pool.Job`

        :param use_loose_tessellation: Whether to use the coarse tessellation.
        :type use_loose_tessellation: bool

        :param cancelled: Set by the caller to give up on the conversion.
        :type cancelled: :class:`~threading.Event`
        """

        self.handler = handler
        self.job = job
        self.use_loose_tessellation = use_loose_tessellation
        self.cancelled = cancelled
        self.exception = None

        threading.Thread.__init__(self, name='model_conversion')
        self.daemon = True

    def _step(self, step: int) -> None:
        """
        Record and report that a step was reached.

        :param step: The step.
        :type step: int

        :raises _Cancelled: If the conversion has been given up on.
        """

        if self.cancelled.is_set():
            raise _Cancelled()

        self.job.data['step'] = step
        self.handler.manager.model_step(self.job, step)

    def _error(self, **fields: Any) -> None:
        """
        Report that the conversion failed.

        :param fields: Error details added to the job's data.
        :type fields: Any

        :raises _Cancelled: If the conversion has been given up on.
        """

        if self.cancelled.is_set():
            raise _Cancelled()

        message = self.job.data

        message.update(fields)

        self.handler.manager.model_error(self.job, message, MODEL_ERROR_TITLE)

    def run(self) -> None:
        """
        Thread body: open a connection, convert, and close it.

        An unexpected exception is kept in ``exception`` for the waiting thread.
        """

        connector = None

        try:
            connector = self.handler.connect()
            self._convert(connector)

        except _Cancelled:
            pass

        except Exception as err:  # NOQA
            self.exception = err

        finally:
            if connector is not None:
                connector.close()

    def _convert(self, connector: "_db_broker.BaseConnector") -> None:
        """
        Download the model, convert it and record the result.

        Steps 1 to 11 are reported along the way. Expected failures are reported
        through :meth:`_error` and end the conversion. The downloaded source
        file is removed once the database row has been updated.

        :param connector: This thread's database connection.
        :type connector: :class:`~harness_designer.process.db_broker.BaseConnector`

        :raises _Cancelled: If the conversion has been given up on.
        """

        message = self.job.data

        model_id = message['id']
        model_dir = message['path']

        self._step(1)

        connector.execute(f'SELECT target_count, aggressiveness, '
                          f'update_rate, iterations, simplify, '
                          f'path FROM models3d WHERE id=?;', (model_id,))

        model_data = connector.fetchall()

        if not model_data:
            self._error(err_msg='invalid database row', err_no=-10001,
                        allow_retry=False)
            return

        self._step(2)

        (target_count, aggressiveness, update_rate,
         iterations, simplify, path) = model_data[0]

        if not path:
            self._error(err_msg='invalid model url/path', err_no=-10002,
                        allow_retry=True)
            return

        self._step(3)

        try:
            file_path = _resources.collect_resource(
                connector, _resources.RESOURCE_TYPE_MODEL, path)
        except _resources.RequestsError as err:
            self._error(err_no=err.code, err_msg=err.__msg__,
                        traceback=''.join(traceback.format_exception(err)),
                        allow_retry=True)
            return

        # catchall for all other resource exceptions
        except _resources.ResourceException as err:
            self._error(err_no=err.code, err_msg=err.__msg__,  # NOQA
                        err_path=err.path,  # NOQA
                        traceback=''.join(traceback.format_exception(err)),
                        allow_retry=False)
            return

        if file_path is None:
            self._error(
                err_no=-10003, allow_retry=False,
                err_msg=f'This should not occur "models3d" ({model_id})')
            return

        self._step(4)

        model_path, file_type_id = file_path

        connector.execute(
            f'SELECT extension FROM file_types WHERE id=?;', (file_type_id,))

        rows = connector.fetchall()

        if not rows:
            self._error(err_msg='unsupported file type', err_no=-10004,
                        allow_retry=False)
            return

        ext = rows[0][0]

        self._step(5)

        if not os.path.exists(model_path):
            self._error(err_msg=f'file does not exist ("{model_path}")',
                        err_no=-10005, allow_retry=False)
            return

        if ext.lower() in ('step', 'stp'):
            assembly_markers = _find_assembly_markers(model_path)

            if assembly_markers:
                self._error(
                    err_msg=(
                        f'Manufacturer "{message["mfg"]}", part number '
                        f'"{message["part_number"]}": this STEP file bundles multiple '
                        f'assembled part instances instead of a single part (found: '
                        f'{", ".join(assembly_markers)}). Mesh simplification has no '
                        f'way to reduce triangle count across bodies it does not know '
                        f'are related, so this file needs to be split into separate '
                        f'model files -- one per part -- before it can be imported.'),
                    err_no=-10006, allow_retry=False, model_path=model_path)
                return

        try:
            vertices, faces = _load(
                model_path,
                use_loose_tessellation=self.use_loose_tessellation)
        except ModelLoadError as err:
            self._error(
                err_msg=(f'Manufacturer "{message["mfg"]}", part number '
                         f'"{message["part_number"]}": the {ext.upper()} '
                         f'file {err}'),
                err_no=-10007, allow_retry=False, model_path=model_path)
            return

        vertices = _center_model(vertices)

        if simplify:
            self._step(6)

            vertices, faces = _reduce_triangles(
                vertices, faces, target_count, aggressiveness, iterations
            )

        self._step(7)

        packed, vertex_count = _utils.compute_normals(vertices, faces)

        self._step(8)

        # The packed array is saved as an uncompressed .hdm file: a
        # short text header (see utils/hdm.py) followed by the plain
        # .npy data. The main thread opens the file as a numpy memory map
        # and streams it straight into the GPU vertex buffer.
        unpacked_verts = packed[:vertex_count * 3].reshape(-1, 3)
        aabb1, aabb2 = _utils.compute_aabb(unpacked_verts)

        aabb = np.array(
            [aabb1.as_float, aabb2.as_float], dtype=np.float32)

        aabb = [[float(str(item2)) for item2 in item1]
                for item1 in aabb.tolist()]

        obb = _utils.compute_obb(aabb1, aabb2)

        obb = [[float(str(item2)) for item2 in item1]
               for item1 in obb.tolist()]

        uuid = str(_uuid.uuid4())

        directory = os.path.join(model_dir, uuid[:2])
        os.makedirs(directory, exist_ok=True)

        # nothing is written for a conversion the watchdog gave up on
        if self.cancelled.is_set():
            raise _Cancelled()

        _utils.save_hdm(os.path.join(
            directory, f'{uuid}{_utils.HDM_EXTENSION}'), packed)

        self._step(9)

        # Only DB writes permitted here: uuid, file_type_id and the model
        # metadata (vertex_count, aabb, obb).
        connector.execute('UPDATE models3d SET file_type_id=?, uuid=?, '
                          'vertex_count=?, aabb=?, obb=? WHERE id=?;',
                          (file_type_id, uuid, vertex_count,
                           str(aabb), str(obb), model_id))

        connector.commit()

        self._step(10)

        os.remove(model_path)

        # Step 11: final success; the main thread updates resource_state.
        self._step(11)


class ModelHandler(_pool.Handler):
    """
    Download and convert models.

    Each job is converted on a thread of its own that the pool's thread waits
    for, up to the watchdog time.

    * manager: The :class:`~harness_designer.process.manager.ProcessManager`
               that gets the progress and the errors.
    """

    def __init__(self, credentials: dict[str, Any],
                 manager: "_manager.ProcessManager"):

        """
        Store how to open the database and who to report to.

        :param credentials: How to open the database, as
                            ``db_broker.connect_to_database`` wants it.
        :type credentials: dict[str, Any]

        :param manager: Gets the progress and the errors.
        :type manager: :class:`~harness_designer.process.manager.ProcessManager`
        """

        self._credentials = credentials
        self.manager = manager

    def connect(self) -> "_db_broker.BaseConnector":
        """
        Open a database connection for a conversion.

        :returns: The connector.
        :rtype: :class:`~harness_designer.process.db_broker.BaseConnector`

        :raises RuntimeError: If the database type is unknown.
        """

        from . import db_broker

        connector = db_broker.connect_to_database(self._credentials)

        if connector is None:
            raise RuntimeError('MODEL DOWNLOADER: unknown database type')

        return connector

    def open(self) -> None:
        """
        Set up nothing for a pool thread.

        A conversion opens the connection it uses itself.
        """

        # a conversion opens the connection it uses itself
        return None

    def close(self, state: None) -> None:
        """
        Release nothing when a pool thread ends.

        :param state: What :meth:`open` returned, always ``None``.
        :type state: None
        """

        pass

    def _convert(self, job: _pool.Job, use_loose_tessellation: bool,
                 timeout: float) -> bool:

        """
        Convert on a new thread and wait for it.

        When it does not finish in time it is marked cancelled and left to end
        on its own. An unexpected exception in it is reported with :meth:`fail`.

        :param job: The download to convert.
        :type job: :class:`~harness_designer.process.pool.Job`

        :param use_loose_tessellation: Whether to use the coarse tessellation.
        :type use_loose_tessellation: bool

        :param timeout: Longest time to wait, seconds.
        :type timeout: float

        :returns: ``False`` when it did not finish in *timeout* seconds.
        :rtype: bool
        """

        cancelled = threading.Event()

        conversion = _Conversion(
            self, job, use_loose_tessellation, cancelled)

        conversion.start()
        conversion.join(timeout)

        if conversion.is_alive():
            cancelled.set()

            return False

        if conversion.exception is not None:
            trace = ''.join(traceback.format_exception(conversion.exception))

            self.fail(job, -10000, 'Unknown Error', trace)

        return True

    def run(self, state: None, job: _pool.Job) -> None:
        """
        Convert one model under the watchdog.

        A timeout on the default tessellation is retried once with the coarse
        one; a second timeout is reported as the error.

        :param state: Unused, always ``None``.
        :type state: None

        :param job: The download to convert.
        :type job: :class:`~harness_designer.process.pool.Job`
        """

        timeout = float(_config.Config.resources.model_watchdog_timeout)

        if self._convert(job, job.data['use_loose_tessellation'], timeout):
            return

        if not job.data['use_loose_tessellation']:
            # The default (tight) tessellation hung the watchdog: try once
            # more with the coarser settings, without bothering the user.
            # Only a second timeout is a failure.
            _logger.info(
                f'MODEL PROCESS: watchdog timeout on default tessellation '
                f'for part "{job.data["part_number"]}" -- retrying with '
                f'coarser tessellation settings.')

            job.data['use_loose_tessellation'] = True

            if self._convert(job, True, timeout):
                return

        message = job.data

        message['err_no'] = -10100
        message['err_msg'] = 'watchdog timeout'
        message['allow_retry'] = False

        self.manager.model_error(job, message, MODEL_WATCHDOG_TITLE)

    def fail(self, job: _pool.Job, err_no: int, err_msg: str, trace: str) -> None:
        """
        Report a conversion that ended in an error nothing else handled.

        :param job: The download.
        :type job: :class:`~harness_designer.process.pool.Job`

        :param err_no: Error number; a retry is allowed only for ``-20000``.
        :type err_no: int

        :param err_msg: Error message.
        :type err_msg: str

        :param trace: Formatted traceback.
        :type trace: str
        """

        message = job.data

        message['err_no'] = err_no
        message['err_msg'] = err_msg
        message['tb'] = trace
        message['allow_retry'] = err_no == -20000

        self.manager.model_error(job, message, MODEL_ERROR_TITLE)
