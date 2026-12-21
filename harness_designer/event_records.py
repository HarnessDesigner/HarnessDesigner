# © 2025-2026 Kevin G. Schlosser

"""
Immutable copies of Qt events, made on the main thread so
another thread can read them.

Qt deletes an event as soon as its handler returns, and in Qt 6 a pointer event
keeps its position and button state in a separate heap object, so the event
cannot be copied as memory (measured 2026-12-08, ``event_copy_check.py``).
The handler reads the few values it needs through the event's own methods
(about 7 microseconds for a mouse event), puts them in one of these tuples and
passes that on. A tuple can not change after it is made, so the controlling
worker and the main thread can both hold one without any locking.

Only the values the application uses are copied: add a field here when a
handler needs another one.
"""

from typing import NamedTuple

from PySide6 import QtCore
from PySide6 import QtGui

from . import check_types as _check_types
from . import mouse_log as _mouse_log


class MouseEvent(NamedTuple):
    """
    A copy of a mouse press, release, double click or move.

    The position is in widget coordinates, rounded to whole pixels
    (``QPointF.toPoint``).

    Fields:

    * ``type``: The Qt event type.
    * ``button``: The button that changed (``NoButton`` for a move).
    * ``buttons``: Every button held.
    * ``x``: Horizontal position in the widget.
    * ``y``: Vertical position in the widget.
    """

    type: QtCore.QEvent.Type
    button: QtCore.Qt.MouseButton
    buttons: QtCore.Qt.MouseButton
    x: int
    y: int


class WheelEvent(NamedTuple):
    """
    A copy of a mouse wheel turn.

    It holds everything a listener needs to send the event on to another widget
    as a new Qt wheel event (see :meth:`to_qt`).

    Fields:

    * ``type``: The Qt event type.
    * ``x``: Horizontal position in the widget, in whole pixels.
    * ``y``: Vertical position in the widget, in whole pixels.
    * ``pixel_delta_x``: Horizontal scroll distance in pixels.
    * ``pixel_delta_y``: Vertical scroll distance in pixels.
    * ``angle_delta_x``: Horizontal wheel rotation.
    * ``angle_delta_y``: Vertical wheel rotation.
    * ``buttons``: Mouse buttons held.
    * ``modifiers``: Keyboard modifiers held.
    * ``phase``: Scroll phase.
    * ``inverted``: Whether the delta direction is inverted by the system.
    * ``source``: What synthesised the event, if anything did.
    * ``timestamp``: The event time stamp.
    """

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
    def to_qt(self, local_pos: QtCore.QPointF,
              global_pos: QtCore.QPointF) -> QtGui.QWheelEvent:

        """
        Build a Qt wheel event with these values at another position.

        The result is meant for ``QApplication.sendEvent``.

        :param local_pos: Position in the receiving widget.
        :type local_pos: :class:`~PySide6.QtCore.QPointF`

        :param global_pos: Position on the screen.
        :type global_pos: :class:`~PySide6.QtCore.QPointF`

        :returns: A new wheel event carrying the copied time stamp.
        :rtype: :class:`~PySide6.QtGui.QWheelEvent`
        """

        wheel = QtGui.QWheelEvent(
            local_pos, global_pos,
            QtCore.QPoint(self.pixel_delta_x, self.pixel_delta_y),
            QtCore.QPoint(self.angle_delta_x, self.angle_delta_y),
            self.buttons, self.modifiers, self.phase, self.inverted,
            self.source)

        wheel.setTimestamp(self.timestamp)
        return wheel


@_mouse_log.MOUSE_LOG.stamp_arrival
@_check_types.do
def mouse_event_from_qt(event: QtGui.QMouseEvent) -> MouseEvent:
    """
    Copy a Qt mouse event into a :class:`MouseEvent`.

    Main thread only: the Qt event is gone once its handler returns.

    :param event: Event being handled.
    :type event: :class:`~PySide6.QtGui.QMouseEvent`

    :returns: The copied values.
    :rtype: :class:`MouseEvent`
    """

    p = event.position().toPoint()

    return MouseEvent(event.type(), event.button(),
                      event.buttons(), p.x(), p.y())


@_mouse_log.MOUSE_LOG.stamp_arrival
@_check_types.do
def wheel_event_from_qt(event: QtGui.QWheelEvent) -> WheelEvent:
    """
    Copy a Qt wheel event into a :class:`WheelEvent`.

    Main thread only: the Qt event is gone once its handler returns.

    :param event: Event being handled.
    :type event: :class:`~PySide6.QtGui.QWheelEvent`

    :returns: The copied values.
    :rtype: :class:`WheelEvent`
    """

    p = event.position().toPoint()
    pixel = event.pixelDelta()
    angle = event.angleDelta()

    return WheelEvent(event.type(), p.x(), p.y(), pixel.x(), pixel.y(),
                      angle.x(), angle.y(), event.buttons(), event.modifiers(),
                      event.phase(), event.inverted(), event.source(),
                      event.timestamp())
