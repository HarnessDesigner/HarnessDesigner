# © 2025-2026 Kevin G. Schlosser

"""
Design rule checks (DRT) of the circuit table.

Holds the severity levels, the records the checks work on, the ampacity and
metric wire size tables, the rule evaluation (:func:`run_drt`) and the
suggestions to split an oversized wire in a bundle
(:func:`generate_suggestions`).
"""

from typing import TYPE_CHECKING, Union as _Union

from enum import Enum, auto
from dataclasses import dataclass
import math
from ... import check_types as _check_types

if TYPE_CHECKING:
    from ...database import project_db as _project_db
    from ...database.project_db import pjt_bundle as _pjt_bundle
    from . import editor_circuit as _editor_circuit


MAX_VDROP_PCT = 5.0   # design-rule voltage-drop limit


# ---------------------------------------------------------------------------
# DRT severity
# ---------------------------------------------------------------------------
class Severity(Enum):
    """
    How serious a design rule issue is, from ``OK`` up to ``ERROR``.
    """

    OK = auto()
    INFO = auto()
    WARNING = auto()
    ERROR = auto()


SEV_BG = {Severity.OK: "#2d5a2d", Severity.INFO: "#1a3a5c",
          Severity.WARNING: "#5a4a00", Severity.ERROR: "#5a1a1a"}

SEV_FG = {Severity.OK: "#7dcc7d", Severity.INFO: "#7ab8f5",
          Severity.WARNING: "#ffd060", Severity.ERROR: "#ff7070"}

SEV_ICO = {Severity.OK: "✓", Severity.INFO: "ℹ",
           Severity.WARNING: "⚠", Severity.ERROR: "✕"}


@dataclass
class DRTIssue:
    """
    One finding of the design rule check.

    * severity: How serious it is.
    * code: Short identifier of the rule, e.g. ``"OVERCURRENT"``.
    * message: Text shown to the user.
    """

    severity: Severity
    code: str
    message: str


@dataclass
class SplitSuggestion:
    """
    A proposal to replace one thick wire with several thinner parallel wires.

    * original_awg: Gauge of the wire being replaced.
    * original_mm2: Its conductor cross section in mm².
    * suggested_awg: Gauge of each replacement wire.
    * suggested_mm2: Cross section of each replacement wire in mm².
    * num_parallel: Number of replacement wires.
    * combined_mm2: Total cross section of the replacement wires in mm².
    * reason: Explanation shown to the user.
    """

    original_awg: int
    original_mm2: float
    suggested_awg: int
    suggested_mm2:  float
    num_parallel: int
    combined_mm2: float
    reason:  str


@dataclass
class WireLoad:
    """
    One wire of a circuit and the current the solver finds in it.

    * name: Name of the wire.
    * awg: Gauge of the wire, ``None`` when unknown.
    * amps: Current in the wire.
    * bundled: Whether the wire is in a bundle.
    """

    name: str
    awg: int | None
    amps: float
    bundled: bool


@dataclass
class HotPart:
    """
    A part that the solver finds hotter than it is rated for.

    * name: Name of the part.
    * temperature_c: Temperature the solver finds, in degrees Celsius.
    * rated_c: Rated maximum temperature in degrees Celsius.
    """

    name: str
    temperature_c: float
    rated_c: float


@dataclass
class DropCheck:
    """
    The voltage drop to a load terminal and the drop the user allows there.

    * name: Name of the terminal.
    * drop_v: Voltage drop the solver finds, in volts.
    * allowed_v: Largest allowed drop in volts, 0 when none is set.
    """

    name: str
    drop_v: float
    allowed_v: float


# ---------------------------------------------------------------------------
# Ampacity tables  (NEC + ISO 6722 chassis-wiring bundled-derating)
# {awg: (bundled_A, open_air_A)}
# ---------------------------------------------------------------------------
AWG_AMPACITY: dict[int, tuple[float, float]] = {
    30: (0.5,  0.86),
    28: (0.8,  1.0),
    26: (1.0,  1.3),
    24: (2.0,  2.1),
    22: (3.0,  3.5),
    20: (5.0,  6.0),
    18: (7.5,  10.0),
    16: (13.0, 17.0),
    14: (20.0, 24.0),
    12: (26.0, 32.0),
    10: (35.0, 45.0),
    8:  (46.0, 60.0),
    6:  (62.0, 80.0),
    4:  (84.0, 105.0),
    2:  (113.0, 140.0),
    1:  (130.0, 165.0),
    0:  (150.0, 195.0)
}

