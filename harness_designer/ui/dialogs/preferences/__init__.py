# © 2025-2026 Kevin G. Schlosser

"""
The Preferences dialog (Settings > Preferences).

Re-exports
:class:`~harness_designer.ui.dialogs.preferences.dialog.PreferencesDialog`.
"""

from . import dialog as _dialog


PreferencesDialog = _dialog.PreferencesDialog


del _dialog
