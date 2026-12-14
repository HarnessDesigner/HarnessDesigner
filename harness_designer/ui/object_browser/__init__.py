# © 2025-2026 Kevin G. Schlosser

"""
The object browser dock, a tree of the objects in the project.

Re-exports the dock wrapper and its panel from
:mod:`~harness_designer.ui.object_browser.objectbrowser`.
"""

from . import objectbrowser as _objectbrowser


ObjectBrowser = _objectbrowser.ObjectBrowser
ObjectBrowserPanel = _objectbrowser.ObjectBrowserPanel


del _objectbrowser
