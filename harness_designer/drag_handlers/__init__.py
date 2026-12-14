# © 2025-2026 Kevin G. Schlosser

"""
Per drag handler classes of the editors.

A handler is built when a drag starts, called for every mouse move and deleted
when the drag ends. :mod:`~harness_designer.drag_handlers.base` holds the
shared contract; the ``editor_3d``, ``editor_schematic`` and
``editor_pegboard`` subpackages hold the handlers of each editor.
"""