# © 2025-2026 Kevin G. Schlosser

"""
Wire size conversions between AWG, mm², square inches and diameter.

This is the single place wire sizes are derived from one another.

Several functions take a *strands* count.  1 (the default) means a solid wire.
0 means a stranded wire whose strand count is not known, in which case a usual
count for that size is assumed.  Stranded diameters assume a concentric twist,
so they are close estimates and not exact figures.
"""

import math

from ..geometry.decimal import Decimal as _d
from .. import check_types as _check_types


# ---------------------------------------------------------------------------
# Unit conversion constant
# ---------------------------------------------------------------------------
MM2_PER_IN2 = 645.16


# ---------------------------------------------------------------------------
# Stranding tables
# ---------------------------------------------------------------------------

# Generic strand counts by AWG used when strands=0 (stranded but count unknown)
_AWG_STRAND_COUNT = {
    -4: 2109,
    -3: 1665,
    -2: 1330,
    0: 1045,
    1: 817,
    2: 665,
    4: 133,
    6: 133,
    8: 133,
    10: 37,
    12: 19,
    14: 19,
    16: 19,
    18: 19,
    20: 19,
    22: 19,
    24: 19,
    26: 19,
    28: 7,
    30: 7,
}

# Packing factors by strand count
_PACKING_FACTOR = {
    1: 1.000,
    7: 0.750,
    19: 0.780,
    37: 0.800,
    133: 0.830,
    665: 0.850,
    817: 0.850,
    1045: 0.850,
    1330: 0.850,
    1665: 0.850,
    2109: 0.850,
}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

# The functions below have a "strand" parameter. This parameter is
# defaulted to 1 which means a single strcand or a solid wire.
# If this parameter is set to zero that means the wire is a stranded wire
# but the strand count is not known. When that occurs a default value for the
# number of strands is used based on the size of the wire. This is not going
# to produce an exact size for the wire but it will produce a closer estimate
# than calculating it as a solid wire. The calculations are doing using a
# concentric twist for the strands and once again depending on the twist there
# could be a deviation from what the actual diameter of the wire is.
# These functions are a calculated best and not perfect.


@_check_types.do
def _get_strand_count(awg: int | _d, strands: int | _d) -> int:
    """
    Resolve the strand count used for diameter calculations.

    :param awg: Wire gauge, used when *strands* is 0.
    :type awg: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :param strands: Requested strand count.
    :type strands: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: The strand count to calculate with.
    :rtype: int
    """

    strands = int(strands)
    if strands == 1:
        return 1

    if strands == 0:
        return _AWG_STRAND_COUNT.get(int(awg), 19)

    return strands


@_check_types.do
def _get_packing_factor(strand_count: int | _d) -> float:
    """
    Return the packing factor of a conductor bundle.

    Counts between two entries of the table are linearly interpolated.  Counts
    outside the table use the nearest entry.

    :param strand_count: Number of strands in the bundle.
    :type strand_count: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Fraction of the bundle area filled by conductor.
    :rtype: float
    """

    if strand_count in _PACKING_FACTOR:
        return _PACKING_FACTOR[strand_count]

    known = sorted(_PACKING_FACTOR.keys())
    for i, k in enumerate(known):
        if strand_count < k:
            if i == 0:
                return _PACKING_FACTOR[k]

            lo, hi = known[i - 1], k
            t = (strand_count - lo) / (hi - lo)
            return _PACKING_FACTOR[lo] + t * (
                _PACKING_FACTOR[hi] - _PACKING_FACTOR[lo])

    return _PACKING_FACTOR[known[-1]]


@_check_types.do
def _solid_to_bundle(solid_d_mm: float | _d, strand_count: int | _d) -> float:
    """
    Convert a solid-conductor diameter to a stranded bundle diameter.

    :param solid_d_mm: Diameter of the equivalent solid wire in mm.
    :type solid_d_mm: float | :class:`~harness_designer.geometry.decimal.Decimal`

    :param strand_count: Number of strands in the bundle.
    :type strand_count: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Approximate bundle diameter in mm.
    :rtype: float | :class:`~harness_designer.geometry.decimal.Decimal`
    """

    if strand_count == 1:
        return solid_d_mm

    return solid_d_mm / math.sqrt(_get_packing_factor(strand_count))


