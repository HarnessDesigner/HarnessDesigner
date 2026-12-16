# © 2025-2026 Kevin G. Schlosser

"""
The object editor dock and the panel that shows an object's properties.
"""

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtCore
from PySide6 import QtWidgets

from .. import dock_base as _dock_base
from . import object_header as _object_header
from ... import app as _app
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import objects as _objects
    from .. import mainframe as _mainframe


class EditorObj(_dock_base.DockBase):
    """
    The object editor's dock, titled "Object Editor".

    A :class:`~harness_designer.ui.dock_base.DockBase` holding an
    :class:`EditorObjPanel`, placed in the left dock area.
    """

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Build the panel and the dock around it.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self._ui_obj = EditorObjPanel(mainframe)

        super().__init__(mainframe, 'Object Editor', 'editor_obj',
                         QtCore.Qt.DockWidgetArea.LeftDockWidgetArea)

    @_app.call_on_main_now
    @_check_types.do
    def set_selected(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Show the properties of the selected object, with a wait cursor.

        It may be called from any thread: the property controls are swapped on the
        main thread.

        :param obj: The selected object, or ``None`` to clear the editor.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        QtWidgets.QApplication.setOverrideCursor(
            QtCore.Qt.CursorShape.WaitCursor)
        try:
            self._ui_obj.set_selected(obj)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

    @property
    @_check_types.do
    def editor(self) -> "EditorObjPanel":
        """
        The panel shown in the dock.

        :returns: The property panel.
        :rtype: :class:`EditorObjPanel`
        """

        return self._ui_obj


class EditorObjPanel(QtWidgets.QWidget):
    """
    Holds the property control of the selected object.

    The control belongs to the object's database table and is shared by every row
    of that table. It is borrowed while one of those rows is selected and handed
    back to the main window afterwards.

    * mainframe: Main application window.
    * control: The property control now shown, or ``None``.
    * header: The header naming the object the control edits.
    * sizer: The layout the control is placed in.
    """

    @_check_types.do
    def __init__(self, parent: "_mainframe.MainFrame"):
        """
        Create the empty panel.

        :param parent: Main application window.
        :type parent: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        super().__init__(parent)
        self.mainframe = parent
        self.control = None

        vsizer = QtWidgets.QVBoxLayout(self)
        self.header = _object_header.ObjectHeader(self)
        vsizer.addWidget(self.header)
        hsizer = QtWidgets.QHBoxLayout()
        vsizer.addLayout(hsizer, 1)

        self.sizer = hsizer
        self._selected = None

    @_check_types.do
    def set_selected(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Swap in the property control for the selected object.

        The control shown before is hidden, returned to the main window and cleared of
        its row. That is what lets the outgoing object be garbage collected: the
        control is a per-table class-level widget that lives as long as the
        application.

        Not every selectable object has a properties editor (a peg-board floating data
        table has no ``control``, by design, and a pseudo row such as a cable's split
        marker has no table at all). Such an object just clears the panel.

        :param obj: The selected object, or ``None``.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        if obj is None:
            self.header.set_object(None)

            if self.control is not None:
                self.control.hide()
                self.sizer.removeWidget(self.control)
                self.control.setParent(self.mainframe)
                # self.control is a per-table CLASS-level singleton widget
                # (see PJT*Table._control/start_control), reused for the
                # lifetime of the app -- clearing its db_obj here (not just
                # detaching this panel's own pointer to it) is what lets
                # the outgoing object actually become collectible instead
                # of staying pinned by the widget forever.
                self.control.set_obj(None)
                self.control = None
        else:
            # Not every selectable object type has a properties-editor
            # tab of its own (e.g. a peg-board floating data table --
            # PJTPegboardTablesTable has no .control at all, by design:
            # its own context menu/drag/resize already cover everything
            # it has to configure). Treat that the same as obj is None
            # above -- clear whatever was showing and stop -- rather
            # than assuming every db_obj.table exposes .control.
            # an object whose row has no table (a pseudo row, such as a cable's split marker) has no editor either
            table = obj.db_obj.table
            control = None if table is None else table.control
            if control is None:
                self.header.set_object(None)

                if self.control is not None:
                    self.control.hide()
                    self.sizer.removeWidget(self.control)
                    self.control.setParent(self.mainframe)
                    self.control.set_obj(None)
                    self.control = None

                self.updateGeometry()
                return

            control.set_obj(obj.db_obj)
            control.setParent(self)

            if self.control is not None and self.control is not control:
                self.control.hide()
                self.sizer.removeWidget(self.control)
                self.control.setParent(self.mainframe)
                self.control.set_obj(None)

            self.sizer.addWidget(control, 1)
            # Qt does not have wx.EXPAND|wx.ALL; margins go on the layout
            self.sizer.setContentsMargins(10, 10, 10, 10)
            self.control = control
            control.show()
            self.header.set_object(obj)

        self.updateGeometry()
        self.update()

        self._selected = obj
