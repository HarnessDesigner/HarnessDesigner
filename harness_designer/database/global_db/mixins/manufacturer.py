# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's manufacturer.
"""

from typing import TYPE_CHECKING, Union as _Union

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType, NIL_ID
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import manufacturer as _manufacturer  # NOQA
    from ....ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets


class ManufacturerMixin(BaseMixin):
    """
    Add the ``mfg_id`` column and the manufacturer it refers to.
    """

    _stored_manufacturer: _Union[DefaultStoredValueType, "_manufacturer.Manufacturer"] = DefaultStoredValue

    @property
    @_check_types.do
    def manufacturer(self) -> _Union["_manufacturer.Manufacturer", None]:
        """
        The manufacturer of the part.

        :returns: The ``manufacturers`` row, or ``None`` when the column holds the nil
                  id, meaning no manufacturer is set.
        :rtype: :class:`~harness_designer.database.global_db.manufacturer.Manufacturer` | None
        """

        if self._stored_manufacturer is DefaultStoredValue:
            from .. import manufacturer as _manufacturer  # NOQA

            mfg_id = self._table.select('mfg_id', id=self._db_id)[0][0]

            if mfg_id == NIL_ID:
                self._stored_manufacturer = None
            else:
                self._stored_manufacturer = _manufacturer.Manufacturer(
                    self._table.db.manufacturers_table, mfg_id)

        return self._stored_manufacturer

    _stored_mfg_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def mfg_id(self) -> bytes:
        """
        Row id of the part's manufacturer.

        :returns: The stored id, the nil id when none is set.
        :rtype: bytes
        """

        if self._stored_mfg_id is DefaultStoredValue:
            self._stored_mfg_id = self._table.select('mfg_id', id=self._db_id)[0][0]

        return self._stored_mfg_id

    @mfg_id.setter
    @_check_types.do
    def mfg_id(self, value: bytes) -> None:
        """
        Set the manufacturer id, write it to the database and notify the callbacks.

        :param value: Row id in ``manufacturers``.
        :type value: bytes
        """

        self._stored_mfg_id = value
        self._stored_manufacturer = DefaultStoredValue

        self._table.update(self._db_id, mfg_id=value)
        self._populate('mfg_id')


class ManufacturerControl(_prop_ctrls.Category):
    """
    Property category that picks a part's manufacturer and edits its details.

    The fields after the name are columns of the ``manufacturers`` row, so editing
    them changes that manufacturer for every part that refers to it.
    """
    
    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the manufacturer fields and connect their change signals.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: ManufacturerMixin | None = None
        self.choices: list[str] = []
        
        super().__init__(parent, 'Manufacturer')

        self.name_ctrl = _prop_ctrls.ComboBoxProperty(self, 'Name')
        self.desc_ctrl = _prop_ctrls.LongStringProperty(self, 'Description')
        self.address_ctrl = _prop_ctrls.LongStringProperty(self, 'Address')
        self.contact_ctrl = _prop_ctrls.StringProperty(self, 'Contact')
        self.phone_ctrl = _prop_ctrls.StringProperty(self, 'Phone')
        self.ext_ctrl = _prop_ctrls.StringProperty(self, 'Ext')
        self.email_ctrl = _prop_ctrls.StringProperty(self, 'Email')
        self.website_ctrl = _prop_ctrls.StringProperty(self, 'Website')

        self.addWidget(self.name_ctrl)
        self.addWidget(self.desc_ctrl)
        self.addWidget(self.address_ctrl)
        self.addWidget(self.contact_ctrl)
        self.addWidget(self.phone_ctrl)
        self.addWidget(self.ext_ctrl)
        self.addWidget(self.email_ctrl)
        self.addWidget(self.website_ctrl)

        self.website_ctrl.propertyChanged.connect(self._on_website_change)
        self.email_ctrl.propertyChanged.connect(self._on_email_change)
        self.ext_ctrl.propertyChanged.connect(self._on_ext_change)
        self.phone_ctrl.propertyChanged.connect(self._on_phone_change)
        self.contact_ctrl.propertyChanged.connect(self._on_contact_change)
        self.address_ctrl.propertyChanged.connect(self._on_addr_change)
        self.desc_ctrl.propertyChanged.connect(self._on_desc_change)
        self.name_ctrl.propertyChanged.connect(self._on_name_change)

    @_check_types.do
    def set_obj(self, db_obj: ManufacturerMixin | None) -> None:
        """
        Show the manufacturer of a row.

        With no row the fields are emptied and disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`ManufacturerMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.choices = []

            self.name_ctrl.SetItems(self.choices)
            self.name_ctrl.SetValue('')

            self.desc_ctrl.SetValue('')
            self.address_ctrl.SetValue('')
            self.contact_ctrl.SetValue('')
            self.phone_ctrl.SetValue('')
            self.ext_ctrl.SetValue('')
            self.email_ctrl.SetValue('')
            self.website_ctrl.SetValue('')

            self.name_ctrl.setEnabled(False)
            self.desc_ctrl.setEnabled(False)
            self.address_ctrl.setEnabled(False)
            self.contact_ctrl.setEnabled(False)
            self.phone_ctrl.setEnabled(False)
            self.ext_ctrl.setEnabled(False)
            self.email_ctrl.setEnabled(False)
            self.website_ctrl.setEnabled(False)

        else:
            # None when the part has no manufacturer, the name can still be picked
            mfg = db_obj.manufacturer

            if mfg is None:
                name = ''
                desc = ''
                addr = ''
                contact = ''
                phone = ''
                ext = ''
                email = ''
                website = ''
            else:
                db_obj.table.execute(
                    'SELECT name, description, address, contact_person, phone, ext, email, website '
                    'FROM manufacturers WHERE id=?;', (mfg.db_id,))
                rows = db_obj.table.fetchall()
                name, desc, addr, contact, phone, ext, email, website = rows[0]

            db_obj.table.execute('SELECT name FROM manufacturers;')
            rows = db_obj.table.fetchall()

            self.choices = sorted([row[0] for row in rows])

            self.name_ctrl.SetItems(self.choices)
            self.name_ctrl.SetValue(name)

            self.desc_ctrl.SetValue(desc)
            self.address_ctrl.SetValue(addr)
            self.contact_ctrl.SetValue(contact)
            self.phone_ctrl.SetValue(phone)
            self.ext_ctrl.SetValue(ext)
            self.email_ctrl.SetValue(email)
            self.website_ctrl.SetValue(website)

            self.name_ctrl.setEnabled(True)
            self._enable_details(mfg is not None)

    @_check_types.do
    def _on_name_change(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Handle a name picked or typed in the name combo box.

        The name is looked up in ``manufacturers``; the code is meant to assign that
        manufacturer to the row, adding one with empty details for a new name, and to
        show its details.

        :param evt: Property change event carrying the name.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        name = evt.GetValue()
        self.db_obj.table.execute(
            'SELECT id, description, address, contact_person, phone, ext, email, website '
            'FROM manufacturers WHERE name=?;', (name,))
        rows = self.db_obj.table.fetchall()

        if rows:
            db_id, desc, addr, contact, phone, ext, email, website = rows[0]
            self.db_obj.mfg_id = db_id
        else:
            mfg = self.db_obj.table.db.manufacturers_table.insert(name, '', '', '', '', '', '', '')
            self.db_obj.mfg_id = mfg.db_id

            desc = ''
            addr = ''
            contact = ''
            phone = ''
            ext = ''
            email = ''
            website = ''

            self.choices.append(name)
            self.choices.sort()

            self.name_ctrl.SetItems(self.choices)
            self.name_ctrl.SetValue(name)

        self.desc_ctrl.SetValue(desc)
        self.address_ctrl.SetValue(addr)
        self.contact_ctrl.SetValue(contact)
        self.phone_ctrl.SetValue(phone)
        self.ext_ctrl.SetValue(ext)
        self.email_ctrl.SetValue(email)
        self.website_ctrl.SetValue(website)

        self._enable_details(True)

    @_check_types.do
    def _enable_details(self, enable: bool) -> None:
        """
        Enable or disable the manufacturer's detail fields.

        :param enable: True when the row has a manufacturer to edit.
        :type enable: bool
        """

        self.desc_ctrl.setEnabled(enable)
        self.address_ctrl.setEnabled(enable)
        self.contact_ctrl.setEnabled(enable)
        self.phone_ctrl.setEnabled(enable)
        self.ext_ctrl.setEnabled(enable)
        self.email_ctrl.setEnabled(enable)
        self.website_ctrl.setEnabled(enable)

    @_check_types.do
    def _on_desc_change(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited description on the row's manufacturer.

        :param evt: Property change event carrying the description.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.manufacturer.description = evt.GetValue()

    @_check_types.do
    def _on_addr_change(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited address on the row's manufacturer.

        :param evt: Property change event carrying the address.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.manufacturer.address = evt.GetValue()

    @_check_types.do
    def _on_contact_change(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited contact person on the row's manufacturer.

        :param evt: Property change event carrying the contact name.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.manufacturer.contact_person = evt.GetValue()

    @_check_types.do
    def _on_phone_change(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited phone number on the row's manufacturer.

        :param evt: Property change event carrying the phone number.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.manufacturer.phone = evt.GetValue()

    @_check_types.do
    def _on_ext_change(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited phone extension on the row's manufacturer.

        :param evt: Property change event carrying the extension.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.manufacturer.ext = evt.GetValue()

    @_check_types.do
    def _on_email_change(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited email address on the row's manufacturer.

        :param evt: Property change event carrying the email address.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.manufacturer.email = evt.GetValue()

    @_check_types.do
    def _on_website_change(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited website on the row's manufacturer.

        :param evt: Property change event carrying the website.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.manufacturer.website = evt.GetValue()
