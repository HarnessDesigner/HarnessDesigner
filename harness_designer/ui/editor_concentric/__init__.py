# © 2025-2026 Kevin G. Schlosser

"""
The Concentric Editor dock: the harness, and a sheet per bundled section.

Re-exports
:class:`~harness_designer.ui.editor_concentric.editor_concentric.EditorConcentric`.
"""

from . import editor_concentric as _editor_concentric


EditorConcentric = _editor_concentric.EditorConcentric


del _editor_concentric
