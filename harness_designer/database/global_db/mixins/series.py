# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's product series.
"""

from typing import TYPE_CHECKING, Union as _Union

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType, NIL_ID
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import series as _series  # NOQA
    from PySide6 import QtWidgets


class SeriesMixin(BaseMixin):
    """
    Add the ``series_id`` column and the series it refers to.

    Unlike most lookup references, an unset series is not ``None``: the nil id is a
    real "No Series" row.
    """

    _stored_series: _Union[DefaultStoredValueType, "_series.Series"] = DefaultStoredValue

    @property
    @_check_types.do
    def series(self) -> "_series.Series":
        """
        The product series of the part.

        :returns: The ``series`` row, the "No Series" row when none is set.
        :rtype: :class:`~harness_designer.database.global_db.series.Series`
        """

        if self._stored_series is DefaultStoredValue:
            from .. import series as _series  # NOQA

            # A part with no series has the nil id (see series_id), which is
            # the real "No Series" row -- not None.
            self._stored_series = _series.Series(self._table.db.series_table, self.series_id)

        return self._stored_series

    _stored_series_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def series_id(self) -> bytes:
        """
        Row id of the part's series.

        A column that reads back as ``NULL`` is reported as the nil id.

        :returns: The series id, the nil id when none is set.
        :rtype: bytes
        """

        if self._stored_series_id is DefaultStoredValue:
            series_id = self._table.select('series_id', id=self._db_id)[0][0]

            # None is not NIL: a column that reads back as None means
            # "not set", which is the nil id.
            if series_id is None:
                series_id = NIL_ID

            self._stored_series_id = series_id

        return self._stored_series_id

    @series_id.setter
    @_check_types.do
    def series_id(self, value: bytes) -> None:
        """
        Set the series id, write it to the database and notify the callbacks.

        :param value: Row id in ``series``.
        :type value: bytes
        """

        self._stored_series_id = value
        self._stored_series = DefaultStoredValue

        self._table.update(self._db_id, series_id=value)
        self._populate('series_id')


class SeriesControl(_prop_ctrls.Category):
    """
    Property category that picks a part's series and edits its description.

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

        super().__init__(parent, 'Series')

        self.choices: list[str] = []
        self.db_obj: SeriesMixin | None = None

        self.name_ctrl = _prop_ctrls.ComboBoxProperty(self, 'Name')
        self.desc_ctrl = _prop_ctrls.LongStringProperty(self, 'Description')
        self.mfg_ctrl = _prop_ctrls.StringProperty(self, 'Manufacturer', read_only=True)

        self.addWidget(self.name_ctrl)
        self.addWidget(self.desc_ctrl)
        self.addWidget(self.mfg_ctrl)

        self.name_ctrl.propertyChanged.connect(self._on_name)
        self.desc_ctrl.propertyChanged.connect(self._on_desc)

    @_check_types.do
    def set_obj(self, db_obj: SeriesMixin | None) -> None:
        """
        Show the series of a row.

        The name choices are the series of the current series' manufacturer. With no
        row, or a part with no series, the controls are emptied and disabled: there is
        no manufacturer to list names for, and editing would change the shared
        "No Series" row.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`SeriesMixin` | None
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
            if db_obj.series_id == NIL_ID:
                # Nothing set for this part (it points at the "No Series"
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

            series = db_obj.series
            manufacturer = series.manufacturer

            if manufacturer is None:
                self.choices = []
                mfg_name = ''
            else:
                db_obj.table.execute('SELECT name FROM series WHERE mfg_id=?;', (manufacturer.db_id,))

                rows = db_obj.table.fetchall()

                self.choices = sorted([row[0] for row in rows])
                mfg_name = manufacturer.name

            self.name_ctrl.SetItems(self.choices)
            self.name_ctrl.SetValue(series.name)
            self.mfg_ctrl.SetValue(mfg_name)
            self.desc_ctrl.SetValue(series.description)

            self.name_ctrl.setEnabled(True)
            self.mfg_ctrl.setEnabled(True)
            self.desc_ctrl.setEnabled(True)

    @_check_types.do
    def _on_name(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Assign the series with the chosen name to the row.

        The name is looked up among the series of the current series' manufacturer. A
        new name is added to the table for that manufacturer, with an empty
        description.

        :param evt: Property change event carrying the name.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        name = evt.GetValue()
        mfg_id = self.db_obj.series.mfg_id

        self.db_obj.table.execute(f'SELECT id, description FROM series WHERE name="{name}" AND mfg_id=?;',
                                  (mfg_id,))
        rows = self.db_obj.table.fetchall()

        if rows:
            db_id, desc = rows[0]
        else:
            db_obj = self.db_obj.table.db.series_table.insert(name, mfg_id, '')
            db_id = db_obj.db_id
            desc = ''

            self.choices.append(name)
            self.choices.sort()

            self.name_ctrl.SetItems(self.choices)
            self.name_ctrl.SetValue(name)

        self.desc_ctrl.SetValue(desc)

        self.db_obj.series_id = db_id

    @_check_types.do
    def _on_desc(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Store a new description on the row's series.

        The description belongs to the ``series`` row, so it changes for every part of
        that series.

        :param evt: Property change event carrying the description.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        desc = evt.GetValue()
        self.db_obj.series.description = desc
