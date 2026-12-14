# © 2025-2026 Kevin G. Schlosser

"""
Small screen-space hit-test helpers shared by the ring and tick pick tests.
"""

import math

from ... import check_types as _check_types


@_check_types.do
def point_near_segment(px: float, py: float, ax: float, ay: float,
                       bx: float, by: float, tolerance: float) -> bool:
    """
    Test whether a point is within a pixel distance of a segment.

    :param px: Mouse X in screen pixels.
    :type px: float

    :param py: Mouse Y in screen pixels.
    :type py: float

    :param ax: Segment start X.
    :type ax: float

    :param ay: Segment start Y.
    :type ay: float

    :param bx: Segment end X.
    :type bx: float

    :param by: Segment end Y.
    :type by: float

    :param tolerance: Largest pixel distance still counted as a hit.
    :type tolerance: float

    :returns: ``True`` when the point is within *tolerance* of the segment.
    :rtype: bool
    """

    dx = bx - ax
    dy = by - ay
    len_sq = dx * dx + dy * dy

    if len_sq < 1e-9:
        t = 0.0
    else:
        t = ((px - ax) * dx + (py - ay) * dy) / len_sq
        t = max(0.0, min(1.0, t))

    nearest_x = ax + t * dx
    nearest_y = ay + t * dy

    dist = math.hypot(px - nearest_x, py - nearest_y)
    return dist <= tolerance
