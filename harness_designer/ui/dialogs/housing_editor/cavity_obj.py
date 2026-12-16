# © 2025-2026 Kevin G. Schlosser

"""
The housing editor's own cavity object.
"""

import math
from typing import TYPE_CHECKING

import numpy as np

from .... import objects as _objects
from ....objects.objects_3d import base_3d as _base_3d
from ....shapes import box as _box
from ....gl import materials as _materials
from .... import color as _color
from ....geometry.decimal import Decimal as _d
from ....shapes import cylinder as _cylinder
from ....geometry import point as _point
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ....gl import vbo as _vbo
    from . import housing_editor as _housing_editor
    from ....database.global_db import cavity as _cavity


class Cavity(_objects.ObjectBase):
    """
    A cavity of the housing being edited, in the editor's own preview scene.

    Public attributes:

    * dialog: The housing editor dialog.
    * obj3d: The :class:`Cavity3D`.
    """

    obj3d: "Cavity3D" = None

    @_check_types.do
    def __init__(self, parent: "_housing_editor.HousingEditorDialog", cavity: "_cavity.Cavity"):
        """
        Create the 3D cavity and add the object to the dialog's scene.

        :param parent: The housing editor dialog.
        :type parent: :class:`~harness_designer.ui.dialogs.housing_editor.housing_editor.HousingEditorDialog`

        :param cavity: The catalog cavity.
        :type cavity: :class:`~harness_designer.database.global_db.cavity.Cavity`
        """

        super().__init__(parent, cavity)
        self.dialog = parent
        self.obj3d = Cavity3D(self, cavity)
        self.objschematic = None

        parent.add_object(self)


