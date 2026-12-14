# © 2025-2026 Kevin G. Schlosser

"""
The housing editor's own accessory position marker object.
"""

from typing import TYPE_CHECKING

from .... import objects as _objects
from ....objects.objects_3d import base_3d as _base_3d
from ....geometry import point as _point
from ....geometry import angle as _angle
from ....gl import materials as _materials
from .... import color as _color
from ....shapes import sphere as _sphere
from .... import check_types as _check_types


if TYPE_CHECKING:
    from . import housing_editor as _housing_editor
    from ....database.global_db import housing as _housing


class HousingAccessory(_objects.ObjectBase):
    """
    A marker for one accessory position of the housing being edited.

    It belongs to the housing editor's own preview scene.

    Public attributes:

    * dialog: The housing editor dialog.
    * obj3d: The :class:`HousingAccessory3D` sphere.
    """

    obj3d: "HousingAccessory3D" = None

    @_check_types.do
    def __init__(self, parent: "_housing_editor.HousingEditorDialog",
                 position: _point.Point, color: _color.Color):
        """
        Create the marker and add it to the dialog's scene.

        :param parent: The housing editor dialog.
        :type parent: :class:`~harness_designer.ui.dialogs.housing_editor.housing_editor.HousingEditorDialog`

        :param position: Accessory position, the marker stays at this point.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param color: Color of the sphere.
        :type color: :class:`~harness_designer.color.Color`
        """

        super().__init__(parent, None)
        self.dialog = parent
        self.obj3d = HousingAccessory3D(self, position, color)
        self.objschematic = None

        parent.add_object(self)


class HousingAccessory3D(_base_3d.Base3D):
    """
    The sphere that shows an accessory position in the 3D preview.
    """

    db_obj: "_housing.Housing" = None

    @_check_types.do
    def __init__(self, parent: HousingAccessory,
                 position: _point.Point, color: _color.Color):
        """
        Build the sphere and set up the 3D object.

        :param parent: The wrapper object.
        :type parent: :class:`HousingAccessory`

        :param position: Accessory position.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param color: Color of the sphere. A yellow material is used when selected.
        :type color: :class:`~harness_designer.color.Color`
        """

        self.dialog = parent.dialog

        angle = _angle.Angle.from_euler(0.0, 0.0, 0.0)
        scale = _point.Point(3.0, 3.0, 3.0)

        with parent.dialog.mainframe.editor3d.context:
            vbo = _sphere.create_vbo()

            material = _materials.Plastic(color)

            super().__init__(parent, None, vbo, angle,
                             position, scale, material)

            self._selected_material = _materials.Plastic(
                _color.Color(0.8, 0.8, 0.2, 0.99))

            self._is_visible = True
            self.editor3d.Refresh(False)

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Handle a change of position and redraw the dialog's canvas.

        :param position: The new position.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        super()._update_position(position)
        self.dialog.canvas.Refresh()
