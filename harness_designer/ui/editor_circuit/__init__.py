# © 2025-2026 Kevin G. Schlosser

"""
The circuit table editor dock.

Re-exports
:class:`~harness_designer.ui.editor_circuit.editor_circuit.EditorCircuit`.
"""

from . import editor_circuit as _editor_circuit


EditorCircuit = _editor_circuit.EditorCircuit


del _editor_circuit
