# © 2025-2026 Kevin G. Schlosser

"""
The axis orientation gizmo drawn over the 3D view.

:class:`Overlay` is the movable, resizable widget and :class:`GLOverlay` the
OpenGL widget inside it that draws the three axes from the camera's direction.
"""

import numpy as np
from OpenGL import GL
from OpenGL import GLU
from PySide6 import QtWidgets
from PySide6 import QtOpenGLWidgets
from PySide6 import QtCore
from PySide6 import QtGui

from ...geometry import angle as _angle
from ...geometry import point as _point
from ... import color as _color
from ... import utils as _utils
from ...shapes import cylinder as _cylinder
from ...shapes import sphere as _sphere
from ...gl import materials as _materials
from ... import config as _config
from ... import check_types as _check_types
from ... import app as _app

_UP_PARALLEL_DOT_THRESHOLD = 0.999


class Overlay(QtWidgets.QWidget):
    """
    A small box over the 3D view that shows which way the axes point.

    The user can drag it around and resize it by its corners; its size, position
    and visibility are kept in its config section.

    * canvas3d: The widget it floats over.
    * config: Its config section.
    * gl_overlay: The :class:`GLOverlay` that does the drawing.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, config: _config.ConfigAxisOverlayType):
        """
        Create the gizmo and place it where the config says.

        A missing size defaults to 150 x 150. With no stored position it is put near
        the bottom right corner of the parent once the application has started, and
        stays hidden until then.

        :param parent: Widget to float over.
        :type parent: PySide6.QtWidgets.QWidget

        :param config: Its settings: ``size``, ``position`` and ``is_visible``.
        :type config: :class:`~harness_designer.config.Config.editor_3d.axis_overlay`
        """

        self.canvas3d = parent
        super().__init__(parent)

        self.config = config

        if config.size is None:
            config.size = (150, 150)

        w, h = config.size

        if config.position is None:
            config.position = (0, 0)

            @_check_types.do
            def _do() -> None:
                """
                Move to the default bottom right position, record it and show the gizmo.
                """

                psize = parent.size()
                pw = psize.width()
                ph = psize.height()

                new_x, new_y = config.position = (
                    pw - w - (w // 10), ph - h - (h // 10))

                self.move(new_x, new_y)  # NOQA
                self.show()

            from ... import app as _app

            _app.CallAfterStart(_do)
            self.hide()

        x, y = config.position

        self.setFixedSize(w, h)  # NOQA
        self.move(x, y)  # NOQA
        self.setStyleSheet("border: 2px solid gray;")

        self.gl_overlay = GLOverlay(self, size=config.size)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.gl_overlay)

        self.setVisible(config.is_visible)

        QtCore.QTimer.singleShot(0, lambda: (
            self.move(*self.config.position),  # NOQA
            self.gl_overlay.update()))

    @_check_types.do
    def setVisible(self, flag: bool = True) -> None:
        """
        Show or hide the gizmo and store the choice in the config.

        :param flag: Whether it is visible.
        :type flag: bool
        """

        self.config.is_visible = flag
        super().setVisible(flag)

    @_check_types.do
    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        """
        Store the new size and resize the inner GL widget to match.

        Both happen one event loop turn later.

        :param event: The resize event.
        :type event: PySide6.QtGui.QResizeEvent
        """

        @_check_types.do
        def _do() -> None:
            """
            Save the size to the config and apply it to the GL widget.
            """

            w = self.width()
            h = self.height()
            self.config.size = (w, h)
            self.gl_overlay.setFixedSize(w, h)

        QtCore.QTimer.singleShot(0, _do)
        super().resizeEvent(event)

    @_check_types.do
    def moveEvent(self, event: QtGui.QMoveEvent) -> None:
        """
        Store the new position in the config, one event loop turn later.

        :param event: The move event.
        :type event: PySide6.QtGui.QMoveEvent
        """

        @_check_types.do
        def _do() -> None:
            """
            Save the current position to the config.
            """

            pos = self.pos()
            self.config.position = (pos.x(), pos.y())

        QtCore.QTimer.singleShot(0, _do)
        super().moveEvent(event)

    @_check_types.do
    def set_angle(self, point: _point.Point) -> None:
        """
        Turn the gizmo to match a new viewing direction.

        :param point: Direction the main camera looks in, as a vector.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self.gl_overlay.set_angle(point)

    @_check_types.do
    def SetSize(self, size: tuple[int, int]) -> None:
        """
        Resize the gizmo to a square.

        The side is the smaller of the two values.

        :param size: ``(width, height)``.
        :type size: tuple[int, int]
        """

        w, h = size
        w = h = min(w, h)
        self.setFixedSize(w, h)
        self.gl_overlay.setFixedSize(w, h)


