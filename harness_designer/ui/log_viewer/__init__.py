# © 2025-2026 Kevin G. Schlosser

"""
The log viewer dock.

Re-exports the dock wrapper and its panel from
:mod:`~harness_designer.ui.log_viewer.logviewer`.
"""

from . import logviewer as _logviewer


LogViewer = _logviewer.LogViewer
LogViewerPanel = _logviewer.LogViewerPanel


del _logviewer
