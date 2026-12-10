# © 2025-2026 Kevin G. Schlosser

"""The rules of concentric twisting as data and small formulas (``CONCENTRIC_TWIST_DESIGN.md`` sections 4, 5 and 14.8).

Qt-free and database-free. Every number cites where it comes from:

* [STD] MIL-STD-339(AT) Section 600 (Table XXI layer counts, Table XXII filler sizes, Figure 5 layer capacity formula)
* [DERIVED] worked out in the design document from the standard (the lay correction, the core envelope)
* [USER] the user's own rules, 2026-11-21 (design document 14.8)

Diameters are in any one unit (the standard's worked example is in inches); only ratios matter here.
"""

import math


# [USER] the core is a cluster of at most this many large wires (a cable counts as one wire).
CORE_MAX = 7

# [STD] lay length = 8 to 12 times the layer diameter, 10x is the usual default; a shorter lay holds fewer wires in a
# layer (it can be used to complete a layer that would otherwise need a filler). Up to 16x is only a warning ([TE]).
LAY_RATIO_DEFAULT = 10.0
LAY_RATIO_MIN = 8.0
LAY_RATIO_MAX = 12.0
LAY_RATIO_WARN = 16.0

# [STD Figure 5] The lay correction of a ring at the usual 10x lay is 4.7 % of the wire diameter; other lay ratios scale
# it the way the derived formula does (see epsilon).
STANDARD_EPSILON = 0.047

# A ring of 10 wires or more is counted full only when it fits with this fraction of a wire to spare. The standard reads
# its counts off a chart (design section 5.1: "within one wire"), and with this margin the standard's own worked example
# comes out as printed (design section 7: 13 and 34 wires, where the bare formula gives 13.1 and 35.06).
FIT_MARGIN = 0.1

# Two diameters closer than this (relative) are the same wire size.
SIZE_TOLERANCE = 0.002

# [STD] a ring of N wires has N valleys on its outer side; Table XXII gives the diameter of what fits in one, as a
# fraction of the ring wire's diameter (the standard's own numbers, so it is the conservative size for a gap).
_FILLER_TABLE = ((2, 0.67), (3, 0.50), (4, 0.41), (5, 0.39), (6, 0.37), (7, 0.34), (10, 0.32), (17, 0.31), (24, 0.28))
_FILLER_LARGE = 0.25  # N = 25 and up

LEFT = 'left'
RIGHT = 'right'


def same_size(a: float, b: float) -> bool:
    """
    Whether two diameters are the same wire size.

    :param a: First diameter.
    :type a:  float

    :param b: Second diameter.
    :type b:  float

    :returns: True when they differ by at most ``SIZE_TOLERANCE`` (relative).
    :rtype: bool
    """

    return abs(a - b) <= SIZE_TOLERANCE * max(abs(a), abs(b))


def _valley_closed_form(n: int) -> float:
    """
    Largest circle in an outer valley of a ring, over the wire diameter.

    [DERIVED, design 5.5] The circle sits between two touching wires of a ring
    of *n* and does not stick out past the ring's outer envelope.

    :param n: Number of wires in the ring.
    :type n:  int

    :returns: Valley diameter as a fraction of the wire diameter.
    :rtype: float
    """

    t = math.tan(math.pi / (2.0 * n))
    return (1.0 + t) ** 2 / (2.0 * (2.0 + t))


def valley_factor(n: int) -> float:
    """
    What fits in a valley of a ring, as a fraction of the wire diameter.

    [STD Table XXII, DERIVED] The standard's table, except where the geometry
    allows less (the table is rounded up by up to .02 d at some sizes): a wire
    placed in a valley must really fit, so the smaller of the two is used.

    :param n: Number of wires in the ring.
    :type n:  int

    :returns: The fraction, 0.0 for fewer than two wires.
    :rtype: float
    """

    if n < 2:
        return 0.0

    table = _FILLER_LARGE

    for limit, factor in _FILLER_TABLE:
        if n <= limit:
            table = factor
            break

    return min(table, _valley_closed_form(n))


