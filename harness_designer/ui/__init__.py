# © 2025-2026 Kevin G. Schlosser

"""
The application's user interface.

The only name exported here is
:class:`~harness_designer.ui.mainframe.MainFrame`, the main window.
"""

from . import mainframe as _mainframe


MainFrame = _mainframe.MainFrame


del _mainframe
