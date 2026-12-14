# © 2025-2026 Kevin G. Schlosser

"""
The log viewer dock for the application's own log files.
"""

from typing import TYPE_CHECKING

from PySide6 import QtCore

from . import viewer as _viewer
from .. import dock_base as _dock_base
from ... import check_types as _check_types

if TYPE_CHECKING:
    from .. import mainframe as _mainframe


class LogViewer(_dock_base.DockBase):
    """
    The log viewer's dock, titled "Log Viewer".

    A :class:`~harness_designer.ui.dock_base.DockBase` holding a
    :class:`LogViewerPanel`, placed in the left dock area.
    """

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Build the panel on the application's logger and the dock around it.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self._ui_obj = LogViewerPanel(mainframe, mainframe.logger)
        super().__init__(mainframe, 'Log Viewer', 'log_viewer',
                         QtCore.Qt.DockWidgetArea.LeftDockWidgetArea)

    @_check_types.do
    def Destroy(self) -> None:
        """
        Destroy the panel through its own ``Destroy``.

        ``DockBase.Destroy`` only calls ``deleteLater``. The panel's ``Destroy`` also
        marks it destroyed, so the log lines still on their way to ``new_data`` are
        dropped instead of reaching widgets that are already deleted.
        """

        self._ui_obj.Destroy()

    @property
    @_check_types.do
    def viewer(self) -> "LogViewerPanel":
        """
        The panel shown in the dock.

        :returns: The log viewer panel.
        :rtype: :class:`LogViewerPanel`
        """

        return self._ui_obj


class LogViewerPanel(_viewer.ViewerPanel):
    """
    The :class:`~harness_designer.ui.log_viewer.viewer.ViewerPanel` of the
    application's log.

    It adds nothing to the base class.
    """

    pass