def _derived_epsilon(lay_ratio: float) -> float:
    """
    Geometric lay correction ``1/cos(lay angle) - 1`` for a lay ratio.

    :param lay_ratio: Lay length over layer diameter.
    :type lay_ratio:  float

    :returns: The correction as a fraction of the wire diameter.
    :rtype: float
    """

    return math.sqrt(1.0 + (math.pi / lay_ratio) ** 2) - 1.0


def epsilon(lay_ratio: float) -> float:
    """
    How much wider a helical wire's cross-section is than the wire.

    [DERIVED, design 5.2] The geometric value is ``1/cos(lay angle) - 1``. At the
    usual 10x lay it is 4.82 %; the standard's constant is 4.7 %, so the curve is
    scaled to give the standard's number at 10x (and 7.3 % at 8x, 3.3 % at 12x,
    as the derivation says, within a tenth of a percent).

    :param lay_ratio: Lay length over layer diameter.
    :type lay_ratio:  float

    :returns: The correction as a fraction of the wire diameter.
    :rtype: float
    """

    return STANDARD_EPSILON * _derived_epsilon(lay_ratio) / _derived_epsilon(LAY_RATIO_DEFAULT)


def core_envelope(k: int, d: float) -> float:
    """
    Diameter of the circle round a core cluster of touching wires.

    [STD Table XXI / DERIVED]

    :param k: Number of wires in the cluster.
    :type k:  int

    :param d: Wire diameter.
    :type d:  float

    :returns: The envelope diameter.
    :rtype: float
    """

    if k <= 1:
        return d

    if k >= 6:  # a ring of 6 round a hole, or 1 + 6 in a hexagon: both are 3 d
        return 3.0 * d

    return d * (1.0 + 1.0 / math.sin(math.pi / k))


def core_valleys(k: int, d: float) -> list[float]:
    """
    Sizes of the gaps a core cluster leaves for smaller wires.

    A cluster of 2 to 5 has one gap per wire on its outside (Table XXII, N = k:
    the standard's Figure 4 puts three small wires in the three valleys of a core
    of three); a cluster of 6 also has the hole in its middle.

    :param k: Number of wires in the cluster.
    :type k:  int

    :param d: Wire diameter.
    :type d:  float

    :returns: One diameter per gap; empty for a single wire.
    :rtype: list[float]
    """

    if k <= 1:
        return []

    if k == 7:
        return [valley_factor(6) * d] * 6

    gaps = [valley_factor(k) * d] * k

    if k == 6:
        # the hole in the middle takes a wire a little smaller than the ring's: a wire as big as the ring's makes it
        # the hexagon of 7, which is built as a core of 1 with a ring of 6
        gaps.append(d * (1.0 - 2.0 * SIZE_TOLERANCE))

    return gaps


def pair_angle(rho: float, e1: float, e2: float) -> float:
    """
    Angle at the bundle axis between two touching wires of a ring.

    Both wires lie on a ring round a circle.

    :param rho: Radius of the circle the wires sit on (the envelope of the
                layers inside, over two).
    :type rho:  float

    :param e1: Effective diameter of the first wire.
    :type e1:  float

    :param e2: Effective diameter of the second wire.
    :type e2:  float

    :returns: The angle between their centres in radians.
    :rtype: float
    """

    r1 = rho + e1 / 2.0
    r2 = rho + e2 / 2.0
    s = (e1 + e2) / 2.0
    cos_theta = (r1 * r1 + r2 * r2 - s * s) / (2.0 * r1 * r2)
    return math.acos(max(-1.0, min(1.0, cos_theta)))


