# © 2025-2026 Kevin G. Schlosser

"""Prompt for a catalog part's length/width/height when the catalog
data leaves one or more of them at 0.0.

A 0.0 dimension isn't just a display quirk -- ``objects.objects_3d.*``
placeholder geometry (and, for a terminal with no model yet, the
initial floating-preview box) scales its VBO directly off these three
values, so a 0.0 collapses that axis to nothing and the object is
effectively invisible until (if ever) a real 3D model replaces the
placeholder. :func:`ensure_dimensions` is meant to be called from every
``start_add`` classmethod right after the user picks a catalog part,
before any project row gets created for it.
"""

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtCore, QtGui, QtWidgets

from . import dialog_base as _dialog_base
from ... import check_types as _check_types
from ...database.global_db import terminal as _global_terminal
from ...database.global_db.mixins import resource as _resource


if TYPE_CHECKING:
    from ... import ui as _ui
    from ...database.global_db import cad as _global_cad
    from ...database.global_db import datasheet as _global_datasheet
    from ...database.global_db.mixins import dimension as _dimension


@_check_types.do
def _open_local_path(path: str) -> None:
    """
    Open a local file with the OS default handler.

    :param path: Path of the file.
    :type path: str
    """

    QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))


@_check_types.do
def _open_resource(part: "_resource.ResourceMixin", resource_id: bytes | None,
                   table: _Union["_global_datasheet.DatasheetsTable", "_global_cad.CADsTable"]) -> None:
    """
    Open a part's linked datasheet or CAD file with the OS default handler.

    The file is downloaded first if it is linked in the catalog but not yet cached
    locally. Nothing happens when the part has no linked file.

    :param part: The catalog part the file belongs to.
    :type part: :class:`~harness_designer.database.global_db.mixins.resource.ResourceMixin`

    :param resource_id: Database id of the file's row, or ``None``.
    :type resource_id: bytes | None

    :param table: Table that holds the row.
    :type table: :class:`~harness_designer.database.global_db.datasheet.DatasheetsTable` |
                 :class:`~harness_designer.database.global_db.cad.CADsTable`
    """

    if resource_id is None:
        return

    resource = table[resource_id]

    path = resource.data_path
    if path is not None:
        _open_local_path(path)
        return

    @_check_types.do
    def _on_loaded(*_args, **_kwargs) -> None:
        """
        Open the file once it has been downloaded.

        :param _args: Arguments sent by the loader, not used.
        :type _args: Any

        :param _kwargs: Keyword arguments sent by the loader, not used.
        :type _kwargs: Any
        """

        loaded_path = resource.data_path
        if loaded_path is not None:
            _open_local_path(loaded_path)

    resource.load(part.manufacturer.name, part.part_number, _on_loaded)


class _DimensionField(QtWidgets.QLineEdit):
    """
    A plain numeric text entry for one length, width or height field.

    A ``QDoubleSpinBox`` (used everywhere else in the app for a dimension) always
    displays a real, already committed numeric value -- there is no way for it to
    sit genuinely empty. This dialog needs exactly that: a *suggested*
    (unconfirmed, parsed from text) value has to be visibly different from one the
    user actually entered, and a plain ``QLineEdit`` with native placeholder text
    is the direct way to get that -- ghosted, not counted as "entered", until the
    user types over it or explicitly accepts it.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Create the field with a validator for non-negative numbers.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget
        """

        super().__init__(parent)
        self.setValidator(QtGui.QDoubleValidator(0.0, 999999.0, 6, self))

    @_check_types.do
    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        """
        Let the right arrow key accept the suggested value.

        With the field still empty, the right arrow key enters whatever is showing as
        the placeholder and moves on to the next field -- the same "accept the
        suggestion" gesture a browser address bar autocomplete uses, extended to also
        advance focus the way pressing Tab would. Other keys behave as usual.

        :param event: The key event.
        :type event: QtGui.QKeyEvent
        """

        if (
            event.key() == QtCore.Qt.Key.Key_Right and
            not self.text() and self.placeholderText()
        ):
            self.setText(self.placeholderText())
            self.focusNextChild()
            return

        super().keyPressEvent(event)

    @_check_types.do
    def value(self) -> float | None:
        """
        Get the value that has been entered.

        :returns: The number, or ``None`` when the field is empty or not a valid number.
                  A shown placeholder never counts.
        :rtype: float | None
        """

        text = self.text().strip()
        if not text:
            return None

        try:
            return float(text)
        except ValueError:
            return None


