# © 2025-2026 Kevin G. Schlosser

"""
Triangle-mesh helpers for imported 3D models.

Turning a CAD solid into triangles is done in
:mod:`~harness_designer.ocp_ops`, not here.
"""

import collections
import sys
import threading
import traceback
import numpy as np
from PySide6 import QtWidgets

from .. import check_types as _check_types


@_check_types.do
def compute_edges(faces: np.ndarray) -> np.ndarray:
    """
    Return the unique edges of a triangle mesh.

    Each triangle contributes three edges.  The two indices of an edge are
    sorted, so an edge shared by two triangles is only listed once.

    :param faces: ``(M, 3)`` array of vertex indices, one row per triangle.
    :type faces: :class:`numpy.ndarray`

    :returns: ``(E, 2)`` array of vertex index pairs.
    :rtype: :class:`numpy.ndarray`
    """

    # Extract all edges from faces
    # Each triangle has 3 edges: (v0,v1), (v1,v2), (v2,v0)
    edges = np.concatenate(
        [
            faces[:, [0, 1]],  # edge between vertex 0 and 1
            faces[:, [1, 2]],  # edge between vertex 1 and 2
            faces[:, [2, 0]]  # edge between vertex 2 and 0
        ], axis=0
    )

    # Sort each edge so that smaller index comes first
    # This ensures (i,j) and (j,i) are treated as the same edge
    edges = np.sort(edges, axis=1)

    # Remove duplicate edges
    edges = np.unique(edges, axis=0)

    return edges
