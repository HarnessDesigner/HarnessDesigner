# © 2025-2026 Kevin G. Schlosser

"""
The outer widget of an editor canvas.

It holds the fixed-size inner canvas, handles fit-to-project and forwards the
canvas's public API.
"""

from typing import Union as _Union
from collections.abc import Callable
from typing import TYPE_CHECKING

import time
import types
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from . import canvas_base as _canvas_base
from ... import mouse_log as _mouse_log
from ...geometry import point as _point
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui
    from ...ui.dialogs import part_orientation as _part_orientation
    from ...ui.dialogs.housing_editor import housing_editor as _housing_editor
    from ...ui.dialogs.transition_editor import dialog as _transition_editor
    from ... import config as _config
    from ...ui.prop_ctrls import events as _prop_events
    from .. import context as _gl_context
    from . import camera_base as _camera_base
    from ... import objects as _objects
    from ...objects.objectsvar import base_var as _base_var
    from ...bounds import manager as _bounds_manager


# Fit-to-project framing (see CanvasWindowBase.request_fit_all): padding
# added beyond each edge of the project's extent, as a fraction of that
# extent on the same axis, and the closest a fit is allowed to zoom in --
# so a project that is a single small part isn't blown up to fill the
# whole window.
_FIT_PADDING = 0.15
_FIT_MIN_DISTANCE = 100.0