class DimensionsDialog(_dialog_base.BaseDialog):
    """
    Modal length, width and height entry for one catalog part.

    See the module docstring.

    Public attributes:

    * length_field: Entry for the length, in mm.
    * width_field: Entry for the width, in mm.
    * height_field: Entry for the height, in mm.
    """

    @_check_types.do
    def __init__(
        self, parent: "_ui.MainFrame", part: "_dimension.DimensionMixin", part_number: str,
        suggested: dict | None = None
    ):
        """
        Build the three fields and the datasheet and CAD buttons.

        A field whose dimension is already above 0.0 is filled with it, one that only
        has a suggested value shows it as a placeholder, and one with neither is empty.
        OK is enabled only when every field has a value above 0.0.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`

        :param part: The catalog part.
        :type part: :class:`~harness_designer.database.global_db.mixins.dimension.DimensionMixin`

        :param part_number: Part number shown to the user.
        :type part_number: str

        :param suggested: Guessed values by ``'length'``, ``'width'`` and ``'height'``.
        :type suggested: dict | None
        """

        super().__init__(parent, title=f'Missing Dimensions -- {part_number}', size=(380, 260))

        suggested = suggested or {}

        layout = QtWidgets.QVBoxLayout(self.panel)

        message = (
            f'{part_number!r} is missing one or more physical dimensions in '
            f'the catalog. Enter its real length, width, and height before '
            f'adding it to the project.')

        if suggested:
            message += (
                ' A value parsed from the part\'s own catalog description '
                'is shown as a placeholder in the field(s) below -- press '
                'the Right arrow key with the field empty to accept it, or '
                'type a real value instead.')

        label = QtWidgets.QLabel(message, self.panel)
        label.setWordWrap(True)
        layout.addWidget(label)

        form = QtWidgets.QFormLayout()

        self.length_field = _DimensionField(self.panel)
        self.width_field = _DimensionField(self.panel)
        self.height_field = _DimensionField(self.panel)

        # A field already covered by a trusted estimate (see
        # ensure_dimensions -- applied to *part* before this dialog is
        # ever constructed) shows that real, already-committed value;
        # one *suggested* (unconfirmed) instead shows it as a
        # placeholder only; one with neither starts genuinely empty.
        for name, field, current in (
            ('length', self.length_field, part.length),
            ('width', self.width_field, part.width),
            ('height', self.height_field, part.height),
        ):
            if current > 0.0:
                field.setText(f'{current:g}')
            elif name in suggested:
                field.setPlaceholderText(f'{suggested[name]:g}')

            field.textChanged.connect(self._update_ok_enabled)

        form.addRow('Length (mm):', self.length_field)
        form.addRow('Width (mm):', self.width_field)
        form.addRow('Height (mm):', self.height_field)

        layout.addLayout(form)

        # Reference material for filling in the fields above -- disabled
        # outright when this part has no linked row in the catalog at
        # all (nothing to open), regardless of whether it's been
        # downloaded/cached to a local file yet.
        resource_row = QtWidgets.QHBoxLayout()

        has_resources = isinstance(part, _resource.ResourceMixin)

        datasheet_btn = QtWidgets.QPushButton('Open Datasheet', self.panel)
        datasheet_btn.setEnabled(has_resources and part.datasheet_id is not None)
        datasheet_btn.clicked.connect(lambda: _open_resource(
            part, part.datasheet_id, part.table.db.datasheets_table))
        resource_row.addWidget(datasheet_btn)

        cad_btn = QtWidgets.QPushButton('Open CAD', self.panel)
        cad_btn.setEnabled(has_resources and part.cad_id is not None)
        cad_btn.clicked.connect(lambda: _open_resource(
            part, part.cad_id, part.table.db.cads_table))
        resource_row.addWidget(cad_btn)

        layout.addLayout(resource_row)
        layout.addStretch(1)

        # OK stays disabled (Cancel is always available -- BaseDialog
        # never disables it) until every field actually holds an
        # entered, non-zero value -- a still-shown placeholder must
        # not silently count as "entered".
        self._ok_button = self.button_box.button(
            QtWidgets.QDialogButtonBox.StandardButton.Ok)
        self._update_ok_enabled()

    @_check_types.do
    def _update_ok_enabled(self, *_args) -> None:
        """
        Enable OK only when every field has a value above 0.0.

        :param _args: Text sent by the signal, not used.
        :type _args: str
        """

        valid = all(
            field.value() is not None and field.value() > 0.0
            for field in (self.length_field, self.width_field, self.height_field))

        self._ok_button.setEnabled(valid)