# ISO 6722 nominal mm² → nearest AWG
MM2_TO_AWG: dict[float, int] = {
    0.13: 26,
    0.20: 24,
    0.35: 22,
    0.50: 20,
    0.75: 18,
    1.0: 17,
    1.5: 15,
    2.0: 14,
    2.5: 13,
    3.0: 12,
    4.0: 11,
    6.0: 10,
    10.0: 8,
    16.0: 6,
    25.0: 4,
    35.0: 2,
    50.0: 1,
    70.0: 0
}


# ---------------------------------------------------------------------------
# Geometry / wire-size helpers
# ---------------------------------------------------------------------------
@_check_types.do
def awg_to_mm2(awg: int) -> float:
    """
    Return the conductor cross section of a wire gauge.

    :param awg: American wire gauge.
    :type awg: int

    :returns: Cross section in mm².
    :rtype: float
    """

    d_in = 0.005 * (92 ** ((36 - awg) / 39))
    d_mm = d_in * 25.4
    return (math.pi / 4) * (d_mm ** 2)


@_check_types.do
def awg_to_od_mm(awg: int) -> float:
    """
    Estimate the outside diameter of a wire from its gauge.

    This is the conductor diameter plus 2 mm for the insulation, used when the
    part has no outside diameter of its own.

    :param awg: American wire gauge.
    :type awg: int

    :returns: Diameter in millimetres.
    :rtype: float
    """

    d_in = 0.005 * (92 ** ((36 - awg) / 39))
    return d_in * 25.4 + 2.0


@_check_types.do
def nearest_wire_at_least(target_mm2: float) -> tuple[int | None, float | None]:
    """
    Find the smallest metric wire size that reaches a cross section.

    A size that is up to 10 % smaller than the target is accepted.

    :param target_mm2: Wanted cross section in mm².
    :type target_mm2: float

    :returns: Gauge and cross section of the size, ``(None, None)`` when the
              table has none that is large enough.
    :rtype: tuple[int | None, float | None]
    """

    for mm2 in sorted(MM2_TO_AWG):
        if mm2 >= target_mm2 * 0.90:
            return MM2_TO_AWG[mm2], mm2

    return None, None


@_check_types.do
def resolve_awg(awg: float | int | str | None, mm2: float | int | str | None) -> int | None:
    """
    Determine a wire's gauge from whichever size value is available.

    The gauge is used when it is a number; otherwise the gauge of the metric
    size nearest to the cross section is taken from :data:`MM2_TO_AWG`.

    :param awg: American wire gauge.
    :type awg: float | int | str | None

    :param mm2: Cross section in mm².
    :type mm2: float | int | str | None

    :returns: The gauge, or ``None`` when neither value can be used.
    :rtype: int | None
    """

    if awg is not None:
        try:
            return int(awg)

        except (TypeError, ValueError):
            pass

    if mm2 is not None:
        try:
            f = float(mm2)
            best = min(MM2_TO_AWG, key=lambda k: abs(k - f))
            return MM2_TO_AWG[best]

        except (TypeError, ValueError):
            pass


@_check_types.do
def worst_severity(issues: list[DRTIssue]) -> Severity:
    """
    Return the most serious severity of a list of issues.

    :param issues: Issues to look through.
    :type issues: list[DRTIssue]

    :returns: The worst severity, :attr:`Severity.OK` for an empty list.
    :rtype: Severity
    """

    order = [Severity.OK, Severity.INFO, Severity.WARNING, Severity.ERROR]
    sev = Severity.OK
    for i in issues:
        if order.index(i.severity) > order.index(sev):
            sev = i.severity

    return sev


