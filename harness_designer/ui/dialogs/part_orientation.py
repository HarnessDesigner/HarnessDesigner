# © 2025-2026 Kevin G. Schlosser

"""
Dialog that sets the orientation of a part's 3D model in its own 3D preview.
"""

from typing import TYPE_CHECKING, Union as _Union
from collections.abc import Callable

import numpy as np

from PySide6 import QtCore, QtGui
from PySide6 import QtWidgets

from . import dialog_base as _dialog_base
from ... import config as _config
from ...gl import canvas_3d as _canvas3d
from ...gl import vbo as _vbo
from ...gl import materials as _materials
from ...objects import ObjectBase as _ObjectBase
from ...objects.objects_3d import base_3d as _base_3d
from ...objects.objects_pegboard import base_pegboard as _base_pegboard
from ...objects.objects_schematic import base_schematic as _base_schematic
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...geometry.angle import quaternion as _quaternion
from ... import color as _color
from ... import utils as _utils
from ... import ocp_ops as _ocp_ops
from ... import image as _image
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...database.global_db import model3d as _model3d
    from ...gl import context as _gl_context
    from ...gl import shaders as _shaders
    from ... import bounds as _bounds
    from ... import ui as _ui


@_check_types.do
def _obb_face_for_direction(
        local_obb: np.ndarray,
        q: _quaternion.Quaternion,
        target_dir: np.ndarray) -> int:
    """
    Find the box face that points most nearly in a direction after rotation.

    The local oriented bounding box is rotated by *q* and the face whose outward
    normal best aligns with *target_dir* is picked.

    Face indices are defined in local box space by sorting the 8 corners along each
    axis: axis 0 gives faces 0 (min X) and 1 (max X), axis 1 gives 2 and 3 (Y),
    axis 2 gives 4 and 5 (Z).

    :param local_obb: The 8 corners of the box, shape ``(8, 3)``.
    :type local_obb: numpy.ndarray

    :param q: Rotation to apply to the corners.
    :type q: :class:`~harness_designer.geometry.angle.quaternion.Quaternion`

    :param target_dir: Unit direction to match.
    :type target_dir: numpy.ndarray

    :returns: The face index, 0 to 5.
    :rtype: int
    """

    rotated = np.array([q @ c for c in local_obb], dtype=np.float32)
    center = rotated.mean(axis=0)
    best_idx, best_dot = 0, -2.0
    for axis in range(3):
        sorted_i = np.argsort(local_obb[:, axis])
        for sign, corner_i in enumerate([sorted_i[:4], sorted_i[4:]]):
            fc = rotated[corner_i].mean(axis=0) - center
            n = float(np.linalg.norm(fc))
            if n > 1e-8:
                dot = float(np.dot(fc / n, target_dir))
                if dot > best_dot:
                    best_dot, best_idx = dot, axis * 2 + sign
    return best_idx


class _Config(metaclass=_config.ConfigDB):
    """
    Minimal config for the part orientation canvas.

    A ``ConfigDB`` class, because that is what the canvas's ``config`` is checked
    against, but the name starts with an underscore so it is never stored: no table
    and no rows. Lighting, keyboard, input and renderer settings are shared with the
    3D editor's config.
    """

    lighting = _config.Config.editor_3d.lighting
    keyboard_settings = _config.Config.editor_3d.keyboard_settings
    input = _config.Config.editor_3d.input
    renderer = _config.Config.editor_3d.renderer

    selected_color = [0.2, 0.6, 0.2, 0.35]
    background_color = [0.13, 0.13, 0.15, 1.0]

    class headlight:
        """
        Headlight settings of the canvas, with the headlight turned off.
        """

        enable = False
        cutoff = 8.0
        dissipate = 50.0
        color = [0.6, 0.6, 0.4, 0.8]

    class virtual_canvas:
        """
        Size of the canvas's virtual drawing surface.
        """

        width = 1920
        height = 1080

    class floor:
        """
        Floor settings of the canvas, with the floor turned off.
        """

        enable = False
        ground_height = 0.0
        size = 2000
        enable_floor_lock = False

        class grid:
            """
            Floor grid settings, with the grid turned off.
            """

            primary_color = [0.3039, 0.3549, 0.3902, 0.0]
            secondary_color = [0.2925, 0.3430, 0.3430, 0.0]
            primary_line_color = [0.87, 0.88, 0.92, 1.0]
            secondary_line_color = [0.57, 0.59, 0.65, 1.0]
            primary_line_width = 0.8
            secondary_line_width = 0.25
            secondary_lines_per_tile = 4
            secondary_line_pattern = 0x0B2664D0
            secondary_line_shift = False
            size = 80
            enable = False

        class reflections:
            """
            Floor reflection settings, with reflections turned off.
            """

            enable = False
            strength = 50.0

    class focal_target:
        """
        Camera focal point marker settings, with the marker turned off.
        """

        enable = False
        color = [1.0, 0.4, 0.4, 1.0]
        radius = 0.25

    class axis_overlay:
        """
        Axis overlay settings, with the overlay hidden.
        """

        is_visible = False
        size = (35, 35)
        position = (0, 0)


