# © 2025-2026 Kevin G. Schlosser

"""
Standalone 3D model preview widget.

Exposes :class:`~harness_designer.gl.model_preview.canvas.Canvas` as
``PreviewCanvas``.
"""

from . import canvas as _canvas


PreviewCanvas = _canvas.Canvas


del _canvas