@_check_types.do
def _bundle_to_solid(bundle_d_mm: float | _d, strand_count: int | _d) -> float:
    """
    Convert a stranded bundle diameter to a solid-conductor diameter.

    :param bundle_d_mm: Diameter of the stranded bundle in mm.
    :type bundle_d_mm: float | :class:`~harness_designer.geometry.decimal.Decimal`

    :param strand_count: Number of strands in the bundle.
    :type strand_count: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Diameter of the equivalent solid wire in mm.
    :rtype: float | :class:`~harness_designer.geometry.decimal.Decimal`
    """

    if strand_count == 1:
        return bundle_d_mm

    return bundle_d_mm * math.sqrt(_get_packing_factor(strand_count))


# ---------------------------------------------------------------------------
# Public conversion functions
# ---------------------------------------------------------------------------

@_check_types.do
def mm2_to_awg(mm2: float | _d, strands: int | _d = 1) -> int:  # NOQA
    """
    Convert a cross-sectional area in mm² to AWG.

    :param mm2: Conductor area in mm².
    :type mm2: float | :class:`~harness_designer.geometry.decimal.Decimal`

    :param strands: Unused; kept so all conversions share one signature.
                    AWG measures cross-section, which stranding does not change.
    :type strands: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Nearest whole AWG.
    :rtype: int

    :raises ValueError: *mm2* is zero or negative.
    """

    # Derive solid-conductor diameter directly to avoid the circular path
    # mm2_to_awg → mm2_to_d_in → mm2_to_d_mm → mm2_to_awg.
    solid_d_mm = 2 * math.sqrt(float(mm2) / math.pi)
    d_in = solid_d_mm / 25.4
    awg = 36 - 39 * math.log(d_in / 0.005, 92)

    return int(round(awg))



@_check_types.do
def awg_to_mm2(awg: int | _d, strands: int | _d = 1) -> float:  # NOQA
    """
    Convert AWG to the electrical cross-sectional area in mm².

    :param awg: Wire gauge.
    :type awg: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :param strands: Unused; kept so all conversions share one signature.
    :type strands: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Conductor area in mm².
    :rtype: float
    """

    # mm² is always the electrical equivalent cross-section — stranding doesn't change it
    d_in = float(round(0.005 * 92 ** ((36 - int(awg)) / 39), 6))
    d_mm = d_in * 25.4

    return float(round(math.pi / 4 * d_mm ** 2, 4))


@_check_types.do
def awg_to_d_in(awg: int | _d, strands: int | _d = 1) -> float:
    """
    Convert AWG to an approximate conductor diameter in inches.

    :param awg: Wire gauge.
    :type awg: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :param strands: Strand count: 1 for solid, 0 for stranded with an unknown
                    count.
    :type strands: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Diameter in inches.
    :rtype: float
    """

    d_in = float(round(0.005 * 92 ** ((36 - int(awg)) / 39), 6))
    strand_count = _get_strand_count(awg, strands)
    d_mm = _solid_to_bundle(d_in * 25.4, strand_count)

    return float(round(d_mm / 25.4, 4))


@_check_types.do
def awg_to_d_mm(awg: int | _d, strands: int | _d = 1) -> float:
    """
    Convert AWG to an approximate conductor diameter in mm.

    :param awg: Wire gauge.
    :type awg: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :param strands: Strand count: 1 for solid, 0 for stranded with an unknown
                    count.
    :type strands: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Diameter in mm.
    :rtype: float
    """

    d_in = float(round(0.005 * 92 ** ((36 - int(awg)) / 39), 6))
    strand_count = _get_strand_count(awg, strands)

    return float(round(_solid_to_bundle(d_in * 25.4, strand_count), 4))


