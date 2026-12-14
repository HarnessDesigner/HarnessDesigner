# © 2025-2026 Kevin G. Schlosser

"""
Inspector for a web page being scraped.

Re-exports
:class:`~harness_designer.ui.scraper_inspector.inspector.ScraperInspector`,
:class:`~harness_designer.ui.scraper_inspector.insertion.SnippetSink` and
:func:`~harness_designer.ui.scraper_inspector.insertion.insert_snippet`.
"""

from . import inspector as _inspector
from . import insertion as _insertion


ScraperInspector = _inspector.ScraperInspector
SnippetSink = _insertion.SnippetSink
insert_snippet = _insertion.insert_snippet


del _inspector
del _insertion