# ---------------------------------------------------------------------------
# DRT engine
# ---------------------------------------------------------------------------
@_check_types.do
def _check_current(issues: list[DRTIssue], awg: int | None, amps: float, bundled: bool, label: str = "") -> None:
    """
    Add an issue when a current is over, or close to, the ampacity of a gauge.

    Above the limit of :data:`AWG_AMPACITY` is an error, above 85 % of it a
    warning.

    :param issues: The list to add to.
    :type issues: list[DRTIssue]

    :param awg: The wire's gauge; nothing is checked when it is unknown or not
                in the table.
    :type awg: int | None

    :param amps: The current in the wire.
    :type amps: float

    :param bundled: Whether the wire is in a bundle, which has the lower limit.
    :type bundled: bool

    :param label: The wire, named in the message; empty for the circuit as a
                  whole.
    :type label: str
    """

    if awg is None or amps <= 0:
        return

    # a gauge the table does not list, 17 AWG say, is rated as the next thinner one that it does
    rated = [gauge for gauge in AWG_AMPACITY if gauge >= awg]

    if not rated:
        return

    amp = AWG_AMPACITY[min(rated)]

    limit = amp[0] if bundled else amp[1]
    kind = "bundled" if bundled else "open-air"
    where = f" in {label}" if label else ""

    if amps > limit:
        pct = (amps - limit) / limit * 100
        issues.append(DRTIssue(
            Severity.ERROR, "OVERCURRENT",
            f"Load {amps:.2f} A{where} exceeds {kind} ampacity {limit:.1f} A for {awg} AWG ({pct:.0f} % over)."))

    elif amps > limit * 0.85:
        issues.append(DRTIssue(
            Severity.WARNING, "NEAR_LIMIT",
            f"Load {amps:.2f} A{where} is {amps / limit * 100:.0f} % of {limit:.1f} A {kind} limit "
            f"for {awg} AWG — consider upsizing."))


@_check_types.do
def run_drt(row: "_editor_circuit.CircuitRow") -> list[DRTIssue]:
    """
    Check one circuit against the design rules.

    A circuit without a wire gauge only reports that no wire is assigned.
    Otherwise these are reported:

    * Missing data: no load defined, or no system voltage set.
    * Current: each wire's current from the solver against that wire's gauge, or
               the total load against the row's gauge when there are no per wire
               loads.
    * Voltage drop: over, or above 80 % of, :data:`MAX_VDROP_PCT`.
    * Allowed drop: a terminal whose drop is larger than the user allows there.
    * Temperature: parts that run above their rating.

    :param row: Circuit to check.
    :type row: :class:`~harness_designer.ui.editor_circuit.editor_widget.CircuitRow`

    :returns: The issues found, empty when there are none.
    :rtype: list[DRTIssue]
    """

    issues: list[DRTIssue] = []
    awg = resolve_awg(row.wire_gauge_awg, row.wire_gauge_mm2)
    load = row.total_load_a
    in_bun = bool(row.bundle_names)

    if awg is None and row.wire_gauge_mm2 is None:
        issues.append(DRTIssue(
            Severity.WARNING, "NO_WIRE",
            "No wire part assigned to this circuit."))

        return issues

    if load == 0:
        issues.append(DRTIssue(
            Severity.INFO, "NO_LOAD",
            "No load (A) defined — overcurrent checking disabled."))

    if row.volts == 0 and load > 0:
        issues.append(DRTIssue(
            Severity.INFO, "NO_VOLTS",
            "System voltage not set — voltage-drop checking disabled."))

    if row.wire_loads:
        # the current the solver finds in each wire, against that wire's own gauge
        for wire_load in row.wire_loads:
            _check_current(issues, wire_load.awg, wire_load.amps, wire_load.bundled, wire_load.name)

    elif awg is not None and load > 0:
        _check_current(issues, awg, load, in_bun)

    if row.volts > 0 and row.voltage_drop_pct > 0:
        if row.voltage_drop_pct > MAX_VDROP_PCT:
            issues.append(DRTIssue(
                Severity.ERROR, "V_DROP",
                f"Voltage drop {row.voltage_drop_pct:.1f} % exceeds "
                f"{MAX_VDROP_PCT:.0f} % limit "
                f"({row.voltage_drop_v:.3f} V on {row.volts:.1f} V)."))

        elif row.voltage_drop_pct > MAX_VDROP_PCT * 0.80:
            issues.append(DRTIssue(
                Severity.WARNING, "V_DROP_NEAR",
                f"Voltage drop {row.voltage_drop_pct:.1f} % approaching "
                f"{MAX_VDROP_PCT:.0f} % limit."))

    for check in row.drop_checks:
        if check.allowed_v > 0 and check.drop_v > check.allowed_v:
            issues.append(DRTIssue(
                Severity.ERROR, "V_DROP_ALLOWED",
                f"Voltage drop to {check.name} is {check.drop_v:.3f} V, more than the "
                f"{check.allowed_v:.3f} V allowed there."))

    for part in row.hot_parts:
        issues.append(DRTIssue(
            Severity.ERROR, "OVER_TEMP",
            f"{part.name} runs at {part.temperature_c:.0f} °C, above its {part.rated_c:.0f} °C rating."))

    return issues



