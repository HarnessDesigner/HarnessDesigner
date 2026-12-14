# © 2025-2026 Kevin G. Schlosser

"""
The peg board editor dock: a top-down formboard view of the harness.

The rendering itself lives in :mod:`harness_designer.gl.canvas_pegboard`; this
module is the dock and the thin forwarding methods the main window calls.
"""

from typing import TYPE_CHECKING, Union as _Union
from collections.abc import Callable

from PySide6 import QtCore, QtWidgets

from ...gl import canvas_pegboard as _canvas_pegboard
from ...objects.objects_pegboard import wire_highlight as _wire_highlight
from ... import config as _config
from .. import dock_base as _dock_base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import mainframe as _mainframe
    from ... import objects as _objects
    from ...gl import context as _gl_context
    from ...gl.canvas_pegboard import camera as _camera


Config = _config.Config.editor_pegboard


class EditorPegboard(_dock_base.DockBase):
    """
    The peg board editor's dock, titled "Pegboard Editor".

    Structural mirror of
    :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematic`:
    same dock-creation shape and same thin forwarding methods, so that
    :class:`~harness_designer.ui.mainframe.MainFrame`'s per-editor fan-out can
    treat this editor uniformly alongside the schematic and 3D editors without
    special-casing it.

    * wire_highlight: Lights up in blue what the wire selected in a wire table
                      touches on the peg board.
    """

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Build the canvas panel, the dock around it and the wire highlighter.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self._ui_obj = EditorPegboardPanel(mainframe)

        super().__init__(mainframe, 'Pegboard Editor', 'editor_pegboard',
                         QtCore.Qt.DockWidgetArea.RightDockWidgetArea)

        # What the wire selected in any wire table touches, lit up blue --
        # see objects_pegboard/wire_highlight.py.
        self.wire_highlight = _wire_highlight.WireHighlight(self)

    @property
    @_check_types.do
    def context(self) -> "_gl_context.GLContext":
        """
        The GL context manager owned by the inner canvas.

        Mirrors ``Editor3D.context``. The peg board views call
        ``context.acquire()`` / ``release()`` through it when they load their models.

        :returns: The GL context.
        :rtype: :class:`~harness_designer.gl.context.GLContext`
        """

        return self._ui_obj.context

    @property
    @_check_types.do
    def camera(self) -> "_camera.Camera":
        """
        The camera owned by the inner canvas.

        Mirrors ``Editor3D.camera``.

        :returns: The camera.
        :rtype: :class:`~harness_designer.gl.canvas_pegboard.camera.Camera`
        """

        return self._ui_obj.camera

    @_check_types.do
    def set_selected(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Show *obj* as selected on the peg board.

        Forwards to the panel so that the main window can treat this editor like the
        others.

        :param obj: The selected object, or ``None``.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        self._ui_obj.set_selected(obj)

    @_check_types.do
    def add_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Add an object to the peg board.

        Forwards to the panel, which registers ``obj.objpegboard`` with the inner
        canvas; objects without an active peg board view are skipped.

        :param obj: The object to draw.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self._ui_obj.add_object(obj)

    @_check_types.do
    def remove_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Remove an object from the peg board.

        Forwards to the panel, which unregisters ``obj.objpegboard`` from the inner
        canvas.

        :param obj: The object to stop drawing.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self._ui_obj.remove_object(obj)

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
        Accept a clone object and do nothing with it.

        The peg board has no clone/paste model yet; this forwards to the panel's no-op.

        :param obj: The object being cloned, or ``None``.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        self._ui_obj.set_clone_obj(obj)

    @_check_types.do
    def clear(self) -> None:
        """
        Drop every anchor and strand in bulk, without touching the database.

        See :meth:`harness_designer.gl.canvas_pegboard.canvas.Canvas.clear`.
        """

        self._ui_obj.clear()

    @property
    @_check_types.do
    def editor(self) -> "EditorPegboardPanel":
        """
        The canvas panel shown in the dock.

        :returns: The panel.
        :rtype: :class:`EditorPegboardPanel`
        """

        return self._ui_obj


class EditorPegboardPanel(_canvas_pegboard.CanvasPegboard):
    """
    The GL canvas of the peg board editor.

    Structural mirror of
    :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematicPanel`:
    same virtual-canvas auto-sizing, reading from
    ``Config.editor_pegboard.virtual_canvas``.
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
    def set_selected(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Record the canvas's selected object and repaint.

        This picks up a selection made in another editor.

        The canvas's drawing keys off its single ``_selected`` attribute (set only via
        ``set_selected``), not a per-object ``is_selected`` flag read live during the
        render loop. Without this call that attribute never changes, so the previously
        selected anchor keeps being treated as the selected one (and is never repainted
        back to its unselected colour) after a different object is selected.

        :param obj: The selected object, or ``None``.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        self._canvas.set_selected(obj)
        self._canvas.update()

    @_check_types.do
    def add_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Register an object's peg board anchor with the inner canvas.

        Every :class:`~harness_designer.objects.object_base.ObjectBase` subclass has its
        own
        :class:`~harness_designer.objects.objects_pegboard.base_pegboard.BasePegboard`
        subclass, but most construct it with ``vbo=None``: inert, ``is_active`` is
        ``False``. Those are skipped, matching the gate in the canvas's anchor
        collection.

        :param obj: The object to draw.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self._canvas.add_object(obj)

    @_check_types.do
    def remove_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Unregister an object's peg board anchor from the inner canvas.

        Inactive anchors are skipped (see :meth:`add_object`).

        :param obj: The object to stop drawing.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self._canvas.remove_object(obj)

    @_check_types.do
    def set_clone_obj(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Do nothing: the peg board has no clone/paste model yet.

        :param obj: The object being cloned, or ``None``.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        pass

    @_check_types.do
    def clear(self) -> None:
        """
        Forward to the inner GL canvas's bulk teardown.

        See :meth:`harness_designer.gl.canvas_pegboard.canvas.Canvas.clear`.
        """

        self._canvas.clear()

    @_check_types.do
    def center_on_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Pan to an object, zooming out only if it would not fit.

        The camera never zooms in. Nothing happens for an object with no peg board
        position, or while the automatic whole-project framing is still showing, since
        everything is already in view and panning would only cancel that framing.

        Mirrors ``center_on_object`` of the schematic and 3D editor panels. It is here
        rather than a raw ``.camera`` call in the main window because the peg board's
        anchor position lives on ``obj.objpegboard``, not on ``obj`` itself.

        :param obj: The object to bring into view.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        if obj.objpegboard is None or obj.objpegboard.position is None:
            return

        # Still showing the automatic whole-project framing (see
        # request_fit_all) -- everything is already in view, and panning
        # here would only cancel that framing.
        if self.is_fit_active:
            return

        self.camera.CenterOn(obj.objpegboard.position)

        aabb_min, aabb_max = obj.objpegboard.aabb
        scale = self.required_zoom_scale(aabb_min, aabb_max)
        if scale > 1.0:
            # Camera.Zoom(delta): distance = distance - delta, so a
            # NEGATIVE delta is what widens (zooms out) this camera's own
            # distance -- literally the same Zoom() the mouse wheel drives.
            self.camera.Zoom(-(self.camera.distance * (scale - 1.0)))
