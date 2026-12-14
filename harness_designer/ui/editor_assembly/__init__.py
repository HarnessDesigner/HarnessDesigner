# © 2025-2026 Kevin G. Schlosser

"""
The assembly editor dock.

Re-exports
:class:`~harness_designer.ui.editor_assembly.editor_assembly.EditorAssembly` and
:class:`~harness_designer.ui.editor_assembly.editor_assembly.EditorAssemblyPanel`.
"""

from . import editor_assembly as _editor_assembly


EditorAssembly = _editor_assembly.EditorAssembly
EditorAssemblyPanel = _editor_assembly.EditorAssemblyPanel


del _editor_assembly
