# © 2025-2026 Kevin G. Schlosser

"""
The 3D editor dock.

Re-exports :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3D` and
:class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`.
"""

from . import editor_3d as _editor_3d


Editor3D = _editor_3d.Editor3D
Editor3DPanel = _editor_3d.Editor3DPanel


del _editor_3d
