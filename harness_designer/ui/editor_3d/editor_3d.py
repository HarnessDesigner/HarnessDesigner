# © 2025-2026 Kevin G. Schlosser

"""
The 3D editor: its dock and the 3D canvas inside it.
"""

from typing import TYPE_CHECKING, Union as _Union
from collections.abc import Callable

from PySide6 import QtWidgets
from PySide6 import QtCore

from ... import config as _config
from ...gl import canvas_3d as _canvas3d
from .. import dock_base as _dock_base
from ... import check_types as _check_types

if TYPE_CHECKING:
    from .. import mainframe as _mainframe
    from ... import objects as _objects
    from ...gl import context as _gl_context
    from ...gl.canvas_3d import camera as _camera


Config = _config.Config.editor_3d


class Editor3D(_dock_base.DockBase):
    """
    Dock wrapper of the 3D editor.

    It forwards the scene calls to its :class:`Editor3DPanel`, so that the main
    window can treat every editor alike.
    """

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Create the 3D canvas and put it in a dock on the right side.

        :param mainframe: The main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self._ui_obj = Editor3DPanel(mainframe)

        super().__init__(mainframe, '3D Editor', 'editor_3d',
                         QtCore.Qt.DockWidgetArea.RightDockWidgetArea,
                         features=(QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetMovable |
                                   QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetFloatable))

    @property
    @_check_types.do
    def context(self) -> "_gl_context.GLContext":
        """
        OpenGL context of the 3D canvas.

        :returns: Use it as ``with editor.context:``.
        :rtype: :class:`~harness_designer.gl.context.GLContext`
        """

        return self._ui_obj.context

    @property
    @_check_types.do
    def camera(self) -> "_camera.Camera":
        """
        Camera of the 3D canvas.

        :returns: The camera.
        :rtype: :class:`~harness_designer.gl.canvas_3d.camera.Camera`
        """

        return self._ui_obj.camera

    @property
    @_check_types.do
    def config(self) -> _config.ConfigEditor3DType:
        """
        Settings the 3D canvas runs with.

        :returns: The ``Config.editor_3d`` section.
        :rtype: :class:`~harness_designer.config.Config.editor_3d`
        """

        return self._ui_obj.config

    @_check_types.do
    def set_selected(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Select an object in the 3D canvas.

        :param obj: Object to select, ``None`` to clear the selection.
        :type obj: :class:`~harness_designer.objects.ObjectBase` | None
        """

        self._ui_obj.set_selected(obj)

    @_check_types.do
    def add_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Add an object to the 3D scene.

        :param obj: Object to draw.
        :type obj: :class:`~harness_designer.objects.ObjectBase`
        """

        self._ui_obj.add_object(obj)

    @_check_types.do
    def remove_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Remove an object from the 3D scene.

        :param obj: Object to stop drawing.
        :type obj: :class:`~harness_designer.objects.ObjectBase`
        """

        self._ui_obj.remove_object(obj)

    @_check_types.do
    def clear(self) -> None:
        """
        Drop every scene object in bulk, without touching the database.

        See
        :meth:`harness_designer.gl.canvas_base.canvas_window_base.CanvasWindowBase.clear`.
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
        Pass the object to clone on to the 3D canvas.

        :param obj: Object to clone, ``None`` to clear it.
        :type obj: :class:`~harness_designer.objects.ObjectBase` | None
        """

        self._ui_obj.set_clone_obj(obj)

    @property
    @_check_types.do
    def editor(self) -> "Editor3DPanel":
        """
        The 3D canvas widget inside the dock.

        :returns: The panel.
        :rtype: Editor3DPanel
        """

        return self._ui_obj


class Editor3DPanel(_canvas3d.Canvas3D):
    """
    The 3D canvas of the main window.
    """

    @_check_types.do
    def __init__(self, parent: "_mainframe.MainFrame"):
        """
        Create the canvas at the configured virtual size.

        When no virtual canvas size is configured yet, one is derived from the
        combined width of all screens at a 16:9 aspect ratio and stored in
        ``Config``.

        :param parent: The main window.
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

        super().__init__(parent, Config, size, True)

    @_check_types.do
    def set_clone_obj(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Do nothing: there is no clone/paste model yet.

        :param obj: Object to clone, ``None`` to clear it.
        :type obj: :class:`~harness_designer.objects.ObjectBase` | None
        """

    @_check_types.do
    def center_on_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Bring an object into view.

        The camera is panned to the object and then zoomed out (never in) just
        enough to fit it, if it would not otherwise fit in the visible window.
        This mirrors ``center_on_object`` of the peg board and schematic editor
        panels.  Nothing is done while the automatic whole project framing is
        still active, since everything is already in view and panning would
        cancel that framing.

        :param obj: Object to show.
        :type obj: :class:`~harness_designer.objects.ObjectBase`
        """

        if obj.obj3d is None or obj.obj3d.position is None:
            return

        # Still showing the automatic whole-project framing (see
        # request_fit_all) -- everything is already in view, and panning
        # here would only cancel that framing.
        if self.is_fit_active:
            return

        self.camera.CenterOn(obj.obj3d.position)

        aabb_min, aabb_max = obj.obj3d.aabb
        scale = self.required_zoom_scale(aabb_min, aabb_max)
        if scale > 1.0:
            # CameraBase.Zoom(delta) negates delta internally before
            # applying it (target_distance = current - (-delta) = current
            # + delta), so -- unlike the schematic/peg board cameras'
            # own Zoom() overrides -- a POSITIVE delta is what widens
            # (zooms out) this camera's own focal_distance. Literally the
            # same Zoom() the mouse wheel drives.
            self.camera.Zoom(self.camera.focal_distance * (scale - 1.0))