class PartModel(_ObjectBase):
    """
    Non-selectable wrapper for the part model in the orientation dialog.

    It holds the 3D representation of the model and the do-nothing peg board and
    schematic representations that go with it.

    Public attributes:

    * dialog: The dialog that owns the object.
    * obj3d: The :class:`PartModel3D`.
    """

    obj3d: "PartModel3D" = None

    @_check_types.do
    def __init__(self, dialog: "PartOrientationDialog", model_db: "_model3d.Model3D"):
        """
        Create the three representations and add the object to the dialog.

        :param dialog: The orientation dialog.
        :type dialog: :class:`PartOrientationDialog`

        :param model_db: The model being oriented.
        :type model_db: :class:`~harness_designer.database.global_db.model3d.Model3D`
        """

        super().__init__(dialog, model_db)
        self.dialog = dialog
        self.obj3d = PartModel3D(self, model_db)
        self.objpegboard = PartModelPegboard(self, model_db)
        self.objschematic = PartModelSchematic(self, model_db)

        dialog.add_object(self)

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Do nothing, the object cannot be selected.

        :param flag: Selection state, not used.
        :type flag: bool
        """

        pass

    @_check_types.do
    def delete(self) -> None:
        """
        Do nothing, the object cannot be deleted.
        """

        pass

    @_check_types.do
    def close(self) -> None:
        """
        Do nothing.
        """

        pass


class PartModel3D(_base_3d.Base3D):
    """
    3D representation of the part model being oriented.

    It is built with the model record's own angle, position and scale objects, and
    a plain plastic material.
    """

    @_check_types.do
    def __init__(self, parent: PartModel, model_db: "_model3d.Model3D"):
        """
        Get or build the model's VBO and set up the 3D object.

        A VBO already pooled under the model's UUID is used. Otherwise one is built
        from the model's data file, with the stored angle and position applied. A model
        with no data file has no VBO.

        :param parent: The wrapper object.
        :type parent: :class:`PartModel`

        :param model_db: The model being oriented.
        :type model_db: :class:`~harness_designer.database.global_db.model3d.Model3D`
        """

        self.db_obj = model_db

        with parent.dialog.context:
            uuid = model_db.uuid
            if uuid in _vbo.PooledVBOHandler:
                vbo = _vbo.PooledVBOHandler(uuid)
            else:
                data_path = model_db.data_path
                if data_path is not None:
                    packed = _utils.load_hdm(model_db.data_path).reshape(-1, 3)

                    angle = model_db.angle3d
                    position = model_db.position3d
                    count = model_db.vertex_count

                    obb = model_db.obb
                    aabb = model_db.aabb

                    obb @= angle
                    aabb @= angle

                    obb += position
                    aabb += position

                    packed @= angle
                    packed[:count] += position

                    packed = packed.reshape(-1)

                    vbo = _vbo.PooledVBOHandler(uuid, packed, count, aabb=aabb, obb=obb)
                else:
                    vbo = None

            # Working copies — not bound to DB until accept()
            angle = model_db.angle3d
            pos = model_db.position3d
            scale = model_db.scale
            material = _materials.Plastic(_color.Color(0.6, 0.6, 0.8, 1.0))

            super().__init__(parent, model_db, vbo, angle, pos, scale, material)
            self._is_visible = True

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Do nothing, the object cannot be selected.

        :param flag: Selection state, not used.
        :type flag: bool
        """

        pass

    @_check_types.do
    def delete(self) -> None:
        """
        Do nothing, the object cannot be deleted.
        """

        pass