@_check_types.do
def ensure_dimensions(
    mainframe: "_ui.MainFrame", part: "_dimension.DimensionMixin", part_number: str,
    estimates: dict | None = None, suggested: dict | None = None
) -> bool:
    """
    Prompt for length, width and height if a part has any at 0.0.

    *estimates* (optional ``{'length'|'width'|'height': value}``, e.g. from
    ``handlers.terminal_handler.estimate_dimensions``) is applied first, silently,
    to whichever of those fields is currently 0.0 -- if that alone clears every
    dimension AND *suggested* is empty, the dialog never opens at all.

    *suggested* (same shape) is never applied silently, no matter what -- it is a
    guess (e.g. a value parsed out of free-text catalog description text), not a
    value already trusted in the catalog like *estimates* is. Its presence forces
    the dialog open even if *estimates* alone already cleared every dimension,
    showing the guessed field(s) as a placeholder the user still has to look at and
    either accept (Right arrow) or type over -- responsibility for what actually
    lands in the catalog stays with the user, regardless of how the guess was
    arrived at.

    Values are written straight to *part*'s own catalog row (see
    ``DimensionMixin``'s own setters) -- fixing a part here fixes it for every
    future placement, not just this one, and for every view (3D, schematic,
    pegboard) that reads the same part.

    When a suggested width is confirmed for a terminal that has no blade size, the
    width is also recorded as its blade size.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.MainFrame`

    :param part: The catalog part to check.
    :type part: :class:`~harness_designer.database.global_db.mixins.dimension.DimensionMixin`

    :param part_number: Part number shown to the user.
    :type part_number: str

    :param estimates: Trusted estimates for missing dimensions.
    :type estimates: dict | None

    :param suggested: Guessed values the user has to confirm.
    :type suggested: dict | None

    :returns: ``True`` to proceed with adding *part* (nothing was missing and there
              was nothing to confirm, or the user filled in or confirmed the rest);
              ``False`` if the user cancelled, in which case the caller should
              abort its own add flow the same way it would a cancelled part search
              dialog.
    :rtype: bool
    """

    if estimates:
        if 'length' in estimates and part.length <= 0.0:
            part.length = estimates['length']
        if 'width' in estimates and part.width <= 0.0:
            part.width = estimates['width']
        if 'height' in estimates and part.height <= 0.0:
            part.height = estimates['height']

    if not suggested and part.length > 0.0 and part.width > 0.0 and part.height > 0.0:
        return True

    dlg = DimensionsDialog(mainframe, part, part_number, suggested)
    try:
        accepted = dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted

        if accepted:
            # The OK button only enables once every field holds a real
            # entered value (see DimensionsDialog._update_ok_enabled),
            # so these are never None/0.0 here.
            part.length = dlg.length_field.value()
            part.width = dlg.width_field.value()
            part.height = dlg.height_field.value()

            # Now a user-confirmed value, not a guess -- fold it back
            # into blade_size (same width == height == blade_size
            # convention estimate_dimensions itself reads elsewhere)
            # if this part never had one recorded at all.
            if (
                suggested and 'width' in suggested and
                isinstance(part, _global_terminal.Terminal) and
                part.blade_size <= 0.0
            ):
                part.blade_size = part.width

        return accepted
    finally:
        dlg.deleteLater()
