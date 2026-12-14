# © 2025-2026 Kevin G. Schlosser

"""
PegboardSnapButton — QToolButton that toggles Peg Board Editor grid
snapping and edits the manual snap-spacing override through a popup.

Left-clicking the button toggles snap-to-grid on/off; the state is shown
by a checked/unchecked checkbox composited onto the icon's bottom-right
corner -- the exact same convention
:class:`harness_designer.ui.toolbar.snap_angle_button.SnapAngleButton` uses
for rotation-drag snapping. Right-clicking opens a popup with an "Auto"
checkbox and a QDoubleSpinBox: while "Auto" is checked the manual override
is cleared (``None``), so
:meth:`harness_designer.gl.canvas_pegboard.canvas.Canvas.snap_to_grid`
keeps using the live grid LOD spacing (``self._grid.grid_spacing``);
unchecking "Auto" (or editing the spin box, which implicitly unchecks it)
commits a fixed spacing value that overrides the LOD spacing instead.

Unlike :class:`SnapAngleButton`'s angle popup, there is no small enumerable
set of legal manual-spacing values to autocomplete against, so this uses a
plain QDoubleSpinBox + a QCheckBox rather than an
:class:`~harness_designer.ui.widgets.autocomplete_combobox.AutoCompleteComboBox`
-- the interaction *shape* (left = toggle, right = adjust the related
setting) is what's mirrored, not the exact popup widgetry.
"""

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets
from ... import check_types as _check_types