class GLOverlay(QtOpenGLWidgets.QOpenGLWidget):
    """
    The OpenGL widget of the axis gizmo.

    It uses the fixed-function pipeline to draw a sphere with one cylinder per
    axis (X red, Y green, Z blue), and handles the mouse for moving and resizing
    the surrounding :class:`Overlay`.
    """

    @_check_types.do
    def __init__(self, parent: Overlay, size: tuple[int, int] = (-1, -1)):
        """
        Set up the gizmo's own camera and build the axes if a size is known.

        :param parent: The widget this one fills.
        :type parent: :class:`Overlay`

        :param size: ``(width, height)``; the model is only built when both are above
                     0.
        :type size: tuple[int, int]
        """

        super().__init__(parent)
        self.parent_overlay = parent
        self._init = False
        self.size = None

        self.mouse_pos = None
        self.grab_location = 0

        self.camera_pos = _point.Point(0.0, 1.0, 0.0)
        self.camera_eye = _point.Point(0.0, 0.5, 10.0)

        self.distance = 10.0
        self._last_angle = _point.Point(0.0, 0.0, 0.0)

        self._triangles = []

        w, h = size
        if w > 0 and h > 0:
            self.build_model(min(w, h))

        self.setMouseTracking(True)

    @_check_types.do
    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Pass a left or right button press to its handler.

        :param event: The mouse event.
        :type event: PySide6.QtGui.QMouseEvent
        """

        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._on_left_down(event)
        elif event.button() == QtCore.Qt.MouseButton.RightButton:
            self._on_right_down(event)

    @_check_types.do
    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Pass a left or right button release to its handler.

        :param event: The mouse event.
        :type event: PySide6.QtGui.QMouseEvent
        """

        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._on_left_up(event)
        elif event.button() == QtCore.Qt.MouseButton.RightButton:
            self._on_right_up(event)

    @_check_types.do
    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Handle a mouse move.

        :param event: The mouse event.
        :type event: PySide6.QtGui.QMouseEvent
        """

        self._on_mouse_motion(event)

    @_check_types.do
    def _on_left_down(self, event: QtGui.QMouseEvent) -> None:
        """
        Start a drag: resize from a corner, or move from anywhere else.

        ``grab_location`` is set to 1 (top left), 2 (top right), 3 (bottom left), 4
        (bottom right) or 5 (move), and the mouse is grabbed. The corners are 10 pixel
        squares.

        :param event: The mouse event.
        :type event: PySide6.QtGui.QMouseEvent
        """

        x = event.position().x()
        y = event.position().y()
        w = self.parent_overlay.width()
        h = self.parent_overlay.height()

        sx = event.globalPosition().x()
        sy = event.globalPosition().y()
        self.mouse_pos = _point.Point(sx, sy)

        if 0 <= x <= 10 and 0 <= y <= 10:
            # top left
            self.grab_location = 1
        elif w - 10 <= x <= w and 0 <= y <= 10:
            # top right
            self.grab_location = 2
        elif 0 <= x <= 10 and h - 10 <= y <= h:
            # bottom left
            self.grab_location = 3
        elif w - 10 <= x <= w and h - 10 <= y <= h:
            # bottom right
            self.grab_location = 4
        else:
            self.grab_location = 5

        self.grabMouse()

    @_check_types.do
    def _on_left_up(self, event: QtGui.QMouseEvent) -> None:
        """
        End the drag and release the mouse.

        :param event: The mouse event.
        :type event: PySide6.QtGui.QMouseEvent
        """

        self.releaseMouse()
        self.grab_location = 0

    @_check_types.do
    def _on_right_up(self, event: QtGui.QMouseEvent) -> None:
        """
        Do nothing; a right button release is ignored.

        :param event: The mouse event.
        :type event: PySide6.QtGui.QMouseEvent
        """

        pass

    @_check_types.do
    def _on_right_down(self, event: QtGui.QMouseEvent) -> None:
        """
        Do nothing; a right button press is ignored.

        :param event: The mouse event.
        :type event: PySide6.QtGui.QMouseEvent
        """

        pass

    @_check_types.do
    def _on_mouse_motion(self, event: QtGui.QMouseEvent) -> None:
        """
        Resize or move the gizmo while dragging, else set the cursor.

        A corner drag keeps the box square and rebuilds the axes for the new size. A
        move drag is kept inside the widget underneath. Without a drag the cursor shows
        what a press at that spot would do.

        :param event: The mouse event.
        :type event: PySide6.QtGui.QMouseEvent
        """

        size = self.parent_overlay.size()
        w = size.width()
        h = size.height()

        pos = self.parent_overlay.pos()
        x = pos.x()
        y = pos.y()

        sx = event.globalPosition().x()
        sy = event.globalPosition().y()

        mx = event.position().x()
        my = event.position().y()

        mouse_pos = _point.Point(sx, sy)

        if self.mouse_pos is None:
            self.mouse_pos = mouse_pos

        mouse_delta = mouse_pos - self.mouse_pos
        self.mouse_pos = mouse_pos

        delta_x = int(mouse_delta.x)
        delta_y = int(mouse_delta.y)

        if self.grab_location:
            if self.grab_location == 1:
                # top left
                delta = min(delta_x, delta_y)
                w += -delta
                h += -delta

                s = min(w, h)

                x += delta
                y += delta

                self.parent_overlay.setFixedSize(s, s)
                self.parent_overlay.move(x, y)

            elif self.grab_location == 2:
                # top right
                if abs(delta_x) > abs(delta_y):
                    w += delta_x
                    h += delta_x

                    y += -delta_x
                else:
                    w += -delta_y
                    h += -delta_y

                    y += delta_y

                s = min(w, h)

                self.parent_overlay.setFixedSize(s, s)
                self.parent_overlay.move(x, y)

            elif self.grab_location == 3:
                # bottom left
                if abs(delta_x) > abs(delta_y):
                    w += -delta_x
                    h += -delta_x

                    x += delta_x

                else:
                    w += delta_y
                    h += delta_y

                    x += -delta_y

                s = min(w, h)

                self.parent_overlay.setFixedSize(s, s)
                self.parent_overlay.move(x, y)

            elif self.grab_location == 4:
                # bottom right
                delta = min(delta_x, delta_y)

                w += delta
                h += delta

                w = h = min(w, h)

                self.parent_overlay.setFixedSize(w, h)
            elif self.grab_location == 5:
                # move
                x1 = x + delta_x
                y1 = y + delta_y

                x2 = x1 + w
                y2 = y1 + h

                size = self.parent_overlay.canvas3d.size()
                cw = size.width()
                ch = size.height()

                if x1 < 0:
                    x_offset = -x1
                elif x2 > cw:
                    x_offset = cw - x2
                else:
                    x_offset = 0

                if y1 < 0:
                    y_offset = -y1
                elif y2 > ch:
                    y_offset = ch - y2
                else:
                    y_offset = 0

                x = x1 + x_offset
                y = y1 + y_offset

                self.parent_overlay.move(x, y)

            if self.grab_location != 5:
                self.build_model(max(w, h))
                self.set_angle(self._last_angle)

            parent = self.parent_overlay.parent()

            if parent is not None:
                parent.update()

            self.parent_overlay.update()

        elif (
            (0 <= mx <= 10 and 0 <= my <= 10) or
            (w - 10 <= mx <= w and h - 10 <= my <= h)
        ):
            self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.SizeFDiagCursor))
        elif (
            (w - 10 <= mx <= w and 0 <= my <= 10) or
            (0 <= mx <= 10 and h - 10 <= my <= h)
        ):
            self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.SizeBDiagCursor))
        else:
            self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.SizeAllCursor))

    @_check_types.do
    def build_model(self, size: float) -> None:
        """
        Build the sphere and the three axis cylinders for a gizmo size.

        The gizmo camera's distance is scaled to match.

        :param size: Side length of the gizmo in pixels.
        :type size: float
        """

        self.distance = size / 14.0
        size /= 40.0
        r = (size / 22)

        x_vertices, x_faces = _cylinder.create(r, size, resolution=10, split=1)
        y_vertices, y_faces = _cylinder.create(r, size, resolution=10, split=1)
        z_vertices, z_faces = _cylinder.create(r, size, resolution=10, split=1)
        s_vertices, s_faces = _sphere.create(r, resolution=10)

        x_material = _materials.Plastic(
            _color.Color(1.0, 0.2, 0.2, 1.0))

        y_material = _materials.Plastic(
            _color.Color(0.2, 1.0, 0.2, 1.0))

        z_material = _materials.Plastic(
            _color.Color(0.2, 0.2, 1.0, 1.0))

        s_material = _materials.Plastic(
            _color.Color(0.1, 0.1, 0.1, 1.0))

        @_check_types.do
        def _unpack(packed: np.ndarray, count: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
            """
            Split a packed mesh array into its three blocks.

            :param packed: Positions, smooth normals and face normals in one array.
            :type packed: numpy.ndarray

            :param count: Number of vertices.
            :type count: int

            :returns: Writable views of the positions, smooth normals and face normals.
            :rtype: tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]
            """

            # mutable views into the packed array, one block per attribute
            return (packed[:count * 3],
                    packed[count * 3:count * 6],
                    packed[count * 6:])

        x_packed, x_count = _utils.compute_normals(x_vertices, x_faces)
        x_tris, x_smooth_nrmls, x_face_nrmls = _unpack(x_packed, x_count)

        y_packed, y_count = _utils.compute_normals(y_vertices, y_faces)
        y_tris, y_smooth_nrmls, y_face_nrmls = _unpack(y_packed, y_count)

        z_packed, z_count = _utils.compute_normals(z_vertices, z_faces)
        z_tris, z_smooth_nrmls, z_face_nrmls = _unpack(z_packed, z_count)

        s_packed, s_count = _utils.compute_normals(s_vertices, s_faces)
        s_tris, s_smooth_nrmls, s_face_nrmls = _unpack(s_packed, s_count)

        x_angle = _angle.Angle.from_euler(0.0, 90.0, 0.0)
        y_angle = _angle.Angle.from_euler(270.0, 0.0, 0.0)

        x_tris @= x_angle
        x_smooth_nrmls @= x_angle
        x_face_nrmls @= x_angle

        y_tris @= y_angle
        y_smooth_nrmls @= y_angle
        y_face_nrmls @= y_angle

        self._triangles = [
            [s_tris, s_smooth_nrmls, s_face_nrmls, s_count, s_material],
            [x_tris, x_smooth_nrmls, x_face_nrmls, x_count, x_material],
            [y_tris, y_smooth_nrmls, y_face_nrmls, y_count, y_material],
            [z_tris, z_smooth_nrmls, z_face_nrmls, z_count, z_material]
        ]

    @_app.call_on_main_now
    @_check_types.do
    def set_angle(self, point: _point.Point) -> None:
        """
        Move the gizmo's camera so it looks along a direction, and repaint.

        A direction of (nearly) zero length keeps the current one.

        Only the main thread changes the gizmo: it is a widget painted on the main thread, and
        its camera and model are read there while a paint runs. A call from another thread (the
        render thread of the 3D editor sends the camera's direction every frame) is handed to the
        main thread and does not wait.

        :param point: Viewing direction, as a vector.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._last_angle = point

        camera_pos = self.camera_pos.as_numpy
        forward = point.as_numpy
        distance = np.linalg.norm(forward)

        if distance < 1e-6:
            forward = (self.camera_pos - self.camera_eye).as_numpy
            distance = np.linalg.norm(forward)

            if distance < 1e-6:
                forward = np.array([0.0, 0.0, -1.0], dtype=np.float32)
            else:
                forward = forward / distance
        else:
            forward = forward / distance

        new_camera_eye = camera_pos - (forward * self.distance)
        nce = _point.Point(*[float(item) for item in new_camera_eye])

        self.camera_eye = nce

        self.update()

    @_check_types.do
    def initializeGL(self) -> None:
        """
        Set the fixed-function state, light, projection and first view.
        """

        w = self.width()
        h = self.height()
        GL.glClearColor(0.1, 0.1, 0.1, 1.0)
        GL.glViewport(0, 0, w, h)

        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glEnable(GL.GL_LIGHTING)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glEnable(GL.GL_BLEND)

        GL.glEnable(GL.GL_DITHER)
        GL.glEnable(GL.GL_MULTISAMPLE)
        GL.glDepthMask(GL.GL_TRUE)

        GL.glShadeModel(GL.GL_SMOOTH)
        GL.glColorMaterial(GL.GL_FRONT, GL.GL_AMBIENT_AND_DIFFUSE)
        GL.glEnable(GL.GL_COLOR_MATERIAL)
        GL.glEnable(GL.GL_RESCALE_NORMAL)

        GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, [0.5, 0.5, 0.5, 1.0])
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, [0.3, 0.3, 0.3, 1.0])
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_SPECULAR, [0.5, 0.5, 0.5, 1.0])

        GL.glMaterialfv(GL.GL_FRONT, GL.GL_AMBIENT, [0.3, 0.3, 0.3, 1.0])
        GL.glMaterialfv(GL.GL_FRONT, GL.GL_DIFFUSE, [0.5, 0.5, 0.5, 1.0])
        GL.glMaterialfv(GL.GL_FRONT, GL.GL_SPECULAR, [0.8, 0.8, 0.8, 1.0])
        GL.glMaterialf(GL.GL_FRONT, GL.GL_SHININESS, 80.0)

        GL.glEnable(GL.GL_LIGHT0)

        GL.glMatrixMode(GL.GL_PROJECTION)
        GLU.gluPerspective(45, 1.0, 0.1, 50.0)

        GL.glMatrixMode(GL.GL_MODELVIEW)

        camera = (self.camera_eye.as_float +
                  self.camera_pos.as_float +
                  (0.0, 1.0, 0.0))

        GLU.gluLookAt(*camera)

    @_check_types.do
    def resizeGL(self, width: int, height: int) -> None:
        """
        Record the new size and set the viewport.

        :param width: Width in pixels.
        :type width: int

        :param height: Height in pixels.
        :type height: int
        """

        self.size = (width, height)
        GL.glViewport(0, 0, width, height)

    @_check_types.do
    def paintGL(self) -> None:
        """
        Draw the sphere and axes as seen from the current direction.

        An up vector is derived for the look-at, switching to world Z when the view is
        nearly straight up or down.
        """

        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadIdentity()

        forward = (self.camera_pos - self.camera_eye).as_numpy

        fn = np.linalg.norm(forward)
        if fn < 1e-6:
            forward = np.array([0.0, 0.0, -1.0], dtype=np.float32)
        else:
            forward = forward / fn

        temp_up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        if abs(np.dot(forward, temp_up)) > _UP_PARALLEL_DOT_THRESHOLD:
            temp_up = np.array([0.0, 0.0, 1.0], dtype=np.float32)

        right = np.cross(temp_up, forward)  # NOQA

        rn = np.linalg.norm(right)
        if rn < 1e-6:
            right = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        else:
            right = right / rn

        up = np.cross(forward, right)  # NOQA

        un = np.linalg.norm(up)
        if un < 1e-6:
            up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        else:
            up = up / un

        camera = (self.camera_eye.as_float +
                  self.camera_pos.as_float +
                  tuple(float(str(v)) for v in up.tolist()))

        GLU.gluLookAt(*camera)

        GL.glPushMatrix()

        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_NORMAL_ARRAY)

        for tris, nrmls, _, count, material in self._triangles:
            GL.glColor4f(*material.color_scalar)
            GL.glMaterialfv(GL.GL_FRONT, GL.GL_AMBIENT, material.ambient)
            GL.glMaterialfv(GL.GL_FRONT, GL.GL_DIFFUSE, material.diffuse)
            GL.glMaterialfv(GL.GL_FRONT, GL.GL_SPECULAR, material.specular)
            GL.glMaterialf(GL.GL_FRONT, GL.GL_SHININESS, material.shininess)

            GL.glVertexPointer(3, GL.GL_FLOAT, 0, tris.reshape(-1, 3))
            GL.glNormalPointer(GL.GL_FLOAT, 0, nrmls.reshape(-1, 3))
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, count)

        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisableClientState(GL.GL_NORMAL_ARRAY)

        GL.glPopMatrix()
        # Qt handles SwapBuffers automatically.