class PartModelPegboard(_base_pegboard.BasePegboard):
    """
    Peg board representation of the part model that draws nothing.
    """

    @_check_types.do
    def __init__(self, parent: PartModel, db_obj: "_model3d.Model3D"):
        """
        Create the empty peg board representation.

        :param parent: The wrapper object.
        :type parent: :class:`PartModel`

        :param db_obj: The model being oriented.
        :type db_obj: :class:`~harness_designer.database.global_db.model3d.Model3D`
        """

        super().__init__(
            parent, db_obj, None, None,
            None, None, None
            )

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw nothing.

        :param shaders: Shader program, not used.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        pass


class PartModelSchematic(_base_schematic.BaseSchematic):
    """
    Schematic representation of the part model that draws nothing.
    """

    @_check_types.do
    def __init__(self, parent: PartModel, db_obj: "_model3d.Model3D"):
        """
        Create the empty schematic representation.

        :param parent: The wrapper object.
        :type parent: :class:`PartModel`

        :param db_obj: The model being oriented.
        :type db_obj: :class:`~harness_designer.database.global_db.model3d.Model3D`
        """

        super().__init__(
            parent, db_obj, None, None,
            None, None, None
            )

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw nothing.

        :param shaders: Shader program, not used.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        pass



class AxisLabel(_ObjectBase):
    """
    Non-selectable label marking a fixed world direction.

    Public attributes:

    * dialog: The dialog that owns the object.
    * obj3d: The :class:`AxisLabel3D`.
    """

    obj3d: "AxisLabel3D" = None

    @_check_types.do
    def __init__(self, dialog: "PartOrientationDialog", text: str,
                 position: _point.Point, angle: _angle.Angle):
        """
        Create the label and add it to the dialog.

        :param dialog: The orientation dialog.
        :type dialog: :class:`PartOrientationDialog`

        :param text: Text of the label.
        :type text: str

        :param position: Where to put the label.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param angle: Rotation of the label.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        super().__init__(dialog, None)
        self.dialog = dialog
        self.obj3d = AxisLabel3D(self, text, position, angle)
        dialog.add_object(self)

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Do nothing, the label cannot be selected.

        :param flag: Selection state, not used.
        :type flag: bool
        """

        pass

    @_check_types.do
    def delete(self) -> None:
        """
        Do nothing, the label cannot be deleted.
        """

        pass

    @_check_types.do
    def close(self) -> None:
        """
        Do nothing.
        """

        pass


class AxisLabel3D(_base_3d.Base3D):
    """
    3D extruded text label indicating a canonical axis direction.
    """

    @_check_types.do
    def __init__(self, parent: AxisLabel, text: str,
                 position: _point.Point, angle: _angle.Angle):
        """
        Build the text mesh and set up the 3D object.

        :param parent: The wrapper object.
        :type parent: :class:`AxisLabel`

        :param text: Text of the label.
        :type text: str

        :param position: Where to put the label.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param angle: Rotation of the label.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        self.db_obj = None

        with parent.dialog.context:
            vertices, faces = _ocp_ops.build_text_mesh(
                text, 8.0, 0.5,
                text_align=(_ocp_ops.TextAlign.CENTER, _ocp_ops.TextAlign.CENTER))
            packed, count = _utils.compute_normals(vertices, faces)
            vbo = _vbo.NonPooledVBOHandler(packed, count)

            scale = _point.Point(1.0, 1.0, 1.0)
            material = _materials.Plastic(_color.Color(1.0, 0.85, 0.0, 1.0))

            super().__init__(parent, None, vbo, angle, position, scale, material)
            self._is_visible = True

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Do nothing, the label cannot be selected.

        :param flag: Selection state, not used.
        :type flag: bool
        """

        pass

    @_check_types.do
    def delete(self) -> None:
        """
        Do nothing, the label cannot be deleted.
        """

        pass


