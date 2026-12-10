# © 2025-2026 Kevin G. Schlosser

"""
The ``cavities`` catalog table, its row class and the cavity editor.
"""

from typing import Iterable as _Iterable, TYPE_CHECKING, Union as _Union

from PySide6 import QtWidgets
import uuid
import numpy as np

from ...ui import prop_ctrls as _prop_ctrls
from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import NameMixin, DimensionMixin, DimensionControl
from ...geometry import point as _point
from ...geometry import angle as _angle
from ..common_db.lazy_tab_mixin import LazyTabMixin
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import housing as _housing
    from . import terminal as _terminal
    from ... import ui as _ui
    from ...ui.prop_ctrls import events as _prop_events
    from ... import splash_screen as _splash_screen


class CavitiesTable(TableBase):
    """
    The catalog table of housing cavities.
    """

    __table_name__ = 'cavities'

    _control: "CavityControl" = None

    @property
    @_check_types.do
    def control(self) -> "CavityControl":
        """
        The cavity editor made by :meth:`start_control`.

        :returns: The cavity editor.
        :rtype: :class:`CavityControl`

        :raises RuntimeError: When :meth:`start_control` has not been called.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the hidden editor that :attr:`control` returns.

        :param mainframe: Main application frame, the parent of the editor.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        cls._control = CavityControl(mainframe)
        cls._control.hide()

        # for i in range(20):
        #     control = CavityControl(mainframe)
        #     control.hide()
        #     control.SetIndex(i + 1)
        #     cls._controls.append(control)

    _controls: list["CavityControl"] = []

    @_check_types.do
    def get_control(self, index: int) -> "CavityControl":
        """
        Return one of the pooled cavity editors, creating more as needed.

        A housing editor shows one editor per cavity, and they are reused from one
        housing to the next.

        :param index: Position of the editor in the pool.
        :type index: int

        :returns: The editor at that position.
        :rtype: :class:`CavityControl`
        """

        controls_len = len(self._controls)

        if controls_len - 1 < index:
            for i in range(controls_len - 1, index):
                ctrl = CavityControl(self.db.mainframe)
                ctrl.SetIndex(i + 1)
                ctrl.hide()
                self._controls.append(ctrl)

        return self._controls[index]

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``cavities`` table is missing any fields.

        :returns: ``True`` when fields have to be added.
        :rtype: bool
        """

        from ..create_database import cavities

        return cavities.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, _: "_splash_screen.Splash") -> None:
        """
        Create the ``cavities`` table.

        :param _: Splash screen. Not used.
        :type _: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import cavities

        cavities.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add any missing fields to the ``cavities`` table.
        """

        from ..create_database import cavities

        cavities.table.update_fields(self)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Cavity":
        """
        Return the cavity with the given row id.

        :param item: The row id. A str cannot be looked up in this table.
        :type item: int | bytes | str

        :returns: The cavity.
        :rtype: :class:`Cavity`

        :raises IndexError: When there is no row with that id.

        :raises KeyError: When *item* is a str.
        """

        if isinstance(item, (int, bytes)):
            if item in Cavity or item in self:
                return Cavity(self, item)
            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def __iter__(self) -> _Iterable["Cavity"]:
        """
        Iterate over every cavity in the table.

        :returns: A generator that yields each cavity.
        :rtype: Iterable[:class:`Cavity`]
        """

        for db_id in TableBase.__iter__(self):
            yield Cavity(self, db_id)

    @_check_types.do
    def insert(self, housing_id: bytes, idx: int) -> "Cavity":
        """
        Add a cavity to the table.

        :param housing_id: Id of the housing the cavity belongs to.
        :type housing_id: bytes

        :param idx: Index of the cavity within the housing.
        :type idx: int

        :returns: The new entry.
        :rtype: :class:`Cavity`
        """

        db_id = TableBase.insert(self, housing_id=housing_id, idx=idx)

        return Cavity(self, db_id)


