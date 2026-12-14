# © 2025-2026 Kevin G. Schlosser

"""
The built-in web browser dock used by the scraper tool.

Re-exports :class:`~harness_designer.ui.web_viewer.browser_dock.ScraperBrowser`
and
:class:`~harness_designer.ui.web_viewer.browser_dock.ScraperBrowserPanel`.
Importing this package imports QtWebEngine (Chromium), so it is imported only
when the browser is first opened.
"""

# Importing this package imports QtWebEngine (Chromium). Import it only when
# the browser is first opened, never at application start.

from . import browser_dock as _browser_dock


ScraperBrowser = _browser_dock.ScraperBrowser
ScraperBrowserPanel = _browser_dock.ScraperBrowserPanel


del _browser_dock
