# © 2025-2026 Kevin G. Schlosser

"""
OpenGL canvas package for the Schematic Editor.

Exposes
:class:`~harness_designer.gl.canvas_schematic.canvas_window.CanvasWindow` as
``CanvasSchematic``.
"""

from . import canvas_window as _canvas_window

CanvasSchematic = _canvas_window.CanvasWindow

del _canvas_window
