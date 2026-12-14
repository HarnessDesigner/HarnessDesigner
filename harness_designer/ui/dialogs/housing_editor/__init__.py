# © 2025-2026 Kevin G. Schlosser

"""
The housing editor, for authoring a catalog housing's cavities and accessories.

Re-exports
:class:`~harness_designer.ui.dialogs.housing_editor.housing_editor.HousingEditorDialog`.
"""

from . import housing_editor as _housing_editor


HousingEditorDialog = _housing_editor.HousingEditorDialog


del _housing_editor