class PegboardSnapButton(QtWidgets.QToolButton):
    """
    Toolbar button for peg board grid snapping.

    Left click toggles snapping (shown by a checkbox drawn on the icon); right
    click opens a popup with an "Auto" check box and a spacing spin box. "Auto"
    means no manual override, so the canvas keeps using the live grid spacing.

    Public signals:

    * snapEnabledChanged: Emitted with a ``bool`` when the toggle changes.
    * manualSpacingChanged: Emitted with the manual spacing as a ``float``, or
                            ``None`` for "Auto".
    """

    snapEnabledChanged: QtCore.SignalInstance = QtCore.Signal(bool)
    manualSpacingChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str,
                 checked_icon: QtGui.QIcon, unchecked_icon: QtGui.QIcon):
        """
        Build the button and its popup, snapping off and spacing Auto.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Name shown in the tooltip.
        :type label: str

        :param checked_icon: Icon shown while snapping is on.
        :type checked_icon: :class:`~PySide6.QtGui.QIcon`

        :param unchecked_icon: Icon shown while snapping is off.
        :type unchecked_icon: :class:`~PySide6.QtGui.QIcon`
        """

        super().__init__(parent)

        self._label = label
        self._checked_icon = checked_icon
        self._unchecked_icon = unchecked_icon

        self._enabled_state = False
        self._manual_spacing: float | None = None

        # ── icon on top, spacing text centred below ─────────────────────────
        self.setIconSize(QtCore.QSize(32, 32))
        self.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextUnderIcon)

        self.setFixedHeight(55)
        self.setFixedWidth(72)

        self.setToolTip(f'{label}\nLeft click: enable/disable\n'
                        f'Right click: set manual grid spacing')

        self.clicked.connect(self._on_clicked)

        # ── right-click popup: "Auto" checkbox + manual spacing spin box ───
        self._menu = QtWidgets.QMenu(self)
        widget_action = QtWidgets.QWidgetAction(self._menu)

        self._row = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(self._row)

        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(8)

        self._auto_check = QtWidgets.QCheckBox('Auto')
        self._auto_check.setChecked(True)
        self._auto_check.toggled.connect(self._on_auto_toggled)
        layout.addWidget(self._auto_check)

        self._spin = QtWidgets.QDoubleSpinBox()
        self._spin.setRange(0.01, 9999.99)
        self._spin.setSingleStep(1.0)
        self._spin.setDecimals(2)
        self._spin.setSuffix(' mm')
        self._spin.setFixedWidth(90)
        self._spin.setKeyboardTracking(True)  # emit while the user types
        self._spin.setValue(10.0)
        self._spin.setEnabled(False)
        self._spin.valueChanged.connect(self._on_spin_changed)
        layout.addWidget(self._spin)

        widget_action.setDefaultWidget(self._row)
        self._menu.addAction(widget_action)

        self._refresh_icon()
        self._refresh_text()

    # ── public API ─────────────────────────────────────────────────────────

    @_check_types.do
    def GetManualSpacing(self) -> float | None:
        """
        Return the manual spacing override.

        :returns: Spacing in millimetres, or ``None`` for "Auto".
        :rtype: float | None
        """

        return self._manual_spacing

    @_check_types.do
    def SetManualSpacing(self, value: float | None) -> None:
        """
        Set the manual spacing without emitting a signal.

        :param value: Spacing in millimetres, or ``None`` for "Auto".
        :type value: float | None
        """

        self._manual_spacing = None if value is None else float(value)

        with QtCore.QSignalBlocker(self._auto_check), QtCore.QSignalBlocker(self._spin):
            self._auto_check.setChecked(self._manual_spacing is None)
            self._spin.setEnabled(self._manual_spacing is not None)

            if self._manual_spacing is not None:
                self._spin.setValue(self._manual_spacing)

        self._refresh_text()

    @_check_types.do
    def IsSnapEnabled(self) -> bool:
        """
        Tell whether grid snapping is on.

        :returns: ``True`` if on.
        :rtype: bool
        """

        return self._enabled_state

    @_check_types.do
    def SetSnapEnabled(self, enabled: bool) -> None:
        """
        Set the toggle state without emitting a signal.

        :param enabled: ``True`` to show snapping as on.
        :type enabled: bool
        """

        self._enabled_state = bool(enabled)
        self._refresh_icon()

    # ── internals ──────────────────────────────────────────────────────────

    @_check_types.do
    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Open the popup on a right click.

        Other buttons are handled by ``QToolButton``.

        :param event: Mouse press event.
        :type event: :class:`~PySide6.QtGui.QMouseEvent`
        """

        if event.button() == QtCore.Qt.MouseButton.RightButton:
            self._menu.exec(self.mapToGlobal(self.rect().bottomLeft()))
            event.accept()
            return

        super().mousePressEvent(event)

    @_check_types.do
    def _on_clicked(self, _: bool = False) -> None:
        """
        Toggle snapping and emit ``snapEnabledChanged``.

        :param _: Checked state from the ``clicked`` signal; not used.
        :type _: bool
        """

        self._enabled_state = not self._enabled_state
        self._refresh_icon()
        self.snapEnabledChanged.emit(self._enabled_state)

    @_check_types.do
    def _refresh_icon(self) -> None:
        """
        Show the checked or unchecked icon to match the state.
        """

        self.setIcon(self._checked_icon if self._enabled_state
                     else self._unchecked_icon)

    @_check_types.do
    def _refresh_text(self) -> None:
        """
        Show the spacing, or ``Auto``, under the icon.
        """

        if self._manual_spacing is None:
            self.setText('Auto')
        else:
            self.setText(f'{self._manual_spacing:g}')

    @_check_types.do
    def _on_auto_toggled(self, checked: bool) -> None:
        """
        Switch between automatic and manual spacing.

        :param checked: ``True`` when "Auto" is checked.
        :type checked: bool
        """

        self._spin.setEnabled(not checked)

        new_value = None if checked else self._spin.value()
        changed = new_value != self._manual_spacing
        self._manual_spacing = new_value

        self._refresh_text()

        if changed:
            self.manualSpacingChanged.emit(new_value)

    @_check_types.do
    def _on_spin_changed(self, value: float) -> None:
        """
        Commit a new manual spacing.

        Nothing happens while "Auto" is checked.

        :param value: Spin box value.
        :type value: float
        """

        if self._auto_check.isChecked():
            return

        changed = value != self._manual_spacing
        self._manual_spacing = value

        self._refresh_text()

        if changed:
            self.manualSpacingChanged.emit(value)
