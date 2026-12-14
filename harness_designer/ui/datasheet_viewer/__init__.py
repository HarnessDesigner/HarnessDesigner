# © 2025-2026 Kevin G. Schlosser

"""
Full size viewers for a part's datasheet, either a PDF or an image.

Re-exports :class:`~harness_designer.ui.datasheet_viewer.viewer.DatasheetViewer`,
:class:`~harness_designer.ui.datasheet_viewer.viewer.ImageViewer` and
:class:`~harness_designer.ui.datasheet_viewer.viewer.PDFViewer`.
"""

from . import viewer as _viewer


DatasheetViewer = _viewer.DatasheetViewer
ImageViewer = _viewer.ImageViewer
PDFViewer = _viewer.PDFViewer

del _viewer
