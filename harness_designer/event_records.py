# © 2025-2026 Kevin G. Schlosser

"""Immutable copies of Qt events, made on the main thread so another thread can read them.

Qt deletes an event as soon as its handler returns, and in Qt 6 a pointer event keeps its position and button state in a
separate heap object, so the event can not be copied as memory (measured 2026-12-08, ``event_copy_check.py``). The handler
reads the few values it needs through the event's own methods (about 7 microseconds for a mouse event), puts them in one of
these tuples and passes that on. A tuple can not change after it is made, so the controlling worker and the main thread can
both hold one without any locking.

Only the values the application uses are copied: add a field here when a handler needs another one.
"""

from typing import NamedTuple

from PySide6 import QtCore
from PySide6 import QtGui

from . import check_types as _check_types


class MouseEvent(NamedTuple):
    """A mouse press, release, double click or move.

    ``x`` and ``y`` are the position in the widget, rounded to whole pixels (``QPointF.toPoint``). ``button`` is the button
    that changed (``NoButton`` for a move); ``buttons`` is every button held.
    """

    type: QtCore.QEvent.Type
    button: QtCore.Qt.MouseButton
    buttons: QtCore.Qt.MouseButton
    x: int
    y: int


class WheelEvent(NamedTuple):
    """A mouse wheel turn, with everything a listener needs to send it on to another widget as a new Qt wheel event."""

    type: QtCore.QEvent.Type
    x: int
    y: int
    pixel_delta_x: int
    pixel_delta_y: int
    angle_delta_x: int
    angle_delta_y: int
    buttons: QtCore.Qt.MouseButton
    modifiers: QtCore.Qt.KeyboardModifier
    phase: QtCore.Qt.ScrollPhase
    inverted: bool
    source: QtCore.Qt.MouseEventSource
    timestamp: int

    @_check_types.do
    def to_qt(self, local_pos: QtCore.QPointF, global_pos: QtCore.QPointF) -> QtGui.QWheelEvent:
        """A new Qt wheel event with this one's values at another position, for ``QApplication.sendEvent``."""
        wheel = QtGui.QWheelEvent(
            local_pos, global_pos,
            QtCore.QPoint(self.pixel_delta_x, self.pixel_delta_y),
            QtCore.QPoint(self.angle_delta_x, self.angle_delta_y),
            self.buttons, self.modifiers, self.phase, self.inverted, self.source)
        wheel.setTimestamp(self.timestamp)
        return wheel


@_check_types.do
def mouse_event_from_qt(event: QtGui.QMouseEvent) -> MouseEvent:
    """Copy a Qt mouse event. Main thread only: the event is gone once its handler returns."""
    p = event.position().toPoint()
    return MouseEvent(event.type(), event.button(), event.buttons(), p.x(), p.y())


@_check_types.do
def wheel_event_from_qt(event: QtGui.QWheelEvent) -> WheelEvent:
    """Copy a Qt wheel event. Main thread only: the event is gone once its handler returns."""
    p = event.position().toPoint()
    pixel = event.pixelDelta()
    angle = event.angleDelta()

    return WheelEvent(
        event.type(), p.x(), p.y(), pixel.x(), pixel.y(), angle.x(), angle.y(),
        event.buttons(), event.modifiers(), event.phase(), event.inverted(), event.source(), event.timestamp())
