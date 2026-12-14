# © 2025-2026 Kevin G. Schlosser

"""
The housing editor dialog's own scene objects for the edited housing.

:class:`Housing` and its three view objects are look-alikes of the real
application's housing classes that exist only to drive the dialog's
self-contained preview scene.
"""

from typing import TYPE_CHECKING

from .... import objects as _objects
from ....objects.objects_3d import base_3d as _base_3d
from ....objects.objects_pegboard import base_pegboard as _base_pegboard
from ....objects.objects_schematic import base_schematic as _base_schematic

from ....geometry import point as _point
from ....geometry import angle as _angle
from ....shapes import box as _box
from ....gl import vbo as _vbo
from ....gl import materials as _materials
from .... import color as _color
from .... import utils as _utils
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ....database.global_db import housing as _housing
    from ....gl import shaders as _shaders
    from . import housing_editor as _housing_editor


class Housing(_objects.ObjectBase):
    """
    The housing shown in the housing editor dialog.

    A facade that owns one view object per editor type.  Only the 3D one is ever
    drawn.

    * obj3d: :class:`Housing3D`, the visible model.
    * objpegboard: :class:`HousingPegboard`, draws nothing.
    * objschematic: :class:`HousingSchematic`, draws nothing.
    """

    obj3d: "Housing3D" = None

    @_check_types.do
    def __init__(self, parent: "_housing_editor.HousingEditorDialog",
                 housing: "_housing.Housing"):
        """
        Create the view objects and add the housing to the dialog's scene.

        :param parent: Dialog that owns the scene.
        :type parent: :class:`~harness_designer.ui.dialogs.housing_editor.housing_editor.HousingEditorDialog`

        :param housing: Catalog housing being edited.
        :type housing: :class:`~harness_designer.database.global_db.housing.Housing`
        """

        super().__init__(parent, housing)

        self.dialog = parent
        self.obj3d = Housing3D(self, housing)
        self.objpegboard = HousingPegboard(self, housing)
        self.objschematic = HousingSchematic(self, housing)

        parent.add_object(self)

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Ignore selection requests, the edited housing is never selected.

        :param flag: Requested selection state, not used.
        :type flag: bool
        """

        pass
        # if self.dialog.can_select:
        #     super().set_selected(flag)


class Housing3D(_base_3d.Base3D):
    """
    3D view object of the edited housing.
    """

    db_obj: "_housing.Housing" = None

    @_check_types.do
    def __init__(self, parent: Housing, db_obj: "_housing.Housing"):
        """
        Load the housing model, or a plain box if the part has no model.

        The model's own angle and position are baked into the pooled vertex
        buffer, so this object's angle, position and scale are identity and the
        surface picker can work in world space.  Without a model a box of the
        part's width, height and length is used instead.

        :param parent: The owning housing facade.
        :type parent: :class:`Housing`

        :param db_obj: Catalog housing being edited.
        :type db_obj: :class:`~harness_designer.database.global_db.housing.Housing`
        """

        self.dialog: "_housing_editor.HousingEditorDialog" = parent.dialog
        self.db_obj = db_obj

        with parent.dialog.mainframe.editor3d.context:
            model = db_obj.model3d

            angle3d = _angle.Angle.from_euler(0.0, 0.0, 0.0)
            position3d = _point.Point(0.0, 0.0, 0.0)

            if model is None:
                length = db_obj.length
                width = db_obj.width
                height = db_obj.height

                scale3d = _point.Point(width, height, length)
                vbo = _box.create_vbo()
            else:
                uuid = model.uuid
                scale3d = _point.Point(1.0, 1.0, 1.0)

                if uuid in _vbo.PooledVBOHandler:
                    vbo = _vbo.PooledVBOHandler(uuid)
                else:
                    packed = _utils.load_hdm(model.data_path).reshape(-1, 3)

                    angle = model.angle3d
                    position = model.position3d
                    count = model.vertex_count

                    obb = model.obb
                    aabb = model.aabb

                    obb @= angle
                    aabb @= angle

                    obb += position
                    aabb += position

                    packed @= angle
                    packed[:count] += position

                    packed = packed.reshape(-1)

                    vbo = _vbo.PooledVBOHandler(uuid, packed, count, aabb=aabb, obb=obb)

            material = _materials.Plastic(
                _color.Color(0.6, 0.6, 0.8, 0.6))

            super().__init__(parent, db_obj, vbo, angle3d, position3d, scale3d, material)

            self._selected_material = _materials.Plastic(
                _color.Color(0.3, 0.8, 0.3, 1.0))

            self._is_visible = True
            self.editor3d.Refresh(False)

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Apply a position change and repaint the dialog's canvas.

        :param position: The changed position.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        super()._update_position(position)
        self.dialog.canvas.Refresh()


class HousingPegboard(_base_pegboard.BasePegboard):
    """
    Peg board stand-in of the dialog's housing that draws nothing.
    """

    @_check_types.do
    def __init__(self, parent: Housing, db_obj: "_housing.Housing"):
        """
        Create the placeholder without any geometry.

        :param parent: The owning housing facade.
        :type parent: :class:`Housing`

        :param db_obj: Catalog housing being edited.
        :type db_obj: :class:`~harness_designer.database.global_db.housing.Housing`
        """

        super().__init__(parent, db_obj, None, None,
                         None, None, None)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw nothing.

        :param shaders: Shader program of the canvas, not used.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        pass


class HousingSchematic(_base_schematic.BaseSchematic):
    """
    Schematic stand-in of the dialog's housing that draws nothing.
    """

    @_check_types.do
    def __init__(self, parent: Housing, db_obj: "_housing.Housing"):
        """
        Create the placeholder without any geometry.

        :param parent: The owning housing facade.
        :type parent: :class:`Housing`

        :param db_obj: Catalog housing being edited.
        :type db_obj: :class:`~harness_designer.database.global_db.housing.Housing`
        """

        super().__init__(parent, db_obj, None, None,
                         None, None, None)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw nothing.

        :param shaders: Shader program of the canvas, not used.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        pass
