# © 2025-2026 Kevin G. Schlosser

"""
Editors for a 32 bit line stipple pattern.
"""

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui

from . import checkbox_ctrl as _checkbox_ctrl
from ... import check_types as _check_types


class StippleEditor(QtWidgets.QWidget):
    """
    Row of 32 toggle squares representing a ``uint32`` stipple pattern.

    Square 0 (leftmost) is bit 0 (LSB), the first 1/32 of each tile-length segment
    in the floor shader. The squares are meant to be grouped into four bytes of
    eight for readability.

    Interactions:

    * Left click: Toggle a single square.
    * Left click and drag: Paint a run of squares to the same state as the first
                           square clicked (on to off, or off to on).

    Public attributes:

    * valueChanged: Signal carrying the current ``uint32`` on every change.
    """

    # emits the current uint32 on every change
    valueChanged: QtCore.SignalInstance = QtCore.Signal(int)

    # ── appearance ────────────────────────────────────────────────────────────

    # lit square fill
    _C_ON = QtGui.QColor(45,  45,  45)

    # unlit square fill
    _C_OFF = QtGui.QColor(210, 210, 210)

    # square outline
    _C_BORDER = QtGui.QColor(255,  80,  80)

    # widget background
    _C_BG = QtGui.QColor(28,  28,  28)

    @_check_types.do
    def __init__(self, value: int = 0, parent: QtWidgets.QWidget | None = None):
        """
        Create the editor with a starting pattern.

        :param value: Starting pattern; only the low 32 bits are used.
        :type value: int

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None
        """

        super().__init__(parent)

        self._value = int(value) & 0xFFFFFFFF

        # True = painting ON, False = painting OFF
        self._drag_on = None

    # ── public API ────────────────────────────────────────────────────────────
    @_check_types.do
    def GetValue(self) -> int:
        """
        The current stipple pattern.

        :returns: The pattern as a ``uint32``.
        :rtype: int
        """

        return self._value

    @_check_types.do
    def SetValue(self, v: int) -> None:
        """
        Set the pattern, repainting and emitting ``valueChanged`` if it differs.

        :param v: The new pattern; only the low 32 bits are used.
        :type v: int
        """

        v = int(v) & 0xFFFFFFFF
        if v != self._value:
            self._value = v
            self.update()
            self.valueChanged.emit(self._value)

    # ── geometry ──────────────────────────────────────────────────────────────
    @_check_types.do
    def _rect(self, i: int) -> QtCore.QRect:
        """
        The rectangle of a square, used for painting and hit testing.

        :param i: Bit index of the square.
        :type i: int

        :returns: The rectangle in widget coordinates.
        :rtype: :class:`~PySide6.QtCore.QRect`
        """

        size = self.size()

        w = size.width()
        h = size.height()

        f_steps = w / 32.0
        steps = int(f_steps)
        i_steps = steps * 32

        pad = int((w - i_steps) / 2.0)

        x = pad + (steps * i)
        y = pad

        h -= int(pad * 2)

        return QtCore.QRect(x, y, steps, h)

    @_check_types.do
    def _index_at(self, pt: QtCore.QPoint) -> int:
        """
        Find the square under a point.

        :param pt: Position in widget coordinates.
        :type pt: :class:`~PySide6.QtCore.QPoint`

        :returns: The first bit index whose square holds the point, or ``-1``.
        :rtype: int
        """

        for i in range(32):
            if self._rect(i).contains(pt):
                return i

        return -1

    # ── bit helpers ───────────────────────────────────────────────────────────
    @_check_types.do
    def _bit(self, i: int) -> bool:
        """
        The state of one bit of the pattern.

        :param i: Bit index.
        :type i: int

        :returns: ``True`` when the bit is set.
        :rtype: bool
        """

        return bool(self._value & (1 << i))

    @_check_types.do
    def _set_bit(self, i: int, on: bool) -> None:
        """
        Set or clear one bit, repaint and emit ``valueChanged``.

        :param i: Bit index.
        :type i: int

        :param on: ``True`` to set the bit.
        :type on: bool
        """

        if on:
            self._value |= (1 << i)
        else:
            self._value &= ~(1 << i)
        self._value &= 0xFFFFFFFF
        self.update()
        self.valueChanged.emit(self._value)

    # ── mouse events ──────────────────────────────────────────────────────────
    @_check_types.do
    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Toggle the clicked square and start painting with its new state.

        :param event: The mouse event.
        :type event: :class:`~PySide6.QtGui.QMouseEvent`
        """

        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            i = self._index_at(event.position().toPoint())
            if i >= 0:
                # paint state is the opposite of whatever was clicked
                self._drag_on = not self._bit(i)
                self._set_bit(i, self._drag_on)

    @_check_types.do
    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Paint the square under the pointer while dragging.

        :param event: The mouse event.
        :type event: :class:`~PySide6.QtGui.QMouseEvent`
        """

        if self._drag_on is not None:
            i = self._index_at(event.position().toPoint())
            if i >= 0:
                self._set_bit(i, self._drag_on)

    @_check_types.do
    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Stop painting when the left button is released.

        :param event: The mouse event.
        :type event: :class:`~PySide6.QtGui.QMouseEvent`
        """

        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._drag_on = None

    # ── paint ─────────────────────────────────────────────────────────────────
    @_check_types.do
    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        """
        Draw the 32 squares, dark for set bits and light for clear ones.

        :param event: The paint event.
        :type event: :class:`~PySide6.QtGui.QPaintEvent`
        """

        p = QtGui.QPainter(self)
        pen = QtGui.QPen(self._C_BORDER, 1)

        p.fillRect(self.rect(), self._C_BG)

        for i in range(32):
            r = self._rect(i)
            p.fillRect(r, self._C_ON if self._bit(i) else self._C_OFF)
            p.setPen(pen)
            p.drawRect(r)

        p.end()


class StippleCtrl(QtWidgets.QWidget):
    """
    A stipple pattern editor with a "Shift Odd Lines" check box.

    Public attributes:

    * stipple_ctrl: The :class:`StippleEditor`.
    * offset_ctrl: The check box.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Create the editor and the check box.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        super().__init__(parent)

        sizer = QtWidgets.QVBoxLayout(self)
        sizer.setContentsMargins(0, 0, 0, 0)

        self.stipple_ctrl = StippleEditor(self)
        self.offset_ctrl = _checkbox_ctrl.CheckboxCtrl(
            self, 'Shift Odd Lines:')

        self.offset_ctrl.SetValue(False)

        sizer.addWidget(self.stipple_ctrl, 1)
        sizer.addWidget(self.offset_ctrl)

    @_check_types.do
    def SetValue(self, pattern: int, offset: bool) -> None:
        """
        Set the pattern and the odd line shift.

        :param pattern: The ``uint32`` stipple pattern.
        :type pattern: int

        :param offset: ``True`` to shift odd lines.
        :type offset: bool
        """

        self.stipple_ctrl.SetValue(pattern)
        self.offset_ctrl.SetValue(offset)

    @_check_types.do
    def GetValue(self) -> tuple[int, bool]:
        """
        The pattern and the odd line shift.

        :returns: ``(pattern, shift odd lines)``.
        :rtype: tuple[int, bool]
        """

        return self.stipple_ctrl.GetValue(), self.offset_ctrl.GetValue()



