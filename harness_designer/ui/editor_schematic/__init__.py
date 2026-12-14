# © 2025-2026 Kevin G. Schlosser

"""
The schematic editor dock.

Re-exports the dock wrapper and its canvas panel from
:mod:`~harness_designer.ui.editor_schematic.editor_schematic`.
"""

from . import editor_schematic as _editor_schematic


EditorSchematic = _editor_schematic.EditorSchematic
EditorSchematicPanel = _editor_schematic.EditorSchematicPanel


del _editor_schematic