@_check_types.do
def d_in_to_d_mm(d_in: float | _d, strands: int | _d = 1) -> float:  # NOQA
    """
    Convert a diameter in inches to mm.

    :param d_in: Diameter in inches.
    :type d_in: float | :class:`~harness_designer.geometry.decimal.Decimal`

    :param strands: Unused; kept so all conversions share one signature.
    :type strands: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Diameter in mm.
    :rtype: float
    """

    return float(round(float(d_in) * 25.4, 4))


@_check_types.do
def d_mm_to_mm2(d_mm: float | _d, strands: int | _d = 1) -> float:  # NOQA
    """
    Convert a diameter in mm to the area of that circle in mm².

    :param d_mm: Diameter in mm.
    :type d_mm: float | :class:`~harness_designer.geometry.decimal.Decimal`

    :param strands: Unused; kept so all conversions share one signature.
    :type strands: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Cross-sectional area in mm².
    :rtype: float
    """

    return float(round(math.pi / 4 * float(d_mm) ** 2, 4))


@_check_types.do
def mm2_to_d_mm(mm2: float | _d, strands: int | _d = 1) -> float:
    """
    Convert an area in mm² to an approximate conductor diameter in mm.

    :param mm2: Conductor area in mm².
    :type mm2: float | :class:`~harness_designer.geometry.decimal.Decimal`

    :param strands: Strand count: 1 for solid, 0 for stranded with an unknown
                    count.
    :type strands: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Diameter in mm.
    :rtype: float
    """

    solid_d_mm = 2 * math.sqrt(float(mm2 / math.pi))
    strand_count = _get_strand_count(mm2_to_awg(mm2, strands=1), strands)

    return float(round(_solid_to_bundle(solid_d_mm, strand_count), 4))


@_check_types.do
def mm2_to_d_in(mm2: float | _d, strands: int | _d = 1) -> float:
    """
    Convert an area in mm² to an approximate conductor diameter in inches.

    :param mm2: Conductor area in mm².
    :type mm2: float | :class:`~harness_designer.geometry.decimal.Decimal`

    :param strands: Strand count: 1 for solid, 0 for stranded with an unknown
                    count.
    :type strands: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Diameter in inches.
    :rtype: float
    """

    return float(round(mm2_to_d_mm(mm2, strands) / 25.4, 4))


@_check_types.do
def d_mm_to_awg(d_mm: float | _d, strands: int | _d = 1) -> int:
    """
    Convert a conductor diameter in mm to AWG.

    For a stranded wire the bundle diameter is first reduced to the diameter of
    the equivalent solid wire.

    :param d_mm: Diameter in mm.
    :type d_mm: float | :class:`~harness_designer.geometry.decimal.Decimal`

    :param strands: Strand count: 1 for solid, 0 for stranded with an unknown
                    count.
    :type strands: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Nearest whole AWG.
    :rtype: int
    """

    # Convert bundle diameter back to solid equivalent, then derive AWG
    approx_awg = mm2_to_awg(d_mm_to_mm2(float(d_mm), strands), strands=1)
    strand_count = _get_strand_count(approx_awg, strands)
    solid_d_mm = _bundle_to_solid(float(d_mm), strand_count)

    return mm2_to_awg(d_mm_to_mm2(solid_d_mm, strands), strands=1)


@_check_types.do
def mm2_to_in2(mm2: float | _d, strands: int | _d = 1) -> float:  # NOQA
    """
    Convert an area in mm² to square inches.

    :param mm2: Area in mm².
    :type mm2: float | :class:`~harness_designer.geometry.decimal.Decimal`

    :param strands: Unused; kept so all conversions share one signature.
    :type strands: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Area in square inches.
    :rtype: float
    """

    return float(round(mm2 / MM2_PER_IN2, 4))


@_check_types.do
def in2_to_mm2(in2: float | _d, strands: int | _d = 1) -> float:  # NOQA
    """
    Convert an area in square inches to mm².

    :param in2: Area in square inches.
    :type in2: float | :class:`~harness_designer.geometry.decimal.Decimal`

    :param strands: Unused; kept so all conversions share one signature.
    :type strands: int | :class:`~harness_designer.geometry.decimal.Decimal`

    :returns: Area in mm².
    :rtype: float
    """

    return float(round(in2 * MM2_PER_IN2, 4))
