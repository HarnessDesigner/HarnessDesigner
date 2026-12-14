# © 2025-2026 Kevin G. Schlosser

"""
The peg board editor dock.

Re-exports the dock wrapper and its canvas panel from
:mod:`~harness_designer.ui.editor_pegboard.editor_pegboard`.
"""

from . import editor_pegboard as _editor_pegboard


EditorPegboard = _editor_pegboard.EditorPegboard
EditorPegboardPanel = _editor_pegboard.EditorPegboardPanel


del _editor_pegboard
