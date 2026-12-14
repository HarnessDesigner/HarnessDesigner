# © 2025-2026 Kevin G. Schlosser

"""
OpenGL canvas package for the Peg Board Editor.

Exposes :class:`~harness_designer.gl.canvas_pegboard.canvas_window.CanvasWindow`
as ``CanvasPegboard``.
"""

from . import canvas_window as _canvas_window


CanvasPegboard = _canvas_window.CanvasWindow


del _canvas_window
