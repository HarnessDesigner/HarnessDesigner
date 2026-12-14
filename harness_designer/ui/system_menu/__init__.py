# © 2025-2026 Kevin G. Schlosser

"""
The main window's menu bar.

Re-exports
:class:`~harness_designer.ui.system_menu.system_menu.SystemMenu`.
"""

from . import system_menu as _system_menu


SystemMenu = _system_menu.SystemMenu


del _system_menu
