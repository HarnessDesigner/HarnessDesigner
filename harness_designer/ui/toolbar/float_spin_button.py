# © 2025-2026 Kevin G. Schlosser

"""
Toolbar button showing a number that is edited in a drop-down spin box.
"""

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets
from ... import check_types as _check_types


class FloatSpinButton(QtWidgets.QToolButton):
    """
    Toolbar button with an icon and a float value below it.

    Clicking anywhere on the button opens a drop-down ``QDoubleSpinBox``.

    Public signals:

    * valueChanged: Emitted with the new ``float`` on every spin box change.
    """

    valueChanged: QtCore.SignalInstance = QtCore.Signal(float)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str, icon: QtGui.QIcon,
                 min_val: float, max_val: float, step: float = 0.1, decimals: int = 2,
                 suffix: str = ""):
        """
        Build the button and its drop-down spin box.

        The value starts at 0.0 (limited to the spin box range).

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Name shown as the tooltip.
        :type label: str

        :param icon: Icon shown above the value.
        :type icon: :class:`~PySide6.QtGui.QIcon`

        :param min_val: Spin box minimum.
        :type min_val: float

        :param max_val: Spin box maximum.
        :type max_val: float

        :param step: Single step increment.
        :type step: float

        :param decimals: Decimal places shown on the button and in the spin box.
        :type decimals: int

        :param suffix: Unit text, for example ``'mm'`` or ``'%'``.
        :type suffix: str
        """

        super().__init__(parent)

        self._label = label
        self._decimals = decimals
        self._suffix = suffix

        # ── icon on top, value text centred below ─────────────────────────
        self.setIcon(icon)
        self.setIconSize(QtCore.QSize(32, 32))
        self.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextUnderIcon)

        self.setFixedHeight(55)
        self.setFixedWidth(72)

        self.setToolTip(label)
        self.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        self._refresh_text(0.0)

        # ── dropdown menu with spin box ────────────────────────
        menu = QtWidgets.QMenu(self)
        widget_action = QtWidgets.QWidgetAction(menu)

        self._row = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(self._row)

        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(8)

        self._spin = QtWidgets.QDoubleSpinBox()
        self._spin.setRange(min_val, max_val)
        self._spin.setSingleStep(step)
        self._spin.setDecimals(decimals)
        self._spin.setValue(0.0)
        self._spin.setSuffix(suffix)
        self._spin.setFixedWidth(85)
        self._spin.setKeyboardTracking(True)   # emit while the user types
        self._spin.valueChanged.connect(self._on_spin_changed)
        layout.addWidget(self._spin)
        # row.setLayout(layout)

        widget_action.setDefaultWidget(self._row)
        menu.addAction(widget_action)

        self.setMenu(menu)

    @_check_types.do
    def GetValue(self) -> float:
        """
        Return the current value.

        :returns: The spin box value.
        :rtype: float
        """

        return self._spin.value()

    @_check_types.do
    def SetValue(self, v: float) -> None:
        """
        Set the value and button text without emitting ``valueChanged``.

        :param v: New value.
        :type v: float
        """

        with QtCore.QSignalBlocker(self._spin):
            self._spin.setValue(v)  # valueChanged is suppressed
        self._refresh_text(v)  # still update the button label

    # ── internals ─────────────────────────────────────────────────────────

    @_check_types.do
    def _refresh_text(self, value: float) -> None:
        """
        Show a value under the icon.

        Only the number and unit are shown; the icon and tooltip name it.

        :param value: Value to show.
        :type value: float
        """

        # Only the formatted number goes under the icon; the icon/tooltip
        # conveys the label so the button stays compact.
        self.setText(f"{value:.{self._decimals}f}{self._suffix}")

    @_check_types.do
    def _on_spin_changed(self, value: float) -> None:
        """
        Update the button text and emit ``valueChanged``.

        :param value: New spin box value.
        :type value: float
        """

        self._refresh_text(value)
        self.valueChanged.emit(value)
        # QtWidgets.QApplication.processEvents(
        #     QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
        # )