class Cavity(EntryBase, NameMixin, DimensionMixin):
    """
    One cavity of a catalog housing.

    Positions and angles are relative to the housing.
    """

    _table: CavitiesTable = None

    _stored_housing: _Union[DefaultStoredValueType, "_housing.Housing"] = DefaultStoredValue

    @property
    @_check_types.do
    def housing(self) -> "_housing.Housing":
        """
        The housing this cavity belongs to.

        :returns: The housing.
        :rtype: :class:`~harness_designer.database.global_db.housing.Housing`
        """

        if self._stored_housing is DefaultStoredValue:
            from .housing import Housing

            self._stored_housing = Housing(self._table.db.housings_table, self.housing_id)

        return self._stored_housing

    _stored_housing_id: DefaultStoredValueType | bytes = DefaultStoredValue

    @property
    @_check_types.do
    def housing_id(self) -> bytes:
        """
        The id of the housing.

        :returns: The housing row id.
        :rtype: bytes
        """

        if self._stored_housing_id is DefaultStoredValue:
            self._stored_housing_id = self._table.select('housing_id', id=self._db_id)[0][0]

        return self._stored_housing_id

    _stored_idx: DefaultStoredValueType | int = DefaultStoredValue

    @property
    @_check_types.do
    def idx(self) -> int:
        """
        Index of the cavity within its housing.

        :returns: The index.
        :rtype: int
        """

        if self._stored_idx is DefaultStoredValue:
            self._stored_idx = self._table.select('idx', id=self._db_id)[0][0]

        return self._stored_idx

    @idx.setter
    @_check_types.do
    def idx(self, value: int) -> None:
        """
        Set the cavity index and save it.

        :param value: The new index.
        :type value: int
        """

        self._stored_idx = value
        self._table.update(self._db_id, idx=value)
        self._populate('idx')

    _stored_terminal_sizes: DefaultStoredValueType | list[float] = DefaultStoredValue

    @property
    @_check_types.do
    def terminal_sizes(self) -> list[float]:
        """
        The terminal sizes the cavity accepts.

        :returns: A copy of the sizes; empty when none are recorded.
        :rtype: list[float]
        """

        if self._stored_terminal_sizes is DefaultStoredValue:
            value = self._table.select('terminal_sizes', id=self._db_id)[0][0]

            # Never-set cavities carry the schema default '""' (a literal
            # two-quote-char string), and an explicitly-cleared list is
            # stored as '' (see the setter's str(value)[1:-1]) -- both mean
            # "no sizes recorded", not a one-element list containing an
            # empty string. Without this check, `not value.startswith('[')`
            # wraps either into '[""]'/'[]', and eval('[""]') == [''] --
            # a truthy singleton that made every caller checking
            # `if terminal_sizes:` (e.g. Terminal._get_cavity_compat_pns)
            # believe real size data existed, then run a doomed exact-match
            # blade_size='' query instead of going straight to their own
            # width/height-based fallback.
            if value.strip('"'):
                if not value.startswith('['):
                    value = f'[{value}]'

                self._stored_terminal_sizes = eval(value)
            else:
                self._stored_terminal_sizes = []

        return list(self._stored_terminal_sizes)

    @terminal_sizes.setter
    @_check_types.do
    def terminal_sizes(self, value: list[float]) -> None:
        """
        Set the terminal sizes and save them.

        :param value: The new sizes. The list itself is rounded to 6 places in place.
        :type value: list[float]
        """

        for i, item in enumerate(value):
            value[i] = round(item, 6)

        self._stored_terminal_sizes = value
        self._table.update(self._db_id, terminal_sizes=str(value)[1:-1])
        self._populate('terminal_sizes')

    _position3d_id: bytes | None = None
    _stored_position3d: _point.Point | DefaultStoredValueType = DefaultStoredValue

    @_check_types.do
    def __update_position3d(self, point: _point.Point) -> None:
        """
        Save the 3D position after the point has changed.

        :param point: The changed point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._table.update(self._db_id, point3d=str(list(point.as_float)))

    @property
    @_check_types.do
    def position3d(self) -> _point.Point:
        """
        The 3D position of the cavity, relative to the housing.

        Changing the returned point saves it.

        :returns: The position.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_position3d is DefaultStoredValue:
            if self._position3d_id is None:
                self._position3d_id = uuid.uuid4().bytes + b'3d'

            x, y, z = eval(self._table.select('point3d', id=self._db_id)[0][0])
            point = _point.Point(x, y, z, self._position3d_id)
            point.bind(self.__update_position3d)

            self._stored_position3d = point

        return self._stored_position3d

    _position2d_id: bytes | None = None
    _stored_position2d: _point.Point | DefaultStoredValueType = DefaultStoredValue

    @_check_types.do
    def __update_position2d(self, point: _point.Point) -> None:
        """
        Save the 2D position after the point has changed.

        :param point: The changed point; only x and y are stored.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._table.update(self._db_id, point2d=str(list(point.as_float[:-1])))

    @property
    @_check_types.do
    def position2d(self) -> _point.Point:
        """
        The 2D position of the cavity, relative to the housing.

        Changing the returned point saves it.

        :returns: The position.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_position2d is DefaultStoredValue:
            if self._position2d_id is None:
                self._position2d_id = uuid.uuid4().bytes + b'2d'

            x, y = eval(self._table.select('point2d', id=self._db_id)[0][0])
            point = _point.Point(x, y, db_id=self._position2d_id)

            point.bind(self.__update_position2d)

            self._stored_position2d = point

        return self._stored_position2d

    _angle3d_id: bytes | None = None
    _stored_angle3d: _angle.Angle | DefaultStoredValueType = DefaultStoredValue

    @_check_types.do
    def _update_angle3d(self, angle: _angle.Angle) -> None:
        """
        Save the 3D angle after it has changed.

        Nothing is written when the angle holds a NaN.

        :param angle: The changed angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        euler = str(list(angle.as_euler_float))
        quat = str(list(angle.as_quat_float))

        if 'nan' in euler or 'nan' in quat:
            return

        self._table.update(self._db_id, angle3d=euler, quat3d=quat)

    @property
    @_check_types.do
    def angle3d(self) -> _angle.Angle:
        """
        The 3D angle of the cavity, relative to the housing angle.

        Changing the returned angle saves it.

        :returns: The angle.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        if self._stored_angle3d is DefaultStoredValue:
            if self._angle3d_id is None:
                self._angle3d_id = uuid.uuid4().bytes

            euler = eval(self._table.select('angle3d', id=self._db_id)[0][0])
            quat = eval(self._table.select('quat3d', id=self._db_id)[0][0])

            angle = _angle.Angle.from_quat(quat, euler, self._angle3d_id)
            angle.bind(self._update_angle3d)

            self._stored_angle3d = angle

        return self._stored_angle3d

    _angle2d_id: bytes | None = None
    _stored_angle2d: _angle.Angle | DefaultStoredValueType = DefaultStoredValue

    @_check_types.do
    def _update_angle2d(self, angle: _angle.Angle) -> None:
        """
        Save the 2D angle after it has changed.

        Nothing is written when the angle holds a NaN.

        :param angle: The changed angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        euler = str(list(angle.as_euler_float))
        quat = str(list(angle.as_quat_float))

        if 'nan' in euler or 'nan' in quat:
            return

        self._table.update(self._db_id, angle2d=str(euler), quat2d=str(quat))

    @property
    @_check_types.do
    def angle2d(self) -> _angle.Angle:
        """
        The 2D angle of the cavity, relative to the housing angle.

        Changing the returned angle saves it.

        :returns: The angle.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        if self._stored_angle2d is DefaultStoredValue:
            if self._angle2d_id is None:
                self._angle2d_id = uuid.uuid4().bytes

            euler = eval(self._table.select('angle2d', id=self._db_id)[0][0])
            quat = eval(self._table.select('quat2d', id=self._db_id)[0][0])

            angle = _angle.Angle.from_quat(quat, euler, self._angle2d_id)
            angle.bind(self._update_angle2d)

            self._stored_angle2d = angle

        return self._stored_angle2d

    _stored_aabb: DefaultStoredValueType | np.ndarray | None = DefaultStoredValue

    @property
    @_check_types.do
    def aabb(self) -> np.ndarray | None:
        """
        The axis-aligned bounding box of the cavity.

        A row with no stored box (one made before the column existed) gets one
        computed from the position and size, and it is saved.

        :returns: A new float32 array holding the minimum and maximum corners.
        :rtype: :class:`numpy.ndarray`
        """

        if self._stored_aabb is DefaultStoredValue:
            value = self._table.select('aabb', id=self._db_id)[0][0]

            if value is None:
                # Legacy fallback -- a row from before this column
                # existed. Recompute fresh (same formula the old aabb
                # property itself used to fall back to) rather than
                # trusting the old column's own possibly-stale cache.
                x, y, z = self.position3d.as_float
                width, height, length = self.size
                hw, hh, hl = width / 2.0, height / 2.0, length / 2.0

                aabb = [[x - hw, y - hh, z - hl],
                        [x + hw, y + hh, z + hl]]

                value = str(aabb)

                self._table.update(self._db_id, aabb=value)

            self._stored_aabb = eval(value)

        return np.array(self._stored_aabb, dtype=np.float32)

    @aabb.setter
    @_check_types.do
    def aabb(self, value: np.ndarray) -> None:
        """
        Set the axis-aligned bounding box and save it.

        :param value: The minimum and maximum corners.
        :type value: :class:`numpy.ndarray`
        """

        value_list = [[float(str(item)) for item in items]
                 for items in value.tolist()]

        self._stored_aabb = value_list
        self._table.update(self._db_id, aabb=str(value_list))

    _stored_obb: DefaultStoredValueType | np.ndarray | None = DefaultStoredValue

    @property
    @_check_types.do
    def obb(self) -> np.ndarray | None:
        """
        The oriented bounding box of the cavity.

        A row with no stored box gets one computed from :attr:`aabb`, and it is
        saved.

        :returns: A new float32 array holding the box corners.
        :rtype: :class:`numpy.ndarray`
        """

        if self._stored_obb is DefaultStoredValue:
            value = self._table.select('obb', id=self._db_id)[0][0]

            if value is None:
                from ... import utils as _utils

                p1, p2 = self.aabb

                p1 = _point.Point(*p1)
                p2 = _point.Point(*p2)
                obb = _utils.compute_obb(p1, p2)

                value = str([[float(str(item)) for item in items]
                             for items in obb.tolist()])

                self._table.update(self._db_id, obb=value)

            self._stored_obb = eval(value)

        return np.array(self._stored_obb, dtype=np.float32)

    @obb.setter
    @_check_types.do
    def obb(self, value: np.ndarray) -> None:
        """
        Set the oriented bounding box and save it.

        :param value: The box corners.
        :type value: :class:`numpy.ndarray`
        """

        value_list = [[float(str(item)) for item in items]
                 for items in value.tolist()]

        self._stored_obb = value_list
        self._table.update(self._db_id, obb=str(value_list))

    _stored_round_terminal: DefaultStoredValueType | bool = DefaultStoredValue

    @property
    @_check_types.do
    def round_terminal(self) -> bool:
        """
        Whether the cavity takes a round terminal.

        :returns: ``True`` for a round terminal.
        :rtype: bool
        """

        if self._stored_round_terminal is DefaultStoredValue:
            self._stored_round_terminal = bool(self._table.select('round_terminal', id=self._db_id)[0][0])

        return self._stored_round_terminal

    @round_terminal.setter
    @_check_types.do
    def round_terminal(self, value: bool) -> None:
        """
        Set whether the cavity takes a round terminal and save it.

        :param value: ``True`` for a round terminal.
        :type value: bool
        """

        self._stored_round_terminal = bool(value)
        self._table.update(self._db_id, round_terminal=int(value))
        self._populate('round_terminal')

    _stored_render_terminal_marker: DefaultStoredValueType | bool = DefaultStoredValue

    @property
    @_check_types.do
    def render_terminal_marker(self) -> bool:
        """
        Whether a synthetic terminal-plane marker should be rendered.

        Housings with a single continuous terminal-side plane (no distinct
        recessed mesh surface per cavity) have no way to distinguish cavities by
        mesh geometry alone. When this flag is set, the OBB (already stored per
        cavity) and :attr:`round_terminal` are used to render and click-test a
        synthetic circle/rectangle marker in place of real mesh geometry.

        :returns: ``True`` when the marker is to be drawn.
        :rtype: bool
        """

        if self._stored_render_terminal_marker is DefaultStoredValue:
            self._stored_render_terminal_marker = bool(
                self._table.select('render_terminal_marker', id=self._db_id)[0][0])

        return self._stored_render_terminal_marker

    @render_terminal_marker.setter
    @_check_types.do
    def render_terminal_marker(self, value: bool) -> None:
        """
        Set whether a synthetic terminal-plane marker should be rendered.

        :param value: ``True`` to draw the marker.
        :type value: bool
        """

        self._stored_render_terminal_marker = bool(value)
        self._table.update(self._db_id, render_terminal_marker=(1 if value else None))
        self._populate('render_terminal_marker')

    _stored_render_wire_marker: DefaultStoredValueType | bool = DefaultStoredValue

    @property
    @_check_types.do
    def render_wire_marker(self) -> bool:
        """
        Whether a synthetic wire-plane marker should be rendered.

        Set when this cavity's wire-side mesh surface is shared with one or more
        other cavities (no distinguishable per-cavity wire-side geometry in the
        source CAD). When set, the OBB (already stored per cavity, computed from
        the terminal-side footprint extruded to the cavity's back) and
        :attr:`round_terminal` are used to render and click-test a synthetic
        circle/rectangle marker for the wire side in place of the shared real
        mesh surface. The terminal side is unaffected by this flag.

        :returns: ``True`` when the marker is to be drawn.
        :rtype: bool
        """

        if self._stored_render_wire_marker is DefaultStoredValue:
            self._stored_render_wire_marker = bool(
                self._table.select('render_wire_marker', id=self._db_id)[0][0])

        return self._stored_render_wire_marker

    @render_wire_marker.setter
    @_check_types.do
    def render_wire_marker(self, value: bool) -> None:
        """
        Set whether a synthetic wire-plane marker should be rendered.

        :param value: ``True`` to draw the marker.
        :type value: bool
        """

        self._stored_render_wire_marker = bool(value)
        self._table.update(self._db_id, render_wire_marker=(1 if value else None))
        self._populate('render_wire_marker')

    _stored_terminal_surf_indices: DefaultStoredValueType | list[int] = DefaultStoredValue

    @property
    @_check_types.do
    def terminal_surf_indices(self) -> list[int]:
        """
        The mesh surfaces selected as this cavity's terminal face.

        Indices are into ``MeshSurfacePicker.surfaces`` for this part's mesh
        (see ``objects_3d/housing.py`` ``match_cavity_surfaces``) -- stable as
        long as the underlying model isn't re-simplified/re-imported.

        :returns: A copy of the surface indices chosen in the housing editor, or ``[]`` if
                  never assigned.
        :rtype: list[int]
        """

        if self._stored_terminal_surf_indices is DefaultStoredValue:
            value = self._table.select('terminal_surf_indices', id=self._db_id)[0][0]

            if value is None:
                self._stored_terminal_surf_indices = []
            else:
                self._stored_terminal_surf_indices = list(eval(value))

        return list(self._stored_terminal_surf_indices)

    @terminal_surf_indices.setter
    @_check_types.do
    def terminal_surf_indices(self, value: list[int]) -> None:
        """
        Set the terminal-face mesh-surface indices and save them.

        :param value: The surface indices.
        :type value: list[int]
        """

        self._stored_terminal_surf_indices = list(value)
        self._table.update(self._db_id, terminal_surf_indices=str(list(value)))
        self._populate('terminal_surf_indices')

    _stored_wire_surf_indices: DefaultStoredValueType | list[int] = DefaultStoredValue

    @property
    @_check_types.do
    def wire_surf_indices(self) -> list[int]:
        """
        The mesh surfaces selected as this cavity's wire face.

        See :attr:`terminal_surf_indices` for details.

        :returns: A copy of the surface indices chosen in the housing editor, or ``[]`` if
                  never assigned.
        :rtype: list[int]
        """

        if self._stored_wire_surf_indices is DefaultStoredValue:
            value = self._table.select('wire_surf_indices', id=self._db_id)[0][0]

            if value is None:
                self._stored_wire_surf_indices = []
            else:
                self._stored_wire_surf_indices = list(eval(value))

        return list(self._stored_wire_surf_indices)

    @wire_surf_indices.setter
    @_check_types.do
    def wire_surf_indices(self, value: list[int]) -> None:
        """
        Set the wire-face mesh-surface indices and save them.

        :param value: The surface indices.
        :type value: list[int]
        """

        self._stored_wire_surf_indices = list(value)
        self._table.update(self._db_id, wire_surf_indices=str(list(value)))
        self._populate('wire_surf_indices')

    _stored_length: DefaultStoredValueType | float = DefaultStoredValue

    @property
    @_check_types.do
    def length(self) -> float:
        """
        Length of the cavity.

        :returns: The length.
        :rtype: float
        """

        if self._stored_length is DefaultStoredValue:
            self._stored_length = self._table.select('length', id=self._db_id)[0][0]

        return self._stored_length

    @length.setter
    @_check_types.do
    def length(self, value: float) -> None:
        """
        Set the length and save it.

        :param value: The new length.
        :type value: float
        """

        self._stored_length = value
        self._table.update(self._db_id, length=value)
        self._populate('length')

    _stored_width: DefaultStoredValueType | float = DefaultStoredValue

    @property
    @_check_types.do
    def width(self) -> float:
        """
        Width of the cavity.

        A round cavity has equal width and height; if the stored values differ
        the smaller one is used for both and saved.

        :returns: The width.
        :rtype: float
        """

        if self._stored_width is DefaultStoredValue:
            if self.round_terminal:
                width, height = self._table.select('width', 'height', id=self._db_id)[0]
                if width != height:
                    width = min(width, height)
                    self._table.update(self._db_id, width=width, height=width)

                self._stored_width = width
                self._stored_height = width
            else:
                self._stored_width = self._table.select('width', id=self._db_id)[0][0]

        return self._stored_width

    @width.setter
    @_check_types.do
    def width(self, value: float) -> None:
        """
        Set the width and save it.

        For a round cavity the height is set to the same value.

        :param value: The new width.
        :type value: float
        """

        if self.round_terminal:
            self._stored_width = value
            self._stored_height = value
            self._table.update(self._db_id, width=value, height=value)
        else:
            self._stored_width = value
            self._table.update(self._db_id, width=value)

        self._populate('width')

    _stored_height: DefaultStoredValueType | float = DefaultStoredValue

    @property
    @_check_types.do
    def height(self) -> float:
        """
        Height of the cavity.

        A round cavity has equal width and height; if the stored values differ
        the smaller one is used for both and saved.

        :returns: The height.
        :rtype: float
        """

        if self._stored_height is DefaultStoredValue:
            if self.round_terminal:
                width, height = self._table.select('width', 'height', id=self._db_id)[0]
                if width != height:
                    height = min(width, height)
                    self._table.update(self._db_id, width=height, height=height)

                self._stored_height = height
                self._stored_width = height
            else:
                self._stored_height = self._table.select('height', id=self._db_id)[0][0]

        return self._stored_height

    @height.setter
    @_check_types.do
    def height(self, value: float) -> None:
        """
        Set the height and save it.

        For a round cavity the width is set to the same value.

        :param value: The new height.
        :type value: float
        """

        if self.round_terminal:
            self._stored_width = value
            self._stored_height = value
            self._table.update(self._db_id, width=value, height=value)
        else:
            self._stored_height = value
            self._table.update(self._db_id, height=value)

        self._populate('height')

    _scale_id: bytes | None = None
    _stored_scale: _point.Point | DefaultStoredValueType = DefaultStoredValue

    @_check_types.do
    def _update_scale(self, scale: _point.Point) -> None:
        """
        Save the width, height and length after the scale point has changed.

        A round cavity takes the smaller of width and height for both.

        :param scale: The changed scale: x is width, y is height, z is length.
        :type scale: :class:`~harness_designer.geometry.point.Point`
        """

        width, height, length = scale.as_float

        if self.round_terminal and width != height:
            width = height = min(width, height)

        self._stored_width = width
        self._stored_height = height
        self._stored_length = length

        self._table.update(self._db_id, width=width, height=height, length=length)

    @property
    @_check_types.do
    def scale(self) -> _point.Point:
        """
        The cavity size as a point: width, height and length.

        Dimensions of zero or less are replaced and saved: a round cavity takes the
        other cross dimension if that one is set, anything else becomes 1.0. Changing
        the returned point saves the new size.

        :returns: The size.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_scale is DefaultStoredValue:
            if self._scale_id is None:
                self._scale_id = uuid.uuid4().bytes + b'3d'

            x = self.width
            y = self.height
            z = self.length

            if x <= 0:
                if self.round_terminal:
                    if y > 0:
                        x = y
                        self._stored_width = y
                        self._table.update(self._db_id, width=y)
                    else:
                        self._stored_width = 1.0
                        self._stored_height = 1.0
                        self._table.update(self._db_id, width=1.0, height=1.0)
                        x = y = 1.0
                else:
                    self._stored_width = 1.0
                    self._table.update(self._db_id, width=1.0)
                    x = 1.0

            if y <= 0:
                if self.round_terminal:
                    if x > 0:
                        y = x
                        self._stored_height = x
                        self._table.update(self._db_id, height=x)
                    else:
                        self._stored_width = 1.0
                        self._stored_height = 1.0
                        self._table.update(self._db_id, width=1.0, height=1.0)
                        x = y = 1.0
                else:
                    self._stored_height = 1.0
                    self._table.update(self._db_id, height=1.0)
                    y = 1.0

            if z <= 0:
                self._stored_length = 1.0
                self._table.update(self._db_id, length=1.0)
                z = 1.0

            scale = _point.Point(x, y, z, db_id=self._scale_id)
            scale.bind(self._update_scale)
            self._stored_scale = scale

        return self._stored_scale

    @property
    @_check_types.do
    def compat_terminals(self) -> list["_terminal.Terminal"]:
        """
        The terminals that fit this cavity.

        Taken from the housing's compatible terminals: the round or flat shape
        has to match, and, when the cavity lists terminal sizes, the blade size
        has to be one of them.

        :returns: The terminals.
        :rtype: list[:class:`~harness_designer.database.global_db.terminal.Terminal`]
        """

        terminal_sizes = self.terminal_sizes
        round_terminal = self.round_terminal

        res = []

        for terminal in self.housing.compat_terminals:
            if terminal.round_terminal == round_terminal:
                blade_size = terminal.blade_size
                if (
                    (blade_size and blade_size in terminal_sizes) or
                    not terminal_sizes
                ):
                    res.append(terminal)

        return res


class CavityControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for a catalog cavity.

    A housing loads all of its cavities as tabs in a notebook (see
    ``HousingControl``), so this is itself a notebook -- like every other
    per-part-type control (``PJTTerminalControl`` is the reference) -- rather than
    a ``Category`` page wrapping a second, nested notebook.
    """

    _label = 'Cavity'

    @_check_types.do
    def GetLabel(self) -> str:
        """
        Return the tab label a parent notebook should use for this editor.

        :returns: The label.
        :rtype: str
        """

        return self._label

    @_check_types.do
    def SetLabel(self, value: str) -> None:
        """
        Set the tab label a parent notebook should use for this editor.

        :param value: The new label.
        :type value: str
        """

        self._label = value

    @_check_types.do
    def SetIndex(self, index: int) -> None:
        """
        Label the editor ``Cavity <index>``.

        :param index: Number to show in the label.
        :type index: int
        """

        self.SetLabel(f'Cavity {index}')

    @_check_types.do
    def set_obj(self, db_obj: Cavity | None) -> None:
        """
        Show a cavity in the editor.

        Only the visible tab is filled now; each other tab is filled when it is first
        shown.

        :param db_obj: The cavity to edit, or ``None`` to clear the editor.
        :type db_obj: :class:`Cavity` | None
        """

        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill the controls of one tab from the current database object.

        :param index: Index of the tab.
        :type index: int
        """

        page = self.widget(index)
        db_obj = self.db_obj

        if page is self._general_page:
            if db_obj is None:
                self.index_ctrl.SetValue(0)
                self.terminal_sizes_ctrl.SetValue([])
                self.round_terminal_ctrl.SetValue(False)

                self.index_ctrl.setEnabled(False)
                self.terminal_sizes_ctrl.setEnabled(False)
                self.round_terminal_ctrl.setEnabled(False)
            else:
                self.index_ctrl.SetValue(db_obj.idx)
                self.terminal_sizes_ctrl.SetValue(db_obj.terminal_sizes)
                self.round_terminal_ctrl.SetValue(db_obj.round_terminal)

                self.index_ctrl.setEnabled(True)
                self.terminal_sizes_ctrl.setEnabled(True)
                self.round_terminal_ctrl.setEnabled(True)
        elif page is self.dimension_page:
            self.dimension_page.set_obj(db_obj)
        elif page is self._position_page:
            self.position3d_ctrl.SetValue(None if db_obj is None else db_obj.position3d)
            self.position2d_ctrl.SetValue(None if db_obj is None else db_obj.position2d)
        elif page is self._angle_page:
            self.angle3d_ctrl.SetValue(None if db_obj is None else db_obj.angle3d)

        self._tab_loaded[index] = True

    @_check_types.do
    def _on_round_terminal(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save an edited round terminal flag to the cavity.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.round_terminal = value

    @_check_types.do
    def _on_terminal_sizes(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save edited terminal sizes to the cavity.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.terminal_sizes = value

    @_check_types.do
    def _on_index(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save an edited index to the cavity.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.idx = value

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tabs and controls of the editor.

        :param parent: Parent widget.
        :type parent: :class:`PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Cavity | None = None
        self._label = 'Cavity'

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')

        self.index_ctrl = _prop_ctrls.IntProperty(general_page, 'Index', min_value=0, max_value=999)
        self.round_terminal_ctrl = _prop_ctrls.BoolProperty(general_page, 'Is Round')
        self.terminal_sizes_ctrl = _prop_ctrls.ArrayFloatProperty(general_page, 'Terminal sizes')

        general_page.addWidget(self.index_ctrl)
        general_page.addWidget(self.round_terminal_ctrl)
        general_page.addWidget(self.terminal_sizes_ctrl)

        self.dimension_page = DimensionControl(self)

        self._position_page = position_page = _prop_ctrls.Category(self, 'Position')
        self.position2d_ctrl = _prop_ctrls.PositionProperty(position_page, '2D Position', axes='xy')
        self.position3d_ctrl = _prop_ctrls.PositionProperty(position_page, '3D Position', axes='xyz')

        position_page.addWidget(self.position2d_ctrl)
        position_page.addWidget(self.position3d_ctrl)

        self._angle_page = angle_page = _prop_ctrls.Category(self, 'Angle')
        self.angle3d_ctrl = _prop_ctrls.AngleProperty(angle_page, '3D Angle')

        angle_page.addWidget(self.angle3d_ctrl)

        self.round_terminal_ctrl.propertyChanged.connect(self._on_round_terminal)
        self.index_ctrl.propertyChanged.connect(self._on_index)
        self.terminal_sizes_ctrl.propertyChanged.connect(self._on_terminal_sizes)

        for page in (
            general_page,
            self.dimension_page,
            position_page,
            angle_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
