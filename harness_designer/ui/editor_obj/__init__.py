# © 2025-2026 Kevin G. Schlosser

"""
The object editor dock, which shows the selected object's properties.

Re-exports
:class:`~harness_designer.ui.editor_obj.editorobj.EditorObj`.
"""

from . import editorobj as _editorobj


EditorObj = _editorobj.EditorObj


del _editorobj
