# © 2025-2026 Kevin G. Schlosser

"""Context menus shown when a view is right clicked over empty space.

The position of that right click (a canvas-local :class:`Point`, the same
kind every mouse event carries) is where whatever the chosen action adds
goes. Every action is deferred one event-loop tick, past the menu closing,
since most of them open a modal part-search dialog first.
"""

from typing import TYPE_CHECKING
from collections.abc import Callable

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...geometry import point as _point
    from ... import ui as _ui


class _EmptySpaceMenu(QtWidgets.QMenu):
    """
    Shared shell: holds the main window and the right-click position.

    Public attributes:

    * mainframe: The main window.
    * mouse_pos: Where whatever an action adds goes.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", mouse_pos: "_point.Point"):
        """
        Store the main window and the click position.

        :param mainframe: The main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param mouse_pos: Canvas-local position of the right click.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        QtWidgets.QMenu.__init__(self)
        self.mainframe = mainframe
        self.mouse_pos = mouse_pos

    @_check_types.do
    def _add_action(self, text: str, callback: Callable[[], None]) -> QtGui.QAction:
        """
        Add an action that runs *callback* one tick after the menu closes.

        :param text: Text of the action.
        :type text: str

        :param callback: What to run.
        :type callback: Callable[[], None]

        :returns: The new action.
        :rtype: :class:`~PySide6.QtGui.QAction`
        """

        @_check_types.do
        def _triggered() -> None:
            """
            Schedule the callback for the next pass of the event loop.
            """

            QtCore.QTimer.singleShot(0, callback)

        action = self.addAction(text)
        action.triggered.connect(_triggered)

        return action


class EmptySpaceMenu3D(_EmptySpaceMenu):
    """
    3D view menu: add a wire, terminal, housing or the project model.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", mouse_pos: "_point.Point"):
        """
        Build the actions.

        The last one reads "Add Project Model" or "Edit Project Model" according to
        whether the project has a model.

        :param mainframe: The main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param mouse_pos: Canvas-local position of the right click.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        super().__init__(mainframe, mouse_pos)

        self._add_action('Add Wire', self.on_add_wire)
        self._add_action('Add Terminal', self.on_add_terminal)
        self._add_action('Add Housing', self.on_add_housing)
        self.addSeparator()

        if mainframe.project.db_obj.model is None:
            text = 'Add Project Model'
        else:
            text = 'Edit Project Model'

        self._add_action(text, self.on_add_project_model)

    @_check_types.do
    def on_add_wire(self) -> None:
        """
        Start adding a wire in the 3D view, its first point at the click.
        """

        from ...objects.objects_3d import wire as _wire_3d

        _wire_3d.Wire.start_add(self.mainframe, mouse_pos=self.mouse_pos)

    @_check_types.do
    def on_add_terminal(self) -> None:
        """
        Add a free-standing terminal in the 3D view at the click.
        """

        from ...objects.objects_3d import terminal as _terminal_3d

        _terminal_3d.Terminal.add_free(self.mainframe, '3d', self.mouse_pos)

    @_check_types.do
    def on_add_housing(self) -> None:
        """
        Start adding a housing in the 3D view at the click.
        """

        from ...objects.objects_3d import housing as _housing_3d

        _housing_3d.Housing.start_add(self.mainframe, mouse_pos=self.mouse_pos)

    @_check_types.do
    def on_add_project_model(self) -> None:
        """
        Open the project model dialog and apply the chosen file and colour.

        Nothing changes when the dialog is cancelled or no file is chosen.
        """

        from ..dialogs import project_model_dialog as _project_model_dialog

        project = self.mainframe.project

        dlg = _project_model_dialog.ProjectModelDialog(self.mainframe, project.db_obj)

        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            path, color_id = dlg.GetValue()

            if path:
                project.set_project_model(path, color_id)

        dlg.deleteLater()


class EmptySpaceMenuPegboard(_EmptySpaceMenu):
    """
    Peg board view menu: add a wire, terminal or housing.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", mouse_pos: "_point.Point"):
        """
        Build the actions.

        :param mainframe: The main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param mouse_pos: Canvas-local position of the right click.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        super().__init__(mainframe, mouse_pos)

        self._add_action('Add Wire', self.on_add_wire)
        self._add_action('Add Terminal', self.on_add_terminal)
        self._add_action('Add Housing', self.on_add_housing)

    @_check_types.do
    def on_add_wire(self) -> None:
        """
        Start adding a wire on the peg board, its first point at the click.
        """

        from ...objects.objects_pegboard import wire as _wire_pegboard

        _wire_pegboard.Wire.start_add(self.mainframe, mouse_pos=self.mouse_pos)

    @_check_types.do
    def on_add_terminal(self) -> None:
        """
        Add a free-standing terminal on the peg board at the click.
        """

        from ...objects.objects_3d import terminal as _terminal_3d

        _terminal_3d.Terminal.add_free(self.mainframe, 'pegboard', self.mouse_pos)

    @_check_types.do
    def on_add_housing(self) -> None:
        """
        Start adding a housing on the peg board at the click.
        """

        from ...objects.objects_pegboard import housing as _housing_pegboard

        _housing_pegboard.Housing.start_add(self.mainframe, mouse_pos=self.mouse_pos)


class EmptySpaceMenuSchematic(_EmptySpaceMenu):
    """
    Schematic view menu: add a terminal or housing.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", mouse_pos: "_point.Point"):
        """
        Build the actions.

        :param mainframe: The main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param mouse_pos: Canvas-local position of the right click.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        super().__init__(mainframe, mouse_pos)

        self._add_action('Add Terminal', self.on_add_terminal)
        self._add_action('Add Housing', self.on_add_housing)

    @_check_types.do
    def on_add_terminal(self) -> None:
        """
        Add a free-standing terminal in the schematic at the click.
        """

        from ...objects.objects_3d import terminal as _terminal_3d

        _terminal_3d.Terminal.add_free(self.mainframe, 'schematic', self.mouse_pos)

    @_check_types.do
    def on_add_housing(self) -> None:
        """
        Start adding a housing in the schematic at the click.
        """

        from ...objects.objects_schematic import housing as _housing_schematic

        _housing_schematic.Housing.start_add(self.mainframe, mouse_pos=self.mouse_pos)
