# © 2025-2026 Kevin G. Schlosser

"""
The global parts catalog database: one module per catalog table.

Re-exports :class:`~harness_designer.database.global_db.bases.EntryBase`,
:class:`~harness_designer.database.global_db.bases.TableBase` and
:class:`~harness_designer.database.global_db.bases.GLBTables`.
"""

from . import bases as _bases


EntryBase = _bases.EntryBase
TableBase = _bases.TableBase
GLBTables = _bases.GLBTables


del _bases