class MeshStatsOverlay(QtWidgets.QLabel):
    """
    Debug HUD showing the part model's vertex and triangle counts.

    The text is static -- the mesh does not change while this dialog is open, so it
    is set once at construction rather than redrawn every frame (see
    housing_editor.py's SurfaceOverlay for the per-frame-cost alternative this
    deliberately avoids). It is only ever constructed when
    ``Config.debug.rendering3d.show_mesh_stats`` is on.

    It is parented to the Canvas3D *wrapper* (``dialog.canvas``), not its inner
    ``._canvas`` GL widget -- the inner widget is a fixed, deliberately oversized
    "virtual canvas" (see MEMORY.md's fixed-virtual-size canvas entry; this
    dialog's own is 1600x900) that the wrapper clips down to the actually visible
    size, so positioning against the inner widget's own width and height places
    this far outside the visible area. See axis_overlay.py's ``Overlay`` for the
    same wrapper-relative pattern.
    """

    @_check_types.do
    def __init__(self, canvas_wrapper: QtWidgets.QWidget, vertex_count: int):
        """
        Set the text and show the label in the canvas's top right corner.

        :param canvas_wrapper: The canvas widget to sit on.
        :type canvas_wrapper: QtWidgets.QWidget

        :param vertex_count: Number of vertices of the model.
        :type vertex_count: int
        """

        super().__init__(canvas_wrapper)
        triangle_count = vertex_count // 3
        self.setText(f'Vertices: {vertex_count}\nTriangles: {triangle_count}')
        self.setStyleSheet(
            'color: white; background-color: rgba(0, 0, 0, 140); '
            'padding: 4px; font-family: monospace;')

        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.adjustSize()
        canvas_wrapper.installEventFilter(self)
        self._reposition(canvas_wrapper)
        self.show()
        self.raise_()

    @_check_types.do
    def _reposition(self, canvas_wrapper: QtWidgets.QWidget) -> None:
        """
        Move the label to the top right corner of the canvas.

        :param canvas_wrapper: The canvas widget the label sits on.
        :type canvas_wrapper: QtWidgets.QWidget
        """

        self.move(canvas_wrapper.width() - self.width() - 10, 10)

    @_check_types.do
    def eventFilter(self, obj: QtWidgets.QWidget, event: QtCore.QEvent) -> bool:
        """
        Keep the label in the corner when the canvas is resized.

        :param obj: The watched canvas widget.
        :type obj: QtWidgets.QWidget

        :param event: The event.
        :type event: QtCore.QEvent

        :returns: ``False``, so the event is handled as usual.
        :rtype: bool
        """

        if event.type() == QtCore.QEvent.Type.Resize:
            self._reposition(obj)

        return False


