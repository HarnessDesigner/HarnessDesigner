# © 2025-2026 Kevin G. Schlosser

"""
Stateless helper functions shared by the whole application.

Each helper lives in its own submodule.  This package re-exports the public
names so that callers can write ``utils.remap(...)`` without knowing which
submodule a helper is defined in.

* :mod:`~harness_designer.utils.wire_conversions`: AWG, mm² and diameter
                                                   conversions.
* :mod:`~harness_designer.utils.remap`: Linear value-range conversion.
* :mod:`~harness_designer.utils.ui_utils`: Qt layout helper and file-dialog
                                           filters.
* :mod:`~harness_designer.utils.snap_pool`: Nearest-point snapping.
* :mod:`~harness_designer.utils.paths`: Application-data and documents
                                        directories.
* :mod:`~harness_designer.utils.mesh_normals`: Vertex and face normals.
* :mod:`~harness_designer.utils.bounding_boxes`: AABB and OBB math.
* :mod:`~harness_designer.utils.model_utils`: Triangle-mesh edge extraction.
* :mod:`~harness_designer.utils.window_geometry`: Multi-monitor window
                                                  centering.
* :mod:`~harness_designer.utils.natural_sort`: Number-aware name sorting.
* :mod:`~harness_designer.utils.hdm`: Reading and writing ``.hdm`` files.
"""

from . import wire_conversions as _wc
from . import remap as _remap
from . import ui_utils as _uu
from . import snap_pool as _snap_pool
from . import paths as _paths
from . import mesh_normals as _mn
from . import bounding_boxes as _bb
from . import model_utils as _mu
from . import window_geometry as _wg
from . import natural_sort as _ns
from . import hdm as _hdm


mm2_to_awg = _wc.mm2_to_awg
awg_to_mm2 = _wc.awg_to_mm2
awg_to_d_in = _wc.awg_to_d_in
awg_to_d_mm = _wc.awg_to_d_mm
d_in_to_d_mm = _wc.d_in_to_d_mm
d_mm_to_mm2 = _wc.d_mm_to_mm2
mm2_to_d_mm = _wc.mm2_to_d_mm
mm2_to_d_in = _wc.mm2_to_d_in
d_mm_to_awg = _wc.d_mm_to_awg
mm2_to_in2 = _wc.mm2_to_in2
in2_to_mm2 = _wc.in2_to_mm2

remap = _remap.remap

HSizer = _uu.HSizer
IMAGE_FILE_WILDCARDS = _uu.IMAGE_FILE_WILDCARDS
MODEL_FILE_WILDCARDS = _uu.MODEL_FILE_WILDCARDS

SnapPool = _snap_pool.SnapPool

get_appdata = _paths.get_appdata
get_documents = _paths.get_documents
SKELETON_WORKER_NAME = _paths.SKELETON_WORKER_NAME

compute_smooth_normals = _mn.compute_smooth_normals
compute_face_normals = _mn.compute_face_normals
compute_normals = _mn.compute_normals
compute_face_indexes = _mn.compute_face_indexes


adjust_aabb = _bb.adjust_aabb
compute_aabb = _bb.compute_aabb
compute_obb = _bb.compute_obb

compute_edges = _mu.compute_edges

safe_center = _wg.safe_center

natural_sort_key = _ns.natural_sort_key

HDM_EXTENSION = _hdm.EXTENSION
save_hdm = _hdm.save
save_hdm_arrays = _hdm.save_arrays
load_hdm = _hdm.load
load_hdm_arrays = _hdm.load_arrays
migrate_hdm = _hdm.migrate


del _wc
del _remap
del _uu
del _snap_pool
del _paths
del _mn
del _bb
del _mu
del _wg
del _ns
del _hdm
