# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's width, height and length.
"""

from typing import TYPE_CHECKING

import uuid

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....geometry import point as _point
from .... import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


class DimensionMixin(BaseMixin):
    """
    Add the ``width``, ``height`` and ``length`` columns of a part, in mm.

    The three can be used one at a time, together through :attr:`size` (one
    ``UPDATE`` instead of three), or as the scale point of the 3D model through
    :attr:`scale`.
    """

    _scale_id: bytes | None = None
    _stored_scale3d: _point.Point | None | DefaultStoredValueType = DefaultStoredValue

    @_check_types.do
    def _update_scale(self, scale: _point.Point) -> None:
        """
        Write the dimensions back when the scale point changes.

        The point's ``x`` is the width, ``y`` the height and ``z`` the length.

        :param scale: The scale point that changed.
        :type scale: :class:`~harness_designer.geometry.point.Point`
        """

        width, height, length = scale.as_float

        self._stored_width = width
        self._stored_height = height
        self._stored_length = length
        self._stored_size = DefaultStoredValue

        self._table.update(self._db_id, width=width, height=height, length=length)

    @property
    @_check_types.do
    def scale(self) -> _point.Point:
        """
        The dimensions as a point, for scaling the 3D model.

        The point is made on first use and bound so that changing it writes the
        dimensions back. A dimension of zero or less is first set to ``1.0``, in the
        database as well.

        :returns: Point with ``x`` = width, ``y`` = height and ``z`` = length.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_scale3d is DefaultStoredValue:
            if self._scale_id is None:
                self._scale_id = uuid.uuid4().bytes + b'3d'

            x = self.width
            y = self.height
            z = self.length

            if x <= 0:
                self._stored_width = 1.0
                self._table.update(self._db_id, width=1.0)
                x = 1.0

            if y <= 0:
                self._stored_height = 1.0
                self._table.update(self._db_id, height=1.0)
                y = 1.0

            if z <= 0:
                self._stored_length = 1.0
                self._table.update(self._db_id, length=1.0)
                z = 1.0

            self._stored_size = (x, y, z)

            scale = _point.Point(x, y, z, db_id=self._scale_id)
            scale.bind(self._update_scale)
            self._stored_scale3d = scale

        return self._stored_scale3d

    _stored_length: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def length(self) -> float:
        """
        The length of the part.

        :returns: Length in mm.
        :rtype: float
        """

        if self._stored_length is DefaultStoredValue:
            self._stored_length = self._table.select('length', id=self._db_id)[0][0]

        return self._stored_length

    @length.setter
    @_check_types.do
    def length(self, value: float) -> None:
        """
        Set the length, write it to the database and notify the callbacks.

        :param value: Length in mm.
        :type value: float
        """

        self._stored_length = value
        stored_size = self._stored_size

        if stored_size is DefaultStoredValue:
            self._stored_size = (self.width, self.height, value)
        else:
            self._stored_size = (stored_size[0], stored_size[1], value)

        self._table.update(self._db_id, length=value)
        self._populate('length')

    _stored_width: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def width(self) -> float:
        """
        The width of the part.

        :returns: Width in mm.
        :rtype: float
        """

        if self._stored_width is DefaultStoredValue:
            self._stored_width = self._table.select('width', id=self._db_id)[0][0]

        return self._stored_width

    @width.setter
    @_check_types.do
    def width(self, value: float) -> None:
        """
        Set the width, write it to the database and notify the callbacks.

        :param value: Width in mm.
        :type value: float
        """

        self._stored_width = value
        stored_size = self._stored_size

        if stored_size is DefaultStoredValue:
            self._stored_size = (value, self.height, self.length)
        else:
            self._stored_size = (value, stored_size[1], stored_size[2])

        self._table.update(self._db_id, width=value)
        self._populate('width')

    _stored_height: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def height(self) -> float:
        """
        The height of the part.

        :returns: Height in mm.
        :rtype: float
        """

        if self._stored_height is DefaultStoredValue:
            self._stored_height = self._table.select('height', id=self._db_id)[0][0]

        return self._stored_height

    @height.setter
    @_check_types.do
    def height(self, value: float) -> None:
        """
        Set the height, write it to the database and notify the callbacks.

        :param value: Height in mm.
        :type value: float
        """

        self._stored_height = value
        stored_size = self._stored_size

        if stored_size is DefaultStoredValue:
            self._stored_size = (self.width, value, self.length)
        else:
            self._stored_size = (stored_size[0], value, stored_size[2])

        self._table.update(self._db_id, height=value)
        self._populate('height')

    _stored_size: tuple[float, float, float] | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def size(self) -> tuple[float, float, float]:
        """
        The three dimensions at once.

        :returns: ``(width, height, length)`` in mm.
        :rtype: tuple[float, float, float]
        """

        if self._stored_size is DefaultStoredValue:
            self._stored_size = self._table.select('width', 'height', 'length', id=self._db_id)[0]

        return self._stored_size

    @size.setter
    @_check_types.do
    def size(self, value: tuple[float, float, float]) -> None:
        """
        Set all three dimensions with a single database update.

        :param value: ``(width, height, length)`` in mm.
        :type value: tuple[float, float, float]
        """

        self._stored_size = value
        self._stored_width = value[0]
        self._stored_height = value[1]
        self._stored_length = value[2]

        self._table.update(self._db_id, width=value[0], height=value[1], length=value[2])


class DimensionControl(_prop_ctrls.Category):
    """
    Property category that edits a part's length, width and height.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the three dimension controls under "Dimensions".

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: DimensionMixin | None = None

        super().__init__(parent, 'Dimensions')

        self.length_ctrl = _prop_ctrls.FloatProperty(
            self, 'Length', min_value=0.01, max_value=999.0, increment=0.01, units='mm')

        self.width_ctrl = _prop_ctrls.FloatProperty(
            self, 'Width', min_value=0.01, max_value=999.0, increment=0.01, units='mm')

        self.height_ctrl = _prop_ctrls.FloatProperty(
            self, 'Height', min_value=0.01, max_value=999.0, increment=0.01, units='mm')

        self.addWidget(self.length_ctrl)
        self.addWidget(self.width_ctrl)
        self.addWidget(self.height_ctrl)

        self.length_ctrl.propertyChanged.connect(self._on_length)
        self.width_ctrl.propertyChanged.connect(self._on_width)
        self.height_ctrl.propertyChanged.connect(self._on_height)

    @_check_types.do
    def set_obj(self, db_obj: DimensionMixin | None) -> None:
        """
        Show the dimensions of a row.

        With no row the controls show zero and are disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`DimensionMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.length_ctrl.SetValue(0.0)
            self.width_ctrl.SetValue(0.0)
            self.height_ctrl.SetValue(0.0)
            self.length_ctrl.setEnabled(False)
            self.width_ctrl.setEnabled(False)
            self.height_ctrl.setEnabled(False)
        else:
            self.length_ctrl.SetValue(db_obj.length)
            self.width_ctrl.SetValue(db_obj.width)
            self.height_ctrl.SetValue(db_obj.height)
            self.length_ctrl.setEnabled(True)
            self.width_ctrl.setEnabled(True)
            self.height_ctrl.setEnabled(True)

    @_check_types.do
    def _on_length(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Store the edited length on the row.

        :param evt: Property change event carrying the length.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.length = evt.GetValue()

    @_check_types.do
    def _on_width(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Store the edited width on the row.

        :param evt: Property change event carrying the width.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.width = evt.GetValue()

    @_check_types.do
    def _on_height(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Store the edited height on the row.

        :param evt: Property change event carrying the height.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.height = evt.GetValue()
