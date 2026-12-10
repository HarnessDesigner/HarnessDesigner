# © 2025-2026 Kevin G. Schlosser

"""
Export triangle meshes to CAD and mesh file formats.

Two independent backends work on the same ``(verts, normals)`` buffers, with no
shared intermediate mesh type:

* OCP (OpenCascade): IGES, BREP and VRML.
* pyassimp (libassimp): OBJ, OPENGEX, PLY, 3DS, ASSBIN, ASSXML, COLLADA, FBX,
  STL, X, X3D, GLTF, 3MF, PBRT, ASSJSON and STEP.

The ``EXPORT_TYPE_*`` constants number the formats, and ``FILE_WILDCARDS``,
``FORMAT_NAMES``, ``OCP_FORMAT_STRINGS`` and ``ASSIMP_FORMAT_IDS`` map them to
file dialog filters, display names and backend format ids.
"""

from typing import Any
from collections.abc import Callable

import ctypes
from pyassimp import structs
from OCP.gp import gp_Dir
from OCP.gp import gp_Pnt
from OCP.Poly import Poly_Triangulation, Poly_Triangle
from OCP.TopLoc import TopLoc_Location
from OCP.BRep import BRep_Builder
from OCP.TopoDS import TopoDS_Face
import numpy as np
import pyassimp.core as _assimp

from .. import check_types as _check_types


# Packed array layout produced by compute_normals() in utils.py:
#   [0   : n*3)  triangle-soup vertex positions  (n verts × 3 floats)
#   [n*3 : n*6)  smooth normals per vertex
#   [n*6 : n*9)  face normals per vertex
# where n = vertex_count = F*3  (F triangles × 3 verts)


