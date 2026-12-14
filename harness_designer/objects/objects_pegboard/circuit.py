# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a circuit, an inert placeholder so it can be selected.
"""

from typing import TYPE_CHECKING

from . import base_pegboard as _base_pegboard
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import circuit as _circuit
    from ...database.project_db import pjt_circuit as _pjt_circuit


class Circuit(_base_pegboard.BasePegboard):
    """The peg-board editor's view of a circuit: an inert placeholder, never drawn and never pickable with the mouse. See
    ``objects.objects_3d.circuit.Circuit`` for why it exists and how it behaves."""
    parent: "_circuit.Circuit" = None
    db_obj: "_pjt_circuit.PJTCircuit"

    @_check_types.do
    def __init__(self, parent: "_circuit.Circuit", db_obj: "_pjt_circuit.PJTCircuit"):
        """
        Build the hidden placeholder view.

        A circuit row has no peg board visibility column, so visibility is set to
        False here, as for a note that was never placed.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.circuit.Circuit`

        :param db_obj: Project database row of the circuit.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_circuit.PJTCircuit`
        """

        super().__init__(parent, db_obj)

        # a circuit row has no peg-board visibility column; say so directly, the same way an unplaced Note does
        self._is_visible = False

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """Select or deselect this view. Deselecting also tells the circuit editor, so its table stops showing the circuit's row as selected.

        A click on another object, or on empty space, in an editor ends the circuit's selection through ``Circuit.set_selected(False)``, which
        calls this on each of the circuit's views. The circuit editor does nothing when its selected row is not this circuit's, which is also
        what ends the loop when it was the circuit editor that changed the selection.

        :param flag: ``True`` to select, ``False`` to deselect.
        :type flag: bool
        """
        super().set_selected(flag)

        if not flag:
            self.parent.deselect_in_editor()
