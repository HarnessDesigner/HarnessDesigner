# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's image, datasheet and CAD files.
"""

from typing import TYPE_CHECKING, Union as _Union

from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....ui import prop_ctrls as _prop_ctrls
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import cad as _cad_mod
    from .. import image as _image_mod
    from .. import datasheet as _datasheet_mod
    from ....ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets


class ResourceMixin(BaseMixin):
    """
    Add the ``image_id``, ``datasheet_id`` and ``cad_id`` columns of a part.

    The :attr:`image`, :attr:`datasheet` and :attr:`cad` properties give the local
    path of each file's data, and the ``*_type`` properties its file extension.
    """

    _stored_cad_obj: _Union[DefaultStoredValueType, "_cad_mod.CAD", None] = DefaultStoredValue

    @_check_types.do
    def _get_cad_obj(self) -> _Union["_cad_mod.CAD", None]:
        """
        Return the ``cads`` row of the part's CAD file, reading it once.

        :returns: The row, or ``None`` when the part has no CAD file id.
        :rtype: :class:`~harness_designer.database.global_db.cad.CAD` | None
        """

        if self._stored_cad_obj is DefaultStoredValue:
            cad_id = self.cad_id

            if cad_id is None:
                self._stored_cad_obj = None
            else:
                self._stored_cad_obj = self._table.db.cads_table[cad_id]

        return self._stored_cad_obj

    @property
    @_check_types.do
    def cad(self) -> str | None:
        """
        Local path of the part's CAD file data.

        :returns: The path, or ``None`` when the part has no CAD file or the row has no
                  data path.
        :rtype: str | None
        """

        cad = self._get_cad_obj()
        if cad is None:
            return None

        return cad.data_path

    @property
    @_check_types.do
    def cad_type(self) -> str | None:
        """
        File extension of the part's CAD file.

        :returns: The extension, or ``None`` when there is no CAD file data.
        :rtype: str | None
        """

        cad = self._get_cad_obj()

        if cad is not None and cad.data_path is not None:
            return cad.file_type.extension

    _stored_cad_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def cad_id(self) -> bytes:
        """
        Row id of the part's CAD file.

        :returns: The stored id, or ``None`` when the part has none.
        :rtype: bytes | None
        """

        if self._stored_cad_id is DefaultStoredValue:
            self._stored_cad_id = self._table.select('cad_id', id=self._db_id)[0][0]

        return self._stored_cad_id

    @cad_id.setter
    @_check_types.do
    def cad_id(self, value: bytes) -> None:
        """
        Set the CAD file id, write it to the database and notify the callbacks.

        :param value: Row id in ``cads``.
        :type value: bytes
        """

        self._stored_cad_id = value
        self._stored_cad_obj = DefaultStoredValue
        self._table.update(self._db_id, cad_id=value)
        self._populate('cad_id')

    _stored_image_obj: _Union[DefaultStoredValueType, "_image_mod.Image", None] = DefaultStoredValue

    @_check_types.do
    def _get_image_obj(self) -> _Union["_image_mod.Image", None]:
        """
        Return the ``images`` row of the part's image, reading it once.

        :returns: The row, or ``None`` when the part has no image id.
        :rtype: :class:`~harness_designer.database.global_db.image.Image` | None
        """

        if self._stored_image_obj is DefaultStoredValue:
            image_id = self.image_id

            if image_id is None:
                self._stored_image_obj = None
            else:
                self._stored_image_obj = self._table.db.images_table[image_id]

        return self._stored_image_obj

    @property
    @_check_types.do
    def image(self) -> str | None:
        """
        Local path of the part's image data.

        :returns: The path, or ``None`` when the part has no image or the row has no
                  data path.
        :rtype: str | None
        """

        image = self._get_image_obj()
        if image is None:
            return None

        return image.data_path

    @property
    @_check_types.do
    def image_type(self) -> str:
        """
        File extension of the part's image.

        :returns: The extension, or ``None`` when there is no image data.
        :rtype: str | None
        """

        image = self._get_image_obj()

        if image is not None and image.data_path is not None:
            return image.file_type.extension

    _stored_image_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def image_id(self) -> bytes:
        """
        Row id of the part's image.

        :returns: The stored id, or ``None`` when the part has none.
        :rtype: bytes | None
        """

        if self._stored_image_id is DefaultStoredValue:
            self._stored_image_id = self._table.select('image_id', id=self._db_id)[0][0]

        return self._stored_image_id

    @image_id.setter
    @_check_types.do
    def image_id(self, value: bytes) -> None:
        """
        Set the image id, write it to the database and notify the callbacks.

        :param value: Row id in ``images``.
        :type value: bytes
        """

        self._stored_image_id = value
        self._stored_image_obj = DefaultStoredValue
        self._table.update(self._db_id, image_id=value)
        self._populate('image_id')

    _stored_datasheet_obj: _Union[DefaultStoredValueType, "_datasheet_mod.Datasheet", None] = DefaultStoredValue

    @_check_types.do
    def _get_datasheet_obj(self) -> _Union["_datasheet_mod.Datasheet", None]:
        """
        Return the ``datasheets`` row of the part's datasheet, reading it once.

        :returns: The row, or ``None`` when the part has no datasheet id.
        :rtype: :class:`~harness_designer.database.global_db.datasheet.Datasheet` | None
        """

        if self._stored_datasheet_obj is DefaultStoredValue:
            datasheet_id = self.datasheet_id

            if datasheet_id is None:
                self._stored_datasheet_obj = None
            else:
                self._stored_datasheet_obj = self._table.db.datasheets_table[datasheet_id]

        return self._stored_datasheet_obj

    @property
    @_check_types.do
    def datasheet(self) -> str | None:
        """
        Local path of the part's datasheet data.

        :returns: The path, or ``None`` when the part has no datasheet or the row has no
                  data path.
        :rtype: str | None
        """

        datasheet = self._get_datasheet_obj()
        if datasheet is None:
            return None

        return datasheet.data_path

    @property
    @_check_types.do
    def datasheet_type(self) -> str:
        """
        File extension of the part's datasheet.

        :returns: The extension, or ``None`` when there is no datasheet data.
        :rtype: str | None
        """

        datasheet = self._get_datasheet_obj()

        if datasheet is not None and datasheet.data_path is not None:
            return datasheet.file_type.extension

    _stored_datasheet_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def datasheet_id(self) -> bytes | None:
        """
        Row id of the part's datasheet.

        :returns: The stored id, or ``None`` when the part has none.
        :rtype: bytes | None
        """

        if self._stored_datasheet_id is DefaultStoredValue:
            self._stored_datasheet_id = self._table.select('datasheet_id', id=self._db_id)[0][0]

        return self._stored_datasheet_id

    @datasheet_id.setter
    @_check_types.do
    def datasheet_id(self, value: bytes) -> None:
        """
        Set the datasheet id, write it to the database and notify the callbacks.

        :param value: Row id in ``datasheets``.
        :type value: bytes
        """

        self._stored_datasheet_id = value
        self._stored_datasheet_obj = DefaultStoredValue
        self._table.update(self._db_id, datasheet_id=value)
        self._populate('datasheet_id')


class ResourcesControl(_prop_ctrls.Category):
    """
    Property category that edits a part's image, datasheet and CAD file.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the three resource controls and connect their change signals.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        super().__init__(parent, 'Resources')
        self.db_obj: ResourceMixin | None = None
        self.file_types: dict | None = None

        self.image_ctrl = _prop_ctrls.ImageProperty(self, 'Image')
        self.datasheet_ctrl = _prop_ctrls.DatasheetCADProperty(self, 'Datasheet')
        self.cad_ctrl = _prop_ctrls.DatasheetCADProperty(self, 'CAD')

        self.addWidget(self.image_ctrl)
        self.addWidget(self.datasheet_ctrl)
        self.addWidget(self.cad_ctrl)

        self.image_ctrl.propertyChanged.connect(self._on_image)
        self.datasheet_ctrl.propertyChanged.connect(self._on_datasheet)
        self.cad_ctrl.propertyChanged.connect(self._on_cad)

    @_check_types.do
    def set_obj(self, db_obj: ResourceMixin | None) -> None:
        """
        Show the resources of a row.

        The controls are told which non-model file types exist. With no row they are
        emptied and disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`ResourceMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.image_ctrl.SetValue(['', None])
            self.datasheet_ctrl.SetValue(['', None])
            self.cad_ctrl.SetValue(['', None])

            self.image_ctrl.setEnabled(False)
            self.datasheet_ctrl.setEnabled(False)
            self.cad_ctrl.setEnabled(False)

        else:
            db_obj.table.execute('SELECT mimetype, extension FROM file_types WHERE is_model=0;')
            rows = db_obj.table.fetchall()

            self.file_types = {k: v for k, v in rows}

            self.image_ctrl.SetFileTypes(self.file_types)
            self.datasheet_ctrl.SetFileTypes(self.file_types)
            self.cad_ctrl.SetFileTypes(self.file_types)

            db_id = db_obj.image_id
            if db_id is None:
                self.image_ctrl.SetValue(['', None])
            else:
                image = db_obj.table.db.images_table[db_id]

                self.image_ctrl.SetValue([image.path, image.data_path])

            db_id = db_obj.cad_id
            if db_id is None:
                self.cad_ctrl.SetValue(['', None])
            else:
                image = db_obj.table.db.cads_table[db_id]

                self.cad_ctrl.SetValue([image.path, image.data_path])

            db_id = db_obj.datasheet_id
            if db_id is None:
                self.datasheet_ctrl.SetValue(['', None])
            else:
                image = db_obj.table.db.datasheets_table[db_id]

                self.datasheet_ctrl.SetValue([image.path, image.data_path])

            self.image_ctrl.setEnabled(True)
            self.datasheet_ctrl.setEnabled(True)
            self.cad_ctrl.setEnabled(True)

    @_check_types.do
    def _on_image(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Assign the image at the chosen location to the row.

        A path that is not in ``images`` yet is added to the table.

        :param evt: Property change event carrying the path.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        path = evt.GetValue()

        self.db_obj.table.execute('SELECT id FROM images WHERE path=?;', (path,))
        rows = self.db_obj.table.fetchall()
        if rows:
            db_id = rows[0][0]
        else:
            db_obj = self.db_obj.table.db.images_table.insert(path)
            db_id = db_obj.db_id

        self.db_obj.image_id = db_id

        image = self.db_obj.table.db.images_table[db_id]

        self.image_ctrl.SetValue([path, image.data_path])

    @_check_types.do
    def _on_cad(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Assign the CAD file at the chosen location to the row.

        A path that is not in ``cads`` yet is added to the table.

        :param evt: Property change event carrying the path.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        path = evt.GetValue()

        self.db_obj.table.execute('SELECT id FROM cads WHERE path=?;', (path,))
        rows = self.db_obj.table.fetchall()
        if rows:
            db_id = rows[0][0]
        else:
            db_obj = self.db_obj.table.db.cads_table.insert(path)
            db_id = db_obj.db_id

        self.db_obj.cad_id = db_id

        cad = self.db_obj.table.db.cads_table[db_id]

        self.cad_ctrl.SetValue([path, cad.data_path])

    @_check_types.do
    def _on_datasheet(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Assign the datasheet at the chosen location to the row.

        A path that is not in ``datasheets`` yet is added to the table.

        :param evt: Property change event carrying the path.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        path = evt.GetValue()

        self.db_obj.table.execute('SELECT id FROM datasheets WHERE path=?;', (path,))
        rows = self.db_obj.table.fetchall()
        if rows:
            db_id = rows[0][0]
        else:
            db_obj = self.db_obj.table.db.datasheets_table.insert(path)
            db_id = db_obj.db_id

        self.db_obj.datasheet_id = db_id

        datasheet = self.db_obj.table.db.datasheets_table[db_id]

        self.datasheet_ctrl.SetValue([path, datasheet.data_path])
