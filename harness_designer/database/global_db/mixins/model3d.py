# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's 3D model.
"""

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtWidgets

from .... import utils as _utils
from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from .... import check_types as _check_types

if TYPE_CHECKING:
    from .. import model3d as _model3d
    from ....ui.prop_ctrls import events as _prop_events


class Model3DMixin(BaseMixin):
    """
    Add the ``model3d_id`` column and the 3D model it refers to.
    """

    _stored_model3d: _Union[DefaultStoredValueType, "_model3d.Model3D", None] = DefaultStoredValue

    @property
    @_check_types.do
    def model3d(self) -> _Union["_model3d.Model3D", None]:
        """
        The 3D model of the part, read once and cached.

        :returns: The ``models3d`` row, or ``None`` when the part has no model id.
        :rtype: :class:`~harness_designer.database.global_db.model3d.Model3D` | None
        """

        if self._stored_model3d is DefaultStoredValue:
            model3d_id = self.model3d_id

            if model3d_id is None:
                self._stored_model3d = None
            else:
                self._stored_model3d = self._table.db.models3d_table[model3d_id]

        return self._stored_model3d

    _stored_model3d_id: bytes | DefaultStoredValueType | None = DefaultStoredValue

    @property
    @_check_types.do
    def model3d_id(self) -> bytes | None:
        """
        Row id of the part's 3D model.

        :returns: The stored id, or ``None`` when the part has no model.
        :rtype: bytes | None
        """

        if self._stored_model3d_id is DefaultStoredValue:
            self._stored_model3d_id = self._table.select('model3d_id', id=self._db_id)[0][0]

        return self._stored_model3d_id

    @model3d_id.setter
    @_check_types.do
    def model3d_id(self, value: bytes) -> None:
        """
        Set the 3D model id, write it to the database and notify the callbacks.

        :param value: Row id in ``models3d``.
        :type value: bytes
        """

        self._stored_model3d_id = value
        self._stored_model3d = DefaultStoredValue
        self._table.update(self._db_id, model3d_id=value)
        self._populate('model3d_id')


class Model3DControl(_prop_ctrls.Category):
    """
    Property category that edits a part's 3D model.

    It holds a tab widget with pages for the model's location, mesh simplification
    settings, file type, angle, position and an (currently empty) preview.
    """

    @_check_types.do
    def set_obj(self, db_obj: Model3DMixin | None) -> None:
        """
        Show the 3D model of a row in the pages.

        With no row everything is cleared and disabled. For a row without a model only
        the model location can be set.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`Model3DMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.angle3d_page.SetValue(None)
            self.position3d_page.SetValue(None)

            self.path_ctrl.SetWildcards('')
            self.path_ctrl.SetValue('')
            self.data_path_ctrl.SetValue('')
            self.uuid_ctrl.SetValue('')

            self.simplify_ctrl.SetValue(False)
            self.target_count_ctrl.SetValue(10000)
            self.update_rate_ctrl.SetValue(1)
            self.iterations_ctrl.SetValue(1)
            self.aggressiveness_ctrl.SetValue(1.0)

            self.name_ctrl.SetValue('')
            self.extension_ctrl.SetValue('')
            self.mimetype_ctrl.SetValue('')

            self.path_ctrl.setEnabled(False)
            self.data_path_ctrl.setEnabled(False)
            self.uuid_ctrl.setEnabled(False)

            self.simplify_ctrl.setEnabled(False)
            self.target_count_ctrl.setEnabled(False)
            self.update_rate_ctrl.setEnabled(False)
            self.iterations_ctrl.setEnabled(False)
            self.aggressiveness_ctrl.setEnabled(False)

            self.name_ctrl.setEnabled(False)
            self.extension_ctrl.setEnabled(False)
            self.mimetype_ctrl.setEnabled(False)
            self.set_preview_model()

        else:
            model3d = db_obj.model3d

            self.path_ctrl.setEnabled(True)
            self.path_ctrl.SetWildcards(_utils.MODEL_FILE_WILDCARDS)

            if model3d is None:
                self.angle3d_page.SetValue(None)
                self.position3d_page.SetValue(None)

                self.path_ctrl.SetValue('')
                self.data_path_ctrl.SetValue('')
                self.uuid_ctrl.SetValue('')

                self.simplify_ctrl.SetValue(False)
                self.target_count_ctrl.SetValue(10000)
                self.update_rate_ctrl.SetValue(1)
                self.iterations_ctrl.SetValue(1)
                self.aggressiveness_ctrl.SetValue(1.0)

                self.name_ctrl.SetValue('')
                self.extension_ctrl.SetValue('')
                self.mimetype_ctrl.SetValue('')

                self.data_path_ctrl.setEnabled(False)
                self.uuid_ctrl.setEnabled(False)

                self.simplify_ctrl.setEnabled(False)
                self.target_count_ctrl.setEnabled(False)
                self.update_rate_ctrl.setEnabled(False)
                self.iterations_ctrl.setEnabled(False)
                self.aggressiveness_ctrl.setEnabled(False)

                self.name_ctrl.setEnabled(False)
                self.extension_ctrl.setEnabled(False)
                self.mimetype_ctrl.setEnabled(False)
                self.set_preview_model()
            else:
                self.set_preview_model()

                self.angle3d_page.SetValue(model3d.angle3d)
                self.position3d_page.SetValue(model3d.position3d)

                self.path_ctrl.SetValue(model3d.path)
                self.data_path_ctrl.SetValue(model3d.data_path)
                self.uuid_ctrl.SetValue(model3d.uuid)

                self.simplify_ctrl.SetValue(model3d.simplify)
                self.target_count_ctrl.SetValue(model3d.target_count)
                self.update_rate_ctrl.SetValue(model3d.update_rate)
                self.iterations_ctrl.SetValue(model3d.iterations)
                self.aggressiveness_ctrl.SetValue(model3d.aggressiveness)

                filetype = model3d.file_type
                self.name_ctrl.SetValue(filetype.name)
                self.extension_ctrl.SetValue(filetype.extension)
                self.mimetype_ctrl.SetValue(filetype.mimetype)

                self.data_path_ctrl.setEnabled(True)
                self.uuid_ctrl.setEnabled(True)

                self.simplify_ctrl.setEnabled(True)
                self.target_count_ctrl.setEnabled(True)
                self.update_rate_ctrl.setEnabled(True)
                self.iterations_ctrl.setEnabled(True)
                self.aggressiveness_ctrl.setEnabled(True)

                self.name_ctrl.setEnabled(True)
                self.extension_ctrl.setEnabled(True)
                self.mimetype_ctrl.setEnabled(True)

    @_check_types.do
    def set_preview_model(self) -> None:
        """
        Update the model preview.

        Does nothing at present: the preview canvas is commented out.
        """

        # if self.db_obj is None:
        #     self.model_preview.set_model(None, None, None)
        # else:
        #     model3d = self.db_obj.model3d
        #
        #     if model3d is None:
        #         self.model_preview.set_model(None, None, None)
        #     else:
        #         vertices, faces = model3d.load()
        #         color = self.db_obj.color  # NOQA
        #         self.model_preview.set_model(color.ui, vertices, faces)
        pass

    @_check_types.do
    def _on_path(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Add a model for the chosen file and assign it to the row.

        :param evt: Property change event carrying the model location.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()

        model3d = self.db_obj.table.db.models3d_table.insert(value)
        self.db_obj.model3d_id = model3d.db_id
        self.set_preview_model()

    @_check_types.do
    def _on_simplify(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited simplify flag on the row's 3D model.

        :param evt: Property change event carrying the flag.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.model3d.simplify = value
        self.set_preview_model()

    @_check_types.do
    def _on_target_count(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited target vertex count on the row's 3D model.

        :param evt: Property change event carrying the count.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.model3d.target_count = value
        self.set_preview_model()

    @_check_types.do
    def _on_update_rate(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited simplification update rate on the row's 3D model.

        :param evt: Property change event carrying the rate.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.model3d.update_rate = value
        self.set_preview_model()

    @_check_types.do
    def _on_iterations(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited simplification iteration count on the row's 3D model.

        :param evt: Property change event carrying the count.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.model3d.iterations = value
        self.set_preview_model()

    @_check_types.do
    def _on_aggressiveness(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited simplification aggressiveness on the row's 3D model.

        :param evt: Property change event carrying the value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.model3d.aggressiveness = value
        self.set_preview_model()

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tab widget, its pages and their controls.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: Model3DMixin | None = None

        super().__init__(parent, '3D Model')

        self.nb = QtWidgets.QTabWidget(self)
        self.nb.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.nb.setUsesScrollButtons(True)

        self.addWidget(self.nb)

        general_page = _prop_ctrls.Category(self.nb, 'General')
        self.path_ctrl = _prop_ctrls.PathProperty(general_page, 'Model Location')
        self.data_path_ctrl = _prop_ctrls.StringProperty(general_page, 'DB Path', read_only=True)
        self.uuid_ctrl = _prop_ctrls.StringProperty(general_page, 'DB Path', read_only=True)

        general_page.addWidget(self.path_ctrl)
        general_page.addWidget(self.data_path_ctrl)
        general_page.addWidget(self.uuid_ctrl)

        self.path_ctrl.propertyChanged.connect(self._on_path)

        simplify_page = _prop_ctrls.Category(self.nb, 'Simplify')
        self.simplify_ctrl = _prop_ctrls.BoolProperty(simplify_page, 'Enable')
        self.target_count_ctrl = _prop_ctrls.IntProperty(simplify_page, 'Target Vertices Count', min_value=10000, max_value=500000)
        self.update_rate_ctrl = _prop_ctrls.IntProperty(simplify_page, 'Update Rate', min_value=1, max_value=100)
        self.iterations_ctrl = _prop_ctrls.IntProperty(simplify_page, 'Iterations', min_value=1, max_value=100)
        self.aggressiveness_ctrl = _prop_ctrls.FloatProperty(simplify_page, 'Aggressiveness', min_value=1.0, max_value=100.0, increment=0.1)

        simplify_page.addWidget(self.simplify_ctrl)
        simplify_page.addWidget(self.target_count_ctrl)
        simplify_page.addWidget(self.update_rate_ctrl)
        simplify_page.addWidget(self.iterations_ctrl)
        simplify_page.addWidget(self.aggressiveness_ctrl)

        self.simplify_ctrl.propertyChanged.connect(self._on_simplify)
        self.target_count_ctrl.propertyChanged.connect(self._on_target_count)
        self.update_rate_ctrl.propertyChanged.connect(self._on_update_rate)
        self.iterations_ctrl.propertyChanged.connect(self._on_iterations)
        self.aggressiveness_ctrl.propertyChanged.connect(self._on_aggressiveness)

        file_type_page = _prop_ctrls.Category(self.nb, 'File Type')
        self.name_ctrl = _prop_ctrls.StringProperty(file_type_page, 'Name', read_only=True)
        self.extension_ctrl = _prop_ctrls.StringProperty(file_type_page, 'File Extension', read_only=True)
        self.mimetype_ctrl = _prop_ctrls.StringProperty(file_type_page, 'Minetype', read_only=True)

        file_type_page.addWidget(self.name_ctrl)
        file_type_page.addWidget(self.extension_ctrl)
        file_type_page.addWidget(self.mimetype_ctrl)

        self.angle3d_page = _prop_ctrls.AngleProperty(self.nb, 'Angle')
        self.position3d_page = _prop_ctrls.PositionProperty(self.nb, 'Position')

        preview_page = _prop_ctrls.Category(self.nb, 'Model Preview')
        # self.model_preview = _model_preview.PreviewCanvas(preview_page)
        # preview_page.addWidget(self.model_preview)

        for page in (
            general_page,
            simplify_page,
            file_type_page,
            self.angle3d_page,
            self.position3d_page,
            preview_page
        ):
            self.nb.addTab(page, page.GetLabel())
