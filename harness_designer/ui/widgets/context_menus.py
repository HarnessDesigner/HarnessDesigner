# © 2025-2026 Kevin G. Schlosser

"""
Rotate and mirror submenus for the selected object in the views.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets

from ... import check_types as _check_types

if TYPE_CHECKING:
    from ..editor_3d import editor_3d as _editor_3d
    from ..editor_schematic import editor_schematic as _editor_schematic
    from ...objects import object_base as _object_base


class Rotate2DMenu(QtWidgets.QMenu):
    """
    Submenu that rotates an object in the schematic view in quarter turns.

    Public attributes:

    * selected: The object being rotated.
    * canvas: The view the menu belongs to.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_schematic.EditorSchematicPanel", obj: "_object_base.ObjectBase"):
        """
        Build the three rotation actions.

        :param canvas: Parent of the menu.
        :type canvas: :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematicPanel`

        :param obj: The object to rotate.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        super().__init__(canvas)
        self.selected = obj
        self.canvas = canvas

        act = self.addAction('Clockwise 90\u00b0')
        act.triggered.connect(self.on_pos_90)

        act = self.addAction('Counter Clockwise 90\u00b0')
        act.triggered.connect(self.on_neg_90)

        self.addSeparator()
        act = self.addAction('Rotate 180\u00b0')
        act.triggered.connect(self.on_pos_180)

    @_check_types.do
    def on_pos_90(self) -> None:
        """
        Rotate clockwise 90 degrees.

        The angle is kept within -180 to 180 degrees. A housing may only be rotated in
        90 degree increments (see the ``# TODO`` note about that in
        ``objects_schematic/housing.py``); every write made to the angle here keeps it
        on a multiple of 90 by construction.
        """

        y = self.selected.angle.y + 90.0
        if y > 180.0:
            y -= 360.0

        self.selected.angle.y = y

    @_check_types.do
    def on_neg_90(self) -> None:
        """
        Rotate counter-clockwise 90 degrees (see :meth:`on_pos_90`).
        """

        y = self.selected.angle.y - 90.0
        if y < -180.0:
            y += 360.0

        self.selected.angle.y = y

    @_check_types.do
    def on_pos_180(self) -> None:
        """
        Rotate 180 degrees (see :meth:`on_pos_90`).
        """

        y = self.selected.angle.y + 180.0
        if y > 180.0:
            y -= 360.0

        self.selected.angle.y = y


class Mirror2DMenu(QtWidgets.QMenu):
    """
    Submenu for mirroring an object in the schematic view (X or Y).

    The two actions do nothing yet.

    Public attributes:

    * selected: The object the menu was opened for.
    * canvas: The view the menu belongs to.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_schematic.EditorSchematicPanel", obj: "_object_base.ObjectBase"):
        """
        Build the X and Y actions.

        :param canvas: Parent of the menu.
        :type canvas: :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematicPanel`

        :param obj: The object to mirror.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        super().__init__(canvas)
        self.selected = obj
        self.canvas = canvas

        act = self.addAction('X')
        act.triggered.connect(self.on_x)

        act = self.addAction('Y')
        act.triggered.connect(self.on_y)

    @_check_types.do
    def on_x(self) -> None:
        """
        Do nothing; mirroring in X is not implemented.
        """

        pass

    @_check_types.do
    def on_y(self) -> None:
        """
        Do nothing; mirroring in Y is not implemented.
        """

        pass


class Rotate3DMenu(QtWidgets.QMenu):
    """
    Submenu that turns an object's 3D view by 90 degrees about X, Y or Z.

    Public attributes:

    * selected: The object being rotated.
    * canvas: The view the menu belongs to.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", selected: "_object_base.ObjectBase"):
        """
        Build the six rotation actions.

        :param canvas: Parent of the menu.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param selected: The object to rotate.
        :type selected: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        super().__init__(canvas)
        self.selected = selected
        self.canvas = canvas

        self.addAction('X +90\u00b0').triggered.connect(self.on_x_pos_90)
        self.addAction('X -90\u00b0').triggered.connect(self.on_x_neg_90)
        self.addSeparator()
        self.addAction('Y +90\u00b0').triggered.connect(self.on_y_pos_90)
        self.addAction('Y -90\u00b0').triggered.connect(self.on_y_neg_90)
        self.addSeparator()
        self.addAction('Z +90\u00b0').triggered.connect(self.on_z_pos_90)
        self.addAction('Z -90\u00b0').triggered.connect(self.on_z_neg_90)

    @_check_types.do
    def on_x_pos_90(self) -> None:
        """
        Add 90 degrees to the 3D X angle, kept within -180 to 180.
        """

        x = self.selected.obj3d.angle.x
        x += 90.0
        if x > 180.0:
            x -= 360.0

        self.selected.obj3d.angle.x = x

    @_check_types.do
    def on_x_neg_90(self) -> None:
        """
        Subtract 90 degrees from the 3D X angle, kept within -180 to 180.
        """

        x = self.selected.obj3d.angle.x
        x -= 90.0
        if x < -180.0:
            x += 360.0

        self.selected.obj3d.angle.x = x

    @_check_types.do
    def on_y_pos_90(self) -> None:
        """
        Add 90 degrees to the 3D Y angle, kept within -180 to 180.
        """

        y = self.selected.obj3d.angle.y
        y += 90.0
        if y > 180.0:
            y -= 360.0

        self.selected.obj3d.angle.y = y

    @_check_types.do
    def on_y_neg_90(self) -> None:
        """
        Subtract 90 degrees from the 3D Y angle, kept within -180 to 180.
        """

        y = self.selected.obj3d.angle.y
        y -= 90.0
        if y < -180.0:
            y += 360.0

        self.selected.obj3d.angle.y = y

    @_check_types.do
    def on_z_pos_90(self) -> None:
        """
        Add 90 degrees to the 3D Z angle, kept within -180 to 180.
        """

        z = self.selected.obj3d.angle.z
        z += 90.0
        if z > 180.0:
            z -= 360.0

        self.selected.obj3d.angle.z = z

    @_check_types.do
    def on_z_neg_90(self) -> None:
        """
        Subtract 90 degrees from the 3D Z angle, kept within -180 to 180.
        """

        z = self.selected.obj3d.angle.z
        z -= 90.0
        if z < -180.0:
            z += 360.0

        self.selected.obj3d.angle.z = z


class Mirror3DMenu(QtWidgets.QMenu):
    """
    Submenu that "mirrors" an object's 3D view in X, Y or Z.

    Each action adds 180 degrees to the angle about that axis, so it is a half turn
    rather than a reflection of the geometry.

    Public attributes:

    * selected: The object being changed.
    * canvas: The view the menu belongs to.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", selected: "_object_base.ObjectBase"):
        """
        Build the X, Y and Z actions.

        :param canvas: Parent of the menu.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param selected: The object to change.
        :type selected: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        super().__init__(canvas)
        self.selected = selected
        self.canvas = canvas
        self.addAction('X').triggered.connect(self.on_x)
        self.addAction('Y').triggered.connect(self.on_y)
        self.addAction('Z').triggered.connect(self.on_z)

    @_check_types.do
    def on_x(self) -> None:
        """
        Add 180 degrees to the 3D X angle, kept within -180 to 180.
        """

        x = self.selected.obj3d.angle.x
        x += 180.0
        if x > 180.0:
            x -= 360.0

        self.selected.obj3d.angle.x = x

    @_check_types.do
    def on_y(self) -> None:
        """
        Add 180 degrees to the 3D Y angle, kept within -180 to 180.
        """

        y = self.selected.obj3d.angle.y
        y += 180.0
        if y > 180.0:
            y -= 360.0

        self.selected.obj3d.angle.y = y

    @_check_types.do
    def on_z(self) -> None:
        """
        Add 180 degrees to the 3D Z angle, kept within -180 to 180.
        """

        z = self.selected.obj3d.angle.z
        z += 180.0
        if z > 180.0:
            z -= 360.0

        self.selected.obj3d.angle.z = z
