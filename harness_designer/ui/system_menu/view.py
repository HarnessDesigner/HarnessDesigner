# © 2025-2026 Kevin G. Schlosser

"""
The "View" menu of the menu bar.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui


class ViewMenu(QtWidgets.QMenu):
    """
    Menu that shows and raises editor docks and toolbars.

    Public attributes:

    * mainframe: The main application window.
    * schematic_editor, database_editor, circuit_editor, object_editor,
      assembly_editor, object_browser, log_viewer, script_editor, ray_tracing,
      general_toolbar, editor_toolbar, note_toolbar, object_toolbar,
      settings3d_toolbar: The ``QAction`` of each entry.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame"):
        """
        Build the menu entries.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        super().__init__('View', mainframe)
        self.mainframe = mainframe

        self.schematic_editor = self.addAction('Schematic Editor')
        self.schematic_editor.triggered.connect(self.on_show_editor2d)

        self.database_editor = self.addAction('Database Editor')
        self.database_editor.triggered.connect(self.on_show_editor_db)

        self.circuit_editor = self.addAction('Circuit Editor')
        self.circuit_editor.triggered.connect(self.on_show_editor_circuit)

        self.concentric_editor = self.addAction('Concentric Editor')
        self.concentric_editor.triggered.connect(self.on_show_editor_concentric)

        self.object_editor = self.addAction('Object Editor')
        self.object_editor.triggered.connect(self.on_show_editor_obj)

        self.assembly_editor = self.addAction('Assembly Editor')
        self.assembly_editor.triggered.connect(self.on_show_editor_assembly)

        self.object_browser = self.addAction('Object Browser')
        self.object_browser.triggered.connect(self.on_show_object_browser)

        self.log_viewer = self.addAction('Log Viewer')
        self.log_viewer.triggered.connect(self.on_show_log_viewer)

        self.script_editor = self.addAction('Script Editor')
        self.script_editor.triggered.connect(self.on_show_editor_script)

        self.ray_tracing = self.addAction('Ray Tracing')
        self.ray_tracing.triggered.connect(self.on_show_ray_tracing)

        self.addSeparator()

        self.general_toolbar = self.addAction('General Toolbar')
        self.general_toolbar.triggered.connect(self.on_show_general_toolbar)

        self.editor_toolbar = self.addAction('Editor Toolbar')
        self.editor_toolbar.triggered.connect(self.on_show_editor_toolbar)

        self.note_toolbar = self.addAction('Note Toolbar')
        self.note_toolbar.triggered.connect(self.on_show_note_toolbar)

        self.object_toolbar = self.addAction('Object Toolbar')
        self.object_toolbar.triggered.connect(self.on_show_object_toolbar)

        self.settings3d_toolbar = self.addAction('3D Settings Toolbar')
        self.settings3d_toolbar.triggered.connect(self.on_show_settings3d_toolbar)

        self.schematic_toolbar = self.addAction('Schematic Toolbar')
        self.schematic_toolbar.triggered.connect(self.on_show_schematic_toolbar)

    @_check_types.do
    def on_show_general_toolbar(self) -> None:
        """
        Show the general toolbar and bring it to the front.
        """

        self.mainframe.general_toolbar.show()
        self.mainframe.general_toolbar.raise_()

    @_check_types.do
    def on_show_editor_toolbar(self) -> None:
        """
        Show the editor toolbar and bring it to the front.
        """

        self.mainframe.editor_toolbar.show()
        self.mainframe.editor_toolbar.raise_()

    @_check_types.do
    def on_show_note_toolbar(self) -> None:
        """
        Show the note toolbar and bring it to the front.
        """

        self.mainframe.note_toolbar.show()
        self.mainframe.note_toolbar.raise_()

    @_check_types.do
    def on_show_object_toolbar(self) -> None:
        """
        Show the object toolbar and bring it to the front.
        """

        self.mainframe.object_toolbar.show()
        self.mainframe.object_toolbar.raise_()

    @_check_types.do
    def on_show_schematic_toolbar(self) -> None:
        """
        Show the schematic toolbar and bring it to the front.
        """

        self.mainframe.schematic_toolbar.show()
        self.mainframe.schematic_toolbar.raise_()

    @_check_types.do
    def on_show_settings3d_toolbar(self) -> None:
        """
        Show the 3D settings toolbar and bring it to the front.
        """

        self.mainframe.settings3d_toolbar.show()
        self.mainframe.settings3d_toolbar.raise_()

    @_check_types.do
    def on_show_object_browser(self) -> None:
        """
        Show the object browser dock and raise it.
        """

        self.mainframe.object_browser.dock.show()
        self.mainframe.object_browser.dock.raise_()

    @_check_types.do
    def on_show_editor_circuit(self) -> None:
        """
        Show the circuit editor dock and raise it.
        """

        self.mainframe.editor_circuit.dock.show()
        self.mainframe.editor_circuit.dock.raise_()

    @_check_types.do
    def on_show_editor_concentric(self) -> None:
        """
        Show the Concentric Editor and bring it to the front.
        """

        self.mainframe.editor_concentric.dock.show()
        self.mainframe.editor_concentric.dock.raise_()

    @_check_types.do
    def on_show_editor2d(self) -> None:
        """
        Show the schematic editor dock and raise it.
        """

        self.mainframe.editor2d.dock.show()
        self.mainframe.editor2d.dock.raise_()

    @_check_types.do
    def on_show_editor_obj(self) -> None:
        """
        Show the object editor dock and raise it.
        """

        self.mainframe.editor_obj.dock.show()
        self.mainframe.editor_obj.dock.raise_()

    @_check_types.do
    def on_show_log_viewer(self) -> None:
        """
        Show the log viewer dock and raise it.
        """

        self.mainframe.log_viewer.dock.show()
        self.mainframe.log_viewer.dock.raise_()

    @_check_types.do
    def on_show_editor_db(self) -> None:
        """
        Show the database editor dock and raise it.
        """

        self.mainframe.editor_db.dock.show()
        self.mainframe.editor_db.dock.raise_()

    @_check_types.do
    def on_show_editor_assembly(self) -> None:
        """
        Show the assembly editor dock and raise it.
        """

        self.mainframe.editor_assembly.dock.show()
        self.mainframe.editor_assembly.dock.raise_()

    @_check_types.do
    def on_show_ray_tracing(self) -> None:
        """
        Open the ray tracing dialog.
        """

        self.mainframe.show_ray_tracing()

    @_check_types.do
    def on_show_editor_script(self) -> None:
        """
        Handle the "Script Editor" entry: open the script editor.
        """

        self.mainframe.show_script_editor()