class Cavity3D(_base_3d.Base3D):
    """
    The box or cylinder that shows a cavity in the 3D preview.

    It uses the catalog cavity's own angle and position objects, and gives the
    cavity panel read and write access to the catalog cavity's values. Its scale
    point is its own: a round shape is scaled by the radius, which must never be
    written back as the cavity's width.
    """

    db_obj: "_cavity.Cavity" = None

    @_check_types.do
    def __init__(self, parent: Cavity, db_obj: "_cavity.Cavity"):
        """
        Build the cavity's shape and set up the 3D object.

        :param parent: The wrapper object.
        :type parent: :class:`Cavity`

        :param db_obj: The catalog cavity.
        :type db_obj: :class:`~harness_designer.database.global_db.cavity.Cavity`
        """

        self.dialog: "_housing_editor.HousingEditorDialog" = parent.dialog
        self.editor3d = parent.dialog
        self.db_obj = db_obj

        self._angle = db_obj.angle3d
        # reading the catalog scale replaces and saves dimensions of zero or less.
        # Its values are not used: it does not follow the width and height setters
        db_obj.scale  # NOQA
        self._scale = _point.Point(float(db_obj.width), float(db_obj.height), float(db_obj.length))
        self._position = db_obj.position3d

        material = _materials.Plastic(
            _color.Color(0.8, 0.3, 0.3, 1.0))

        with parent.dialog.mainframe.editor3d.context:
            vbo = self.build()

            super().__init__(parent, db_obj, vbo,
                             self._angle, self._position, self._scale, material)

            self._selected_material = _materials.Plastic(
                _color.Color(0.3, 1.0, 0.3, 1.0))

            self._is_visible = True
            self.autoplace = False
            self.editor3d.Refresh(False)

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Show the cavity in the cavity panel, or clear the panel.

        The editor's own selection, which enables dragging with the move and rotate
        gizmos, is only engaged when the dialog allows selecting (``can_select``), that
        is, outside its surface picking modes. Otherwise a terminal plane click, which
        lands on a cavity face, would turn the next camera orbit drag into an object
        drag.

        :param flag: Whether the cavity is being selected.
        :type flag: bool
        """

        if flag:
            self.dialog.cavity_panel.set_cavity(self)
        else:
            self.dialog.cavity_panel.set_cavity(None)

        # Only engage the real editor selection (which enables the
        # move/rotate-gizmo drag handling in mouse_handler.py) outside the
        # dialog's own wire/terminal_plane/terminal surface-picking modes --
        # otherwise a terminal-plane click (which lands on a cavity face via
        # try_pick_cavity) hijacks the next drag from camera-orbit into
        # object dragging. See Housing.set_selected for the same guard.
        if self.dialog.can_select:
            super().set_selected(flag)

    @property
    @_check_types.do
    def compat_part_numbers(self) -> list[str]:
        """
        Part numbers of the terminals set for the cavity.

        :returns: The part numbers, in their stored order.
        :rtype: list[str]
        """

        return [part_number for part_number in self.db_obj.compat_terminals_array if part_number]

    @compat_part_numbers.setter
    @_check_types.do
    def compat_part_numbers(self, value: list[str]) -> None:
        """
        Save the part numbers of the terminals set for the cavity.

        :param value: The part numbers, in the order to keep them.
        :type value: list[str]
        """

        self.db_obj.compat_terminals_array = list(value)

    @_check_types.do
    def _sync_catalog_scale(self) -> None:
        """
        Bring the catalog cavity's shared scale point in step with its dimensions.

        Other views scale the cavity by that point, and the dimension setters do
        not move it.
        """

        width = float(self.db_obj.width)
        height = float(self.db_obj.height)
        length = float(self.db_obj.length)
        scale = self.db_obj.scale

        with scale:
            scale.x = width
            scale.y = height

        scale.z = length

    @property
    @_check_types.do
    def width(self) -> float:
        """
        Width of the cavity.

        :returns: The width.
        :rtype: float
        """

        return self.db_obj.width

    @width.setter
    @_check_types.do
    def width(self, value: float) -> None:
        """
        Set the width of the cavity and of its shape.

        :param value: The new width.
        :type value: float
        """

        self.db_obj.width = value
        self._sync_catalog_scale()

        if self.is_round:
            self._scale.x = value / 2.0
            self._scale.y = value / 2.0
        else:
            self._scale.x = value

    @property
    @_check_types.do
    def height(self) -> float:
        """
        Height of the cavity.

        :returns: The height.
        :rtype: float
        """

        return self.db_obj.height

    @height.setter
    @_check_types.do
    def height(self, value: float) -> None:
        """
        Set the height of the cavity and of its shape.

        :param value: The new height.
        :type value: float
        """

        self.db_obj.height = value
        self._sync_catalog_scale()

        if self.is_round:
            self._scale.x = value / 2.0
            self._scale.y = value / 2.0
        else:
            self._scale.y = value

    @property
    @_check_types.do
    def length(self) -> float:
        """
        Length of the cavity.

        :returns: The length.
        :rtype: float
        """

        return self.db_obj.length

    @length.setter
    @_check_types.do
    def length(self, value: float) -> None:
        """
        Set the length of the cavity and of its shape.

        :param value: The new length.
        :type value: float
        """

        self.db_obj.length = value
        self._sync_catalog_scale()
        self._scale.z = value

    @property
    @_check_types.do
    def is_round(self) -> bool:
        """
        Whether the cavity is round.

        :returns: The catalog cavity's ``round_terminal`` value.
        :rtype: bool
        """

        return self.db_obj.round_terminal

    @is_round.setter
    @_check_types.do
    def is_round(self, value: bool) -> None:
        """
        Set whether the cavity is round and rebuild its shape.

        :param value: ``True`` for a cylinder, ``False`` for a box.
        :type value: bool
        """

        self.db_obj.round_terminal = value
        self.build()

    @property
    @_check_types.do
    def terminal_sizes(self) -> list[float]:
        """
        The terminal sizes of the cavity.

        :returns: The sizes.
        :rtype: list[float]
        """

        return self.db_obj.terminal_sizes

    @terminal_sizes.setter
    @_check_types.do
    def terminal_sizes(self, value: list[float]) -> None:
        """
        Set the terminal sizes of the cavity.

        :param value: The new sizes.
        :type value: list[float]
        """

        self.db_obj.terminal_sizes = value

    @property
    @_check_types.do
    def name(self) -> str:
        """
        Name of the cavity.

        :returns: The name.
        :rtype: str
        """

        return self.db_obj.name

    @name.setter
    @_check_types.do
    def name(self, value: str) -> None:
        """
        Set the name of the cavity.

        :param value: The new name.
        :type value: str
        """

        self.db_obj.name = value

    @property
    @_check_types.do
    def idx(self) -> int:
        """
        Index of the cavity.

        :returns: The index.
        :rtype: int
        """

        return self.db_obj.idx

    @idx.setter
    @_check_types.do
    def idx(self, value: int) -> None:
        """
        Set the index of the cavity.

        :param value: The new index.
        :type value: int
        """

        self.db_obj.idx = value

    @_check_types.do
    def apply_analysis(self, kind: str, params: dict, d_start: float, d_end: float) -> None:
        """
        Set size, position and orientation from surface analysis results.

        The catalog cavity's size, bounding boxes and shape, and the object's angle and
        position, are all updated.

        :param kind: ``'circle'`` or ``'rect'``.
        :type kind: str

        :param params: ``center``, ``normal``, ``u`` and ``v``, plus ``radius`` or
                       ``half_w`` and ``half_h``.
        :type params: dict

        :param d_start: Start of the cavity's extent along the normal.
        :type d_start: float

        :param d_end: End of the cavity's extent along the normal.
        :type d_end: float
        """

        is_round = (kind == 'circle')
        length = abs(float(d_end) - float(d_start))

        if is_round:
            width = float(params['radius']) * 2.0
            height = float(params['radius']) * 2.0
        else:
            width = float(params['half_w']) * 2.0
            height = float(params['half_h']) * 2.0

        self.db_obj.size = (width, height, length)
        self._sync_catalog_scale()

        n = np.array(params['normal'], dtype=np.float64)
        n /= np.linalg.norm(n) + 1e-12
        u = np.array(params['u'], dtype=np.float64)
        v = np.array(params['v'], dtype=np.float64)
        center = np.array(params['center'], dtype=np.float64)

        mid_d = (float(d_start) + float(d_end)) / 2.0
        pos = center + (mid_d - float(d_start)) * n

        # YXZ Euler decomposition matching the engine convention
        R = np.column_stack([u, v, n])
        pitch = math.degrees(float(np.arcsin(np.clip(-R[1, 2], -1.0, 1.0))))
        yaw = math.degrees(float(np.arctan2(R[0, 2], R[2, 2])))
        roll = math.degrees(float(np.arctan2(R[1, 0], R[1, 1])))

        with self.dialog.context:
            with self._angle:
                self._angle.x = pitch
                self._angle.y = yaw

            self._angle.z = roll

            with self._position:
                self._position.x = float(pos[0])
                self._position.y = float(pos[1])

            self._position.z = float(pos[2])

        w2, h2, l2 = width / 2.0, height / 2.0, length / 2.0

        local_signs = np.array([[-1.0, -1.0, -1.0], [-1.0, 1.0, -1.0],
                                [1.0, -1.0, -1.0], [1.0, 1.0, -1.0],
                                [-1.0, -1.0, 1.0], [-1.0, 1.0, 1.0],
                                [1.0, -1.0, 1.0], [1.0, 1.0, 1.0]], dtype=np.float64)

        local_corners = local_signs * np.array([w2, h2, l2], dtype=np.float64)
        obb_corners = (local_corners @ R.T + pos).astype(np.float32)

        aabb = np.array([obb_corners.min(axis=0),
                         obb_corners.max(axis=0)], dtype=np.float32)

        self.db_obj.obb = obb_corners
        self.db_obj.aabb = aabb

        self.is_round = is_round

    @_check_types.do
    def build(self) -> "_vbo.PooledVBOHandler":
        """
        Create the cavity's shape and scale it to the cavity's size.

        A round cavity uses a cylinder, with half the width as the scale in both cross
        directions; any other uses a box.

        :returns: The shape's VBO handler.
        :rtype: :class:`~harness_designer.gl.vbo.PooledVBOHandler`
        """

        with self.editor3d.mainframe.editor3d.context:
            if self.is_round:
                width = height = float(_d(self.width) / _d(2.0))
                self._vbo = _cylinder.create_vbo()
            else:
                width = self.width
                height = self.height
                self._vbo = _box.create_vbo()

            self._vbo.acquire()

            with self._scale:
                self._scale.x = width
                self._scale.y = height

            self._scale.z = self.length

        return self._vbo
