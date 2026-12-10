# © 2025-2026 Kevin G. Schlosser

from typing import TYPE_CHECKING

from PySide6 import QtCore

from . import viewer as _viewer
from .. import dock_base as _dock_base
from ... import check_types as _check_types

if TYPE_CHECKING:
    from .. import mainframe as _mainframe


class LogViewer(_dock_base.DockBase):
    """
    Represent a log viewer in :mod:`harness_designer.ui.log_viewer.viewer`.

    UNKNOWN details are inferred from the class name and surrounding code.
    """

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Initialise the :class:`LogViewer` instance.

        UNKNOWN details are inferred from the callable name and signature.

        :param mainframe: Main application frame.
        :type mainframe: :class:`_mainframe.MainFrame`
        """

        self._ui_obj = LogViewerPanel(mainframe, mainframe.logger)
        super().__init__(mainframe, 'Log Viewer', 'log_viewer',
                         QtCore.Qt.DockWidgetArea.LeftDockWidgetArea)

    @_check_types.do
    def Destroy(self) -> None:
        """
        Go through the panel's own ``Destroy`` (``DockBase.Destroy`` only calls ``deleteLater``): it marks the panel
        destroyed, so the log lines still on their way to ``new_data`` are dropped instead of reaching widgets that
        are already deleted.
        """

        self._ui_obj.Destroy()

    @property
    @_check_types.do
    def viewer(self) -> "LogViewerPanel":
        return self._ui_obj


class LogViewerPanel(_viewer.ViewerPanel):
    pass
