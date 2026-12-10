# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's product family.
"""

from typing import TYPE_CHECKING, Union as _Union

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType, NIL_ID
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import family as _family  # NOQA
    from PySide6 import QtWidgets


class FamilyMixin(BaseMixin):
    """
    Add the ``family_id`` column and the family it refers to.

    Unlike most lookup references, an unset family is not ``None``: the nil id is a
    real "No Family" row.
    """

    _stored_family: _Union[DefaultStoredValueType, "_family.Family"] = DefaultStoredValue

    @property
    @_check_types.do
    def family(self) -> "_family.Family":
        """
        The product family of the part.

        :returns: The ``families`` row, the "No Family" row when none is set.
        :rtype: :class:`~harness_designer.database.global_db.family.Family`
        """

        if self._stored_family is DefaultStoredValue:
            from .. import family as _family  # NOQA

            # A part with no family has the nil id (see family_id), which is
            # the real "No Family" row -- not None.
            self._stored_family = _family.Family(self._table.db.families_table, self.family_id)

        return self._stored_family

    _stored_family_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def family_id(self) -> bytes:
        """
        Row id of the part's family.

        A column that reads back as ``NULL`` is reported as the nil id.

        :returns: The family id, the nil id when none is set.
        :rtype: bytes
        """

        if self._stored_family_id is DefaultStoredValue:
            family_id = self._table.select('family_id', id=self._db_id)[0][0]

            # None is not NIL: a column that reads back as None means
            # "not set", which is the nil id.
            if family_id is None:
                family_id = NIL_ID

            self._stored_family_id = family_id

        return self._stored_family_id

    @family_id.setter
    @_check_types.do
    def family_id(self, value: bytes) -> None:
        """
        Set the family id, write it to the database and notify the callbacks.

        :param value: Row id in ``families``.
        :type value: bytes
        """

        self._stored_family_id = value
        self._stored_family = DefaultStoredValue

        self._table.update(self._db_id, family_id=value)
        self._populate('family_id')


class FamilyControl(_prop_ctrls.Category):
    """
    Property category that picks a part's family and edits its description.

    It has a name combo box, a description field and a read only manufacturer
    field.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the name, description and manufacturer controls.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        super().__init__(parent, 'Family')

        self.choices: list[str] = []
        self.db_obj: FamilyMixin | None = None

        self.name_ctrl = _prop_ctrls.ComboBoxProperty(self, 'Name')
        self.desc_ctrl = _prop_ctrls.LongStringProperty(self, 'Description')
        self.mfg_ctrl = _prop_ctrls.StringProperty(self, 'Manufacturer', read_only=True)

        self.addWidget(self.name_ctrl)
        self.addWidget(self.desc_ctrl)
        self.addWidget(self.mfg_ctrl)

        self.name_ctrl.propertyChanged.connect(self._on_name)
        self.desc_ctrl.propertyChanged.connect(self._on_desc)

    @_check_types.do
    def set_obj(self, db_obj: FamilyMixin | None) -> None:
        """
        Show the family of a row.

        The name choices are the families of the current family's manufacturer. With no
        row, or a part with no family, the controls are emptied and disabled: there is
        no manufacturer to list names for, and editing would change the shared
        "No Family" row.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`FamilyMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.choices = []

            self.name_ctrl.SetItems([])
            self.name_ctrl.SetValue('')
            self.mfg_ctrl.SetValue('')
            self.desc_ctrl.SetValue('')
            self.name_ctrl.setEnabled(False)
            self.mfg_ctrl.setEnabled(False)
            self.desc_ctrl.setEnabled(False)
        else:
            if db_obj.family_id == NIL_ID:
                # Nothing set for this part (it points at the "No Family"
                # row) -- the name choices depend on
                # the manufacturer, which there is none to go by.
                self.choices = []

                self.name_ctrl.SetItems([])
                self.name_ctrl.SetValue('')
                self.mfg_ctrl.SetValue('')
                self.desc_ctrl.SetValue('')
                self.name_ctrl.setEnabled(False)
                self.mfg_ctrl.setEnabled(False)
                self.desc_ctrl.setEnabled(False)
                return

            family = db_obj.family
            manufacturer = family.manufacturer

            if manufacturer is None:
                self.choices = []
                mfg_name = ''
            else:
                db_obj.table.execute('SELECT name FROM families WHERE mfg_id=?;', (manufacturer.db_id,))

                rows = db_obj.table.fetchall()

                self.choices = sorted([row[0] for row in rows])
                mfg_name = manufacturer.name

            self.name_ctrl.SetItems(self.choices)
            self.name_ctrl.SetValue(family.name)
            self.mfg_ctrl.SetValue(mfg_name)
            self.desc_ctrl.SetValue(family.description)
            self.name_ctrl.setEnabled(True)
            self.mfg_ctrl.setEnabled(True)
            self.desc_ctrl.setEnabled(True)

    @_check_types.do
    def _on_name(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Assign the family with the chosen name to the row.

        The name is looked up among the families of the current family's manufacturer.
        A new name is added to the table for that manufacturer, with an empty
        description.

        :param evt: Property change event carrying the name.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        name = evt.GetValue()
        mfg_id = self.db_obj.family.mfg_id

        self.db_obj.table.execute(f'SELECT id, description FROM families WHERE name="{name}" AND mfg_id=?;',
                                  (mfg_id,))
        rows = self.db_obj.table.fetchall()

        if rows:
            db_id, desc = rows[0]
        else:
            db_obj = self.db_obj.table.db.families_table.insert(name, mfg_id, '')
            db_id = db_obj.db_id
            desc = ''

            self.choices.append(name)
            self.choices.sort()

            self.name_ctrl.SetItems(self.choices)
            self.name_ctrl.SetValue(name)

        self.desc_ctrl.SetValue(desc)

        self.db_obj.family_id = db_id

    @_check_types.do
    def _on_desc(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Store a new description on the row's family.

        The description belongs to the ``families`` row, so it changes for every part
        of that family.

        :param evt: Property change event carrying the description.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        desc = evt.GetValue()
        self.db_obj.family.description = desc
