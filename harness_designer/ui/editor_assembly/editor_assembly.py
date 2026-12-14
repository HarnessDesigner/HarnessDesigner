# © 2025-2026 Kevin G. Schlosser

"""
The assembly editor dock, currently an empty placeholder panel.
"""

from typing import TYPE_CHECKING


from PySide6 import QtCore, QtWidgets

from .. import dock_base as _dock_base
from ... import check_types as _check_types

if TYPE_CHECKING:
    from .. import mainframe as _mainframe


class EditorAssembly(_dock_base.DockBase):
    """
    Dock wrapper of the assembly editor.

    Unlike the other editors it forwards no scene calls.
    """

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Create the panel and put it in a dock on the left side.

        :param mainframe: The main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self._ui_obj = EditorAssemblyPanel(mainframe)

        super().__init__(mainframe, 'Assembly Editor', 'editor_assembly',
                         QtCore.Qt.DockWidgetArea.LeftDockWidgetArea)

    @property
    @_check_types.do
    def editor(self) -> "EditorAssemblyPanel":
        """
        The panel inside the dock.

        :returns: The panel.
        :rtype: EditorAssemblyPanel
        """

        return self._ui_obj


class EditorAssemblyPanel(QtWidgets.QWidget):
    """
    Empty panel of the assembly editor.

    * mainframe: The main window.
    """

    @_check_types.do
    def __init__(self, parent: "_mainframe.MainFrame"):
        """
        Create the empty panel.

        :param parent: The main window, also used as the parent widget.
        :type parent: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        QtWidgets.QWidget.__init__(self, parent)
        self.mainframe = parent
