# © 2025-2026 Kevin G. Schlosser

"""Multi-monitor-safe window centering, shared by every borderless window
that centers itself over another rectangle (a parent window, or -- for the
splash screen, which opens before the mainframe window exists -- the
mainframe's own remembered position/size).
"""

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from .. import check_types as _check_types


@_check_types.do
def safe_center(target_rect: QtCore.QRect,
                 candidate_size: tuple[int, int]) -> QtCore.QPoint:
    """
    Return the screen point to center a window on, keeping it visible.

    The window would ideally be centered on *target_rect*.  That is used whenever
    the resulting window is fully covered by the combined available area of all
    connected displays, even if it straddles two adjacent monitors.

    Otherwise the center of the display overlapping *target_rect* the most is
    used, for example when *target_rect* belongs to a display that has since been
    disconnected.  A frameless window has no title bar to drag it back with.

    :param target_rect: Rectangle to center over.
    :type target_rect: :class:`~PySide6.QtCore.QRect`

    :param candidate_size: ``(width, height)`` of the window being positioned.
    :type candidate_size: tuple[int, int]

    :returns: Point to center the window on.
    :rtype: :class:`~PySide6.QtCore.QPoint`
    """

    screens = QtWidgets.QApplication.screens()
    primary = QtWidgets.QApplication.primaryScreen()

    if not screens or primary is None:
        return target_rect.center()

    w, h = candidate_size
    candidate = QtCore.QRect(0, 0, w, h)
    candidate.moveCenter(target_rect.center())

    # Union of every display's own available area -- if *candidate* isn't
    # fully contained in it, some part of the window would render off of
    # every display at once.
    union = QtGui.QRegion()
    for screen in screens:
        union += QtGui.QRegion(screen.availableGeometry())

    if QtGui.QRegion(candidate).subtracted(union).isEmpty():
        return target_rect.center()

    target_screen = primary
    best_area = -1

    for screen in screens:
        overlap = screen.availableGeometry().intersected(target_rect)
        area = overlap.width() * overlap.height()

        if area > best_area:
            best_area = area
            target_screen = screen

    return target_screen.availableGeometry().center()
