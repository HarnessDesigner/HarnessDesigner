# © 2025-2026 Kevin G. Schlosser

"""
The 3D editor's canvas package.

``Canvas3D`` is the package's construction entry point, an alias of
:class:`~harness_designer.gl.canvas_3d.canvas_window.CanvasWindow`.
"""

from . import canvas_window as _canvas_window

Canvas3D = _canvas_window.CanvasWindow

del _canvas_window