@_check_types.do
def bundle_wire_ods(bundle: "_pjt_bundle.PJTBundle") -> list[float]:
    """
    Return the outside diameter of every wire in a bundle.

    A wire whose part has no diameter is left out.

    :param bundle: The bundle.
    :type bundle: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :returns: Diameters in millimetres, one per wire.
    :rtype: list[float]
    """

    ods = []

    for wire in bundle.wires:
        od = wire.part.od_mm

        if od:
            ods.append(float(od))

    return ods



@_check_types.do
def generate_suggestions(row: "_editor_circuit.CircuitRow",
                         project_db: "_project_db.PJTTables") -> list[SplitSuggestion]:
    """
    Suggest splitting a wire that is much thicker than the rest of its bundle.

    For each bundle the circuit runs through, a wire at least 1.5 times as wide
    as the next largest wire (and wider than 2 mm) is proposed to be replaced by
    two parallel wires of about half the cross section, so that the bundle packs
    better.  The same replacement gauge is only proposed once.

    :param row: Circuit to look at.
    :type row: :class:`~harness_designer.ui.editor_circuit.editor_widget.CircuitRow`

    :param project_db: Tables of the open project.
    :type project_db: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :returns: The suggestions, empty when there is nothing to suggest.
    :rtype: list[SplitSuggestion]
    """

    suggestions: list[SplitSuggestion] = []

    awg = resolve_awg(row.wire_gauge_awg, row.wire_gauge_mm2)
    if awg is None:
        return suggestions

    mm2 = awg_to_mm2(awg)
    od = row.od_mm or awg_to_od_mm(awg)

    seen_splits: set[tuple[int, int]] = set()

    for bundle_id, bname in zip(row.bundle_db_ids, row.bundle_names):
        try:
            bundle = project_db.pjt_bundles_table[bundle_id]
        except (KeyError, IndexError):
            continue

        all_ods = bundle_wire_ods(bundle)
        if len(all_ods) < 2:
            continue

        other_ods = [o for o in all_ods if abs(o - od) > 0.1]
        if not other_ods:
            continue

        max_other = max(other_ods)

        if od >= max_other * 1.5 and od > 2.0:
            half_mm2 = mm2 / 2.0
            split_awg, split_mm2 = nearest_wire_at_least(half_mm2)

            if split_awg is None or (split_awg, 2) in seen_splits:
                continue

            seen_splits.add((split_awg, 2))
            combined = split_mm2 * 2
            suggestions.append(SplitSuggestion(
                original_awg=awg,
                original_mm2=round(mm2, 3),
                suggested_awg=split_awg,
                suggested_mm2=round(split_mm2, 3),
                num_parallel=2,
                combined_mm2=round(combined, 3),
                reason=(f"In bundle '{bname}' this {awg} AWG wire (OD {od:.2f} mm) "
                        f"is {od/max_other:.1f}× wider than the next-largest wire "
                        f"({max_other:.2f} mm), disrupting concentric-twist packing. "
                        f"Two parallel {split_awg} AWG wires ({split_mm2} mm² each) "
                        f"give {combined:.3f} mm² combined cross-section vs. the "
                        f"original {mm2:.3f} mm², maintaining current capacity "
                        f"while fitting tightly in the inner concentric layer.")))

    return suggestions