def ring_angle(envelope: float, blocks: list[tuple[float, int]], lay_ratio: float) -> float:
    """
    Total angle round the axis taken by a ring.

    The wires are laid biggest to smallest.

    :param envelope: Diameter of everything inside the ring.
    :type envelope:  float

    :param blocks: ``(wire diameter, count)`` from the biggest wire to the
                   smallest.
    :type blocks:  list[tuple[float, int]]

    :param lay_ratio: Lay length over layer diameter. [STD Figure 5] the lay
                      correction only applies to rings of 10 wires or more
                      (below that the standard says to use the geometry /
                      Table XXI).
    :type lay_ratio:  float

    :returns: The angle in radians; the ring fits when it is at most ``2 pi``.
    :rtype: float
    """

    total = sum(count for _, count in blocks)

    if total <= 1:
        return 0.0

    factor = 1.0 + (epsilon(lay_ratio) if total >= 10 else 0.0)
    rho = envelope / 2.0
    blocks = [(d * factor, c) for d, c in blocks if c > 0]
    angle = 0.0

    # every wire touches the next one round the ring: count - 1 touches inside a block, then one from each block to
    # the next (the last one back round to the first; a ring of one size is its own next)
    for index, (e, count) in enumerate(blocks):
        angle += (count - 1) * pair_angle(rho, e, e)
        angle += pair_angle(rho, e, blocks[(index + 1) % len(blocks)][0])

    return angle


def ring_fits(envelope: float, blocks: list[tuple[float, int]], lay_ratio: float) -> bool:
    """
    Whether a ring of these wires closes round the envelope.

    A ring of 10 wires or more must fit with ``FIT_MARGIN`` of a wire to spare (a
    ring of fewer is exact geometry: six wires round one touch with nothing to
    spare).

    :param envelope: Diameter of everything inside the ring.
    :type envelope:  float

    :param blocks: ``(wire diameter, count)`` from the biggest wire to the
                   smallest.
    :type blocks:  list[tuple[float, int]]

    :param lay_ratio: Lay length over layer diameter.
    :type lay_ratio:  float

    :returns: True when the ring fits.
    :rtype: bool
    """

    total = sum(count for _, count in blocks)
    angle = ring_angle(envelope, blocks, lay_ratio)

    if total >= 10:
        smallest = min(d for d, count in blocks if count > 0)
        angle += FIT_MARGIN * pair_angle(envelope / 2.0, smallest, smallest)

    return angle <= 2.0 * math.pi + 1e-9


def single_size_capacity(envelope: float, d: float, lay_ratio: float) -> int:
    """
    How many wires of one diameter fit in one ring round an envelope.

    This is the standard's Figure 5, rounded down.

    :param envelope: Diameter of everything inside the ring.
    :type envelope:  float

    :param d: Wire diameter.
    :type d:  float

    :param lay_ratio: Lay length over layer diameter.
    :type lay_ratio:  float

    :returns: The count, at least 1.
    :rtype: int
    """

    one = pair_angle(envelope / 2.0, d, d)
    count = max(1, int((2.0 * math.pi) / one) + 2) if one > 0 else 1

    while count > 1 and not ring_fits(envelope, [(d, count)], lay_ratio):
        count -= 1

    while ring_fits(envelope, [(d, count + 1)], lay_ratio):
        count += 1

    return count


def structural_cap(core_k: int, rings_before: int) -> int:
    """
    The standard's count of a ring of equal wires round an equal-wire core.

    [STD Table XXI] The count is ``c + 6 (n - 1)``. The geometry would allow one
    wire more for a core of two; the standard's count wins for equal wires.

    :param core_k: Number of wires in the core cluster.
    :type core_k:  int

    :param rings_before: How many rings are already laid round the core.
    :type rings_before:  int

    :returns: Number of wires in the next ring.
    :rtype: int
    """

    base = 0 if core_k == 1 else core_k
    return base + 6 * (rings_before + 1)


def lay_direction(layers_from_outside: int) -> str:
    """
    Lay direction of a layer.

    [STD / TE / user] The outermost layer is left hand and every layer inside it
    is the opposite of the one outside.

    :param layers_from_outside: 0 for the outermost layer, 1 for the one inside
                                it, and so on.
    :type layers_from_outside:  int

    :returns: ``'left'`` or ``'right'``.
    :rtype: str
    """

    return LEFT if layers_from_outside % 2 == 0 else RIGHT
