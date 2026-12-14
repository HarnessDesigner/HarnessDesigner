# © 2025-2026 Kevin G. Schlosser

"""
A check box with three states (empty, checked and X) and its labelled form.
"""

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui
from ... import check_types as _check_types


# ---------------------------------------------------------------------------
# Non-colour constants
# ---------------------------------------------------------------------------
BOX_SIZE = 20
RADIUS = 5


@_check_types.do
def _palette() -> dict:
    """
    Build the check box colours from the application palette.

    The widget then matches the system theme (light, dark, high contrast). The
    ``QPalette`` roles used are:

    * Base: Input widget background.
    * Text: Foreground text colour.
    * Highlight: Selection colour, used for the checked border and fill.
    * HighlightedText: Text on top of Highlight, used for the mark.
    * Mid: Idle border.
    * Shadow: Hover border.
    * BrightText: Used as the X colour when it is reddish, otherwise a fixed red is
                  used.

    :returns: Colours keyed by use, plus the ``radius`` and ``box_size`` values.
    :rtype: dict
    """

    qp: QtGui.QPalette = QtWidgets.QApplication.palette()

    base = qp.color(QtGui.QPalette.ColorRole.Base)
    text = qp.color(QtGui.QPalette.ColorRole.Text)
    highlight = qp.color(QtGui.QPalette.ColorRole.Highlight)
    hi_text = qp.color(QtGui.QPalette.ColorRole.HighlightedText)
    mid = qp.color(QtGui.QPalette.ColorRole.Mid)
    shadow = qp.color(QtGui.QPalette.ColorRole.Shadow)
    bright_text = qp.color(QtGui.QPalette.ColorRole.BrightText)

    # X colour: use BrightText if it looks reddish, else a fixed red that
    # still reads clearly on any theme.
    x_color = (
        bright_text
        if bright_text.red() > 180 and bright_text.green() < 120
        else QtGui.QColor("#ef4444")
    )

    return {
        "border_idle":    mid,
        "border_hover":   shadow,
        "border_checked": highlight,
        "border_x":       x_color,
        "fill_empty":     base,
        "fill_checked":   highlight,
        "fill_x":         x_color,
        "mark_color":     hi_text,
        "label_color":    text,
        "radius":         RADIUS,
        "box_size":       BOX_SIZE,
    }


