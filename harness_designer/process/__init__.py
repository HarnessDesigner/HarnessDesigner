# © 2025-2026 Kevin G. Schlosser

"""
Background downloading of the catalog's files.

Images, data sheets, CAD files and 3D models are collected on pools of worker
threads; :class:`~harness_designer.process.manager.ProcessManager` is what the
rest of the application uses.
"""

from . import manager as _manager


ProcessManager = _manager.ProcessManager


del _manager
