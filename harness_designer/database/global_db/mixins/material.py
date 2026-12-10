# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's material.
"""

from typing import TYPE_CHECKING, Union as _Union

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import material as _material
    from PySide6 import QtWidgets


class MaterialMixin(BaseMixin):
    """
    Add the ``material_id`` column and the material it refers to.
    """

    _stored_material: _Union[DefaultStoredValueType, "_material.Material"] = DefaultStoredValue

    @property
    @_check_types.do
    def material(self) -> "_material.Material":
        """
        The material of the part, read once and cached.

        :returns: The ``materials`` row.
        :rtype: :class:`~harness_designer.database.global_db.material.Material`
        """

        if self._stored_material is DefaultStoredValue:
            material_id = self._table.select('material_id', id=self._db_id)
            self._stored_material = self._table.db.materials_table[material_id[0][0]]

        return self._stored_material

    _stored_material_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def material_id(self) -> bytes:
        """
        Row id of the part's material.

        :returns: The stored id.
        :rtype: bytes
        """

        if self._stored_material_id is DefaultStoredValue:
            self._stored_material_id = self._table.select('material_id', id=self._db_id)[0][0]

        return self._stored_material_id

    @material_id.setter
    @_check_types.do
    def material_id(self, value: bytes) -> None:
        """
        Set the material id, write it to the database and notify the callbacks.

        :param value: Row id in ``materials``.
        :type value: bytes
        """

        self._stored_material_id = value
        self._stored_material = DefaultStoredValue

        self._table.update(self._db_id, material_id=value)
        self._populate('material_id')


class MaterialControl(_prop_ctrls.ComboBoxProperty):
    """
    Combo box property that picks a part's material.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Material" combo box and connect its change signal.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: MaterialMixin | None = None
        self.choices: list[str] = []

        super().__init__(parent, 'Material')
        self.propertyChanged.connect(self._on_material)

    @_check_types.do
    def set_obj(self, db_obj: MaterialMixin | None) -> None:
        """
        Show the material of a row.

        The choices are read from the ``materials`` table. With no row the control is
        emptied and disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`MaterialMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.choices = []
            self.SetItems(self.choices)
            self.SetValue('')
            self.setEnabled(False)
        else:
            db_obj.table.execute('SELECT name FROM materials;')
            rows = db_obj.table.fetchall()

            self.choices = sorted([row[0] for row in rows])
            self.SetItems(self.choices)
            self.SetValue(db_obj.material.name)
            self.setEnabled(True)

    @_check_types.do
    def _on_material(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Assign the chosen material to the row.

        A name that no material has yet is added to the table and to the choices.

        :param evt: Property change event carrying the name.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        name = evt.GetValue()

        self.db_obj.table.execute('SELECT id FROM materials WHERE name=?;', (name,))
        rows = self.db_obj.table.fetchall()
        if rows:
            db_id = rows[0][0]
        else:
            db_obj = self.db_obj.table.db.materials_table.insert(name)
            db_id = db_obj.db_id

            self.choices.append(name)
            self.choices.sort()

            self.SetItems(self.choices)
            self.SetValue(name)

        self.db_obj.material_id = db_id
