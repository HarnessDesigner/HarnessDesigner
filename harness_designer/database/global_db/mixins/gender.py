# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's gender.
"""

from typing import TYPE_CHECKING, Union as _Union

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType, NIL_ID
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import gender as _gender  # NOQA
    from PySide6 import QtWidgets


class GenderMixin(BaseMixin):
    """
    Add the ``gender_id`` column and the gender it refers to.
    """

    _stored_gender: _Union[DefaultStoredValueType, "_gender.Gender"] = DefaultStoredValue

    @property
    @_check_types.do
    def gender(self) -> _Union["_gender.Gender", None]:
        """
        The gender of the part.

        :returns: The ``genders`` row, or ``None`` when the column holds the nil id,
                  meaning no gender is set.
        :rtype: :class:`~harness_designer.database.global_db.gender.Gender` | None
        """

        if self._stored_gender is DefaultStoredValue:
            from .. import gender as _gender  # NOQA

            gender_id = self._table.select('gender_id', id=self._db_id)[0][0]

            if gender_id == NIL_ID:
                self._stored_gender = None
            else:
                self._stored_gender = _gender.Gender(self._table.db.genders_table, gender_id)

        return self._stored_gender

    _stored_gender_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def gender_id(self) -> bytes:
        """
        Row id of the part's gender.

        :returns: The stored id, the nil id when none is set.
        :rtype: bytes
        """

        if self._stored_gender_id is DefaultStoredValue:
            self._stored_gender_id = self._table.select('gender_id', id=self._db_id)[0][0]

        return self._stored_gender_id

    @gender_id.setter
    @_check_types.do
    def gender_id(self, value: bytes) -> None:
        """
        Set the gender id, write it to the database and notify the callbacks.

        :param value: Row id in ``genders``.
        :type value: bytes
        """

        self._stored_gender_id = value
        self._stored_gender = DefaultStoredValue

        self._table.update(self._db_id, gender_id=value)
        self._populate('gender_id')


class GenderControl(_prop_ctrls.ComboBoxProperty):
    """
    Combo box property that picks a part's gender.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Gender" combo box and connect its change signal.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.choices: list[str] = []
        self.db_obj: GenderMixin | None = None

        super().__init__(parent, 'Gender')
        self.propertyChanged.connect(self._on_gender)

    @_check_types.do
    def set_obj(self, db_obj: GenderMixin | None) -> None:
        """
        Show the gender of a row.

        The choices are read from the ``genders`` table. With no row the control is
        emptied and disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`GenderMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.choices = []
            self.SetItems(self.choices)
            self.SetValue('')
            self.setEnabled(False)
        else:
            db_obj.table.execute('SELECT name FROM genders;')
            rows = db_obj.table.fetchall()

            self.choices = sorted([row[0] for row in rows])
            self.SetItems(self.choices)
            gender = db_obj.gender

            if gender is None:
                self.SetValue('')
            else:
                self.SetValue(gender.name)

            self.setEnabled(True)

    @_check_types.do
    def _on_gender(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Assign the chosen gender to the row.

        A name that no gender has yet is added to the table and to the choices.

        :param evt: Property change event carrying the name.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        name = evt.GetValue()

        self.db_obj.table.execute('SELECT id FROM genders WHERE name=?;', (name,))
        rows = self.db_obj.table.fetchall()
        if rows:
            db_id = rows[0][0]
        else:
            db_obj = self.db_obj.table.db.genders_table.insert(name)
            db_id = db_obj.db_id

            self.choices.append(name)
            self.choices.sort()

            self.SetItems(self.choices)
            self.SetValue(name)

        self.db_obj.gender_id = db_id
