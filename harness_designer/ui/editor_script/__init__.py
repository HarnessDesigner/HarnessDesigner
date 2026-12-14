# © 2025-2026 Kevin G. Schlosser

"""
The script editor dock, where scraper scripts are written and run.

Re-exports the dock wrapper and its panel from
:mod:`~harness_designer.ui.editor_script.script_editor`.
"""

from . import script_editor as _script_editor


ScriptEditor = _script_editor.ScriptEditor
ScriptEditorPanel = _script_editor.ScriptEditorPanel


del _script_editor
