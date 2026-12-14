# © 2025-2026 Kevin G. Schlosser

"""
SnapAngleButton — QToolButton that toggles rotation-drag snapping and edits
the snap angle through a popup AutoCompleteComboBox.

Left-clicking the button toggles snapping on/off; the state is shown by a
checked/unchecked checkbox composited onto the icon's bottom-right corner
(the same convention the view toolbar uses). Right-clicking opens a popup
with the autocomplete combo listing every valid snap angle — a valid angle
has at most 2 decimal places and divides the 360 degree range evenly, which
makes the set fully enumerable (the divisors of 36000 in hundredths). Typed
entries autocomplete inline and are coerced to the nearest valid value on
commit, so an illegal angle can never be selected.
"""

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from ..widgets import autocomplete_combobox as _acb
from ... import check_types as _check_types


@_check_types.do
def valid_snap_angles(max_angle: float = 180.0) -> list[float]:
    """
    Return every legal snap angle up to a maximum, ascending.

    A legal angle has at most 2 decimal places and divides 360 degrees evenly,
    that is, its value in hundredths is a divisor of 36000.

    :param max_angle: Largest angle to include, in degrees.
    :type max_angle: float

    :returns: The angles in degrees.
    :rtype: list[float]
    """

    limit = int(round(max_angle * 100.0))

    return [d / 100.0 for d in range(1, limit + 1) if 36000 % d == 0]


@_check_types.do
def _format_angle(value: float) -> str:
    """
    Format a snap angle without trailing zeros (15, 22.5, 0.05).

    :param value: Angle in degrees.
    :type value: float

    :returns: The text.
    :rtype: str
    """

    return f'{value:g}'


class SnapAngleButton(QtWidgets.QToolButton):
    """
    Toolbar button for rotation drag snapping.

    It shows the snap angle under the icon. Left click toggles snapping (shown
    by a checkbox drawn on the icon); right click opens a popup with an auto
    completing combo box of the legal angles.

    Public signals:

    * snapEnabledChanged: Emitted with a ``bool`` when the toggle changes.
    * snapAngleChanged: Emitted with the ``float`` angle when a new one is
                        committed.
    """

    snapEnabledChanged: QtCore.SignalInstance = QtCore.Signal(bool)
    snapAngleChanged: QtCore.SignalInstance = QtCore.Signal(float)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str,
                 checked_icon: QtGui.QIcon, unchecked_icon: QtGui.QIcon):
        """
        Build the button and its popup, snapping off.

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

        self._angles = valid_snap_angles()
        self._value = self._angles[0]
        self._enabled_state = False

        # ── icon on top, angle text centred below ──────────────────────────
        self.setIconSize(QtCore.QSize(32, 32))
        self.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextUnderIcon)

        self.setFixedHeight(55)
        self.setFixedWidth(72)

        self.setToolTip(f'{label}\nLeft click: enable/disable\n'
                        f'Right click: set snap angle')

        self.clicked.connect(self._on_clicked)

        # ── right-click popup with the autocomplete combo ──────────────────
        self._menu = QtWidgets.QMenu(self)
        widget_action = QtWidgets.QWidgetAction(self._menu)

        self._row = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(self._row)

        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(8)

        self._combo = _acb.AutoCompleteComboBox(
            choices=[_format_angle(v) for v in self._angles])
        self._combo.setFixedWidth(95)
        self._combo.activated.connect(self._on_combo_committed)
        self._combo.lineEdit().editingFinished.connect(self._on_combo_committed)
        layout.addWidget(self._combo)

        widget_action.setDefaultWidget(self._row)
        self._menu.addAction(widget_action)

        self._refresh_icon()
        self._refresh_text()

    # ── public API ─────────────────────────────────────────────────────────

    @_check_types.do
    def GetValue(self) -> float:
        """
        Return the snap angle.

        :returns: Angle in degrees.
        :rtype: float
        """

        return self._value

    @_check_types.do
    def SetValue(self, value: float) -> None:
        """
        Set the snap angle without emitting a signal.

        The value is coerced to the nearest legal angle.

        :param value: Angle in degrees.
        :type value: float
        """

        self._value = self._nearest_valid(value)

        with QtCore.QSignalBlocker(self._combo):
            self._combo.SetValue(_format_angle(self._value))

        self._refresh_text()

    @_check_types.do
    def IsSnapEnabled(self) -> bool:
        """
        Tell whether rotation snapping is on.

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
    def _nearest_valid(self, value: float | int | str | None) -> float:
        """
        Coerce a value to the closest legal snap angle.

        :param value: Number or numeric text.
        :type value: float | int | str | None

        :returns: The legal angle, or the current one if *value* is not a number.
        :rtype: float
        """

        try:
            v = float(value)
        except (TypeError, ValueError):
            return self._value

        return min(self._angles, key=lambda a: abs(a - v))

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
        Show the current angle under the icon.
        """

        self.setText(f'{_format_angle(self._value)}°')

    @_check_types.do
    def _on_combo_committed(self, *_) -> None:
        """
        Take the angle entered in the combo box.

        The coerced value is written back into the box and ``snapAngleChanged`` is
        emitted if it differs from the current one.

        :param _: Arguments of the signal that fired; not used.
        """

        new_value = self._nearest_valid(self._combo.GetValue())

        changed = new_value != self._value
        self._value = new_value

        # reflect the (possibly coerced) value back into the combo
        with QtCore.QSignalBlocker(self._combo):
            self._combo.SetValue(_format_angle(self._value))

        self._refresh_text()

        if changed:
            self.snapAngleChanged.emit(self._value)
