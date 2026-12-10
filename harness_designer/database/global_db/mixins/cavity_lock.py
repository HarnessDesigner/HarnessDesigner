# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's cavity lock.
"""

from typing import TYPE_CHECKING, Union as _Union

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType, NIL_ID
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import cavity_lock as _cavity_lock  # NOQA
    from PySide6 import QtWidgets


class CavityLockMixin(BaseMixin):
    """
    Add the ``cavity_lock_id`` column and the cavity lock it refers to.
    """

    _stored_cavity_lock: _Union[DefaultStoredValueType, "_cavity_lock.CavityLock"] = DefaultStoredValue

    @property
    @_check_types.do
    def cavity_lock(self) -> _Union["_cavity_lock.CavityLock", None]:
        """
        The cavity lock of the part.

        :returns: The ``cavity_locks`` row, or ``None`` when the column holds the nil
                  id, meaning no cavity lock is set.
        :rtype: :class:`~harness_designer.database.global_db.cavity_lock.CavityLock` | None
        """

        if self._stored_cavity_lock is DefaultStoredValue:
            from ..cavity_lock import CavityLock

            cavity_lock_id = self.cavity_lock_id

            if cavity_lock_id == NIL_ID:
                self._stored_cavity_lock = None
            else:
                self._stored_cavity_lock = CavityLock(self._table.db.cavity_locks_table, cavity_lock_id)

        return self._stored_cavity_lock

    _stored_cavity_lock_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def cavity_lock_id(self) -> bytes:
        """
        Row id of the part's cavity lock.

        :returns: The stored id, the nil id when none is set.
        :rtype: bytes
        """

        if self._stored_cavity_lock_id is DefaultStoredValue:
            self._stored_cavity_lock_id = self._table.select('cavity_lock_id', id=self._db_id)[0][0]

        return self._stored_cavity_lock_id

    @cavity_lock_id.setter
    @_check_types.do
    def cavity_lock_id(self, value: bytes) -> None:
        """
        Set the cavity lock id, write it to the database and notify the callbacks.

        :param value: Row id in ``cavity_locks``.
        :type value: bytes
        """

        self._stored_cavity_lock_id = value
        self._stored_cavity_lock = DefaultStoredValue
        self._table.update(self._db_id, cavity_lock_id=value)
        self._populate('cavity_lock_id')


class CavityLockControl(_prop_ctrls.Property):
    """
    Property group that picks a part's cavity lock and edits its description.

    It has a name combo box and a description field.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the name and description controls.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        super().__init__(parent, 'Cavity Lock', orientation='vertical')
        self.db_obj: CavityLockMixin | None = None
        self.choices: list[str] = []

        self.name_ctrl = _prop_ctrls.ComboBoxProperty(self, 'Name')
        self.desc_ctrl = _prop_ctrls.StringProperty(self, 'Description')

        self.addWidget(self.name_ctrl)
        self.addWidget(self.desc_ctrl)
        self.name_ctrl.propertyChanged.connect(self._on_name)
        self.desc_ctrl.propertyChanged.connect(self._on_desc)

    @_check_types.do
    def set_obj(self, db_obj: CavityLockMixin | None) -> None:
        """
        Show the cavity lock of a row.

        The name list is read from the ``cavity_locks`` table. With no row the
        controls are emptied and disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`CavityLockMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.choices = []
            self.name_ctrl.SetItems(self.choices)
            self.name_ctrl.SetValue('')
            self.desc_ctrl.SetValue('')
            self.name_ctrl.setEnabled(False)
            self.desc_ctrl.setEnabled(False)
        else:
            db_obj.table.execute(f'SELECT name FROM cavity_locks;')
            rows = db_obj.table.fetchall()

            self.choices = sorted([row[0] for row in rows])
            self.name_ctrl.SetItems(self.choices)
            cavity_lock = db_obj.cavity_lock

            if cavity_lock is None:
                self.name_ctrl.SetValue('')
                self.desc_ctrl.SetValue('')
            else:
                self.name_ctrl.SetValue(cavity_lock.name)
                self.desc_ctrl.SetValue(cavity_lock.description)

            self.name_ctrl.setEnabled(True)
            self.desc_ctrl.setEnabled(True)

    @_check_types.do
    def _on_name(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Assign the cavity lock with the chosen name to the row.

        A name that no cavity lock has yet is added to the table, with an empty
        description, and to the combo box.

        :param evt: Property change event carrying the name.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        name = evt.GetValue()

        self.db_obj.table.execute(f'SELECT id, description FROM cavity_locks WHERE name="{name}";')
        rows = self.db_obj.table.fetchall()

        if rows:
            db_id, desc = rows[0]
        else:
            db_obj = self.db_obj.table.db.cavity_locks_table.insert(name, '')
            db_id = db_obj.db_id
            desc = ''

            self.choices.append(name)
            self.choices.sort()

            self.name_ctrl.SetItems(self.choices)
            self.name_ctrl.SetValue(name)

        self.db_obj.cavity_lock_id = db_id
        self.desc_ctrl.SetValue(desc)

    @_check_types.do
    def _on_desc(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Store a new description on the row's cavity lock.

        The description belongs to the ``cavity_locks`` row, so it changes for every
        part that uses that cavity lock.

        :param evt: Property change event carrying the description.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        desc = evt.GetValue()
        self.db_obj.cavity_lock.description = desc