class CanvasWindowBase(QtWidgets.QWidget):
    """
    Wrapper widget around a fixed-size inner canvas.

    The inner canvas has a fixed virtual render size. Resizing the wrapper only
    moves the canvas to keep it centered; Qt clips the rest, and the camera and
    viewport are not touched. The rest of the application is handed this wrapper,
    so it forwards the canvas's API.

    * config: The editor's config section.
    """

    # Closest a fit may zoom in -- see _FIT_MIN_DISTANCE.
    _fit_min_distance = _FIT_MIN_DISTANCE

    # the canvas must be set before calling super()
    _canvas: _canvas_base.CanvasBase = None

    # `config` is a `Config.editor_3d`/`.editor_pegboard`/etc. *class*, not an
    # instance -- its metaclass is `ConfigDB`, a `type` subclass, so a bare
    # `type` annotation here would trip Cython's pure-Python-mode ArgTypeTest
    # (it rejects any `type` subclass) the moment a real config section is
    # passed in. Keep this `object`, not `type`.
    @_check_types.do
    def __init__(self, parent: _Union["_ui.MainFrame", "_part_orientation.PartOrientationDialog", "_housing_editor.HousingEditorDialog", "_transition_editor.TransitionEditorDialog"], config: "_config.ConfigEditorBaseType", size: tuple[int, int]):
        """
        Wrap the canvas a subclass has already created.

        A subclass must set ``self._canvas`` before calling this.

        :param parent: The main window, or the dialog the view is part of.
        :type parent: :class:`~harness_designer.ui.mainframe.MainFrame` |
            :class:`~harness_designer.ui.dialogs.part_orientation.PartOrientationDialog` |
            :class:`~harness_designer.ui.dialogs.housing_editor.housing_editor.HousingEditorDialog` |
            :class:`~harness_designer.ui.dialogs.transition_editor.dialog.TransitionEditorDialog`

        :param config: The editor's config section.
        :type config: :class:`~harness_designer.config.Config.editor_3d` |
                      :class:`~harness_designer.config.Config.editor_schematic` |
                      :class:`~harness_designer.config.Config.editor_pegboard`

        :param size: Virtual size of the canvas, ``(width, height)``.
        :type size: tuple[int, int]
        """

        QtWidgets.QWidget.__init__(self, parent)

        self._canvas.setParent(self)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)

        self._ref_count = 0
        self.config = config

        # Fit-to-project bookkeeping -- see request_fit_all().
        self._fit_requested = False
        self._fit_state = None
        self._fit_bounds = None

        vw, vh = size
        self._canvas.setFixedSize(vw, vh)
        self._virtual_size = QtCore.QSize(vw, vh)

        real_size = self.size()
        w = real_size.width()
        h = real_size.height()

        x = (w - vw) // 2
        y = (h - vh) // 2
        self._canvas.move(x, y)

    # ------------------------------------------------------------------
    # Virtual-size API  (mirrors wx SetVirtualSize / GetVirtualSize)
    # ------------------------------------------------------------------

    @_check_types.do
    def set_virtual_size(self, w: int, h: int) -> None:
        """
        Change the canvas's virtual (render) size.

        The canvas keeps this size however the surrounding panel is resized, so the
        aspect ratio and GL viewport are stable, like wx ``SetVirtualSize``.

        :param w: Width.
        :type w: int

        :param h: Height.
        :type h: int
        """

        self._virtual_size = QtCore.QSize(w, h)
        self._canvas.setFixedSize(w, h)
        # Tell the inner canvas to update its GL viewport for the new size
        self._canvas.notify_virtual_size_changed(w, h)

    @_check_types.do
    def get_virtual_size(self) -> tuple[int, int]:
        """
        Get the canvas's virtual (render) size.

        :returns: ``(width, height)``.
        :rtype: tuple[int, int]
        """

        return self._virtual_size.width(), self._virtual_size.height()

    # ------------------------------------------------------------------
    # QAbstractScrollArea overrides
    # ------------------------------------------------------------------

    @_check_types.do
    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        """
        Recenter the canvas and re-apply a pending or active fit.

        :param event: The resize event.
        :type event: PySide6.QtGui.QResizeEvent
        """

        QtWidgets.QWidget.resizeEvent(self, event)

        vw = self._virtual_size.width()
        vh = self._virtual_size.height()

        size = self.size()
        w = size.width()
        h = size.height()

        x = (w - vw) // 2
        y = (h - vh) // 2
        self._canvas.move(x, y)

        self._try_fit_all()

    @_check_types.do
    def showEvent(self, event: QtGui.QShowEvent) -> None:
        """
        Retry a pending fit-to-project now that the window is on screen.

        See :meth:`request_fit_all`. It is deferred one event loop turn so that the
        surrounding dock layout has settled into its real size.

        :param event: The show event.
        :type event: PySide6.QtGui.QShowEvent
        """

        QtWidgets.QWidget.showEvent(self, event)

        QtCore.QTimer.singleShot(0, self._try_fit_all)

    # ------------------------------------------------------------------
    # Fit-to-project
    # ------------------------------------------------------------------

    @property
    @_check_types.do
    def is_fit_active(self) -> bool:
        """
        Whether the view still shows an untouched automatic fit-to-project.

        This includes the wait for the tab to be shown for the first time, before any
        fit has been applied.

        :returns: ``True`` while the fit request stands.
        :rtype: bool
        """

        return self._fit_requested

    @_check_types.do
    def request_fit_all(self, bounds: list[list[float]] | None = None) -> None:
        """
        Frame the whole project in this view.

        The fit needs the size of the *visible* window (not the fixed virtual canvas),
        which is not known until the tab is actually shown: a tab not selected at
        startup has no real size yet. So the fit is applied right away when it can be,
        and otherwise remembered and applied on the first show or resize with a real
        size. Until the user pans or zooms it is also applied again on every resize
        (the dock settling, the main window being maximized), so the framing stays
        correct.

        :param bounds: Extent to frame, ``[[min x, y, z], [max x, y, z]]``, normally
                       the project's stored bounds, which are known before any object
                       has loaded. With ``None`` the extent is read from this view's
                       AABB pool, which is only useful once the objects are in.
        :type bounds: list[list[float]] | None
        """

        self._fit_requested = True
        self._fit_state = None
        self._fit_bounds = bounds

        self._try_fit_all()

    @_check_types.do
    def clear_user_input(self) -> None:
        """
        Start watching for the user taking over the camera.

        A fit requested after this is skipped if a mouse button is pressed or the wheel
        turned in the meantime. Called as a project load begins.
        """

        self._canvas.clear_user_input()

    @_check_types.do
    def _camera_state(self) -> tuple[float, ...]:
        """
        Get everything a fit sets on the camera.

        It is compared before and after to tell whether something other than a fit has
        moved the camera. The 3D window overrides this.

        :returns: ``(distance, focal x, focal z)``.
        :rtype: tuple[float, ...]
        """

        camera = self._canvas.camera
        focal = camera.focal_position

        return float(camera.distance), float(focal.x), float(focal.z)

    @_check_types.do
    def _padded_bounds(self) -> tuple[np.ndarray, np.ndarray] | None:
        """
        Get the padded world extent a fit has to show.

        Taken from the bounds :meth:`request_fit_all` was given, else from the view's
        AABB pool, which already holds every object's box. It is grown by
        ``_FIT_PADDING`` of the extent past each edge on every axis.

        :returns: ``(min corner, max corner)`` as float64 arrays, or ``None`` if there
                  is nothing to frame.
        :rtype: tuple[numpy.ndarray, numpy.ndarray] | None
        """

        if self._fit_bounds is not None:
            lo = np.asarray(self._fit_bounds[0], dtype=np.float64)
            hi = np.asarray(self._fit_bounds[1], dtype=np.float64)
        else:
            extent = self.bounds_manager.aabb.extent()
            if extent is None:
                return None

            lo, hi = extent

        pad = (hi - lo) * _FIT_PADDING

        return lo - pad, hi + pad

    @_check_types.do
    def _apply_fit(self, lo: np.ndarray, hi: np.ndarray, width: int, height: int) -> None:
        """
        Point the camera so a box just fills the visible window.

        This is the top-down 2D (schematic and peg board) version, working in the X/Z
        plane; the 3D window overrides it.

        :param lo: Minimum corner of the box.
        :type lo: numpy.ndarray

        :param hi: Maximum corner of the box.
        :type hi: numpy.ndarray

        :param width: Visible width of the window in pixels.
        :type width: int

        :param height: Visible height of the window in pixels.
        :type height: int
        """

        # world units per pixel is distance / 1000 on these cameras (see
        # Camera.screen_to_world), so the distance that makes the
        # project just span the window is 1000 * (extent / pixels).
        # The view plane is X/Z.
        distance = max((hi[0] - lo[0]) / width, (hi[2] - lo[2]) / height)
        distance = max(distance * 1000.0, self._fit_min_distance)

        camera = self._canvas.camera
        camera.CenterOn(_point.Point(float((lo[0] + hi[0]) / 2.0), 0.0, float((lo[2] + hi[2]) / 2.0)))
        camera.distance = distance

    @_check_types.do
    def _try_fit_all(self) -> None:
        """
        Apply a requested fit if the window is ready for it.

        Does nothing if none was requested or the window is not visible with a real
        size yet. The request is dropped if the user has used the mouse or moved the
        camera since, or there is nothing to frame.
        """

        if not self._fit_requested:
            return

        if self._canvas.user_input_seen:
            # A mouse button was pressed or the wheel turned since the
            # fit was armed (a project load pumps the event loop, so the
            # user can navigate while it runs) -- don't fight them.
            self._fit_requested = False
            return

        if self._fit_state is not None and self._camera_state() != self._fit_state:
            # Something other than a fit moved the camera since the last
            # one -- the user took over, don't fight them.
            self._fit_requested = False
            return

        # Only the part of the virtual canvas the window actually shows.
        w = min(self.width(), self._virtual_size.width())
        h = min(self.height(), self._virtual_size.height())

        if not self.isVisible() or w <= 0 or h <= 0:
            return

        bounds = self._padded_bounds()
        if bounds is None:
            self._fit_requested = False
            return

        self._apply_fit(bounds[0], bounds[1], w, h)

        self._fit_state = self._camera_state()

    # ------------------------------------------------------------------
    # Forwarded API — identical public interface as before
    # ------------------------------------------------------------------

    @_mouse_log.MOUSE_LOG.widget_event(
        QtCore.QEvent.Type.KeyPress, QtCore.QEvent.Type.KeyRelease, QtCore.QEvent.Type.ShortcutOverride)
    @_check_types.do
    def event(self, evt: QtCore.QEvent) -> bool:
        """
        Pass an event to ``QWidget.event``.

        :param evt: The event.
        :type evt: PySide6.QtCore.QEvent

        :returns: Whether the event was handled.
        :rtype: bool
        """

        return QtWidgets.QWidget.event(self, evt)

    @property
    @_check_types.do
    def context(self) -> "_gl_context.GLContext":
        """
        The inner canvas's GL context wrapper.

        :returns: Use it as ``with window.context:``.
        :rtype: :class:`~harness_designer.gl.context.GLContext`
        """

        return self._canvas.context

    @property
    @_check_types.do
    def camera(self) -> "_camera_base.CameraBase":
        """
        The inner canvas's camera.

        :returns: The camera.
        :rtype: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase`
        """

        return self._canvas.camera

    @property
    @_check_types.do
    def mainframe(self) -> "_ui.MainFrame":
        """
        The owning main window, forwarded from the inner canvas.

        Every drag, rotation and add handler built with this wrapper as its ``canvas``
        needs it (for example ``Base3D.handle_interaction`` arming a handler with
        ``self.editor3d.editor``), as they are never handed the inner canvas.

        :returns: The main window, or the dialog.
        :rtype: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        return self._canvas.mainframe

    @_check_types.do
    def objects_in_window(self) -> list["_objects.ObjectBase"]:
        """
        Get the drawn objects that are visible through the on-screen window.

        The bounds pool is culled against the full, fixed-size virtual canvas, but the
        canvas is recentered inside this wrapper and whatever does not fit is clipped.
        So an object can be inside the camera frustum and still be in a part the user
        cannot see. This checks each candidate's projected position against the visible
        rectangle.

        It is only used to decide whether an editor should re-center on a newly
        selected object (``MainFrame._set_selected``). Elsewhere "in view" means the
        frustum (for example accessory placement gating on ``is_in_3dview``), which is
        why this is separate from ``objects_in_view``.

        :returns: The visible objects.
        :rtype: list[:class:`~harness_designer.objects.object_base.ObjectBase`]
        """

        vw = self._virtual_size.width()
        vh = self._virtual_size.height()

        w = self.width()
        h = self.height()

        left = (vw - w) // 2
        top = (vh - h) // 2
        right = left + w
        bottom = top + h

        camera = self._canvas.camera

        result = []
        for view_obj in self._canvas.bounds_manager.aabb.visible_objects():
            if view_obj.position is None:
                continue

            screen = camera.ProjectPoint(view_obj.position)
            if screen is None:
                continue

            if left <= screen.x <= right and top <= screen.y <= bottom:
                result.append(view_obj.parent)

        return result

    @_check_types.do
    def required_zoom_scale(self, aabb_min: np.ndarray, aabb_max: np.ndarray) -> float:
        """
        Get how much the zoom has to widen for a box to fit in the visible window.

        A 30% margin is included. The result is never below 1.0: callers only scale up
        (out), never in, matching ``center_on_object``'s rule of not changing how
        zoomed in the user is beyond what is needed to see the thing. A tab that is not
        showing has a placeholder size, so 1.0 is returned for it.

        :param aabb_min: Minimum corner of the world box.
        :type aabb_min: numpy.ndarray

        :param aabb_max: Maximum corner of the world box.
        :type aabb_max: numpy.ndarray

        :returns: The scale factor, at least 1.0.
        :rtype: float
        """

        if not self.isVisible():
            # A tab that isn't showing has a placeholder size, not the
            # real one -- scaling against it zooms out absurdly far.
            return 1.0

        camera = self._canvas.camera

        xs = []
        ys = []
        for x in (float(aabb_min[0]), float(aabb_max[0])):
            for y in (float(aabb_min[1]), float(aabb_max[1])):
                for z in (float(aabb_min[2]), float(aabb_max[2])):
                    screen = camera.ProjectPoint((x, y, z))
                    if screen is None:
                        return 1.0

                    xs.append(screen.x)
                    ys.append(screen.y)

        proj_w = max(xs) - min(xs)
        proj_h = max(ys) - min(ys)

        w = self.width()
        h = self.height()

        if proj_w <= 0.0 or proj_h <= 0.0 or w <= 0 or h <= 0:
            return 1.0

        margin = 1.30
        scale = max((proj_w * margin) / w, (proj_h * margin) / h)

        return max(scale, 1.0)

    @_check_types.do
    def get_selected(self) -> _Union["_objects.ObjectBase", None]:
        """
        Forwarded to :meth:`CanvasBase.get_selected`.

        :returns: The selected object, or ``None``.
        :rtype: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        return self._canvas.get_selected()

    @property
    @_check_types.do
    def active_handler_obj(self) -> _Union["_base_var.BaseVar", None]:
        """
        The armed view object, forwarded from the inner canvas.

        Outward facing code (every ``start_add`` classmethod, the arming of drag and
        rotation handlers in ``Base3D.handle_interaction``,
        ``MainFrame._cancel_active_handler_obj``) is handed this wrapper, so it needs
        to reach the value here. See
        ``objectsvar.base_var.BaseVar.handle_interaction``.

        :returns: The view object, or ``None``.
        :rtype: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar` | None
        """

        return self._canvas.active_handler_obj

    @active_handler_obj.setter
    @_check_types.do
    def active_handler_obj(self, value: _Union["_base_var.BaseVar", None]) -> None:
        """
        Set the armed view object on the inner canvas.

        :param value: The view object, or ``None``.
        :type value: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar` | None
        """

        self._canvas.active_handler_obj = value

    @property
    @_check_types.do
    def bounds_manager(self) -> _Union["_bounds_manager.Manager", "_bounds_manager.View"]:
        """
        The inner canvas's bounds manager view.

        ``gl.object_picker.find_object`` picks through it, and many handlers hand it
        this wrapper (their ``self.canvas``) rather than the inner canvas.

        :returns: The inner canvas's ``bounds_manager``.
        :rtype: :class:`~harness_designer.bounds.manager.Manager` |
                :class:`~harness_designer.bounds.manager.View`
        """

        return self._canvas.bounds_manager

    @_check_types.do
    def set_selected(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Forwarded to :meth:`CanvasBase.set_selected`.

        :param obj: The object, or ``None``.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        self._canvas.set_selected(obj)

    @_check_types.do
    def set_mode(self, mode: int) -> None:
        """
        Forwarded to :meth:`CanvasBase.set_mode`.

        :param mode: Mode number.
        :type mode: int
        """

        self._canvas.set_mode(mode)

    @_check_types.do
    def add_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Forwarded to :meth:`CanvasBase.add_object`.

        :param obj: The object to draw.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self._canvas.add_object(obj)

    @_check_types.do
    def remove_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Forwarded to :meth:`CanvasBase.remove_object`.

        :param obj: The object to stop drawing.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self._canvas.remove_object(obj)

    @_check_types.do
    def clear(self) -> None:
        """
        Forwarded to :meth:`CanvasBase.clear`, which drops every scene object.
        """

        self._canvas.clear()

    @_check_types.do
    def __enter__(self) -> "CanvasWindowBase":
        """
        Start a batch during which :meth:`Refresh` does nothing; it nests.

        :returns: This window.
        :rtype: :class:`CanvasWindowBase`
        """

        self._ref_count += 1
        return self

    @_check_types.do
    def __exit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: types.TracebackType | None) -> None:
        """
        End one level of the batch. No repaint is made by this.

        :param exc_type: Class of an exception raised in the block, or ``None``.
        :type exc_type: type[BaseException] | None

        :param exc_val: The exception raised in the block, or ``None``.
        :type exc_val: BaseException | None

        :param exc_tb: Traceback of that exception, or ``None``.
        :type exc_tb: types.TracebackType | None
        """

        self._ref_count -= 1

    @_check_types.do
    def bind(self, signal_name: str, handler: Callable[..., None]) -> None:
        """
        Connect a handler to one of the inner canvas's GL event signals.

        :param signal_name: Event type name, see :meth:`CanvasBase.event_signal`.
        :type signal_name: str

        :param handler: Slot to connect.
        :type handler: Callable[..., None]

        :raises KeyError: If the name is unknown.
        """

        self._canvas.event_signal(signal_name).connect(handler)

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        """
        Ask the inner canvas to repaint, unless inside a ``with`` batch.

        :param _: Ignored.

        :param __: Ignored.
        """

        if self._ref_count:
            return

        self._canvas.update()

    @_check_types.do
    def Truck(self, delta: float) -> None:
        """
        Move the camera sideways.

        :param delta: Input, scaled as in :meth:`CanvasBase.TruckPedestal`.
        :type delta: float
        """

        self._canvas.TruckPedestal(delta, 0.0)

    @_check_types.do
    def Pedestal(self, delta: float) -> None:
        """
        Move the camera up or down.

        :param delta: Input, scaled as in :meth:`CanvasBase.TruckPedestal`.
        :type delta: float
        """

        self._canvas.TruckPedestal(0.0, delta)

    @_check_types.do
    def TruckPedestal(self, truck_delta: float, pedestal_delta: float) -> None:
        """
        Forwarded to :meth:`CanvasBase.TruckPedestal`.

        :param truck_delta: Sideways input.
        :type truck_delta: float

        :param pedestal_delta: Vertical input.
        :type pedestal_delta: float
        """

        self._canvas.TruckPedestal(truck_delta, pedestal_delta)

    @_check_types.do
    def Zoom(self, delta: float) -> None:
        """
        Forwarded to :meth:`CanvasBase.Zoom`.

        :param delta: Zoom input.
        :type delta: float
        """

        self._canvas.Zoom(delta, None)

    @_check_types.do
    def RotateAbout(self, delta_x: float, delta_y: float) -> None:
        """
        Orbit the camera, through :meth:`CanvasBase.Rotate`.

        :param delta_x: Horizontal input.
        :type delta_x: float

        :param delta_y: Vertical input.
        :type delta_y: float
        """

        self._canvas.Rotate(delta_x, delta_y)

    @_check_types.do
    def Dolly(self, delta: float) -> None:
        """
        Call :meth:`CanvasBase.Walk` with the value as its *dx* and a *dy* of 0.

        :param delta: Movement input.
        :type delta: float
        """

        self._canvas.Walk(delta, 0.0)

    @_check_types.do
    def Walk(self, delta_z: float, delta_x: float) -> None:
        """
        Call :meth:`CanvasBase.Walk` with the two values in this order.

        :param delta_z: Passed as the first argument (``dx``).
        :type delta_z: float

        :param delta_x: Passed as the second argument (``dy``).
        :type delta_x: float
        """

        self._canvas.Walk(delta_z, delta_x)

    @_check_types.do
    def Pan(self, delta: float) -> None:
        """
        Pan the camera, through :meth:`CanvasBase.PanTilt`.

        :param delta: Pan input.
        :type delta: float
        """

        self._canvas.PanTilt(delta, 0.0)

    @_check_types.do
    def Tilt(self, delta: float) -> None:
        """
        Tilt the camera, through :meth:`CanvasBase.PanTilt`.

        :param delta: Tilt input.
        :type delta: float
        """

        self._canvas.PanTilt(0.0, delta)

    @_check_types.do
    def PanTilt(self, pan_delta: float, tilt_delta: float) -> None:
        """
        Forwarded to :meth:`CanvasBase.PanTilt`.

        :param pan_delta: Pan input.
        :type pan_delta: float

        :param tilt_delta: Tilt input.
        :type tilt_delta: float
        """

        self._canvas.PanTilt(pan_delta, tilt_delta)

    @_check_types.do
    def cleanup(self) -> None:
        """
        Forwarded to :meth:`CanvasBase.cleanup`.
        """

        self._canvas.cleanup()