class _TriStateCheckBox(QtWidgets.QWidget):
    """
    A box that cycles empty, checked, X and back to empty on each click.

    The state is held as 0 (X), 1 (checked) or 2 (empty).

    Public attributes:

    * stateChanged: Signal carrying ``True`` (checked), ``False`` (X) or ``None``
                    (empty) whenever the state changes.
    * STATE_NAMES: Readable name of each state.
    * animProgress: Qt property driving the mark's appearing animation.
    """

    stateChanged: QtCore.SignalInstance = QtCore.Signal(object)

    # Human-readable names for each state
    STATE_NAMES = {0: "x", 1: "checked", 2: "empty"}

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Create the box in the empty state with its mark animation.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        super().__init__(parent)

        # 0=x, 1=check, 2=empty
        self._state = 2
        self._hovered = False

        # suppress ring on click focus
        self._focus_from_mouse = False

        # 0→1 used for draw scale pop
        self._anim_progress = 0.0

        # Animation for the mark appearing
        self._anim = QtCore.QPropertyAnimation(self, b"animProgress", self)
        self._anim.setDuration(120)
        self._anim.setEasingCurve(QtCore.QEasingCurve.Type.OutBack)

        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.TabFocus)
        self._update_size_hint()

    # ------------------------------------------------------------------
    # Qt property for animation
    # ------------------------------------------------------------------
    @_check_types.do
    def _get_anim_progress(self) -> float:
        """
        Getter of the ``animProgress`` property.

        :returns: Animation progress, 0 to about 1.
        :rtype: float
        """

        return self._anim_progress

    @_check_types.do
    def _set_anim_progress(self, v: float) -> None:
        """
        Setter of the ``animProgress`` property; repaints the box.

        :param v: Animation progress.
        :type v: float
        """

        self._anim_progress = v
        self.update()

    animProgress = QtCore.Property(float, _get_anim_progress, _set_anim_progress)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    @property
    @_check_types.do
    def state(self) -> int:
        """
        The raw state number.

        :returns: 0 (X), 1 (checked) or 2 (empty).
        :rtype: int
        """

        return self._state

    @_check_types.do
    def setState(self, state: bool | int | None) -> None:
        """
        Set the state from code.

        ``None`` gives the empty state. Any other value is taken as a truth value:
        true is checked and false is X. ``stateChanged`` is emitted if the state
        changes.

        :param state: The new state.
        :type state: bool | int | None
        """

        if state is None:
            state = 2
        else:
            state = int(bool(state))

        if state == self._state:
            return

        self._state = state
        self._play_anim()
        self.stateChanged.emit(self.getState())
        self.update()

    @_check_types.do
    def getState(self) -> bool | None:
        """
        The state as a value.

        :returns: ``True`` for checked, ``False`` for X, ``None`` for empty.
        :rtype: bool | None
        """

        if self._state == 2:
            return None

        return bool(self._state)

    @_check_types.do
    def stateName(self) -> str:
        """
        The readable name of the state.

        :returns: ``"x"``, ``"checked"`` or ``"empty"``.
        :rtype: str
        """

        return self.STATE_NAMES[self._state]

    # ------------------------------------------------------------------
    # Size
    # ------------------------------------------------------------------
    @_check_types.do
    def _update_size_hint(self) -> None:
        """
        Set the minimum size from the box size and the label font height.
        """

        w = BOX_SIZE
        h = max(BOX_SIZE, self._label_font_height()) + 4
        self.setMinimumSize(w, h)

    @_check_types.do
    def sizeHint(self) -> QtCore.QSize:
        """
        The size the widget asks its layout for.

        :returns: The minimum size.
        :rtype: :class:`~PySide6.QtCore.QSize`
        """

        self._update_size_hint()
        return self.minimumSize()

    # ------------------------------------------------------------------
    # Interaction
    # ------------------------------------------------------------------
    @_check_types.do
    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Advance the state on a left click.

        :param event: The mouse event.
        :type event: :class:`~PySide6.QtGui.QMouseEvent`
        """

        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._focus_from_mouse = True
            self._cycle()

    @_check_types.do
    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        """
        Advance the state on Space or Enter.

        :param event: The key event.
        :type event: :class:`~PySide6.QtGui.QKeyEvent`
        """

        if event.key() in (
            QtCore.Qt.Key.Key_Space,
            QtCore.Qt.Key.Key_Return,
            QtCore.Qt.Key.Key_Enter
        ):
            self._focus_from_mouse = False
            self._cycle()
        else:
            super().keyPressEvent(event)

    @_check_types.do
    def focusInEvent(self, event: QtGui.QFocusEvent) -> None:
        """
        Note how focus arrived; the focus ring is shown only for keyboard focus.

        :param event: The focus event.
        :type event: :class:`~PySide6.QtGui.QFocusEvent`
        """

        # Tab/Shift-Tab → show ring; mouse click → suppress ring
        if event.reason() == QtCore.Qt.FocusReason.MouseFocusReason:
            self._focus_from_mouse = True
        else:
            self._focus_from_mouse = False

        super().focusInEvent(event)
        self.update()

    @_check_types.do
    def enterEvent(self, event: QtGui.QEnterEvent) -> None:
        """
        Mark the box as hovered and repaint.

        :param event: The enter event.
        :type event: :class:`~PySide6.QtGui.QEnterEvent`
        """

        self._hovered = True
        self.update()

    @_check_types.do
    def leaveEvent(self, event: QtCore.QEvent) -> None:
        """
        Clear the hovered mark and repaint.

        :param event: The leave event.
        :type event: :class:`~PySide6.QtCore.QEvent`
        """

        self._hovered = False
        self.update()

    @_check_types.do
    def _cycle(self) -> None:
        """
        Go to the next state and emit ``stateChanged``.
        """

        self._state = (self._state + 1) % 3
        self._play_anim()
        self.stateChanged.emit(self.getState())
        self.update()

    @_check_types.do
    def _play_anim(self) -> None:
        """
        Restart the animation of the mark appearing.
        """

        self._anim.stop()
        self._anim_progress = 0.0
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------
    @_check_types.do
    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        """
        Draw the box, the keyboard focus ring and the mark.

        :param event: The paint event.
        :type event: :class:`~PySide6.QtGui.QPaintEvent`
        """

        pal = _palette()  # fresh from QApplication each paint
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        box = pal["box_size"]
        r = pal["radius"]
        rect = QtCore.QRect(0, (self.height() - box) // 2, box, box)

        # --- choose colours by state ---
        if self._state == 1:
            border_col = pal["border_checked"]
            fill_col = pal["fill_checked"]
        elif self._state == 0:
            border_col = pal["border_x"]
            fill_col = pal["fill_x"]
        else:
            border_col = pal["border_hover"] if self._hovered else pal[
                "border_idle"]
            fill_col = pal["fill_empty"]

        # --- box ---
        p.setPen(QtGui.QPen(border_col, 2))
        p.setBrush(QtGui.QBrush(fill_col))
        p.drawRoundedRect(rect, r, r)

        # --- focus ring (keyboard only) ---
        if self.hasFocus() and not self._focus_from_mouse:
            focus_pen = QtGui.QPen(pal["border_checked"], 2, QtCore.Qt.PenStyle.DotLine)
            p.setPen(focus_pen)
            p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect.adjusted(-2, -2, 2, 2), r + 2, r + 2)

        # --- mark (scaled by anim) ---
        if self._state != 0:
            scale = max(0.0, min(1.0, self._anim_progress))
            cx = rect.center().x()
            cy = rect.center().y()
            p.save()
            p.translate(cx, cy)
            p.scale(scale, scale)
            p.translate(-cx, -cy)
            self._draw_mark(p, rect, pal)
            p.restore()

    @_check_types.do
    def _draw_mark(self, p: QtGui.QPainter, rect: QtCore.QRect, pal: dict) -> None:
        """
        Draw the check mark or the X inside the box.

        :param p: Painter to draw with.
        :type p: :class:`~PySide6.QtGui.QPainter`

        :param rect: Rectangle of the box.
        :type rect: :class:`~PySide6.QtCore.QRect`

        :param pal: Colours from :func:`_palette`.
        :type pal: dict
        """

        pen = QtGui.QPen(
            pal["mark_color"], 2.2,
            QtCore.Qt.PenStyle.SolidLine,
            QtCore.Qt.PenCapStyle.RoundCap,
            QtCore.Qt.PenJoinStyle.RoundJoin,
        )
        p.setPen(pen)
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)

        m = rect.adjusted(4, 4, -4, -4)

        if self._state == 1:  # ✓ checkmark
            path = QtGui.QPainterPath()
            path.moveTo(m.left(), m.top() + m.height() * 0.5)
            path.lineTo(m.left() + m.width() * 0.38, m.bottom())
            path.lineTo(m.right(), m.top())
            p.drawPath(path)

        elif self._state == 0:  # ✗ X
            p.drawLine(m.topLeft(), m.bottomRight())
            p.drawLine(m.topRight(), m.bottomLeft())

    @staticmethod
    @_check_types.do
    def _label_font() -> QtGui.QFont:
        """
        The font whose height helps size the widget.

        :returns: The default font at 10 points.
        :rtype: :class:`~PySide6.QtGui.QFont`
        """

        f = QtGui.QFont()
        f.setPointSize(10)
        return f

    @_check_types.do
    def _label_font_height(self) -> int:
        """
        The height of the label font.

        :returns: Height in pixels.
        :rtype: int
        """

        return QtGui.QFontMetrics(self._label_font()).height()


class TriStateCheckboxCtrl(QtWidgets.QWidget):
    """
    Label and three-state check box composite widget.

    Public attributes:

    * st: The label.
    * ctrl: The :class:`_TriStateCheckBox`.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None, label: str = ''):
        """
        Create the label and the box side by side.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param label: Text of the label.
        :type label: str
        """

        super().__init__(parent)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.st = QtWidgets.QLabel(label, self)
        self.ctrl = _TriStateCheckBox(self)

        layout.addWidget(self.st, 1)
        layout.addWidget(self.ctrl, 1)

    @_check_types.do
    def SetLabel(self, value: str) -> None:
        """
        Change the label text.

        :param value: The text.
        :type value: str
        """

        self.st.setText(value)

    @_check_types.do
    def GetLabel(self) -> str:
        """
        The label text.

        :returns: The text.
        :rtype: str
        """

        return self.st.text()

    # ------------------------------------------------------------------
    # wx-compatible API
    # ------------------------------------------------------------------
    @_check_types.do
    def Enable(self, flag: bool = True) -> None:
        """
        Enable or disable both the label and the box.

        :param flag: ``True`` to enable, ``False`` to disable.
        :type flag: bool
        """

        self.ctrl.setEnabled(flag)
        self.st.setEnabled(flag)

    @_check_types.do
    def SetToolTip(self, text: str) -> None:
        """
        Set the tooltip on both the label and the box.

        ``SetToolTipString`` is an alias, kept for call site compatibility.

        :param text: Tooltip text.
        :type text: str
        """

        self.ctrl.setToolTip(text)
        self.st.setToolTip(text)

    # kept for call-site compatibility
    SetToolTipString = SetToolTip

    @_check_types.do
    def SetValue(self, value: bool | None) -> None:
        """
        Set the state without emitting the box's signals.

        :param value: ``True`` for checked, ``False`` for X, ``None`` for empty.
        :type value: bool | None
        """

        self.ctrl.blockSignals(True)
        self.ctrl.setState(value)
        self.ctrl.blockSignals(False)

    @_check_types.do
    def GetValue(self) -> bool | None:
        """
        The state of the box.

        :returns: ``True`` for checked, ``False`` for X, ``None`` for empty.
        :rtype: bool | None
        """

        return self.ctrl.getState()

    # Expose the inner checkbox's signals so callers can do
    # ctrl.ctrl.checkStateChanged.connect(handler) or use the
    # convenience property below.
    @property
    @_check_types.do
    def checkStateChanged(self) -> QtCore.SignalInstance:
        """
        The box's ``stateChanged`` signal.

        :returns: The signal of the inner box.
        :rtype: :class:`~PySide6.QtCore.SignalInstance`
        """

        return self.ctrl.stateChanged