class PartOrientationDialog(_dialog_base.BaseDialog):
    """
    Dialog for setting the orientation and position offset of a 3D part model.

    The model is shown in its own GL canvas with "FORWARD" (+Z side) and "TOP"
    (+Y side) labels. Buttons turn the model in 90 degree steps about the X, Y and
    Z axes, and the model is re-centered on the origin after each turn. The model's
    stored angle is updated as the buttons are used; when the dialog closes, the
    final angle and position are written and the model's VBO is dropped so that it
    is rebuilt from them.

    The dialog also stands in for the main window as far as the canvas needs, with
    its own bounds manager so that its objects stay out of the real editors'
    picking pools.
    """

    config = _Config

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame"):
        """
        Build the canvas, the orientation buttons and the position offset control.

        Load a model with :meth:`SetValue` before showing the dialog.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`
        """

        _dialog_base.BaseDialog.__init__(
            self, parent, 'Part Orientation', size=(1100, 650),
            button_ids=QtWidgets.QDialogButtonBox.StandardButton.Ok)

        self._model_db: _Union["_model3d.Model3D", None] = None
        self._part_model: PartModel | None = None
        self._mainframe = parent
        self._selected_obj = None
        self.o_angle: _angle.Angle = None
        self.o_position: _point.Point = None
        self._obj_handler = None
        self._mesh_stats_overlay: MeshStatsOverlay | None = None

        # This dialog's canvas is its own self-contained scene (the part
        # being oriented -- plus the PartModelPegboard/PartModelSchematic
        # facades below, which need editor_pegboard/editor_schematic
        # bounds views even though only the 3D canvas is ever shown), not
        # a view into the real mainframe's editor_3d/editor_pegboard/
        # editor_schematic canvases -- it must not share the real
        # mainframe's pooled AABB/OBB arrays, or objects added here would
        # get mixed into the live editors' picking pools while this
        # dialog is open, and left there as a stale entry after it closes.
        from ... import bounds as _bounds
        self._bounds_manager = _bounds.Manager()

        # Passes *self* (not self.panel) as the canvas's "mainframe" --
        # Qt widget-parenting is unaffected (the layout's addWidget()
        # below reparents the canvas to self.panel regardless), but
        # anything the canvas builds on its own (e.g. FocalPoint, created
        # in Canvas.initializeGL()) resolves canvas.mainframe.editor3d
        # through this dialog's own editor3d/context/config/Refresh
        # forwarding -- self.panel is a plain QWidget with none of that.
        self.canvas = _canvas3d.Canvas3D(
            self, _Config, size=(1600, 900))

        # Orientation controls — one button per icon, all ±90° steps
        orient_group = QtWidgets.QGroupBox('Orientation', self.panel)
        orient_layout = QtWidgets.QVBoxLayout(orient_group)

        _icon_size = QtCore.QSize(64, 64)

        @_check_types.do
        def _make_btn(icon_img: "_image.Image", tooltip: str, slot: Callable[[], None]) -> QtWidgets.QPushButton:
            """
            Make one of the square icon buttons.

            :param icon_img: Image for the icon.
            :type icon_img: :class:`~harness_designer.image.Image`

            :param tooltip: Tool tip text.
            :type tooltip: str

            :param slot: Called when the button is clicked.
            :type slot: Callable[[], None]

            :returns: The button.
            :rtype: QtWidgets.QPushButton
            """

            btn = QtWidgets.QPushButton()
            btn.setIcon(QtGui.QIcon(icon_img.resize(64, 64).pixmap))
            btn.setIconSize(_icon_size)
            btn.setFixedSize(64, 64)
            btn.setToolTip(tooltip)
            btn.clicked.connect(slot)
            return btn

        self._btn_rotate_left = _make_btn(
            _image.icons.rotate_left, 'Rotate left (Y +90°)', self._on_rotate_left)
        self._btn_rotate_right = _make_btn(
            _image.icons.rotate_right, 'Rotate right (Y -90°)', self._on_rotate_right)
        self._btn_flip_forward = _make_btn(
            _image.icons.flip_forward, 'Flip forward (X +90°)', self._on_flip_forward)
        self._btn_flip_backward = _make_btn(
            _image.icons.flip_backward, 'Flip backward (X −90°)', self._on_flip_backward)
        self._btn_roll_right = _make_btn(
            _image.icons.roll_right, 'Roll right (Z +90°)', self._on_roll_right)
        self._btn_roll_left = _make_btn(
            _image.icons.roll_left, 'Roll left (Z -90°)', self._on_roll_left
        )

        line_layout = QtWidgets.QHBoxLayout()
        line_layout.addStretch(1)
        line_layout.addWidget(self._btn_rotate_left)
        line_layout.addWidget(self._btn_rotate_right)
        line_layout.addStretch(1)

        orient_layout.addLayout(line_layout)
        orient_layout.addSpacing(8)

        line_layout = QtWidgets.QHBoxLayout()
        line_layout.addStretch(1)
        line_layout.addWidget(self._btn_flip_forward)
        line_layout.addWidget(self._btn_flip_backward)
        line_layout.addStretch(1)

        orient_layout.addLayout(line_layout)
        orient_layout.addSpacing(8)

        line_layout = QtWidgets.QHBoxLayout()
        line_layout.addStretch(1)
        line_layout.addWidget(self._btn_roll_right)
        line_layout.addWidget(self._btn_roll_left)
        line_layout.addStretch(1)

        orient_layout.addLayout(line_layout)

        from ..widgets import triple_float_ctrl as _triple_float_ctrl

        self.position_ctrl = _triple_float_ctrl.TripleFloatCtrl(
            self.panel, None, None, True, label='Position Offset'
        )

        h_layout = QtWidgets.QHBoxLayout(self.panel)
        h_layout.addWidget(self.canvas, 4)

        h_layout.addSpacing(5)

        v_layout = QtWidgets.QVBoxLayout()
        v_layout.addWidget(orient_group)
        v_layout.addSpacing(5)
        v_layout.addWidget(self.position_ctrl)
        v_layout.addStretch(1)

        h_layout.addLayout(v_layout, 1)
        self.setLayout(h_layout)

    @_check_types.do
    def SetValue(self, model_db: "_model3d.Model3D") -> None:
        """
        Load the model to be oriented into the dialog.

        The model is added to the canvas and centered, the "FORWARD" and "TOP" labels
        are placed around it, and its forward and up faces are recorded.

        :param model_db: The model to orient.
        :type model_db: :class:`~harness_designer.database.global_db.model3d.Model3D`
        """

        self.canvas.show()
        self.canvas.repaint()
        self.canvas.update()

        self._model_db = model_db
        with self._mainframe.editor3d.context:
            self._part_model = PartModel(self, model_db)

            vbo = self._part_model.obj3d.vbo
            if _config.Config.debug.rendering3d.show_mesh_stats and vbo is not None:
                self._mesh_stats_overlay = MeshStatsOverlay(
                    self.canvas, vbo.vertex_count)

            self.o_angle = self._model_db.angle3d.copy()
            self.o_position = self._model_db.position3d.copy()

            # The position slider drives a standalone offset, NOT the model's
            # position directly -- _recenter_model() owns obj3d.position (it
            # re-derives it from the current rotation on every spin/flip/roll),
            # so binding the slider straight to obj3d.position would fight
            # that recompute. This offset is purely the user's own additional
            # nudge on top of the auto-recentered placement.
            self._position_offset = _point.Point(0.0, 0.0, 0.0)
            self._position_offset.bind(self._on_offset_changed)
            self.position_ctrl.set_obj(self._position_offset)

            self._recenter_model()

            # Compute label placement from model AABB
            aabb = self._part_model.obj3d.aabb
            if aabb is not None:
                cx = float((aabb[0][0] + aabb[1][0]) / 2)
                cy = float((aabb[0][1] + aabb[1][1]) / 2)
                cz = float((aabb[0][2] + aabb[1][2]) / 2)
                ext = max(
                    abs(float(aabb[1][0]) - float(aabb[0][0])),
                    abs(float(aabb[1][1]) - float(aabb[0][1])),
                    abs(float(aabb[1][2]) - float(aabb[0][2])),
                )
                dist = ext * 0.7 + 5.0
            else:
                cx = cy = cz = 0.0
                dist = 15.0

            fwd_pos = _point.Point(cx, cy, cz + dist)
            fwd_angle = _angle.Angle.from_euler(0.0, 0.0, 0.0)
            AxisLabel(self, 'FORWARD', fwd_pos, fwd_angle)

            # TOP label at +Y: text in XY plane, rotate -90° around X to face +Y
            top_pos = _point.Point(cx, cy + dist, cz)
            top_angle = _angle.Angle.from_euler(-90.0, 0.0, 0.0)
            AxisLabel(self, 'TOP', top_pos, top_angle)

        self._update_forward_up()

    @_check_types.do
    def _on_offset_changed(self, _offset: _point.Point) -> None:
        """
        Move the model after the position offset was edited.

        :param _offset: The offset point, not used.
        :type _offset: :class:`~harness_designer.geometry.point.Point`
        """

        self._recenter_model()

    @_check_types.do
    def _recenter_model(self) -> None:
        """
        Re-center the model on the origin, then reapply the user's offset.

        Runs after every rotation (and after every user offset edit): the model's own
        local origin isn't guaranteed to sit at its geometric center (wherever the
        source CAD file's author put it), so spinning it about that off-center local
        origin visibly drags the whole model away from the pivot the user is looking
        at.

        ``obj3d.aabb`` is already world space (the local AABB run through the current
        scale, angle and position -- see ``BaseVar._compute_aabb``) and is recomputed
        synchronously by the angle setters, before this runs. Moving
        ``obj3d.position`` by (target - current world centroid) therefore re-centers
        the model exactly, using whatever scale is actually in effect instead of
        duplicating that transform here.
        """

        if self._part_model is None:
            return

        obj3d = self._part_model.obj3d
        aabb = obj3d.aabb
        if aabb is None:
            return

        current_centroid = _point.Point(
            float((aabb[0][0] + aabb[1][0]) / 2.0),
            float((aabb[0][1] + aabb[1][1]) / 2.0),
            float((aabb[0][2] + aabb[1][2]) / 2.0),
        )

        delta = self._position_offset - current_centroid

        position = obj3d.position
        with position:
            position.x += delta.x
            position.y += delta.y
        position.z += delta.z

    @_check_types.do
    def _on_rotate_left(self) -> None:
        """
        Turn the model +90 degrees about Y.
        """

        angle = self._part_model.obj3d.angle.y + 90.0

        if angle > 180.0:
            angle -= 360.0

        self._part_model.obj3d.angle.y = angle
        self._model_db.angle3d.y = angle

        self._recenter_model()
        self._update_forward_up()

    @_check_types.do
    def _on_rotate_right(self) -> None:
        """
        Turn the model -90 degrees about Y.
        """

        angle = self._part_model.obj3d.angle.y - 90.0

        if angle < -180.0:
            angle += 360.0

        self._part_model.obj3d.angle.y = angle
        self._model_db.angle3d.y = angle
        self._recenter_model()
        self._update_forward_up()

    @_check_types.do
    def _on_flip_forward(self) -> None:
        """
        Turn the model +90 degrees about X.
        """

        angle = self._part_model.obj3d.angle.x + 90.0

        if angle > 180.0:
            angle -= 360.0

        self._part_model.obj3d.angle.x = angle
        self._model_db.angle3d.x = angle

        self._recenter_model()
        self._update_forward_up()

    @_check_types.do
    def _on_flip_backward(self) -> None:
        """
        Turn the model -90 degrees about X.
        """

        angle = self._part_model.obj3d.angle.x - 90.0

        if angle < -180.0:
            angle += 360.0

        self._part_model.obj3d.angle.x = angle
        self._model_db.angle3d.x = angle
        self._recenter_model()
        self._update_forward_up()

    @_check_types.do
    def _on_roll_left(self) -> None:
        """
        Turn the model -90 degrees about Z.
        """

        angle = self._part_model.obj3d.angle.z - 90.0

        if angle < -180.0:
            angle += 360.0

        self._part_model.obj3d.angle.z = angle
        self._model_db.angle3d.z = angle
        self._recenter_model()
        self._update_forward_up()

    @_check_types.do
    def _on_roll_right(self) -> None:
        """
        Turn the model +90 degrees about Z.
        """

        angle = self._part_model.obj3d.angle.z + 90.0

        if angle > 180.0:
            angle -= 360.0

        self._part_model.obj3d.angle.z = angle
        self._model_db.angle3d.z = angle

        self._recenter_model()
        self._update_forward_up()

    @_check_types.do
    def _update_forward_up(self) -> None:
        """
        Record which faces of the model's box point forward and up.

        The faces of the oriented bounding box that now point along +Z and +Y are
        stored in the model's ``forward_up``.
        """

        if self._model_db is None or self._part_model is None:
            return

        local_obb = self._model_db.obb
        if local_obb is None:
            return

        q = self._part_model.obj3d.angle._q  # NOQA
        fwd = _obb_face_for_direction(
            local_obb, q, np.array([0.0, 0.0, 1.0], dtype=np.float32))
        up = _obb_face_for_direction(
            local_obb, q, np.array([0.0, 1.0, 0.0], dtype=np.float32))
        self._model_db.forward_up = [fwd, up]

    @_check_types.do
    def _flush_and_invalidate_vbo(self) -> None:
        """
        Sync working state to the database and evict the stale VBO.

        Must be called before ``exec()`` returns so the next user of this model's VBO
        recreates it from the final database angle and position rather than reusing the
        orientation dialog's initial (pre-rotation) baked data. Calls after the first
        do nothing.
        """

        if self._part_model is None:
            return

        with self.context:
            position = self._part_model.obj3d.position
            model_position = self._model_db.position3d

            delta = position - model_position
            model_position += delta

            angle = self._part_model.obj3d.angle
            model_angle = self._model_db.angle3d

            with model_angle:
                model_angle.x = angle.x
                model_angle.y = angle.y

            model_angle.z = angle.z

            vbo = self._part_model.obj3d.vbo

            if isinstance(vbo, _vbo.PooledVBOHandler):
                uuid = vbo.id
                with _vbo.VBOSingleton._instances_lock:  # NOQA
                    if uuid in _vbo.VBOSingleton._instances:  # NOQA
                        vbo.release()
                        _vbo.PooledVBOHandler.release_model_allocation(uuid)
                        del _vbo.VBOSingleton._instances[uuid]  # NOQA

        self._part_model = None

    @_check_types.do
    def accept(self) -> None:
        """
        Save the orientation, clean up the canvas and accept.
        """

        self._flush_and_invalidate_vbo()
        self.canvas.cleanup()
        super().accept()

    @_check_types.do
    def reject(self) -> None:
        """
        Save the orientation, clean up the canvas and reject.
        """

        self._flush_and_invalidate_vbo()
        self.canvas.cleanup()
        super().reject()

    @_check_types.do
    def closeEvent(self, event: "QtGui.QCloseEvent") -> None:
        """
        Save the orientation and clean up the canvas before closing.

        :param event: The close event.
        :type event: QtGui.QCloseEvent
        """

        self._flush_and_invalidate_vbo()
        self.canvas.cleanup()
        super().closeEvent(event)

    @property
    @_check_types.do
    def editor2d(self) -> None:
        """
        There is no schematic editor in this dialog.

        :returns: ``None``.
        :rtype: None
        """

        return None

    @property
    @_check_types.do
    def editor3d(self) -> "PartOrientationDialog":
        """
        The dialog itself stands in for the 3D editor.

        :returns: This dialog.
        :rtype: :class:`PartOrientationDialog`
        """

        return self

    @property
    @_check_types.do
    def editor_pegboard(self) -> None:
        """
        There is no peg board editor in this dialog.

        :returns: ``None``.
        :rtype: None
        """

        return None

    @property
    @_check_types.do
    def bounds_manager(self) -> "_bounds.Manager":
        """
        The dialog's own bounds manager.

        :returns: The bounds manager.
        :rtype: :class:`~harness_designer.bounds.Manager`
        """

        return self._bounds_manager

    @_check_types.do
    def add_object(self, obj: _ObjectBase) -> None:
        """
        Add an object to the canvas.

        :param obj: The object.
        :type obj: :class:`~harness_designer.objects.ObjectBase`
        """

        self.canvas.add_object(obj)

    @_check_types.do
    def remove_object(self, obj: _ObjectBase) -> None:
        """
        Remove an object from the canvas.

        :param obj: The object.
        :type obj: :class:`~harness_designer.objects.ObjectBase`
        """

        self.canvas.remove_object(obj)

    @_check_types.do
    def _set_selected(self, obj: _ObjectBase | None) -> None:
        """
        Do nothing, objects cannot be selected in this dialog.

        :param obj: The object, not used.
        :type obj: :class:`~harness_designer.objects.ObjectBase` | None
        """

        pass

    @_check_types.do
    def set_selected(self, obj: _ObjectBase | None) -> None:
        """
        Do nothing, objects cannot be selected in this dialog.

        :param obj: The object, not used.
        :type obj: :class:`~harness_designer.objects.ObjectBase` | None
        """

        pass

    @_check_types.do
    def get_selected(self) -> None:
        """
        Get the selected object, of which there is never one.

        :returns: ``None``.
        :rtype: None
        """

        return None

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        """
        Redraw the canvas.

        :param _: Positional arguments, not used.
        :type _: Any

        :param __: Keyword arguments, not used.
        :type __: Any
        """

        self.canvas.Refresh()

    @property
    @_check_types.do
    def context(self) -> "_gl_context.GLContext":
        """
        The canvas's GL context.

        :returns: The GL context.
        :rtype: :class:`~harness_designer.gl.context.GLContext`
        """

        return self.canvas.context
