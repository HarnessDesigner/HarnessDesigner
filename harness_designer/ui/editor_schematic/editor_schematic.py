# © 2025-2026 Kevin G. Schlosser

"""
The schematic editor dock: a flat top-down view of the harness.

The rendering itself lives in :mod:`harness_designer.gl.canvas_schematic`; this
module is the dock and the thin forwarding methods the main window calls.
"""

from typing import TYPE_CHECKING, Union as _Union
from collections.abc import Callable

from PySide6 import QtCore, QtWidgets

from ...gl import canvas_schematic as _canvas_schematic
from ... import config as _config
from .. import dock_base as _dock_base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import mainframe as _mainframe
    from ... import objects as _objects
    from ...gl import context as _gl_context


Config = _config.Config.editor_schematic


class EditorSchematic(_dock_base.DockBase):
    """
    The schematic editor's dock, titled "Schematic Editor".

    A :class:`~harness_designer.ui.dock_base.DockBase` holding an
    :class:`EditorSchematicPanel`, placed in the right dock area. The main window
    keeps it as ``editor2d`` and its Qt object name is ``editor_2d``.
    """

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Build the canvas panel and the dock around it.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self._ui_obj = EditorSchematicPanel(mainframe)
        super().__init__(mainframe, 'Schematic Editor', 'editor_2d',
                         QtCore.Qt.DockWidgetArea.RightDockWidgetArea)

    @property
    @_check_types.do
    def editor(self) -> "EditorSchematicPanel":
        """
        The canvas panel shown in the dock.

        :returns: The panel.
        :rtype: :class:`EditorSchematicPanel`
        """

        return self._ui_obj

    @property
    @_check_types.do
    def context(self) -> "_gl_context.GLContext":
        """
        The GL context manager owned by the inner canvas.

        Mirrors ``Editor3D.context`` and ``EditorPegboard.context``. The schematic
        views call ``context.acquire()`` / ``release()`` through it
        (``BaseSchematic.editor`` resolves to ``mainframe.editor2d``), which otherwise
        would have nowhere to resolve to.

        :returns: The GL context.
        :rtype: :class:`~harness_designer.gl.context.GLContext`
        """

        return self._ui_obj.context

    @_check_types.do
    def set_selected(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Show *obj* as selected on the schematic.

        :param obj: The selected object, or ``None``.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        self._ui_obj.set_selected(obj)

    @_check_types.do
    def add_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Add an object to the schematic.

        :param obj: The object to draw.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self._ui_obj.add_object(obj)

    @_check_types.do
    def remove_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Remove an object from the schematic.

        :param obj: The object to stop drawing.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self._ui_obj.remove_object(obj)

    @_check_types.do
    def clear(self) -> None:
        """
        Drop every scene object in bulk, without touching the database.

        See :meth:`harness_designer.gl.canvas_base.canvas_base.CanvasBase.clear`.
        """

        self._ui_obj.clear()

    @_check_types.do
    def bind(self, signal_name: str, handler: Callable[..., None]) -> None:
        """
        Connect a handler to one of the canvas's GL event signals.

        :param signal_name: Event type name.
        :type signal_name: str

        :param handler: Slot to connect.
        :type handler: collections.abc.Callable[..., None]
        """

        self._ui_obj.bind(signal_name, handler)

    @_check_types.do
    def set_clone_obj(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Pass the object being cloned to the canvas panel.

        :param obj: The object being cloned, or ``None``.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        self._ui_obj.set_clone_obj(obj)


class EditorSchematicPanel(_canvas_schematic.CanvasSchematic):
    """
    The GL canvas of the schematic editor.

    Its virtual canvas is sized from ``Config.editor_schematic.virtual_canvas``.
    """

    @_check_types.do
    def __init__(self, parent: "_mainframe.MainFrame"):
        """
        Size the virtual canvas if needed and create the canvas.

        When no size is stored yet, the width of the desktop (all screens together) is
        used with a 16:9 height, and saved to the settings.

        :param parent: Main application window.
        :type parent: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        if not Config.virtual_canvas.width or not Config.virtual_canvas.height:
            max_x = 0
            max_y = 0
            min_x = 0
            min_y = 0
            for screen in QtWidgets.QApplication.screens():
                geo = screen.geometry()
                x, y, w, h = geo.x(), geo.y(), geo.width(), geo.height()
                max_x = max(x + w, max_x)
                max_y = max(y + h, max_y)
                min_x = min(x, min_x)
                min_y = min(y, min_y)

            width = max_x - min_x
            height = int(width / 1.777777)

            Config.virtual_canvas.width = width
            Config.virtual_canvas.height = height

        size = (Config.virtual_canvas.width,
                Config.virtual_canvas.height)

        super().__init__(parent, Config, size)

    @_check_types.do
    def set_clone_obj(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Do nothing: the schematic has no clone/paste model yet.

        :param obj: The object being cloned, or ``None``.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

    @_check_types.do
    def center_on_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Pan to an object, zooming out only if it would not fit.

        The camera never zooms in. Nothing happens for an object with no schematic
        position, or while the automatic whole-project framing is still showing, since
        everything is already in view and panning would only cancel that framing.

        Mirrors ``center_on_object`` of the peg board and 3D editor panels. It replaced
        the main window's direct ``camera.zoom_to_fit([obj])`` call, which always
        changed the zoom (fitting the object exactly to the viewport) instead of just
        panning to it and widening the zoom only if needed.

        :param obj: The object to bring into view.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        if obj.objschematic is None or obj.objschematic.position is None:
            return

        # Still showing the automatic whole-project framing (see
        # request_fit_all) -- everything is already in view, and panning
        # here would only cancel that framing.
        if self.is_fit_active:
            return

        self.camera.CenterOn(obj.objschematic.position)

        aabb_min, aabb_max = obj.objschematic.aabb
        scale = self.required_zoom_scale(aabb_min, aabb_max)
        if scale > 1.0:
            # Camera.Zoom(delta): distance = distance - delta, so a
            # NEGATIVE delta is what widens (zooms out) this camera's own
            # distance -- literally the same Zoom() the mouse wheel drives.
            self.camera.Zoom(-(self.camera.distance * (scale - 1.0)))
