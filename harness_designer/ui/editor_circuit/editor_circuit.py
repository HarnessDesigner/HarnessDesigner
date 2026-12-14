# © 2025-2026 Kevin G. Schlosser

"""
The dock that holds the circuit table editor.

:class:`EditorCircuit` is the dock wrapper and :class:`EditorCircuitPanel` is
the panel inside it. The panel here is a thin subclass of the one in
:mod:`~harness_designer.ui.editor_circuit.editor_widget`, which does the real
work.
"""

from typing import TYPE_CHECKING

from PySide6 import QtCore

from . import editor_widget as _editor_widget
from .. import dock_base as _dock_base
from ... import check_types as _check_types

if TYPE_CHECKING:
    from ... import ui as _ui


class EditorCircuit(_dock_base.DockBase):
    """
    The circuit editor's dock, titled "Circuit Editor".

    A :class:`~harness_designer.ui.dock_base.DockBase` with the object name
    ``editor_circuit``, placed in the left dock area. The dock itself is reached
    through ``dock`` and the table panel inside it through :attr:`editor`.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame"):
        """
        Build the panel and the dock around it.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self._ui_obj = EditorCircuitPanel(mainframe)

        super().__init__(mainframe, 'Circuit Editor', 'editor_circuit',
                         QtCore.Qt.DockWidgetArea.LeftDockWidgetArea)

    @property
    @_check_types.do
    def editor(self) -> "EditorCircuitPanel":
        """
        The panel shown in the dock.

        :returns: The circuit table panel.
        :rtype: :class:`EditorCircuitPanel`
        """

        return self._ui_obj


class EditorCircuitPanel(_editor_widget.EditorCircuitPanel):
    """
    The circuit table panel as :class:`EditorCircuit` builds it.

    Subclasses
    :class:`~harness_designer.ui.editor_circuit.editor_widget.EditorCircuitPanel`,
    which holds the table, the detail panel and the loading logic, and adds only
    :meth:`Refresh`.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame"):
        """
        Build the panel.

        :param parent: Main application window, passed on as the panel's mainframe.
        :type parent: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        super().__init__(parent)

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        """
        Schedule a repaint of the panel.

        Only calls ``update()``; the rows are not rebuilt (that is what
        :meth:`~harness_designer.ui.editor_circuit.editor_widget.EditorCircuitPanel.refresh`
        does). Any arguments are accepted and ignored.

        :param _: Ignored positional arguments.

        :param __: Ignored keyword arguments.
        """

        self.update()