@_check_types.do
def _unpack(packed: np.ndarray, vertex_count: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Split a packed mesh buffer into its three arrays.

    The buffer is the layout produced by ``compute_normals()``: ``vertex_count``
    triangle-soup positions, then the same number of smooth normals, then the same
    number of face normals, three floats each.

    :param packed: Flat packed array.
    :type packed: np.ndarray

    :param vertex_count: Number of vertices, three per triangle.
    :type vertex_count: int

    :returns: ``(verts, smooth_normals, face_normals)``, each of shape
              ``(vertex_count, 3)``, as views into ``packed``.
    :rtype: tuple[np.ndarray, np.ndarray, np.ndarray]
    """

    n = vertex_count
    verts = packed[:n * 3].reshape(-1, 3)
    smooth = packed[n * 3:n * 6].reshape(-1, 3)
    face_n = packed[n * 6:n * 9].reshape(-1, 3)

    return verts, smooth, face_n


# ---------------------------------------------------------------------------
# OCP path — BREP / IGES / VRML
# ---------------------------------------------------------------------------

@_check_types.do
def _safe_dir(nx: float, ny: float, nz: float) -> gp_Dir:
    """
    Build a ``gp_Dir`` from a normal, tolerating a zero-length one.

    :param nx: X component.
    :type nx: float

    :param ny: Y component.
    :type ny: float

    :param nz: Z component.
    :type nz: float

    :returns: The direction, or ``(0, 0, 1)`` when the vector has no length.
    :rtype: :class:`OCP.gp.gp_Dir`
    """

    if nx * nx + ny * ny + nz * nz < 1e-12:
        return gp_Dir(0.0, 0.0, 1.0)

    return gp_Dir(float(nx), float(ny), float(nz))


@_check_types.do
def _build_ocp_face(verts: np.ndarray, normals: np.ndarray) -> TopoDS_Face:
    """
    Build a triangulated OpenCascade face from a triangle soup.

    :param verts: Vertex positions, shape ``(N, 3)``, three per triangle.
    :type verts: np.ndarray

    :param normals: Normal of each vertex, shape ``(N, 3)``.
    :type normals: np.ndarray

    :returns: A face that carries only the triangulation and its normals.
    :rtype: :class:`OCP.TopoDS.TopoDS_Face`
    """

    n_verts = len(verts)
    n_tris = n_verts // 3

    tri = Poly_Triangulation(n_verts, n_tris, False, True)  # hasUV=False, hasNormals=True

    for i in range(n_verts):
        tri.SetNode(i + 1, gp_Pnt(float(verts[i, 0]), float(verts[i, 1]), float(verts[i, 2])))
        tri.SetNormal(i + 1, _safe_dir(normals[i, 0], normals[i, 1], normals[i, 2]))

    for i in range(n_tris):
        tri.SetTriangle(i + 1, Poly_Triangle(i * 3 + 1, i * 3 + 2, i * 3 + 3))

    builder = BRep_Builder()
    face = TopoDS_Face()
    builder.MakeFace(face)
    builder.UpdateFace(face, tri, TopLoc_Location(), 1e-7)

    return face


@_check_types.do
def _export_ocp(
    packed: np.ndarray,
    vertex_count: int,
    path: str,
    fmt: str
) -> None:
    """
    Export a packed mesh buffer via OCP/OCCT.

    The second array of the packed buffer (the smooth normals) supplies the normals.

    :param packed: Flat float32 array from ``compute_normals()``.
    :type packed: np.ndarray

    :param vertex_count: Second return value of ``compute_normals()``.
    :type vertex_count: int

    :param path: Output file path.
    :type path: str

    :param fmt: ``'brep'``, ``'iges'`` or ``'vrml'``, case-insensitive.
    :type fmt: str

    :raises ValueError: ``fmt`` is not one of the three formats.
    """

    verts, _, normals = _unpack(packed, vertex_count)
    shape = _build_ocp_face(verts, normals)

    fmt = fmt.lower()

    if fmt == 'brep':
        from OCP.BRepTools import BRepTools
        BRepTools.Write_s(shape, path)

    elif fmt == 'iges':
        from OCP.IGESControl import IGESControl_Writer
        writer = IGESControl_Writer()
        writer.AddShape(shape)
        writer.ComputeModel()
        writer.Write(path)

    elif fmt == 'vrml':
        from OCP.VrmlAPI import VrmlAPI_Writer
        writer = VrmlAPI_Writer()
        writer.Write(shape, path)

    else:
        raise ValueError(f'Unknown OCP export format: {fmt!r}  (expected brep/iges/vrml)')


# ---------------------------------------------------------------------------
# pyassimp path — OBJ, PLY, STL, COLLADA, FBX, GLTF, etc.
# ---------------------------------------------------------------------------

@_check_types.do
def _build_assimp_scene(verts: np.ndarray, normals: np.ndarray) -> tuple[structs.Scene, list[Any]]:
    """
    Construct a minimal assimp scene structure that points at the mesh data.

    The scene holds one mesh, one material with no properties and a root node with an
    identity transform, all wired together with raw ctypes pointers.

    :param verts: Vertex positions, shape ``(N, 3)``, three per triangle.
    :type verts: np.ndarray

    :param normals: Normal of each vertex, shape ``(N, 3)``.
    :type normals: np.ndarray

    :returns: ``(scene, refs)``. ``refs`` holds every ctypes allocation the scene's
              pointers refer to and must be kept alive until after
              ``pyassimp.export()`` returns.
    :rtype: tuple[:class:`pyassimp.structs.Scene`, list[Any]]
    """

    n_verts = len(verts)
    n_tris = n_verts // 3
    _AI_PRIMITIVE_TRIANGLES = 4

    # -- vertex positions -------------------------------------------------
    VArr = structs.Vector3D * n_verts
    v_arr = VArr()
    for i in range(n_verts):
        v_arr[i].x = float(verts[i, 0])
        v_arr[i].y = float(verts[i, 1])
        v_arr[i].z = float(verts[i, 2])

    # -- normals ----------------------------------------------------------
    n_arr = VArr()
    for i in range(n_verts):
        n_arr[i].x = float(normals[i, 0])
        n_arr[i].y = float(normals[i, 1])
        n_arr[i].z = float(normals[i, 2])

    # -- faces (each face owns a small 3-element index array) -------------
    FArr = structs.Face * n_tris
    f_arr = FArr()
    idx_bufs = []                          # must outlive the scene
    for i in range(n_tris):
        IdxArr = ctypes.c_uint * 3
        idx = IdxArr(i * 3, i * 3 + 1, i * 3 + 2)
        idx_bufs.append(idx)
        f_arr[i].mNumIndices = 3
        f_arr[i].mIndices = idx

    # -- mesh -------------------------------------------------------------
    mesh = structs.Mesh()
    mesh.mPrimitiveTypes = _AI_PRIMITIVE_TRIANGLES
    mesh.mNumVertices = n_verts
    mesh.mNumFaces = n_tris
    mesh.mVertices = ctypes.cast(v_arr, ctypes.POINTER(structs.Vector3D))
    mesh.mNormals = ctypes.cast(n_arr, ctypes.POINTER(structs.Vector3D))
    mesh.mFaces = ctypes.cast(f_arr, ctypes.POINTER(structs.Face))
    mesh.mMaterialIndex = 0

    # -- material (minimal: zero properties) ------------------------------
    mat = structs.Material()
    mat.mNumProperties = 0
    mat.mNumAllocated = 0

    # -- root node --------------------------------------------------------
    mesh_idx_buf = (ctypes.c_uint * 1)(0)
    node = structs.Node()
    node.mNumMeshes = 1
    node.mMeshes = mesh_idx_buf
    node.mNumChildren = 0
    # identity transform
    node.mTransformation.a1 = 1.0
    node.mTransformation.b2 = 1.0
    node.mTransformation.c3 = 1.0
    node.mTransformation.d4 = 1.0

    # -- pointer arrays ---------------------------------------------------
    mesh_ptr = ctypes.pointer(mesh)
    MeshPArr = ctypes.POINTER(structs.Mesh) * 1
    mesh_p_arr = MeshPArr(mesh_ptr)

    mat_ptr = ctypes.pointer(mat)
    MatPArr = ctypes.POINTER(structs.Material) * 1
    mat_p_arr = MatPArr(mat_ptr)

    node_ptr = ctypes.pointer(node)

    # -- scene ------------------------------------------------------------
    scene = structs.Scene()
    scene.mFlags = 0
    scene.mRootNode = node_ptr
    scene.mNumMeshes = 1
    scene.mMeshes = ctypes.cast(mesh_p_arr, ctypes.POINTER(ctypes.POINTER(structs.Mesh)))
    scene.mNumMaterials = 1
    scene.mMaterials = ctypes.cast(mat_p_arr, ctypes.POINTER(ctypes.POINTER(structs.Material)))

    refs = [v_arr, n_arr, f_arr, idx_bufs,
            mesh, mat, node,
            mesh_ptr, mat_ptr, node_ptr,
            mesh_idx_buf, mesh_p_arr, mat_p_arr]

    return scene, refs


@_check_types.do
def _export_assimp(
    packed: np.ndarray,
    vertex_count: int,
    path: str,
    file_type: str
) -> None:
    """
    Export a packed mesh buffer via pyassimp/libassimp.

    The second array of the packed buffer (the smooth normals) supplies the normals.

    :param packed: Flat float32 array from ``compute_normals()``.
    :type packed: np.ndarray

    :param vertex_count: Second return value of ``compute_normals()``.
    :type vertex_count: int

    :param path: Output file path.
    :type path: str

    :param file_type: Assimp exporter id, e.g. ``'obj'``, ``'stl'``, ``'collada'``,
                      ``'fbx'``, ``'gltf2'``, ``'ply'``, ``'3ds'``, ``'x3d'``,
                      ``'assxml'`` or ``'stp'``.
    :type file_type: str
    """

    verts, _, normals = _unpack(packed, vertex_count)

    scene, refs = _build_assimp_scene(verts, normals)
    try:
        _assimp.export(scene, path, file_type)
    finally:
        del refs


@_check_types.do
def _build_ocp_face_with_progress(verts: np.ndarray, normals: np.ndarray,
                                   progress_cb: Callable[[int, int, str], None] | None = None) -> TopoDS_Face:
    """
    Build a triangulated OpenCascade face, reporting progress as it goes.

    :param verts: Vertex positions, shape ``(N, 3)``, three per triangle.
    :type verts: np.ndarray

    :param normals: Normal of each vertex, shape ``(N, 3)``.
    :type normals: np.ndarray

    :param progress_cb: Called as ``progress_cb(current, total, label)``, or
                        ``None``.
    :type progress_cb: Callable[[int, int, str], None] | None

    :returns: A face that carries only the triangulation and its normals.
    :rtype: :class:`OCP.TopoDS.TopoDS_Face`
    """

    n_verts = len(verts)
    n_tris = n_verts // 3
    total = n_verts + n_tris
    _step = max(1, total // 200)

    tri = Poly_Triangulation(n_verts, n_tris, False, True)  # hasUV=False, hasNormals=True

    for i in range(n_verts):
        tri.SetNode(i + 1, gp_Pnt(float(verts[i, 0]), float(verts[i, 1]), float(verts[i, 2])))
        tri.SetNormal(i + 1, _safe_dir(normals[i, 0], normals[i, 1], normals[i, 2]))
        if progress_cb and i % _step == 0:
            progress_cb(i, total, 'Building OCP nodes & normals')

    for i in range(n_tris):
        tri.SetTriangle(i + 1, Poly_Triangle(i * 3 + 1, i * 3 + 2, i * 3 + 3))
        if progress_cb and i % max(1, n_tris // 50) == 0:
            progress_cb(n_verts + i, total, 'Building OCP triangles')

    builder = BRep_Builder()
    face = TopoDS_Face()
    builder.MakeFace(face)
    builder.UpdateFace(face, tri, TopLoc_Location(), 1e-7)

    return face


@_check_types.do
def _build_assimp_scene_with_progress(verts: np.ndarray, normals: np.ndarray,
                                       progress_cb: Callable[[int, int, str], None] | None = None
                                       ) -> tuple[structs.Scene, list[Any]]:
    """
    Construct the assimp scene structure, reporting progress as it goes.

    Builds the same structure as :func:`_build_assimp_scene`.

    :param verts: Vertex positions, shape ``(N, 3)``, three per triangle.
    :type verts: np.ndarray

    :param normals: Normal of each vertex, shape ``(N, 3)``.
    :type normals: np.ndarray

    :param progress_cb: Called as ``progress_cb(current, total, label)``, or
                        ``None``.
    :type progress_cb: Callable[[int, int, str], None] | None

    :returns: ``(scene, refs)``. ``refs`` must be kept alive until after
              ``pyassimp.export()`` returns.
    :rtype: tuple[:class:`pyassimp.structs.Scene`, list[Any]]
    """

    n_verts = len(verts)
    n_tris = n_verts // 3
    total = n_verts * 2 + n_tris
    _step = max(1, total // 200)

    _AI_PRIMITIVE_TRIANGLES = 4

    VArr = structs.Vector3D * n_verts
    v_arr = VArr()
    for i in range(n_verts):
        v_arr[i].x = float(verts[i, 0])
        v_arr[i].y = float(verts[i, 1])
        v_arr[i].z = float(verts[i, 2])
        if progress_cb and i % _step == 0:
            progress_cb(i, total, 'Filling vertex positions')

    n_arr = VArr()
    for i in range(n_verts):
        n_arr[i].x = float(normals[i, 0])
        n_arr[i].y = float(normals[i, 1])
        n_arr[i].z = float(normals[i, 2])
        if progress_cb and i % _step == 0:
            progress_cb(n_verts + i, total, 'Filling normals')

    FArr = structs.Face * n_tris
    f_arr = FArr()
    idx_bufs = []
    for i in range(n_tris):
        IdxArr = ctypes.c_uint * 3
        idx = IdxArr(i * 3, i * 3 + 1, i * 3 + 2)
        idx_bufs.append(idx)
        f_arr[i].mNumIndices = 3
        f_arr[i].mIndices = idx
        if progress_cb and i % max(1, n_tris // 50) == 0:
            progress_cb(n_verts * 2 + i, total, 'Building face index table')

    mesh = structs.Mesh()
    mesh.mPrimitiveTypes = _AI_PRIMITIVE_TRIANGLES
    mesh.mNumVertices = n_verts
    mesh.mNumFaces = n_tris
    mesh.mVertices = ctypes.cast(v_arr, ctypes.POINTER(structs.Vector3D))
    mesh.mNormals = ctypes.cast(n_arr, ctypes.POINTER(structs.Vector3D))
    mesh.mFaces = ctypes.cast(f_arr, ctypes.POINTER(structs.Face))
    mesh.mMaterialIndex = 0

    mat = structs.Material()
    mat.mNumProperties = 0
    mat.mNumAllocated = 0

    mesh_idx_buf = (ctypes.c_uint * 1)(0)
    node = structs.Node()
    node.mNumMeshes = 1
    node.mMeshes = mesh_idx_buf
    node.mNumChildren = 0
    node.mTransformation.a1 = 1.0
    node.mTransformation.b2 = 1.0
    node.mTransformation.c3 = 1.0
    node.mTransformation.d4 = 1.0

    mesh_ptr = ctypes.pointer(mesh)
    MeshPArr = ctypes.POINTER(structs.Mesh) * 1
    mesh_p_arr = MeshPArr(mesh_ptr)

    mat_ptr = ctypes.pointer(mat)
    MatPArr = ctypes.POINTER(structs.Material) * 1
    mat_p_arr = MatPArr(mat_ptr)

    node_ptr = ctypes.pointer(node)

    scene = structs.Scene()
    scene.mFlags = 0
    scene.mRootNode = node_ptr
    scene.mNumMeshes = 1
    scene.mMeshes = ctypes.cast(mesh_p_arr, ctypes.POINTER(ctypes.POINTER(structs.Mesh)))
    scene.mNumMaterials = 1
    scene.mMaterials = ctypes.cast(mat_p_arr, ctypes.POINTER(ctypes.POINTER(structs.Material)))

    refs = [v_arr, n_arr, f_arr, idx_bufs,
            mesh, mat, node,
            mesh_ptr, mat_ptr, node_ptr,
            mesh_idx_buf, mesh_p_arr, mat_p_arr]

    return scene, refs


@_check_types.do
def export_ocp(verts: np.ndarray, normals: np.ndarray, path: str, fmt: str,
               progress_cb: Callable[[int, int, str], None] | None = None) -> None:
    """
    Export a mesh to BREP, IGES or VRML via OCP/OCCT.

    :param verts: Vertex positions, float32 array of shape ``(N, 3)``, three per
                  triangle.
    :type verts: np.ndarray

    :param normals: Normal of each vertex, float32 array of shape ``(N, 3)``.
    :type normals: np.ndarray

    :param path: Output file path.
    :type path: str

    :param fmt: ``'brep'``, ``'iges'`` or ``'vrml'``, case-insensitive.
    :type fmt: str

    :param progress_cb: Called periodically as
                        ``progress_cb(current, total, phase)``. It is called with
                        ``current`` and ``total`` of ``-1`` just before the file is
                        written.
    :type progress_cb: Callable[[int, int, str], None] | None

    :raises ValueError: ``fmt`` is not one of the three formats.
    """

    fmt = fmt.lower()

    if fmt == 'brep':
        from OCP.BRepTools import BRepTools
        face = _build_ocp_face_with_progress(verts, normals, progress_cb)
        if progress_cb:
            progress_cb(-1, -1, 'Writing BREP file')
        BRepTools.Write_s(face, path)

    elif fmt == 'iges':
        from OCP.IGESControl import IGESControl_Writer
        face = _build_ocp_face_with_progress(verts, normals, progress_cb)
        if progress_cb:
            progress_cb(-1, -1, 'Writing IGES file')
        writer = IGESControl_Writer()
        writer.AddShape(face)
        writer.ComputeModel()
        writer.Write(path)

    elif fmt == 'vrml':
        from OCP.VrmlAPI import VrmlAPI_Writer
        face = _build_ocp_face_with_progress(verts, normals, progress_cb)
        if progress_cb:
            progress_cb(-1, -1, 'Writing VRML file')
        writer = VrmlAPI_Writer()
        writer.Write(face, path)

    else:
        raise ValueError(f'Unknown OCP export format: {fmt!r}')


@_check_types.do
def export_assimp(verts: np.ndarray, normals: np.ndarray, path: str, file_type: str,
                  progress_cb: Callable[[int, int, str], None] | None = None) -> None:
    """
    Export a mesh via pyassimp/libassimp.

    :param verts: Vertex positions, float32 array of shape ``(N, 3)``, three per
                  triangle.
    :type verts: np.ndarray

    :param normals: Normal of each vertex, float32 array of shape ``(N, 3)``.
    :type normals: np.ndarray

    :param path: Output file path.
    :type path: str

    :param file_type: Assimp exporter id, e.g. ``'obj'``, ``'gltf2'`` or ``'stl'``.
    :type file_type: str

    :param progress_cb: Called periodically as
                        ``progress_cb(current, total, phase)``. It is called with
                        ``current`` and ``total`` of ``-1`` just before the file is
                        written.
    :type progress_cb: Callable[[int, int, str], None] | None
    """

    scene, refs = _build_assimp_scene_with_progress(verts, normals, progress_cb)
    try:
        if progress_cb:
            progress_cb(-1, -1, f'Writing {file_type.upper()} file')
        _assimp.export(scene, path, file_type)
    finally:
        del refs


# cadquery-ocp
EXPORT_TYPE_BREP = 1
EXPORT_TYPE_IGES = 2
EXPORT_TYPE_VRML = 3

# pyassimp
EXPORT_TYPE_OBJ = 4
EXPORT_TYPE_OPENGEX = 5
EXPORT_TYPE_GLTF = 6
EXPORT_TYPE_PLY = 7
EXPORT_TYPE_3DS = 8
EXPORT_TYPE_ASSBIN = 9
EXPORT_TYPE_ASSXML = 10
EXPORT_TYPE_COLLADA = 11
EXPORT_TYPE_FBX = 12
EXPORT_TYPE_STL = 13
EXPORT_TYPE_DIRECTX = 14
EXPORT_TYPE_X3D = 15
EXPORT_TYPE_3MF = 16
EXPORT_TYPE_PBRT = 17
EXPORT_TYPE_ASSJSON = 18
EXPORT_TYPE_STEP = 19


FILE_WILDCARDS = {
    EXPORT_TYPE_BREP:    "Open Cascade (brep)|*.brep|",
    EXPORT_TYPE_IGES:    "IGES (igs; iges)|*.igs;*.iges|",
    EXPORT_TYPE_VRML:    "VRML (vrml; wrl)|*.vrml;*.wrl|",
    EXPORT_TYPE_OBJ:     "Wavefront Object (obj)|*.obj|",
    EXPORT_TYPE_OPENGEX: "OpenGEX-Fomat (ogex)|*.ogex|",
    EXPORT_TYPE_GLTF:    "glTF (glTF)|*.glTF|",
    EXPORT_TYPE_PLY:     "Polygon File Format (ply)|*.ply|",
    EXPORT_TYPE_3DS:     "3D Studio Max (3ds; ase)|*.3ds;*.ase|",
    EXPORT_TYPE_ASSBIN:  "ASSBIN (assbin)|*.assbin|",
    EXPORT_TYPE_ASSXML:  "ASSXML (assxml)|*.assxml|",
    EXPORT_TYPE_COLLADA: "Collada (dae)|*.dae|",
    EXPORT_TYPE_FBX:     "FBX-Format (fbx)|*.fbx|",
    EXPORT_TYPE_STL:     "STL (stl)|*.stl|",
    EXPORT_TYPE_DIRECTX: "DirectX X (x)|*.x|",
    EXPORT_TYPE_X3D:     "Extensible 3D (x3d; x3db; x3dz; x3dbz)|*.x3d;*.x3db;*.x3dz;*.x3dbz|",
    EXPORT_TYPE_3MF:     "3MF (3mf)|*.3mf|",
    EXPORT_TYPE_PBRT:    "PBRT (pbrt)|*.pbrt|",
    EXPORT_TYPE_ASSJSON: "ASSJSON (assjson)|*.assjson|",
    EXPORT_TYPE_STEP:    "STEP (stp; step)|*.stp;*.step|",
}

FORMAT_NAMES = {
    EXPORT_TYPE_BREP:    'BREP (Open Cascade)',
    EXPORT_TYPE_IGES:    'IGES',
    EXPORT_TYPE_VRML:    'VRML',
    EXPORT_TYPE_OBJ:     'OBJ (Wavefront)',
    EXPORT_TYPE_COLLADA: 'Collada (DAE)',
    EXPORT_TYPE_FBX:     'FBX',
    EXPORT_TYPE_GLTF:    'GLTF 2.0',
    EXPORT_TYPE_PLY:     'PLY',
    EXPORT_TYPE_STL:     'STL',
    EXPORT_TYPE_3DS:     '3D Studio Max (3DS)',
    EXPORT_TYPE_X3D:     'Extensible 3D (X3D)',
    EXPORT_TYPE_3MF:     '3MF',
    EXPORT_TYPE_STEP:    'STEP',
    EXPORT_TYPE_DIRECTX: 'DirectX X',
    EXPORT_TYPE_OPENGEX: 'OpenGEX',
    EXPORT_TYPE_ASSBIN:  'ASSBIN',
    EXPORT_TYPE_ASSXML:  'ASSXML',
    EXPORT_TYPE_ASSJSON: 'ASSJSON',
    EXPORT_TYPE_PBRT:    'PBRT',
}

OCP_FORMAT_STRINGS = {
    EXPORT_TYPE_BREP: 'brep',
    EXPORT_TYPE_IGES: 'iges',
    EXPORT_TYPE_VRML: 'vrml',
}

ASSIMP_FORMAT_IDS = {
    EXPORT_TYPE_OBJ:     'obj',
    EXPORT_TYPE_OPENGEX: 'ogex',
    EXPORT_TYPE_GLTF:    'gltf2',
    EXPORT_TYPE_PLY:     'ply',
    EXPORT_TYPE_3DS:     '3ds',
    EXPORT_TYPE_ASSBIN:  'assbin',
    EXPORT_TYPE_ASSXML:  'assxml',
    EXPORT_TYPE_COLLADA: 'collada',
    EXPORT_TYPE_FBX:     'fbx',
    EXPORT_TYPE_STL:     'stl',
    EXPORT_TYPE_DIRECTX: 'x',
    EXPORT_TYPE_X3D:     'x3d',
    EXPORT_TYPE_3MF:     '3mf',
    EXPORT_TYPE_PBRT:    'pbrt',
    EXPORT_TYPE_ASSJSON: 'assjson',
    EXPORT_TYPE_STEP:    'stp',
}
