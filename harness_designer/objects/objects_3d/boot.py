# © 2025-2026 Kevin G. Schlosser

"""
The 3D view of a boot and its context menu.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets

from ...ui.widgets import context_menus as _context_menus
from ...geometry import point as _point
from . import base_3d as _base_3d
from . import menu_ops as _menu_ops
from ...shapes import sphere as _sphere
from ...gl import materials as _materials
from ... import config as _config
from ... import check_types as _check_types
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...ui.editor_3d import editor_3d as _editor_3d
    from ...database.project_db import pjt_boot as _pjt_boot
    from .. import boot as _boot


Config = _config.Config.editor_3d


@capturable()
class Boot(_base_3d.Base3D):
    """
    The 3D view of a boot placed in the project.

    The boot starts out as a 3 mm sphere in the part's colour with a rubber
    material; when the part has a 3D model, the model is loaded and replaces the
    sphere.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
    )

    parent: "_boot.Boot" = None
    db_obj: "_pjt_boot.PJTBoot" = None

    @_check_types.do
    def __init__(self, parent: "_boot.Boot", db_obj: "_pjt_boot.PJTBoot"):
        """
        Build the placeholder sphere and start loading the part's model.

        :param parent: The boot wrapper object this view belongs to.
        :type parent: :class:`~harness_designer.objects.boot.Boot`

        :param db_obj: The boot's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_boot.PJTBoot`
        """

        with parent.mainframe.editor3d.context:
            self._part = db_obj.part

            model = self._part.model3d

            vbo = _sphere.create_vbo()

            scale = _point.Point(3.0, 3.0, 3.0)
            material = _materials.Rubber(self._part.color.ui)
            angle = db_obj.angle3d

            super().__init__(parent, db_obj, vbo, angle, db_obj.position3d,
                             scale, material)

        if model is not None:
            model.load(self._part.manufacturer.name,
                       self._part.part_number, self._set_model)

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the boot is drawn with smooth shading.

        :returns: The row's own setting, or the editor's ``smooth_boots`` default
                  when the row has none.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_boots

        return smooth

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        """
        Store the smoothing setting on the view and on the database row.

        :param value: ``True`` or ``False``, or ``None`` to follow the editor's
                      default.
        :type value: bool | None
        """

        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass

    @_check_types.do
    def get_context_menu(self) -> "BootMenu":
        """
        Build the right click menu for this boot.

        :returns: A new menu bound to this view.
        :rtype: :class:`BootMenu`
        """

        return BootMenu(self.mainframe.editor3d.editor, self)


class BootMenu(QtWidgets.QMenu):
    """
    The right click menu of a boot in the 3D editor.

    Offers the rotate and mirror submenus, then Select, Clone, Delete and
    Properties.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", selected: "Boot"):
        """
        Build the menu entries.

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param selected: The boot view the menu was opened on.
        :type selected: :class:`Boot`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        rotate_menu = _context_menus.Rotate3DMenu(canvas, selected.parent)
        self.addMenu(rotate_menu)

        mirror_menu = _context_menus.Mirror3DMenu(canvas, selected.parent)
        self.addMenu(mirror_menu)

        self.addSeparator()
        action = self.addAction('Select')
        action.triggered.connect(self.on_select)

        action = self.addAction('Clone')
        action.triggered.connect(self.on_clone)

        self.addSeparator()
        action = self.addAction('Delete')
        action.triggered.connect(self.on_delete)

        self.addSeparator()
        action = self.addAction('Properties')
        action.triggered.connect(self.on_properties)

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this boot the active selection in all of the editors.
        """

        _menu_ops.select_object(self.selected)

    @_check_types.do
    def on_clone(self) -> None:
        """
        Arm clone mode using this boot as the template.
        """

        _menu_ops.clone_object(self.selected)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this boot from the project.
        """

        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Open the properties dialog for this boot.
        """

        _menu_ops.show_properties(self.selected)
