# © 2025-2026 Kevin G. Schlosser

"""
The circuit table editor: a spreadsheet of every circuit in the project.

One row per circuit, with its connectors and pins, a picture of each distinct
wire it uses, totals (length, resistance, weight, load, voltage drop), the
bundles it runs through and the design rule findings. A detail panel beside the
table shows the selected circuit.

The rows are built on a worker thread so a large project does not freeze the
window. That thread only makes ``QImage`` objects; they are turned into
``QPixmap`` on the GUI thread.

The methods Qt calls into are wrapped by :func:`_guarded`, because an
exception that escapes one of them ends the process in this PySide6 build.
"""

# circuit_spreadsheet.py  — v3
#
# Enhanced Circuit Spreadsheet with:
#   • Per-circuit totals  (length, resistance, weight, voltage drop)
#   • Bundle routing path (which bundles each circuit passes through)
#   • Design Rules Check  (overcurrent, voltage drop, wire-size warnings)
#   • Concentric-twist split suggestions (large wire → 2 smaller parallel)
#   • Async DB load (QThread) so the UI never freezes on large projects
#   • Rendered wire visuals  (primary + stripe + stripped conductor end)
#   • Housing thumbnail images in the From/To connector columns
#

import functools
import traceback
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Union as _Union

from PySide6 import QtCore, QtGui, QtWidgets

from . import design_rules as _design_rules
from . import bitmaps as _bitmaps
from ..widgets import check_choice_ctrl as _check_choice_ctrl
from ... import check_types as _check_types
from ... import logger as _logger
from ... import image as _image
from ...database import id_generator as _id_generator

if TYPE_CHECKING:
    from .. import mainframe as _mainframe
    from ...database import project_db as _project_db
    from ...database.project_db import pjt_circuit as _pjt_circuit
    from ...database.project_db import pjt_housing as _pjt_housing
    from ...objects import circuit as _circuit
    from ...objects import wire as _wire


# Errors already written to the log, so a failure that repeats (a paint, per cell) is reported once.
_REPORTED: set[tuple[str, str]] = set()


def _guarded(fallback: Any = None):
    """
    Make a decorator for the functions Qt calls into the dock.

    Used on slots and on the paint, data, sort and filter overrides.

    An exception that escapes one of those reaches ``run.py``'s hook, and PySide6
    in this build aborts the process right after it (the hook's own comment says
    so). A table of circuits is not worth the user's unsaved work, so the failure is
    written to the log, with its traceback and once per distinct failure, and
    *fallback* is returned (called, when it is callable) so the dock carries on
    without that one thing.

    Put it ABOVE ``@_check_types.do``. The recorder keys what it knows by code
    object, and every function this wraps shares one ``wrapper``: below the
    recorder, all of them are judged against the hints of the first one decorated.

    :param fallback: What to return after a failure, or a callable that makes it.
    :type fallback: :class:`~typing.Any`

    :returns: The decorator.
    :rtype: collections.abc.Callable
    """

    def decorate(func):
        """
        Wrap one function so that a failure in it is logged, not raised.

        :param func: The function to guard.
        :type func: collections.abc.Callable

        :returns: The guarded function.
        :rtype: collections.abc.Callable
        """

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            """
            Call the guarded function and return the fallback if it raises.

            :param args: Positional arguments passed on to the function.

            :param kwargs: Keyword arguments passed on to the function.

            :returns: What the function returns, or the fallback after a failure.
            :rtype: :class:`~typing.Any`
            """

            try:
                return func(*args, **kwargs)
            except Exception as exc:  # NOQA
                key = (func.__qualname__, repr(exc))

                if key not in _REPORTED:
                    _REPORTED.add(key)
                    _logger.error(f"circuit editor: {func.__qualname__} failed: {exc!r}\n{traceback.format_exc()}")

                return fallback() if callable(fallback) else fallback

        return wrapper

    return decorate


# The size of a wire's picture in the table, and in the panel on the right.
WIRE_TABLE_SIZE = (100, 25)
WIRE_PANEL_SIZE = (200, 50)


@dataclass
class WireInfo:
    """
    One distinct wire part used in a circuit.

    A circuit does not use one wire throughout: where it branches off a splice or
    another terminal the wire can change gauge, colour or construction. Wires and
    wire service loops made of the same part are one entry, in the order the circuit
    meets them, with what is specific to that part and the totals of the members
    that use it.

    * part_db_id: Catalog id of the part, ``None`` for members with no part.
    * part_number: The part's part number.
    * wires: How many wires of the circuit are this part.
    * loops: How many wire service loops of the circuit are this part.
    * length_mm: Total length of those members, in mm.
    * resistance: Total resistance of those members, in ohms.
    * weight_g: Total weight of those members, in grams.
    * max_amps: The most current any one of them carries.
    * bundled: Whether any of them is in a bundle.
    * gauge_awg: The part's AWG size.
    * gauge_mm2: The part's size in mm².
    * od_mm: The part's outside diameter in mm.
    * num_conductors: Number of conductors in the part.
    * shielded: Whether the part is shielded.
    * insulation: Name of the insulation material.
    * color_primary: Name of the primary colour.
    * color_stripe: Name of the stripe colour.
    * conductor: Description (or symbol) of the conductor's core material.
    * table_image: Picture at :data:`WIRE_TABLE_SIZE`.
    * panel_image: Picture at :data:`WIRE_PANEL_SIZE`.
    """

    part_db_id: bytes | None = None
    part_number: str = ""
    wires: int = 0
    loops: int = 0
    length_mm: float = 0.0
    resistance: float = 0.0
    weight_g: float = 0.0
    max_amps: float = 0.0
    bundled: bool = False
    gauge_awg: Any = None
    gauge_mm2: Any = None
    od_mm: float | None = None
    num_conductors: int = 1
    shielded: bool = False
    insulation: str | None = None
    color_primary: str | None = None
    color_stripe: str | None = None
    conductor: str | None = None
    # from images.build_wire, as QImage (drawn on the worker thread, where that is safe); _on_loaded and show_row make QPixmaps
    table_image: QtGui.QImage | QtGui.QPixmap | None = None
    panel_image: QtGui.QImage | QtGui.QPixmap | None = None


@dataclass
class CircuitRow:
    """
    Everything the table and the detail panel show about one circuit.

    Built by :func:`_build_row` on the worker thread. A circuit that cannot be
    read gets a stand-in row from :func:`_failed_row` instead.

    * circuit_db_id: Row id of the circuit.
    * circuit_num: The circuit's number.
    * net_name: The circuit's name.
    * notes: The circuit's notes.
    * from_connector: Housing name of the start terminal.
    * from_connector_image: Picture of that housing.
    * from_pin: Cavity name of the start terminal.
    * to_connectors: Housing names of the load terminals, comma separated.
    * to_connector_images: One picture per distinct load housing.
    * to_pins: Cavity names of the load terminals, comma separated.
    * wire_color_primary: Primary colour of the first wire part.
    * wire_color_stripe: Stripe colour of the first wire part.
    * wire_conductor_material: Conductor material of the first wire part.
    * wire_gauge_awg: AWG size of the first wire part.
    * wire_gauge_mm2: Size in mm² of the first wire part.
    * od_mm: Outside diameter of the first wire part, in mm.
    * num_conductors: Conductor count of the first wire part.
    * total_length_mm: Length of all wires and service loops, in mm.
    * total_resistance: Sum of their resistances, in ohms.
    * total_weight_g: Sum of their weights, in grams.
    * volts: The circuit's voltage.
    * total_load_a: Total current drawn, in amps.
    * voltage_drop_v: Largest voltage drop to any load, in volts.
    * voltage_drop_pct: That drop as a percentage of ``volts``.
    * bundle_names: Names of the bundles the circuit runs through.
    * bundle_db_ids: Row ids of those bundles.
    * issues: Design rule findings.
    * worst_severity: The most serious severity among ``issues``.
    * suggestions: Wire split suggestions.
    * wire_loads: Current in each wire and service loop, for the design rules.
    * hot_parts: Parts the solver finds over their temperature rating.
    * drop_checks: Actual and allowed voltage drop at each load.
    * max_wire_amps: The most current in any one wire or service loop.
    * wire_db_ids: Row ids of the circuit's wires (service loops excluded).
    * wires: One :class:`WireInfo` per distinct wire part.
    * start_terminal_db_id: Row id of the start terminal.
    * end_terminal_db_ids: Row ids of the load terminals.
    * build_error: Why the circuit could not be read, empty when it was.

    The single wire description fields are the FIRST wire's, which the design rules
    fall back on; every distinct wire is in ``wires``. The connector pictures are
    drawn on the worker thread as ``QImage``, which is safe there, and made into
    ``QPixmap`` on the GUI thread when the rows arrive.
    """

    circuit_db_id: bytes | None = None
    circuit_num: Any = None
    net_name: str = ""
    notes: str = ""
    from_connector: str = ""
    # drawn on the worker thread as QImage, which is safe there; _on_loaded makes them QPixmap on the GUI thread
    from_connector_image: QtGui.QImage | QtGui.QPixmap | None = None
    from_pin: str = ""
    to_connectors: str = ""
    to_connector_images: list[QtGui.QImage | QtGui.QPixmap] = field(default_factory=list)
    to_pins: str = ""
    # the FIRST wire's description, which the design rules fall back on; every distinct wire is in ``wires``
    wire_color_primary: str | None = None
    wire_color_stripe: str | None = None
    wire_conductor_material: str | None = None
    wire_gauge_awg: Any = None
    wire_gauge_mm2: Any = None
    od_mm: float | None = None
    num_conductors: int = 1
    total_length_mm: float = 0.0
    total_resistance: float = 0.0
    total_weight_g: float = 0.0
    volts: float = 0.0
    total_load_a: float = 0.0
    voltage_drop_v: float = 0.0
    voltage_drop_pct: float = 0.0
    bundle_names: list[str] = field(default_factory=list)
    bundle_db_ids: list[bytes] = field(default_factory=list)
    issues: list[_design_rules.DRTIssue] = field(default_factory=list)
    worst_severity: _design_rules.Severity = _design_rules.Severity.OK
    suggestions: list[_design_rules.SplitSuggestion] = field(default_factory=list)
    # what the solver finds, for the design rules (see _build_row)
    wire_loads: list[_design_rules.WireLoad] = field(default_factory=list)
    hot_parts: list[_design_rules.HotPart] = field(default_factory=list)
    drop_checks: list[_design_rules.DropCheck] = field(default_factory=list)
    max_wire_amps: float = 0.0
    wire_db_ids: list[bytes] = field(default_factory=list)
    # every distinct wire part of the circuit (wires and wire service loops), see WireInfo
    wires: list[WireInfo] = field(default_factory=list)
    start_terminal_db_id: bytes | None = None
    end_terminal_db_ids: list[bytes] = field(default_factory=list)
    # set when the circuit could not be read: the row stands in for it, saying so
    build_error: str = ""


# ---------------------------------------------------------------------------
# Columns
# ---------------------------------------------------------------------------
COL_STATUS = 0
COL_CIRCUIT_NUM = 1
COL_NET_NAME = 2
COL_FROM_CONN = 3
COL_FROM_PIN = 4
COL_TO_CONNS = 5
COL_TO_PIN = 6
COL_WIRE_COLOR = 7
COL_GAUGE = 8
COL_LENGTH_MM = 9
COL_RESISTANCE = 10
COL_LOAD_A = 11
COL_V_DROP_PCT = 12
COL_WEIGHT_G = 13
COL_BUNDLES = 14
COL_NOTES = 15

COLUMNS = ["▲", "Circuit #", "Net Name", "From", "From Pin", "To", "To Pin", "Wire",
           "Gauge", "Length (mm)", "Resistance (Ω)", "Load (A)",
           "V-Drop %", "Weight (g)", "Bundles", "Notes"]

EDITABLE_COLS = {COL_NET_NAME, COL_NOTES}
NUMERIC_COLS = {COL_LENGTH_MM, COL_RESISTANCE, COL_LOAD_A,
                COL_V_DROP_PCT, COL_WEIGHT_G}


@_check_types.do
def _number(value: Any) -> float:
    """
    A cell's value as a number to sort by.

    :param value: The cell's value.
    :type value: :class:`~typing.Any`

    :returns: The value as a float, or 0.0 for anything that is not a number.
    :rtype: float
    """

    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


_SEVERITY_ORDER = {severity: place for place, severity in enumerate(_design_rules.Severity)}

# What each sortable column is ordered by. The cells hold text, and as text "10" comes before "9".
_SORT_KEYS = {
    COL_STATUS: lambda row: _SEVERITY_ORDER[row.worst_severity],
    COL_CIRCUIT_NUM: lambda row: _number(row.circuit_num),
    COL_LENGTH_MM: lambda row: row.total_length_mm,
    COL_RESISTANCE: lambda row: row.total_resistance,
    COL_LOAD_A: lambda row: row.total_load_a,
    COL_V_DROP_PCT: lambda row: row.voltage_drop_pct,
    COL_WEIGHT_G: lambda row: row.total_weight_g
}


# ---------------------------------------------------------------------------
# Async DB builder
# ---------------------------------------------------------------------------
class _BuildWorker(QtCore.QObject):
    """
    Builds the table's rows off the GUI thread.

    It is moved to its own ``QThread`` and :meth:`run` is connected to the thread's
    ``started`` signal. Signals:

    * finished: The list of :class:`CircuitRow`, emitted however the build ends.
    * progress: Percentage of circuits read, 0 to 100.
    """

    # list[CircuitRow]
    finished: QtCore.SignalInstance = QtCore.Signal(list)

    # 0-100
    progress: QtCore.SignalInstance = QtCore.Signal(int)

    @_check_types.do
    def __init__(self, db: "_project_db.PJTTables"):
        """
        Remember which project to read.

        :param db: The project's tables.
        :type db: :class:`~harness_designer.database.project_db.PJTTables`
        """

        super().__init__()
        self._db = db

    @_check_types.do
    def run(self) -> None:
        """
        Build one row per circuit, run the design rules and emit the rows.

        A circuit that cannot be read is logged and gets an error row, and a failure in
        the design rules is logged and shown as a warning on that row. ``finished`` is
        always emitted, even if the whole build fails, because the panel will not start
        another build while it believes this one is still running.
        """

        rows: list[CircuitRow] = []

        try:
            circuits = list(self._db.pjt_circuits_table)
            n = max(len(circuits), 1)

            for i, circuit in enumerate(circuits):
                try:
                    rows.append(_build_row(circuit, self._db))
                except Exception as exc:  # NOQA
                    # a circuit that cannot be read gets a row that says so, not a silent gap in the table
                    _logger.error(f"circuit editor: could not read circuit {circuit.db_id!r}: {exc!r}")
                    rows.append(_failed_row(circuit, exc))

                self.progress.emit(int((i + 1) / n * 100))

            for row in rows:
                if row.build_error:
                    continue

                try:
                    row.issues = _design_rules.run_drt(row)
                    row.suggestions = _design_rules.generate_suggestions(row, self._db)
                except Exception as exc:  # NOQA
                    _logger.error(f"circuit editor: design rules failed for circuit {row.circuit_db_id!r}: {exc!r}")
                    row.issues = [_design_rules.DRTIssue(
                        _design_rules.Severity.WARNING, "RULES_FAILED",
                        f"The design rules could not be checked: {type(exc).__name__}: {exc}")]

                row.worst_severity = _design_rules.worst_severity(row.issues)

        except Exception as exc:  # NOQA
            _logger.error(f"circuit editor: building the table failed: {exc!r}")

        finally:
            # always tell the dock: it will not start another build while it believes this one is still running
            self.finished.emit(rows)


@_check_types.do
def _load_housing_image(housing_obj: "_pjt_housing.PJTHousing") -> QtGui.QImage | None:
    """
    Return the picture of a housing for the connector columns.

    Always returns ``None``: a ``PJTHousing`` has no image, icon or pixmap
    attribute to take one from, so the callers draw a placeholder instead. It is
    called on the worker thread, so a picture source added here must give a
    ``QImage``, not a ``QPixmap``.

    :param housing_obj: The housing.
    :type housing_obj: :class:`~harness_designer.database.project_db.pjt_housing.PJTHousing`

    :returns: ``None``.
    :rtype: QtGui.QImage | None
    """

    # PJTHousing has no image, icon or pixmap attribute, so no pixmap source
    # was ever found and this always returned None (see performance_notes).
    return None



@_check_types.do
def _unset(part: Any, id_attribute: str) -> bool:
    """
    Whether a catalog reference of a part is not set.

    Not set means no id, or the id the database uses for "none". That is the nil id
    for a lookup reference, but the nil id of the colours table is Black (colour
    code 0), so for a colour (``color_id``, ``stripe_color_id``) it is the separate
    "no color" id.

    :param part: The catalog part.
    :type part: :class:`~typing.Any`

    :param id_attribute: Name of the id attribute to test.
    :type id_attribute: str

    :returns: ``True`` if the reference is not set.
    :rtype: bool
    """

    value = getattr(part, id_attribute, None)

    if id_attribute.endswith("color_id"):
        return value is None or value == _id_generator.NO_COLOR_UUID.bytes

    return value is None or value == _id_generator.NIL_UUID.bytes


def _log_once(key: tuple[str, str], message: str) -> None:
    """
    Write an error to the log the first time its key is seen.

    A failure that repeats for every circuit is then reported once.

    :param key: What makes the failure distinct.
    :type key: tuple[str, str]

    :param message: Text to log.
    :type message: str
    """

    if key not in _REPORTED:
        _REPORTED.add(key)
        _logger.error(message)


# A wire's pictures by the generated picture, as (table image, panel image). Every wire that LOOKS the same (colours, jacket,
# shield; not size or part number) has the same picture object, so it shares these too. The generator keeps the full-size
# image itself; this keeps the two sizes made from it. Reset by EditorCircuitPanel.refresh().
_WIRE_IMAGES: dict[Any, tuple[QtGui.QImage, QtGui.QImage]] = {}


@_check_types.do
def _qimage(image: Any, size: tuple[int, int]) -> QtGui.QImage:
    """
    Make a ``QImage`` of a generated image that fits a size, aspect kept.

    A ``QImage`` (not a ``QPixmap``) because this runs on the worker thread.

    :param image: A :class:`~harness_designer.image.Image`.
    :type image: :class:`~typing.Any`

    :param size: ``(width, height)`` to fit inside.
    :type size: tuple[int, int]

    :returns: The resized picture.
    :rtype: QtGui.QImage
    """

    return QtGui.QImage.fromData(image.resize_keep_aspect(*size).png_data)


@_check_types.do
def _wire_part_images(part: Any) -> tuple[QtGui.QImage, QtGui.QImage]:
    """
    A wire part's picture, at the table size and at the panel size.

    ``images.build_wire`` decides which picture the part gets (single wire, twisted
    pair / triple, jacketed or shielded cable, coax); the parts editor, the
    peg-board table and the BOM make the same call. A part it cannot draw, or one
    it fails on (logged once), gets ``images.no_image``. The two sizes are cached
    by the picture they were made from.

    :param part: The catalog wire, or ``None`` for a member with no part.
    :type part: :class:`~typing.Any`

    :returns: ``(table image, panel image)``.
    :rtype: tuple[QtGui.QImage, QtGui.QImage]
    """

    source = None

    try:
        if part is not None:
            source = _image.images.build_wire(part)

    except Exception as exc:  # NOQA
        _log_once(("wire image", repr(exc)), f"circuit editor: could not build a wire image: {exc!r}")
        source = None

    if source is None:
        source = _image.images.no_image

    # keyed by the picture itself, which every wire that looks the same shares (colours, jacket, shield), not by the part
    if source not in _WIRE_IMAGES:
        _WIRE_IMAGES[source] = (_qimage(source, WIRE_TABLE_SIZE), _qimage(source, WIRE_PANEL_SIZE))

    return _WIRE_IMAGES[source]


@_check_types.do
def _table_pixmap(info: WireInfo) -> QtGui.QPixmap | None:
    """
    The table picture of a wire part as a ``QPixmap``.

    Call on the GUI thread only. The picture is converted once and kept on *info*.

    :param info: The wire part.
    :type info: :class:`WireInfo`

    :returns: The picture, or ``None`` if *info* has none.
    :rtype: QtGui.QPixmap | None
    """

    if isinstance(info.table_image, QtGui.QImage):
        info.table_image = QtGui.QPixmap.fromImage(info.table_image)

    return info.table_image


@_check_types.do
def _panel_pixmap(info: WireInfo) -> QtGui.QPixmap | None:
    """
    The panel picture of a wire part as a ``QPixmap``.

    Call on the GUI thread only. The picture is converted once and kept on *info*.

    :param info: The wire part.
    :type info: :class:`WireInfo`

    :returns: The picture, or ``None`` if *info* has none.
    :rtype: QtGui.QPixmap | None
    """

    if isinstance(info.panel_image, QtGui.QImage):
        info.panel_image = QtGui.QPixmap.fromImage(info.panel_image)

    return info.panel_image


@_check_types.do
def _new_wire_info(part: Any) -> WireInfo:
    """
    Describe one wire part: its properties and its pictures.

    The members using the part are added by :func:`_wire_infos`.

    :param part: The catalog wire, or ``None`` for a member with no part.
    :type part: :class:`~typing.Any`

    :returns: The description, with no members counted yet.
    :rtype: :class:`WireInfo`
    """

    info = WireInfo()
    info.table_image, info.panel_image = _wire_part_images(part)

    if part is None:
        return info

    info.part_db_id = part.db_id
    info.part_number = part.part_number or ""
    info.gauge_awg = part.size_awg
    info.gauge_mm2 = part.size_mm2
    info.od_mm = part.od_mm
    info.num_conductors = part.num_conductors or 1
    info.shielded = bool(part.shielded)

    if not _unset(part, "color_id"):
        info.color_primary = part.color.name or None

    if not _unset(part, "stripe_color_id"):
        info.color_stripe = part.stripe_color.name or None

    # The insulation is the wire's MATERIAL (a Material row); the conductor is its CORE material (a Plating).
    if not _unset(part, "material_id"):
        info.insulation = part.material.name or None

    if not _unset(part, "core_material_id"):
        core = part.core_material
        info.conductor = core.description or core.symbol or None

    return info


@_check_types.do
def _wire_infos(circuit: "_pjt_circuit.PJTCircuit", solution: Any) -> list[WireInfo]:
    """
    Every distinct wire part a circuit uses, with the members that use each.

    The parts are in the order the circuit meets them. Wire service loops count as
    wires. Members of one part are one entry: its count, its total length,
    resistance and weight, the most current any of them carries, and whether any is
    in a bundle.

    :param circuit: The circuit to read.
    :type circuit: :class:`~harness_designer.database.project_db.pjt_circuit.PJTCircuit`

    :param solution: What ``circuit.solve()`` found, or ``None`` when nothing could
                     be solved.
    :type solution: :class:`~harness_designer.database.project_db.circuit_solver.CircuitSolution` | None

    :returns: One :class:`WireInfo` per distinct part.
    :rtype: list[WireInfo]
    """

    infos: dict[bytes | None, WireInfo] = {}

    for is_loop, members in ((False, circuit.wires or []), (True, circuit.wire_service_loops or [])):
        for member in members:
            part = member.part
            key = part.db_id if part is not None else None
            info = infos.get(key)

            if info is None:
                info = infos[key] = _new_wire_info(part)

            if is_loop:
                info.loops += 1

                # a loop knows nothing of bundles: it is taken to be in one when any wire of the circuit is (wires come first)
                if any(other.bundled for other in infos.values()):
                    info.bundled = True
            else:
                info.wires += 1

                if member.bundles:
                    info.bundled = True

            info.length_mm += float(member.length_mm or 0)
            info.resistance += float(member.resistance or 0)
            info.weight_g += float(member.weight_g or 0)

            if solution is not None:
                info.max_amps = max(info.max_amps, abs(solution.amps.get(member.db_id, 0.0)))

    for info in infos.values():
        info.length_mm = round(info.length_mm, 2)
        info.resistance = round(info.resistance, 6)
        info.weight_g = round(info.weight_g, 4)
        info.max_amps = round(info.max_amps, 3)

    return list(infos.values())


@_check_types.do
def _wire_text(info: WireInfo) -> str:
    """
    The text of one wire part's card in the detail panel.

    Gives the part, what uses it, its construction, totals and maximum current.
    When the gauge is in the ampacity table, the limit (bundled or open-air) and
    the margin left are added.

    :param info: The wire part.
    :type info: :class:`WireInfo`

    :returns: One aligned ``label value`` line per property.
    :rtype: str
    """

    used = []

    if info.wires:
        used.append(f"{info.wires} wire{'' if info.wires == 1 else 's'}")

    if info.loops:
        used.append(f"{info.loops} wire service loop{'' if info.loops == 1 else 's'}")

    colour = info.color_primary or "unknown"
    if info.color_stripe:
        colour += f", stripe {info.color_stripe}"

    meters = info.length_mm / 1000
    lines = [
        ("Part:", info.part_number or "unknown"),
        ("Used by:", ", ".join(used) or "nothing"),
        ("Gauge:", _gauge_text(info.gauge_awg, info.gauge_mm2) or "unknown"),
        ("Insulation:", info.insulation or "unknown"),
        ("Color:", colour),
        ("Conductor:", info.conductor or "unknown"),
        ("OD:", f"{info.od_mm:.2f} mm" if info.od_mm is not None else "unknown"),
        ("Conductors:", f"{info.num_conductors}" + (" (shielded)" if info.shielded else "")),
        ("Length:", f"{info.length_mm:.1f} mm  /  {meters:.4f} m  /  {meters * 3.28084:.4f} ft"),
        ("Resistance:", f"{info.resistance:.6f} \u03a9"),
        ("Weight:", f"{info.weight_g:.4f} g"),
        ("Max current:", f"{info.max_amps:.3f} A"),
    ]

    awg = _design_rules.resolve_awg(info.gauge_awg, info.gauge_mm2)
    amp = None if awg is None else _design_rules.AWG_AMPACITY.get(awg)

    if amp:
        limit = amp[0] if info.bundled else amp[1]
        lines.append((f"Ampacity ({'bundled' if info.bundled else 'open-air'}):",
                      f"{limit:.1f} A   margin {limit - info.max_amps:+.2f} A"))

    return "\n".join(f"{label:<21}{value}" for label, value in lines)


@_check_types.do
def _add_wire_totals(r: CircuitRow, member: Any, kind: str, solution: Any, bundled: bool) -> None:
    """
    Count a wire, or a wire service loop, in the row.

    Its length, resistance and weight go into the circuit's totals, and the current
    it carries (what *solution* finds) into the inputs of the per-wire overcurrent
    rule.

    :param r: The row being built.
    :type r: :class:`CircuitRow`

    :param member: The wire or wire service loop.
    :type member: :class:`~typing.Any`

    :param kind: ``Wire`` or ``Wire service loop``, for the rule's message.
    :type kind: str

    :param solution: What ``circuit.solve()`` found, or ``None``.
    :type solution: :class:`~harness_designer.database.project_db.circuit_solver.CircuitSolution` | None

    :param bundled: Whether it is in a bundle, which sets the ampacity it is
                    checked against.
    :type bundled: bool
    """

    r.total_length_mm += float(member.length_mm or 0)
    r.total_resistance += float(member.resistance or 0)
    r.total_weight_g += float(member.weight_g or 0)

    if solution is not None:
        part = member.part
        amps = abs(solution.amps.get(member.db_id, 0.0))
        r.max_wire_amps = max(r.max_wire_amps, amps)
        r.wire_loads.append(_design_rules.WireLoad(
            _member_name(member, kind),
            _design_rules.resolve_awg(part.size_awg, part.size_mm2) if part else None,
            amps, bundled))


@_check_types.do
def _member_name(member: Any, kind: str) -> str:
    """
    How a part of a circuit is named in a message.

    :param member: The wire, wire service loop, splice or terminal.
    :type member: :class:`~typing.Any`

    :param kind: What it is, used when it has no name.
    :type kind: str

    :returns: Its name, or its kind and the start of its id.
    :rtype: str
    """

    try:
        name = member.name
    except Exception:  # NOQA
        name = None

    return name or f"{kind} {member.db_id.hex()[:8]}"


@_check_types.do
def _failed_row(circuit: "_pjt_circuit.PJTCircuit", error: Exception) -> CircuitRow:
    """
    Make the row for a circuit that could not be read.

    The row says so, instead of the circuit going missing from the table.

    :param circuit: The circuit that failed.
    :type circuit: :class:`~harness_designer.database.project_db.pjt_circuit.PJTCircuit`

    :param error: What was raised while reading it.
    :type error: Exception

    :returns: A row with an error issue and ``build_error`` set.
    :rtype: :class:`CircuitRow`
    """

    r = CircuitRow()

    try:
        r.circuit_db_id = circuit.db_id
        r.circuit_num = circuit.circuit_num
        r.net_name = circuit.name or ""
    except Exception:  # NOQA
        pass

    r.build_error = f"{type(error).__name__}: {error}"
    r.issues = [_design_rules.DRTIssue(
        _design_rules.Severity.ERROR, "ROW_FAILED", f"This circuit could not be read: {r.build_error}")]
    r.worst_severity = _design_rules.Severity.ERROR

    return r


@_check_types.do
def _build_row(circuit: "_pjt_circuit.PJTCircuit", db: "_project_db.PJTTables") -> CircuitRow:
    """
    Read one circuit into a table row.

    Runs on the worker thread. The circuit is solved once, and the load, the drop
    to each load, the current in each wire and the hot parts come from that
    solution. When nothing can be solved the total load is the sum of what the
    load terminals are rated for. Wire service loops are counted as wire in the
    totals and in the per-wire overcurrent rule.

    The design rules and split suggestions are not filled in here;
    :meth:`_BuildWorker.run` adds them.

    :param circuit: The circuit to read.
    :type circuit: :class:`~harness_designer.database.project_db.pjt_circuit.PJTCircuit`

    :param db: The project's tables. Not used.
    :type db: :class:`~harness_designer.database.project_db.PJTTables`

    :returns: The row.
    :rtype: :class:`CircuitRow`
    """

    r = CircuitRow()
    r.circuit_db_id = circuit.db_id
    r.circuit_num = circuit.circuit_num
    r.net_name = circuit.name or ""
    r.notes = circuit.notes or ""
    r.volts = float(circuit.volts or 0)

    # What the circuit really does (the current in every wire, the voltage reaching every load, how hot every part
    # runs), worked out once for this row. None when there is no voltage terminal, so nothing can be solved.
    try:
        solution = circuit.solve()
    except Exception as exc:  # NOQA
        _logger.error(f"circuit editor: could not solve circuit {circuit.db_id!r}: {exc!r}")
        solution = None

    # Start terminal
    st = circuit.start_terminal
    r.start_terminal_db_id = st.db_id if st else None
    if st:
        cav = st.cavity
        if cav:
            r.from_pin = cav.name or ""

            h = cav.housing
            if h:
                r.from_connector = h.name or ""
                # ── housing image ──────────────────────────────────
                raw_px = _load_housing_image(h)
                if raw_px:
                    r.from_connector_image = _bitmaps.scale_housing_image(
                        raw_px, _bitmaps.ROW_H)

                else:
                    r.from_connector_image = _bitmaps.placeholder_connector_image(
                        r.from_connector, _bitmaps.ROW_H)

    # End terminals
    to_conns, to_pins = [], []
    seen_housing_names: set[str] = set()

    for et in circuit.load_terminals or []:
        r.end_terminal_db_ids.append(et.db_id)

        # a terminal's voltage_drop is the drop the user ALLOWS at that load; what it really drops comes from the solver
        allowed = float(et.voltage_drop or 0)

        if solution is not None:
            drop = max(0.0, r.volts - solution.volts.get(et.db_id, r.volts))
            r.voltage_drop_v = max(r.voltage_drop_v, drop)
            r.drop_checks.append(_design_rules.DropCheck(_member_name(et, "Terminal"), drop, allowed))
        else:
            # nothing is solved, so all there is to show is what the loads are rated for
            r.total_load_a += float(et.load or 0)

        cav = et.cavity
        if cav:
            to_pins.append(cav.name or "")

            h = cav.housing
            if h:
                hname = h.name or ""
                to_conns.append(hname)

                # ── housing image (deduplicate same housing) ───────
                if hname not in seen_housing_names:
                    seen_housing_names.add(hname)

                    raw_px = _load_housing_image(h)
                    if raw_px:
                        r.to_connector_images.append(
                            _bitmaps.scale_housing_image(
                                raw_px, _bitmaps.ROW_H))
                    else:
                        r.to_connector_images.append(
                            _bitmaps.placeholder_connector_image(
                                hname, _bitmaps.ROW_H))

    r.to_connectors = ", ".join(dict.fromkeys(to_conns))
    r.to_pins = ", ".join(to_pins)

    if solution is not None:
        r.total_load_a = round(solution.total_amps, 3)

    if r.volts > 0 and r.voltage_drop_v > 0:
        r.voltage_drop_pct = round((r.voltage_drop_v / r.volts) * 100, 2)

    # Wires and wire service loops. A loop is wire too (user, 2026-10-25): its length, resistance and weight count towards the
    # totals, and the current it carries is checked like any wire's. A loop knows nothing of bundles, so it is taken to be in one
    # when any of the circuit's wires is (the stricter bundled ampacity then applies).
    wires_bundled = False

    for member in circuit.wires or []:
        r.wire_db_ids.append(member.db_id)
        bundled = bool(member.bundles)
        wires_bundled = wires_bundled or bundled
        _add_wire_totals(r, member, "Wire", solution, bundled)

    for member in circuit.wire_service_loops or []:
        _add_wire_totals(r, member, "Wire service loop", solution, wires_bundled)

    r.total_length_mm = round(r.total_length_mm,  2)
    r.total_resistance = round(r.total_resistance, 6)
    r.total_weight_g = round(r.total_weight_g,   4)

    # Every distinct wire the circuit uses, wires and wire service loops together. The wire changes where the circuit branches
    # off a splice or another terminal, so one wire's description is not the circuit's.
    r.wires = _wire_infos(circuit, solution)

    # The first one's description, which the design rules fall back on.
    if r.wires:
        first = r.wires[0]
        r.wire_color_primary = first.color_primary
        r.wire_color_stripe = first.color_stripe
        r.wire_conductor_material = first.conductor
        r.wire_gauge_awg = first.gauge_awg
        r.wire_gauge_mm2 = first.gauge_mm2
        r.od_mm = first.od_mm
        r.num_conductors = first.num_conductors

    # Bundle routing
    bundles = _bundles_for_circuit(circuit)
    r.bundle_db_ids = [bundle_id for bundle_id, _ in bundles]
    r.bundle_names = [name for _, name in bundles]

    # the parts the solver finds hotter than they are rated for, hottest first
    if solution is not None and solution.over_temp:
        members = {member.db_id: (kind, member)
                   for kind, group in (("Wire", circuit.wires), ("Wire service loop", circuit.wire_service_loops),
                                       ("Splice", circuit.splices), ("Terminal", circuit.terminals))
                   for member in group}

        for member_id in solution.over_temp:
            kind, member = members.get(member_id, (None, None))

            if member is not None and member.max_temp_c is not None:
                r.hot_parts.append(_design_rules.HotPart(
                    _member_name(member, kind), solution.temperature[member_id], member.max_temp_c))

        r.hot_parts.sort(key=lambda part: part.temperature_c, reverse=True)

    return r



@_check_types.do
def _bundles_for_circuit(circuit: "_pjt_circuit.PJTCircuit") -> list[tuple[bytes, str]]:
    """
    Return every bundle one of the circuit's wires runs through.

    A wire is in a bundle as ``PJTWire.bundles`` judges it: by the ``bundle_id``
    tag on its route rows, or, for a bundle none of whose wires carry the tag, by
    its concentric layers.

    :param circuit: The circuit to look at.
    :type circuit: :class:`~harness_designer.database.project_db.pjt_circuit.PJTCircuit`

    :returns: ``(id, name)`` for each bundle, once, in the order the circuit's
              wires meet them. A bundle with no name is called ``Unnamed bundle``.
    :rtype: list[tuple[bytes, str]]
    """

    found = {}

    for wire in circuit.wires:
        for bundle in wire.bundles:
            if bundle.db_id not in found:
                found[bundle.db_id] = bundle.name or "Unnamed bundle"

    return list(found.items())


# ---------------------------------------------------------------------------
# Qt Model
# ---------------------------------------------------------------------------
class CircuitTableModel(QtCore.QAbstractTableModel):
    """
    The table model holding one :class:`CircuitRow` per table row.

    Only the net name and notes can be edited; an edit is announced with
    ``cell_edited`` as ``(circuit id, column, new value)``. Rows can be dragged to
    reorder them, which changes the view's order only.

    ``data`` also gives the circuit id under ``UserRole`` and the whole
    :class:`CircuitRow` under ``UserRole + 1``.
    """

    # (circuit id, column, new value). The id is bytes, so the first argument is `object`: declared as `int` the
    # emit could not convert it, and the edit never reached _on_cell_edited.
    cell_edited: QtCore.SignalInstance = QtCore.Signal(object, int, object)

    @_check_types.do
    def __init__(self, parent: QtCore.QObject | None = None):
        """
        Create an empty model.

        :param parent: Qt parent object.
        :type parent: QtCore.QObject | None
        """

        super().__init__(parent)
        self._rows: list[CircuitRow] = []

    @_check_types.do
    def load(self, rows: list[CircuitRow]) -> None:
        """
        Replace all rows with a new list and reset the model.

        The list is kept, not copied.

        :param rows: The rows to show.
        :type rows: list[CircuitRow]
        """

        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    @_check_types.do
    def clear(self) -> None:
        """
        Remove every row.
        """

        self.beginResetModel()
        self._rows = []
        self.endResetModel()

    @_check_types.do
    def row_at(self, index: QtCore.QModelIndex) -> CircuitRow | None:
        """
        Return the row an index points into.

        :param index: An index of this model.
        :type index: QtCore.QModelIndex

        :returns: The row, or ``None`` if the index is out of range.
        :rtype: CircuitRow | None
        """

        r = index.row()

        if 0 <= r < len(self._rows):
            return self._rows[r]

    @_check_types.do
    def rowCount(self, p: QtCore.QModelIndex = QtCore.QModelIndex()) -> int:
        """
        Return the number of circuits.

        :param p: Parent index; not used.
        :type p: QtCore.QModelIndex

        :returns: The number of rows.
        :rtype: int
        """

        return len(self._rows)

    @_check_types.do
    def columnCount(self, p: QtCore.QModelIndex = QtCore.QModelIndex()) -> int:
        """
        Return the number of columns.

        :param p: Parent index; not used.
        :type p: QtCore.QModelIndex

        :returns: The length of :data:`COLUMNS`.
        :rtype: int
        """

        return len(COLUMNS)

    @_check_types.do
    def headerData(self, section: int, orientation: QtCore.Qt.Orientation,
                   role: int = QtCore.Qt.ItemDataRole.DisplayRole
                   ) -> str | QtGui.QFont | None:
        """
        Return the horizontal header's titles and bold font.

        :param section: Column number.
        :type section: int

        :param orientation: Which header is asking.
        :type orientation: QtCore.Qt.Orientation

        :param role: What is asked for.
        :type role: int

        :returns: The column title, a bold font, or ``None`` for anything else.
        :rtype: str | QtGui.QFont | None
        """

        if (
            role == QtCore.Qt.ItemDataRole.DisplayRole and
            orientation == QtCore.Qt.Orientation.Horizontal
        ):
            return COLUMNS[section]

        if (
            role == QtCore.Qt.ItemDataRole.FontRole and
            orientation == QtCore.Qt.Orientation.Horizontal
        ):
            f = QtGui.QFont()
            f.setBold(True)
            return f

    @_guarded(None)
    @_check_types.do
    def data(self, index: QtCore.QModelIndex,
             role: QtCore.Qt.ItemDataRole = QtCore.Qt.ItemDataRole.DisplayRole
             ) -> str | bytes | CircuitRow | QtGui.QBrush | QtCore.Qt.AlignmentFlag | None:
        """
        Return what a cell holds for a role.

        Supplies the cell text (none for the wire and connector columns, which the
        delegates draw), the circuit id and :class:`CircuitRow` under the two user
        roles, the status and voltage drop colours, the alignment and the tooltip.

        :param index: The cell.
        :type index: QtCore.QModelIndex

        :param role: What is asked for.
        :type role: QtCore.Qt.ItemDataRole

        :returns: The value for the role, or ``None`` when there is none.
        :rtype: str | bytes | CircuitRow | QtGui.QBrush | QtCore.Qt.AlignmentFlag | None
        """

        if not index.isValid():
            return None

        row = self._rows[index.row()]
        col = index.column()

        if role in (QtCore.Qt.ItemDataRole.DisplayRole,
                    QtCore.Qt.ItemDataRole.EditRole):

            if col == COL_STATUS:
                return _design_rules.SEV_ICO[row.worst_severity]

            if col == COL_WIRE_COLOR:
                return None   # drawn by delegate

            if col == COL_FROM_CONN:
                return None   # drawn by delegate

            if col == COL_TO_CONNS:
                return None   # drawn by delegate

            return _cell_text(row, col)

        if role == QtCore.Qt.ItemDataRole.UserRole:
            return row.circuit_db_id

        if role == QtCore.Qt.ItemDataRole.UserRole + 1:
            return row

        if role == QtCore.Qt.ItemDataRole.BackgroundRole:
            if col == COL_STATUS:
                return QtGui.QBrush(
                    QtGui.QColor(_design_rules.SEV_BG[row.worst_severity]))

            return QtGui.QBrush(QtCore.Qt.BrushStyle.NoBrush)

        if role == QtCore.Qt.ItemDataRole.ForegroundRole:
            if col == COL_STATUS:
                return QtGui.QBrush(
                    QtGui.QColor(_design_rules.SEV_FG[row.worst_severity]))

            if col == COL_V_DROP_PCT and row.voltage_drop_pct:
                if row.voltage_drop_pct > _design_rules.MAX_VDROP_PCT:
                    return QtGui.QBrush(QtGui.QColor("#ff7070"))

                if row.voltage_drop_pct > _design_rules.MAX_VDROP_PCT * 0.80:
                    return QtGui.QBrush(QtGui.QColor("#ffd060"))

            if col in EDITABLE_COLS:
                return QtGui.QBrush(QtGui.QColor("#a8d8ff"))

            return QtGui.QBrush(QtGui.QColor("#e0e0e0"))

        if role == QtCore.Qt.ItemDataRole.TextAlignmentRole:
            if col in NUMERIC_COLS | {COL_CIRCUIT_NUM, COL_STATUS}:
                return QtCore.Qt.AlignmentFlag.AlignCenter

            return (QtCore.Qt.AlignmentFlag.AlignLeft |
                    QtCore.Qt.AlignmentFlag.AlignVCenter)

        if role == QtCore.Qt.ItemDataRole.ToolTipRole:
            return _cell_tooltip(row, col)

        return None

    @_guarded(False)
    @_check_types.do
    def setData(self, index: QtCore.QModelIndex, value: Any,
                role: QtCore.Qt.ItemDataRole = QtCore.Qt.ItemDataRole.EditRole) -> bool:
        """
        Store an edited net name or notes value in its row.

        The row is changed and ``cell_edited`` is emitted; the panel writes the value
        to the database.

        :param index: The edited cell.
        :type index: QtCore.QModelIndex

        :param value: The new value.
        :type value: :class:`~typing.Any`

        :param role: Only ``EditRole`` is accepted.
        :type role: QtCore.Qt.ItemDataRole

        :returns: ``True`` if the value was stored.
        :rtype: bool
        """

        if not index.isValid() or role != QtCore.Qt.ItemDataRole.EditRole:
            return False

        row = self._rows[index.row()]
        col = index.column()
        if col not in EDITABLE_COLS:
            return False

        if col == COL_NET_NAME:
            row.net_name = value
        elif col == COL_NOTES:
            row.notes = value

        self.dataChanged.emit(
            index, index, [QtCore.Qt.ItemDataRole.DisplayRole])

        self.cell_edited.emit(row.circuit_db_id, col, value)

        return True

    @_check_types.do
    def flags(self, index: QtCore.QModelIndex) -> QtCore.Qt.ItemFlag:
        """
        Return the item flags of a cell.

        Every cell can be selected, dragged and dropped on; the net name and notes
        columns can also be edited.

        :param index: The cell.
        :type index: QtCore.QModelIndex

        :returns: The flags.
        :rtype: QtCore.Qt.ItemFlag
        """

        f = (QtCore.Qt.ItemFlag.ItemIsEnabled |
             QtCore.Qt.ItemFlag.ItemIsSelectable |
             QtCore.Qt.ItemFlag.ItemIsDragEnabled |
             QtCore.Qt.ItemFlag.ItemIsDropEnabled)

        if index.column() in EDITABLE_COLS:
            f |= QtCore.Qt.ItemFlag.ItemIsEditable

        return f

    MIME = "application/x-harness-circuit-rows"

    @_check_types.do
    def supportedDropActions(self) -> QtCore.Qt.DropAction:
        """
        Say that dropped rows are moved, not copied.

        :returns: ``MoveAction``.
        :rtype: QtCore.Qt.DropAction
        """

        return QtCore.Qt.DropAction.MoveAction

    @_check_types.do
    def mimeTypes(self) -> list[str]:
        """
        Return the one MIME type dragged rows are offered as.

        :returns: A list holding :attr:`MIME`.
        :rtype: list[str]
        """

        return [self.MIME]

    @_guarded(QtCore.QMimeData)
    @_check_types.do
    def mimeData(self, indexes: list[QtCore.QModelIndex]) -> QtCore.QMimeData:
        """
        Pack the dragged rows for a drag and drop.

        The payload is ``id,row,id,row,...`` with each circuit id in hex, one pair per
        distinct row among *indexes*.

        :param indexes: The dragged cells.
        :type indexes: list[QtCore.QModelIndex]

        :returns: The data to drag; empty if packing fails.
        :rtype: QtCore.QMimeData
        """

        seen, payload = set(), []
        for idx in indexes:
            r = idx.row()
            if r not in seen:
                seen.add(r)
                payload.append(f"{(self._rows[r].circuit_db_id or b'').hex()},{r}")

        m = QtCore.QMimeData()
        m.setData(self.MIME, QtCore.QByteArray(",".join(payload).encode()))

        return m

    @_guarded(False)
    @_check_types.do
    def dropMimeData(self, data: QtCore.QMimeData, action: QtCore.Qt.DropAction,
                     row: int, col: int, parent: QtCore.QModelIndex) -> bool:
        """
        Move the dragged rows to where they were dropped.

        Only the order of the rows in the model changes; nothing is saved.

        :param data: The dragged data, as made by :meth:`mimeData`.
        :type data: QtCore.QMimeData

        :param action: The drop action; not used.
        :type action: QtCore.Qt.DropAction

        :param row: Row to insert before, or a negative number for the end.
        :type row: int

        :param col: Column of the drop; not used.
        :type col: int

        :param parent: Parent index of the drop; not used.
        :type parent: QtCore.QModelIndex

        :returns: ``True`` if rows were moved.
        :rtype: bool
        """

        if not data.hasFormat(self.MIME):
            return False

        # "id,row,id,row,...": the ids are hex, so the rows are the odd tokens
        toks = bytes(data.data(self.MIME)).decode().split(",")
        indexes = sorted({int(token) for token in toks[1::2] if token.isdigit()})
        indexes = [i for i in indexes if 0 <= i < len(self._rows)]

        if not indexes:
            return False

        target = row if row >= 0 else len(self._rows)

        # the rows leaving from above the drop point move it up by that many places
        target -= sum(1 for i in indexes if i < target)

        self.beginResetModel()
        moved = [self._rows[i] for i in indexes]

        for i in reversed(indexes):
            del self._rows[i]

        self._rows[target:target] = moved
        self.endResetModel()

        return True


# ---------------------------------------------------------------------------
# Filter proxy
# ---------------------------------------------------------------------------
class CircuitFilterProxy(QtCore.QSortFilterProxyModel):
    """
    Filters and sorts the circuit rows by search text and severity.
    """

    @_check_types.do
    def __init__(self, parent: QtCore.QObject | None = None):
        """
        Create the proxy with no filter set.

        :param parent: Qt parent object.
        :type parent: QtCore.QObject | None
        """

        super().__init__(parent)
        self._text = ""
        self._severities = set(_design_rules.Severity)
        self.setFilterCaseSensitivity(QtCore.Qt.CaseSensitivity.CaseInsensitive)

    @_check_types.do
    def set_filter(self, text: str) -> None:
        """
        Set the search text and filter the rows again.

        :param text: Text to look for, without regard to case. Empty shows every row.
        :type text: str
        """

        self._text = text.lower()
        self.invalidateFilter()

    @_check_types.do
    def set_severities(self, severities: set[_design_rules.Severity]) -> None:
        """
        Set the severities to show and filter the rows again.

        :param severities: A row is shown when its worst severity is one of these. All of
            them are shown until this is called, an empty set shows no row.
        :type severities: set[:class:`~harness_designer.ui.editor_circuit.design_rules.Severity`]
        """

        self._severities = severities
        self.invalidateFilter()

    @_guarded(False)
    @_check_types.do
    def lessThan(self, left: QtCore.QModelIndex, right: QtCore.QModelIndex) -> bool:
        """
        Compare two cells for sorting.

        Numeric columns are ordered by their numbers (as text, 10 would come before 9)
        and the status column by how bad it is. Other columns are compared as Qt does.

        :param left: One cell.
        :type left: QtCore.QModelIndex

        :param right: The cell to compare it with.
        :type right: QtCore.QModelIndex

        :returns: ``True`` if *left* sorts before *right*.
        :rtype: bool
        """

        key = _SORT_KEYS.get(left.column())

        if key is not None:
            model = self.sourceModel()
            first = model.data(left, QtCore.Qt.ItemDataRole.UserRole + 1)
            second = model.data(right, QtCore.Qt.ItemDataRole.UserRole + 1)

            if first is not None and second is not None:
                return key(first) < key(second)

        return super().lessThan(left, right)

    @_guarded(True)
    @_check_types.do
    def filterAcceptsRow(self, src_row: int, src_parent: QtCore.QModelIndex) -> bool:
        """
        Decide whether a row passes the severity and text filters.

        The text is looked for in the displayed cells and in the connector names, which
        the delegates draw and so are not in the display data.

        :param src_row: Row number in the source model.
        :type src_row: int

        :param src_parent: Parent index in the source model.
        :type src_parent: QtCore.QModelIndex

        :returns: ``True`` to show the row, also if the test itself fails.
        :rtype: bool
        """

        model = self.sourceModel()
        row: CircuitRow = model.data(
            model.index(src_row, 0, src_parent),
            QtCore.Qt.ItemDataRole.UserRole + 1)

        if row is None:
            return True

        if row.worst_severity not in self._severities:
            return False

        if not self._text:
            return True

        for col in range(model.columnCount()):
            v = model.data(
                model.index(src_row, col, src_parent),
                QtCore.Qt.ItemDataRole.DisplayRole)

            if v and self._text in str(v).lower():
                return True

        # also search connector names (not in display data)
        for s in (row.from_connector, row.to_connectors):
            if self._text in s.lower():
                return True

        return False


# ---------------------------------------------------------------------------
# ── Delegates ─────────────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

class WireDelegate(QtWidgets.QStyledItemDelegate):
    """
    Draws the Wire column: one picture for each distinct wire of the circuit.

    Wires and wire service loops both count, and the pictures are stacked. They are
    the generated wire pictures (``images.build_wire``) at
    :data:`WIRE_TABLE_SIZE`. A circuit whose wires are all the same part shows one;
    where it uses several (the wire changes when it branches off a splice or another
    terminal) the cell is made taller and they are stacked in it: the table sizes
    the row to what :meth:`sizeHint` asks for.
    """

    _MARGIN = 4   # px above, below and beside the pictures
    _GAP = 4      # px between two stacked pictures

    @staticmethod
    @_check_types.do
    def _pixmaps(row: CircuitRow) -> list[QtGui.QPixmap]:
        """
        The row's wire pictures that can be drawn.

        :param row: The circuit's row.
        :type row: :class:`CircuitRow`

        :returns: The pictures, in the order of ``row.wires``.
        :rtype: list[QtGui.QPixmap]
        """

        pixmaps = [_table_pixmap(info) for info in row.wires]

        return [px for px in pixmaps if px is not None and not px.isNull()]

    @_guarded(None)
    @_check_types.do
    def paint(self, painter: QtGui.QPainter, option: QtWidgets.QStyleOptionViewItem,
              index: QtCore.QModelIndex) -> None:
        """
        Draw the wire pictures centred in the cell.

        A dash is drawn when the circuit has no wires.

        :param painter: The painter.
        :type painter: QtGui.QPainter

        :param option: The item's style options.
        :type option: QtWidgets.QStyleOptionViewItem

        :param index: The item.
        :type index: QtCore.QModelIndex
        """

        self.initStyleOption(option, index)
        row: CircuitRow = index.data(QtCore.Qt.ItemDataRole.UserRole + 1)

        if row is None:
            super().paint(painter, option, index)
            return

        painter.save()

        if option.state & QtWidgets.QStyle.StateFlag.State_Selected:
            bg = option.palette.highlight()
        else:
            bg = QtGui.QBrush(QtGui.QColor("#1e1e1e"))

        painter.fillRect(option.rect, bg)

        pixmaps = self._pixmaps(row)

        if pixmaps:
            total = sum(px.height() for px in pixmaps) + self._GAP * (len(pixmaps) - 1)
            y = option.rect.top() + max(self._MARGIN, (option.rect.height() - total) // 2)

            for px in pixmaps:
                x = option.rect.left() + max(0, (option.rect.width() - px.width()) // 2)
                painter.drawPixmap(x, y, px)
                y += px.height() + self._GAP
        else:
            painter.setPen(QtGui.QColor("#888"))
            painter.drawText(option.rect, QtCore.Qt.AlignmentFlag.AlignCenter, "\u2014")

        painter.restore()

    @_guarded(lambda: QtCore.QSize(WIRE_TABLE_SIZE[0] + 12, _bitmaps.ROW_H))
    @_check_types.do
    def sizeHint(self, option: QtWidgets.QStyleOptionViewItem, index: QtCore.QModelIndex) -> QtCore.QSize:
        """
        Ask for a cell as tall as its stacked pictures.

        The cell is never shorter than a normal row.

        :param option: The item's style options.
        :type option: QtWidgets.QStyleOptionViewItem

        :param index: The item.
        :type index: QtCore.QModelIndex

        :returns: The size the cell wants.
        :rtype: QtCore.QSize
        """

        row: CircuitRow = index.data(QtCore.Qt.ItemDataRole.UserRole + 1)
        pixmaps = [] if row is None else self._pixmaps(row)
        width = max([px.width() for px in pixmaps] + [WIRE_TABLE_SIZE[0]]) + self._MARGIN * 2
        height = sum(px.height() for px in pixmaps) + self._GAP * max(0, len(pixmaps) - 1) + self._MARGIN * 2

        return QtCore.QSize(width, max(_bitmaps.ROW_H, height))


class ConnectorImageDelegate(QtWidgets.QStyledItemDelegate):
    """
    Draws the From and To columns as housing pictures side by side.

    The pictures are housing placeholders (or photos, if a source for them is ever
    found). The connector name is drawn as text only when there is no picture.
    Used for both ``COL_FROM_CONN`` and ``COL_TO_CONNS``.
    """

    _PADDING = 3

    @staticmethod
    @_check_types.do
    def _pixmaps_and_name(
        index: QtCore.QModelIndex
    ) -> tuple[list[QtGui.QPixmap], str]:
        """
        Return the pictures and the connector name of a From or To cell.

        Any column other than ``COL_FROM_CONN`` is treated as the To column.

        :param index: The cell.
        :type index: QtCore.QModelIndex

        :returns: ``(pictures, name)``; empty when the cell has no row.
        :rtype: tuple[list[QtGui.QPixmap], str]
        """

        row: CircuitRow = index.data(QtCore.Qt.ItemDataRole.UserRole + 1)
        if row is None:
            return [], ""

        col = index.column()
        if col == COL_FROM_CONN:
            if row.from_connector_image:
                imgs = [row.from_connector_image]
            else:
                imgs = []

            name = row.from_connector
        else:  # COL_TO_CONNS
            imgs = row.to_connector_images
            name = row.to_connectors

        return imgs, name

    @_guarded(None)
    @_check_types.do
    def paint(self, painter: QtGui.QPainter, option: QtWidgets.QStyleOptionViewItem,
              index: QtCore.QModelIndex) -> None:
        """
        Draw the housing pictures, or the connector name when there are none.

        :param painter: The painter.
        :type painter: QtGui.QPainter

        :param option: The item's style options.
        :type option: QtWidgets.QStyleOptionViewItem

        :param index: The item.
        :type index: QtCore.QModelIndex
        """

        self.initStyleOption(option, index)
        row: CircuitRow = index.data(QtCore.Qt.ItemDataRole.UserRole + 1)
        if row is None:
            super().paint(painter, option, index)
            return

        imgs, name = self._pixmaps_and_name(index)

        painter.save()

        # Background
        if option.state & QtWidgets.QStyle.StateFlag.State_Selected:
            bg = option.palette.highlight()
        else:
            bg = QtGui.QBrush(QtGui.QColor("#1e1e1e"))

        painter.fillRect(option.rect, bg)

        p = self._PADDING
        r = option.rect.adjusted(p, p, -p, -p)
        x = r.left()

        if imgs:
            for px in imgs:
                if px and not px.isNull():
                    draw_y = r.top() + max(0, (r.height() - px.height()) // 2)
                    painter.drawPixmap(x, draw_y, px)
                    x += px.width() + 3
        else:
            # No image at all — draw connector name as text
            painter.setPen(QtGui.QColor("#c8c8c8"))
            f = QtGui.QFont("monospace", 9)
            painter.setFont(f)
            painter.drawText(
                r, QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft,
                name or "—")

        painter.restore()

    @_guarded(lambda: QtCore.QSize(80, _bitmaps.ROW_H))
    @_check_types.do
    def sizeHint(self, option: QtWidgets.QStyleOptionViewItem, index: QtCore.QModelIndex) -> QtCore.QSize:
        """
        Ask for a cell wide enough for all of its pictures, at least 80 px.

        :param option: The item's style options.
        :type option: QtWidgets.QStyleOptionViewItem

        :param index: The item.
        :type index: QtCore.QModelIndex

        :returns: The size the cell wants.
        :rtype: QtCore.QSize
        """

        imgs, _ = self._pixmaps_and_name(index)
        total_w = sum((px.width() if px else 0) for px in imgs)
        total_w += max(0, len(imgs) - 1) * 3 + self._PADDING * 2

        return QtCore.QSize(max(total_w, 80), _bitmaps.ROW_H)


class NumericDelegate(QtWidgets.QStyledItemDelegate):
    """
    Formats the text of the numeric columns.
    """

    @_guarded("")
    @_check_types.do
    def displayText(self, value: str, locale: QtCore.QLocale) -> str:
        """
        Format a cell value for display.

        Whole numbers are shown without decimals and others with three. Text that is
        not a number (such as a percentage) is shown as it is.

        :param value: The value of the cell.
        :type value: str

        :param locale: The view's locale; not used.
        :type locale: QtCore.QLocale

        :returns: The text to show.
        :rtype: str
        """

        try:
            f = float(value)
            if f != int(f):
                return f"{f:.3f}"

            return str(int(f))

        except (TypeError, ValueError, OverflowError):
            if value is not None:
                return str(value)

            return "—"


# ---------------------------------------------------------------------------
# Detail panel
# ---------------------------------------------------------------------------
class CircuitDetailPanel(QtWidgets.QWidget):
    """
    The panel beside the table that details the selected circuit.

    It has a title and four tabs: totals and routing, one card per distinct wire,
    the design rule issues and the split suggestions.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None):
        """
        Build the title and the four tabs, with no circuit shown.

        :param parent: Qt parent widget.
        :type parent: QtWidgets.QWidget | None
        """

        super().__init__(parent)
        self.setStyleSheet("background:#1e1e1e; color:#e0e0e0;")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        self._title = QtWidgets.QLabel("No circuit selected")
        self._title.setStyleSheet(
            "font-size:13px; font-weight:bold; color:#ccc;")

        layout.addWidget(self._title)

        # Wire preview in detail panel

        tabs = self._tabs = QtWidgets.QTabWidget()
        tabs.setStyleSheet("""
            QTabWidget::pane { border:1px solid #3a3a3a; background:#1e1e1e; }
            QTabBar::tab { background:#2d2d2d; color:#aaa; padding:4px 12px; }
            QTabBar::tab:selected { background:#1e1e1e; color:#fff;
                                    border-bottom:2px solid #4a8fff; }
        """)

        layout.addWidget(tabs)

        @_check_types.do
        def _te() -> QtWidgets.QTextEdit:
            """
            Make a read-only, monospace text box for a tab.

            :returns: The text box.
            :rtype: QtWidgets.QTextEdit
            """

            w = QtWidgets.QTextEdit()
            w.setReadOnly(True)
            w.setStyleSheet(
                "background:#1e1e1e; color:#e0e0e0; border:none; "
                "font-family:monospace; font-size:11px;")

            return w

        self._totals = _te()
        tabs.addTab(self._totals,  "Totals & Routing")

        # one card per distinct wire of the circuit: its picture centred above what is specific to it
        self._wires_scroll = QtWidgets.QScrollArea()
        self._wires_scroll.setWidgetResizable(True)
        self._wires_scroll.setStyleSheet("QScrollArea { border:none; background:#1e1e1e; }")
        body = QtWidgets.QWidget()
        body.setStyleSheet("background:#1e1e1e;")
        self._wires_layout = QtWidgets.QVBoxLayout(body)
        self._wires_layout.setContentsMargins(6, 6, 6, 6)
        self._wires_layout.setSpacing(10)
        self._wires_scroll.setWidget(body)
        tabs.addTab(self._wires_scroll, "Wires")
        self._drt = QtWidgets.QTreeWidget()
        self._drt.setHeaderHidden(True)
        self._drt.setColumnCount(1)
        self._drt.setStyleSheet("QTreeWidget { background:#1e1e1e; color:#e0e0e0;"
                                " border:none; } "
                                "QTreeWidget::item:selected { background:#2a4a7f; }")

        tabs.addTab(self._drt, "DRT Issues")
        self._sugg = _te()
        tabs.addTab(self._sugg,    "Suggestions")

    # ── Housing image panel ───────────────────────────────────────────
    @staticmethod
    @_check_types.do
    def _make_connector_strip(row: CircuitRow) -> QtGui.QPixmap | None:
        """
        Compose the From and To housing pictures side by side in one pixmap.

        :param row: The circuit's row.
        :type row: :class:`CircuitRow`

        :returns: The combined picture, or ``None`` when the row has no pictures.
        :rtype: QtGui.QPixmap | None
        """

        all_px: list[QtGui.QPixmap] = []
        if row.from_connector_image and not row.from_connector_image.isNull():
            all_px.append(row.from_connector_image)

        for px in row.to_connector_images:
            if px and not px.isNull():
                all_px.append(px)

        if not all_px:
            return None

        gap = 8
        total_w = sum(p.width() for p in all_px) + gap * (len(all_px) - 1)
        total_h = max(p.height() for p in all_px)
        comp = QtGui.QPixmap(total_w, total_h)
        comp.fill(QtCore.Qt.GlobalColor.transparent)
        x = 0
        with _bitmaps.painting(comp) as ptr:
            for p in all_px:
                ptr.drawPixmap(x, (total_h - p.height()) // 2, p)
                x += p.width() + gap

        return comp

    @_check_types.do
    def _show_wires(self, row: CircuitRow | None) -> None:
        """
        Fill the Wires tab with one card per distinct wire of the circuit.

        Each card has the wire's picture centred above its data. The tab's title shows
        the count when there is more than one.

        :param row: The circuit's row, or ``None`` to empty the tab.
        :type row: CircuitRow | None
        """

        layout = self._wires_layout

        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()

            if widget is not None:
                # out of the panel now: deleteLater alone leaves it a child, and drawn, until the event loop gets to it
                widget.setParent(None)
                widget.deleteLater()

        wires = [] if row is None else row.wires
        self._tabs.setTabText(1, f"Wires ({len(wires)})" if len(wires) > 1 else "Wires")

        if not wires:
            note = QtWidgets.QLabel("No circuit selected" if row is None else "This circuit has no wires.")
            note.setStyleSheet("color:#888; padding:8px;")
            layout.addWidget(note)
            layout.addStretch(1)
            return

        for info in wires:
            card = QtWidgets.QFrame()
            card.setObjectName("wireCard")
            card.setStyleSheet("#wireCard { border:1px solid #3a3a3a; border-radius:4px; background:#222; }")

            box = QtWidgets.QVBoxLayout(card)
            box.setContentsMargins(8, 8, 8, 8)
            box.setSpacing(6)

            picture = QtWidgets.QLabel()
            pixmap = _panel_pixmap(info)

            if pixmap is not None:
                picture.setPixmap(pixmap)

            box.addWidget(picture, 0, QtCore.Qt.AlignmentFlag.AlignHCenter)

            text = QtWidgets.QLabel(_wire_text(info))
            text.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
            text.setStyleSheet("font-family:monospace; font-size:11px; color:#e0e0e0;")
            box.addWidget(text)

            layout.addWidget(card)

        layout.addStretch(1)

    @_check_types.do
    def show_row(self, row: CircuitRow | None) -> None:
        """
        Show a circuit in the title and the four tabs.

        :param row: The circuit's row, or ``None`` to clear the panel.
        :type row: CircuitRow | None
        """

        if row is None:
            self._title.setText("No circuit selected")
            self._show_wires(None)
            self._totals.clear()
            self._drt.clear()
            self._sugg.clear()

            return

        name = row.net_name or f"Circuit {row.circuit_num}"
        self._title.setText(f"  {name}")

        # ── Wire preview ──────────────────────────────────────────────
        self._show_wires(row)

        # ── Totals ────────────────────────────────────────────────────
        lm = row.total_length_mm / 1000
        txt = (
            f"  {'Wire parts:':<28} {len(row.wires)}  (see the Wires tab)\n\n"
            f"  {'Total length:':<28} {row.total_length_mm:.1f} mm\n"
            f"  {'':28} {lm:.4f} m   /   {lm*3.28084:.4f} ft\n\n"
            f"  {'Total resistance:':<28} {row.total_resistance:.6f} Ω\n"
            f"  {'Total weight:':<28} {row.total_weight_g:.4f} g\n\n"
            f"  {'System voltage:':<28} {row.volts:.1f} V\n"
            f"  {'Total load:':<28} {row.total_load_a:.3f} A\n"
            f"  {'Voltage drop:':<28} {row.voltage_drop_v:.4f} V  "
            f"({row.voltage_drop_pct:.2f} %)\n\n"
            f"  {'From:':<28} {row.from_connector}  pin {row.from_pin}\n"
            f"  {'To:':<28} {row.to_connectors}  pin {row.to_pins}\n\n"
            f"  {'Bundles traversed:':<28} "
            f"{', '.join(row.bundle_names) or 'None (free wire)'}\n"
        )
        self._totals.setPlainText(txt)

        # ── DRT ───────────────────────────────────────────────────────
        self._drt.clear()
        if not row.issues:
            item = QtWidgets.QTreeWidgetItem(["✓  No design rule violations"])
            item.setForeground(0, QtGui.QBrush(QtGui.QColor(
                _design_rules.SEV_FG[_design_rules.Severity.OK])))

            self._drt.addTopLevelItem(item)
            self._tabs.setTabText(2, "DRT Issues")
        else:
            for iss in row.issues:
                item = QtWidgets.QTreeWidgetItem(
                    [f"{_design_rules.SEV_ICO[iss.severity]}  [{iss.code}]  {iss.message}"])

                item.setForeground(0, QtGui.QBrush(
                    QtGui.QColor(_design_rules.SEV_FG[iss.severity])))

                self._drt.addTopLevelItem(item)

            ec = sum(1 for i in row.issues
                     if i.severity == _design_rules.Severity.ERROR)

            wc = sum(1 for i in row.issues
                     if i.severity == _design_rules.Severity.WARNING)

            self._tabs.setTabText(
                2, f"DRT Issues  ({ec}✕  {wc}⚠)" if (ec or wc) else "DRT Issues")

        # ── Suggestions ───────────────────────────────────────────────
        if not row.suggestions:
            self._sugg.setPlainText("No concentric-twist split suggestions.")
            self._tabs.setTabText(3, "Suggestions")
        else:
            lines = []
            for i, s in enumerate(row.suggestions, 1):
                lines += [
                    f"Suggestion {i}:",
                    f"  {s.reason}",
                    f"",
                    f"  Split:  1 × {s.original_awg} AWG ({s.original_mm2} mm²)",
                    f"      →   {s.num_parallel} × {s.suggested_awg} AWG "
                    f"({s.suggested_mm2} mm² each)",
                    f"  Combined area: {s.combined_mm2} mm²  "
                    f"(original: {s.original_mm2} mm²)",
                    "",
                ]
            self._sugg.setPlainText("\n".join(lines))
            self._tabs.setTabText(3, f"Suggestions ({len(row.suggestions)})")


# ---------------------------------------------------------------------------
# Table view
# ---------------------------------------------------------------------------
_TABLE_STYLE = """
    QTableView {
        background:#1e1e1e; alternate-background-color:#252525;
        color:#e0e0e0; gridline-color:#3a3a3a;
        selection-background-color:#2a4a7f; selection-color:#fff;
        font-size:12px;
    }
    QTableView::item:hover { background:#2e3e50; }
    QHeaderView::section {
        background:#2d2d2d; color:#ccc; border:1px solid #3a3a3a;
        padding:4px; font-weight:bold;
    }
    QScrollBar:vertical   { background:#1a1a1a; width:12px; }
    QScrollBar::handle:vertical { background:#444; border-radius:4px; }
    QScrollBar:horizontal { background:#1a1a1a; height:12px; }
    QScrollBar::handle:horizontal { background:#444; border-radius:4px; }
"""


class CircuitTableView(QtWidgets.QTableView):
    """
    The circuit table widget.

    Rows can be sorted and dragged, a right click offers Delete Circuit, and two
    signals report what the user does:

    * row_selected: The selected :class:`CircuitRow`, or ``None``.
    * delete_requested: Row id of the circuit whose deletion was chosen.
    """

    row_selected: QtCore.SignalInstance = QtCore.Signal(object)
    # the circuit id of the row whose Delete Circuit was chosen
    delete_requested: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame",
                 parent: QtWidgets.QWidget | None = None):
        """
        Set up selection, sorting, dragging and the column sizes.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param parent: Qt parent widget.
        :type parent: QtWidgets.QWidget | None
        """

        super().__init__(parent)
        self._mainframe = mainframe
        self.setStyleSheet(_TABLE_STYLE)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)

        self.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)

        self.setSortingEnabled(True)
        self.setWordWrap(False)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(QtCore.Qt.DropAction.MoveAction)

        vh = self.verticalHeader()
        vh.setDefaultSectionSize(_bitmaps.ROW_H)
        # a row is as tall as its tallest cell: the Wire column stacks a picture per distinct wire
        vh.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        vh.setVisible(False)

        hh = self.horizontalHeader()
        hh.setSectionResizeMode(
            COL_STATUS, QtWidgets.QHeaderView.ResizeMode.Fixed)

        self.setColumnWidth(COL_STATUS, 28)

        for col in (COL_NET_NAME, COL_BUNDLES, COL_NOTES):
            hh.setSectionResizeMode(
                col, QtWidgets.QHeaderView.ResizeMode.Stretch)

        for col in (COL_CIRCUIT_NUM, COL_FROM_PIN, COL_TO_PIN,
                    COL_GAUGE, COL_LOAD_A, COL_V_DROP_PCT):

            hh.setSectionResizeMode(
                col, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)

        # Give connector and wire columns a reasonable fixed width
        self.setColumnWidth(COL_FROM_CONN, 120)
        self.setColumnWidth(COL_TO_CONNS, 160)
        self.setColumnWidth(COL_WIRE_COLOR, WIRE_TABLE_SIZE[0] + 12)

    @_guarded(None)
    @_check_types.do
    def contextMenuEvent(self, event: QtGui.QContextMenuEvent) -> None:
        """
        Right-click a circuit for its menu: Delete Circuit.

        The clicked row is selected first. Choosing the action emits
        ``delete_requested``; nothing is deleted here.

        :param event: The context menu event.
        :type event: QtGui.QContextMenuEvent
        """

        index = self.indexAt(event.pos())

        if not index.isValid():
            return

        row: CircuitRow | None = index.data(QtCore.Qt.ItemDataRole.UserRole + 1)

        if row is None or row.circuit_db_id is None:
            return

        self.selectRow(index.row())

        menu = QtWidgets.QMenu(self)
        delete_action = menu.addAction("Delete Circuit\u2026")

        if self._choose_action(menu, event.globalPos()) is delete_action:
            self.delete_requested.emit(row.circuit_db_id)

    @_check_types.do
    def _choose_action(self, menu: QtWidgets.QMenu, global_pos: QtCore.QPoint) -> QtGui.QAction | None:
        """
        Show a menu and return the action the user chose.

        :param menu: The menu to show.
        :type menu: QtWidgets.QMenu

        :param global_pos: Screen position to show it at.
        :type global_pos: QtCore.QPoint

        :returns: The chosen action, or ``None``.
        :rtype: QtGui.QAction | None
        """

        return menu.exec(global_pos)

    @_guarded(None)
    @_check_types.do
    def selectionChanged(self, selected: QtCore.QItemSelection,
                         deselected: QtCore.QItemSelection) -> None:
        """
        Emit ``row_selected`` whenever the table's selection changes.

        :param selected: Items that became selected.
        :type selected: QtCore.QItemSelection

        :param deselected: Items that stopped being selected.
        :type deselected: QtCore.QItemSelection
        """

        super().selectionChanged(selected, deselected)
        self.row_selected.emit(self.selected_row())

    @_check_types.do
    def selected_row(self) -> CircuitRow | None:
        """
        Return the row that is selected in the table.

        With several rows selected the first one is returned. A sort/filter proxy
        model is mapped back to its source model.

        :returns: The selected row, or ``None`` when no row is selected.
        :rtype: CircuitRow | None
        """

        idxs = self.selectionModel().selectedRows()
        if not idxs:
            return None

        proxy = self.model()

        if isinstance(proxy, QtCore.QSortFilterProxyModel):
            si = proxy.mapToSource(idxs[0])
            sm = proxy.sourceModel()
        else:
            si = idxs[0]
            sm = proxy

        return sm.data(si, QtCore.Qt.ItemDataRole.UserRole + 1)


# ---------------------------------------------------------------------------
# Dock
# ---------------------------------------------------------------------------
class EditorCircuitPanel(QtWidgets.QWidget):
    """
    The circuit table and its detail panel, with a filter toolbar.

    :class:`~harness_designer.ui.editor_circuit.editor_circuit.EditorCircuit` puts
    it in the dock; ``MainFrame`` builds that, and :meth:`load_project` points the
    panel at a project (or at none, when it closes). The rows are built by a
    :class:`_BuildWorker` on its own thread.
    """

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Build the toolbar, the table with its delegates and the detail panel.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        super().__init__(mainframe)
        self._mainframe = mainframe
        self._project_db = None
        self._thread = None
        self._worker = None
        self._refresh_pending = False
        # the circuit that selecting a row selected (see _on_row_selected), so unselecting the row can deselect it
        self._selected_circuit_db_id: bytes | None = None

        self._model = CircuitTableModel(self)
        self._model.cell_edited.connect(self._on_cell_edited)

        self._proxy = CircuitFilterProxy(self)
        self._proxy.setSourceModel(self._model)

        self._wire_delegate = WireDelegate(self)
        self._conn_from_delegate = ConnectorImageDelegate(self)
        self._conn_to_delegate = ConnectorImageDelegate(self)

        self._view = CircuitTableView(mainframe, self)
        self._view.setModel(self._proxy)
        self._view.row_selected.connect(self._on_row_selected)
        self._view.delete_requested.connect(self._on_delete_requested)
        self._view.setItemDelegateForColumn(
            COL_WIRE_COLOR, self._wire_delegate)

        self._view.setItemDelegateForColumn(
            COL_FROM_CONN, self._conn_from_delegate)

        self._view.setItemDelegateForColumn(
            COL_TO_CONNS, self._conn_to_delegate)

        for col in NUMERIC_COLS:
            self._view.setItemDelegateForColumn(col, NumericDelegate(self))

        self._detail = CircuitDetailPanel()

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        splitter.addWidget(self._view)
        splitter.addWidget(self._detail)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([700, 300])
        splitter.setStyleSheet(
            "QSplitter::handle { background:#3a3a3a; width:2px; }")

        self._progress = QtWidgets.QProgressBar()
        self._progress.setFixedHeight(4)
        self._progress.setTextVisible(False)
        self._progress.setStyleSheet(
            "QProgressBar { background:#1a1a1a; border:none; }"
            "QProgressBar::chunk { background:#4a8fff; }")

        self._progress.hide()

        self._count_label = QtWidgets.QLabel("0 circuits  ")
        self._count_label.setStyleSheet("color:#888; padding-right:6px;")

        container = QtWidgets.QWidget()
        container.setStyleSheet("background:#1e1e1e;")
        lay = QtWidgets.QVBoxLayout(container)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._build_toolbar())
        lay.addWidget(splitter, 1)
        lay.addWidget(self._progress)
        # A plain panel, like every other editor's: the dock around it is the one DockBase makes. This used to be a
        # QDockWidget itself, which put a dock (its own title bar, float and close buttons) inside the dock.
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(container)

        self._model.modelReset.connect(self._update_count)
        self._proxy.rowsInserted.connect(self._update_count)
        self._proxy.rowsRemoved.connect(self._update_count)

    # ── Public ────────────────────────────────────────────────────────
    @_guarded(None)
    @_check_types.do
    def load_project(self, project_db: _Union["_project_db.PJTTables", None]) -> None:
        """
        Point the dock at a project, or at none when it closes.

        Rows are built when the dock is on screen: right away if it already is,
        otherwise in :meth:`showEvent`. A dock nobody opens costs nothing.

        :param project_db: The project's tables, or ``None`` to clear the dock.
        :type project_db: :class:`~harness_designer.database.project_db.PJTTables` | None
        """

        self._project_db = project_db

        if project_db is None or self.isVisible():
            self.refresh()

    @_guarded(None)
    @_check_types.do
    def showEvent(self, event: QtGui.QShowEvent) -> None:
        """
        Rebuild the rows whenever the dock is shown.

        What it lists is then current with the circuits made, merged or deleted since.

        :param event: The show event.
        :type event: QtGui.QShowEvent
        """

        super().showEvent(event)

        if self._project_db is not None:
            self.refresh()

    @_guarded(None)
    @_check_types.do
    def refresh(self) -> None:
        """
        Rebuild the rows from the project on a new worker thread.

        With no project the table is only cleared. If a build is already running,
        another is queued to start when it ends. The cached wire pictures are dropped
        first.
        """

        if self._project_db is None:
            self._model.clear()
            return

        if self._thread is not None and self._thread.isRunning():
            # a build is under way, perhaps for a project that has since closed: run again when it ends
            self._refresh_pending = True
            return

        # flush stale pixmaps on reload
        _WIRE_IMAGES.clear()

        self._progress.setValue(0)
        self._progress.show()
        self._thread = QtCore.QThread(self)
        self._worker = _BuildWorker(self._project_db)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)  # NOQA
        self._worker.progress.connect(self._progress.setValue)
        self._worker.finished.connect(self._on_loaded)
        self._worker.finished.connect(self._thread.quit)
        self._thread.finished.connect(self._on_thread_finished)
        self._thread.start()

    @_guarded(None)
    @_check_types.do
    def deselect_circuit(self, circuit_db_id: bytes) -> None:
        """
        Clear the table's selection if the selected row is this circuit's.

        Nothing is done for any other row.

        A circuit's views call this when the circuit is deselected
        (``Circuit.set_selected(False)``: the user clicked another object, or empty
        space, in an editor), so the table stops showing the circuit's row as selected.
        When it is the table that changed the selection, the row is no longer the
        selected one by the time the circuit asks, so this exits without doing anything
        and the two cannot loop.

        :param circuit_db_id: The circuit's row id.
        :type circuit_db_id: bytes
        """

        row = self._view.selected_row()

        if row is None or row.circuit_db_id != circuit_db_id:
            return

        self._view.clearSelection()

    @_guarded(None)
    @_check_types.do
    def highlight_circuit(self, circuit_db_id: bytes) -> None:
        """
        Select a circuit's row in the table and scroll to it.

        The current selection is cleared first, and stays cleared if the circuit has no
        row or its row is filtered out.

        :param circuit_db_id: The circuit's row id.
        :type circuit_db_id: bytes
        """

        self._view.clearSelection()
        for r in range(self._model.rowCount()):
            if self._model.data(self._model.index(r, 0),
                                QtCore.Qt.ItemDataRole.UserRole) == circuit_db_id:

                pi = self._proxy.mapFromSource(self._model.index(r, 0))

                if pi.isValid():
                    self._view.selectRow(pi.row())
                    self._view.scrollTo(pi)

                break

    # ── Private ───────────────────────────────────────────────────────
    @_check_types.do
    def _build_toolbar(self) -> QtWidgets.QToolBar:
        """
        Build the toolbar above the table.

        It holds the search box, the list of severities to show, Refresh, Clear
        (selection) and the circuit count.

        :returns: The toolbar.
        :rtype: QtWidgets.QToolBar
        """

        tb = QtWidgets.QToolBar()
        tb.setMovable(False)
        tb.setStyleSheet(
            "QToolBar { background:#2a2a2a; border:none; spacing:4px; padding:2px; }"
            "QToolButton { color:#ccc; padding:3px 8px; border-radius:3px; border:none; }"
            "QToolButton:hover { background:#3a3a3a; }"
        )

        tb.addWidget(QtWidgets.QLabel("  Filter: "))
        fe = self._filter_edit = QtWidgets.QLineEdit()
        fe.setPlaceholderText("Search circuits…")
        fe.setMaximumWidth(200)
        fe.setStyleSheet("QLineEdit { background:#1e1e1e; color:#ddd;"
                         " border:1px solid #555; border-radius:3px; padding:2px 6px; }")

        fe.textChanged.connect(self._proxy.set_filter)
        tb.addWidget(fe)

        tb.addSeparator()
        tb.addWidget(QtWidgets.QLabel("  Show: "))
        choice = self._sev_choice = _check_choice_ctrl.CheckChoiceCtrl(self)
        choice.ctrl.setStyleSheet("QComboBox { background:#2d2d2d; color:#ccc;"
                                  " border:1px solid #555; border-radius:3px; padding:2px 6px; }"
                                  "QComboBox QAbstractItemView { background:#2d2d2d; color:#ccc; }"
                                  # the native unticked box cannot be seen on the dark list
                                  "QComboBox QAbstractItemView::indicator:unchecked {"
                                  " width:11px; height:11px; border:1px solid #999;"
                                  " border-radius:2px; background:#1e1e1e; }")

        severities = ((_design_rules.Severity.ERROR, "Errors"),
                      (_design_rules.Severity.WARNING, "Warnings"),
                      (_design_rules.Severity.INFO, "Info"),
                      (_design_rules.Severity.OK, "OK"))
        choice.add_items(
            [f"{_design_rules.SEV_ICO[severity]} {name}" for severity, name in severities],
            checked=True, user_data=[severity for severity, _ in severities])

        choice.itemChanged.connect(self._on_sev_changed)
        tb.addWidget(choice)

        tb.addSeparator()
        act = QtGui.QAction("⟳ Refresh", self)
        act.triggered.connect(self.refresh)
        tb.addAction(act)
        act2 = QtGui.QAction("✕ Clear", self)
        act2.triggered.connect(self._view.clearSelection)
        tb.addAction(act2)

        sp = QtWidgets.QWidget()
        sp.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Preferred)

        tb.addWidget(sp)
        tb.addWidget(self._count_label)
        return tb

    @_guarded(None)
    @_check_types.do
    def _on_sev_changed(self, _: _check_choice_ctrl.CheckChoiceItem) -> None:
        """
        Show the rows of the severities ticked in the toolbar.

        :param _: Item that was ticked or unticked, all of them are read instead.
        :type _: :class:`~harness_designer.ui.widgets.check_choice_ctrl.CheckChoiceItem`
        """

        self._proxy.set_severities(
            {item.get_user_data() for item in self._sev_choice.get_checked_items()})

    @_guarded(None)
    @_check_types.do
    def _on_thread_finished(self) -> None:
        """
        Let go of the finished build's thread and worker.

        Another build is started if one was asked for while it ran.
        """

        thread, worker = self._thread, self._worker
        self._thread = self._worker = None

        if worker is not None:
            worker.deleteLater()

        if thread is not None:
            thread.deleteLater()

        if self._refresh_pending:
            self._refresh_pending = False
            self.refresh()

    @_guarded(None)
    @_check_types.do
    def _on_loaded(self, rows: list[CircuitRow]) -> None:
        """
        Put the rows a worker built into the table.

        Their pictures were drawn as ``QImage`` on the worker thread and are turned
        into ``QPixmap`` here, on the GUI thread. Rows from a build for a project that
        has since closed or changed are thrown away.

        :param rows: The rows the worker built.
        :type rows: list[CircuitRow]
        """

        # A build that was still running when the project closed or changed: its rows are for the wrong project.
        if self._project_db is None or self._worker is None or self._worker._db is not self._project_db:
            self._progress.hide()
            return

        # the connector pictures were drawn as QImage on the worker thread; a QPixmap may only be made on this one
        for row in rows:
            if isinstance(row.from_connector_image, QtGui.QImage):
                row.from_connector_image = QtGui.QPixmap.fromImage(row.from_connector_image)

            row.to_connector_images = [
                QtGui.QPixmap.fromImage(image) if isinstance(image, QtGui.QImage) else image
                for image in row.to_connector_images]

            for info in row.wires:
                _table_pixmap(info)

        self._model.load(rows)
        self._view.resizeColumnsToContents()
        # Re-enforce minimum widths for visual columns after resize
        self._view.setColumnWidth(
            COL_WIRE_COLOR, max(self._view.columnWidth(COL_WIRE_COLOR), WIRE_TABLE_SIZE[0] + 12))

        self._view.setColumnWidth(
            COL_FROM_CONN, max(self._view.columnWidth(COL_FROM_CONN), 100))

        self._view.setColumnWidth(
            COL_TO_CONNS, max(self._view.columnWidth(COL_TO_CONNS), 130))

        self._progress.hide()
        self._update_count()

    @_check_types.do
    def _confirm_delete(self, label: str, members: int) -> bool:
        """
        Ask whether to delete a circuit, saying that it cannot be undone.

        The default answer is No.

        :param label: What to call the circuit, e.g. ``#3 Fuel pump``.
        :type label: str

        :param members: How many wires, wire service loops, splices and terminals are
                        in it.
        :type members: int

        :returns: ``True`` to delete it.
        :rtype: bool
        """

        if members:
            what = (f"{members} object{'' if members == 1 else 's'} in it (wires, wire service loops, splices and terminals) "
                    f"will be taken out of the circuit. The objects themselves are kept.\n\n")
        else:
            what = "It has no wires, wire service loops, splices or terminals.\n\n"

        button = QtWidgets.QMessageBox.question(
            self, "Delete Circuit",
            f"Are you sure you want to delete circuit {label}?\n\n{what}This cannot be undone.",
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
            QtWidgets.QMessageBox.StandardButton.No)

        return button == QtWidgets.QMessageBox.StandardButton.Yes

    @_guarded(None)
    @_check_types.do
    def _on_delete_requested(self, circuit_db_id: bytes) -> None:
        """
        Delete the circuit whose Delete Circuit was chosen, after asking.

        Deleting a circuit clears the circuit of every wire, wire service loop, splice
        and terminal in it (``PJTCircuit.detach_members``: the column holds NULL); it
        never deletes them. The table is then rebuilt.

        :param circuit_db_id: The circuit's row id.
        :type circuit_db_id: bytes
        """

        project = self._mainframe.project

        if project is None:
            return

        circuit = _find_obj(project.circuits, circuit_db_id)

        if circuit is None:
            _logger.error(f"circuit editor: no circuit {circuit_db_id!r} to delete")
            return

        db_obj = circuit.db_obj
        members = (len(db_obj.wires) + len(db_obj.wire_service_loops) + len(db_obj.splices) + len(db_obj.terminals))

        if not self._confirm_delete(db_obj.label, members):
            return

        circuit.delete()

        self._detail.show_row(None)
        self.refresh()

    @_guarded(None)
    @_check_types.do
    def _on_row_selected(self, row: CircuitRow | None) -> None:
        """
        Show the selected row and keep the circuit's selection in step with it.

        The detail panel shows the row. The row's circuit is selected in the main
        window, which highlights all of its members. When the row is unselected, the
        circuit it had selected is deselected.

        :param row: The selected row, or ``None``.
        :type row: CircuitRow | None
        """

        self._detail.show_row(row)

        project = self._mainframe.project
        previous_id, self._selected_circuit_db_id = self._selected_circuit_db_id, None

        if row is None:
            # The row was unselected (empty space in the table, the row toggled off, a filter hiding it): deselect the circuit it had
            # selected, everywhere. When a click in an editor ended the selection this does nothing, because the circuit is already
            # deselected (it says so before its views call deselect_circuit, which is what cleared this row).
            if project is not None and previous_id is not None:
                previous = _find_obj(project.circuits, previous_id)

                if previous is not None and previous.is_selected:
                    previous.set_selected(False)

            return

        if project is None:
            return

        obj = _find_obj(project.circuits, row.circuit_db_id)
        if obj:
            self._selected_circuit_db_id = row.circuit_db_id
            # Selecting a circuit highlights all of its members (see
            # Circuit.set_selected); MainFrame.set_selected does not deselect
            # the previous selection, so do that first or two circuits stay lit.
            current = self._mainframe.get_selected()
            if current is not None and current is not obj:
                current.set_selected(False)

            self._mainframe.set_selected(obj)

    @_guarded(None)
    @_check_types.do
    def _on_cell_edited(self, circuit_db_id: bytes, col: int, value: Any) -> None:
        """
        Write an edited net name or notes value to the circuit.

        :param circuit_db_id: The circuit's row id.
        :type circuit_db_id: bytes

        :param col: Column that was edited.
        :type col: int

        :param value: The new value, stored as a string.
        :type value: :class:`~typing.Any`
        """

        if self._project_db is None:
            return
        try:
            c = self._project_db.pjt_circuits_table[circuit_db_id]
        except (KeyError, IndexError):
            return

        if col == COL_NET_NAME:
            c.name = str(value)

        elif col == COL_NOTES:
            c.notes = str(value)

    @_guarded(None)
    @_check_types.do
    def _update_count(self) -> None:
        """
        Show how many circuits are listed and how many have errors.

        Only the rows that pass the filter are counted. The label turns red when there
        are errors.
        """

        n = self._proxy.rowCount()
        errs = 0
        for r in range(self._proxy.rowCount()):
            shown = self._proxy.data(self._proxy.index(r, 0), QtCore.Qt.ItemDataRole.UserRole + 1)

            if shown is not None and shown.worst_severity == _design_rules.Severity.ERROR:
                errs += 1

        label = f"  {n} circuit{'s' if n!=1 else ''}"
        if errs:
            label += f"  ·  {errs} ✕ error{'s' if errs!=1 else ''}  "

        self._count_label.setText(label)
        self._count_label.setStyleSheet(
            "color:#ff7070; padding-right:6px;" if errs else "color:#888; padding-right:6px;")


# ---------------------------------------------------------------------------
# Cell text / tooltip helpers
# ---------------------------------------------------------------------------
@_check_types.do
def _cell_text(row: CircuitRow, col: int) -> str:
    """
    The text of a cell of the circuit table.

    :param row: The circuit's row.
    :type row: :class:`CircuitRow`

    :param col: Column number.
    :type col: int

    :returns: The text, empty for the columns a delegate draws.
    :rtype: str
    """

    m = {
        COL_CIRCUIT_NUM: row.circuit_num,
        COL_NET_NAME: row.net_name,
        COL_FROM_CONN: None,   # handled by delegate
        COL_FROM_PIN: row.from_pin,
        COL_TO_CONNS: None,   # handled by delegate
        COL_TO_PIN: row.to_pins,
        COL_WIRE_COLOR: None,   # handled by delegate
        COL_GAUGE: _gauge(row),
        COL_LENGTH_MM: row.total_length_mm,
        COL_RESISTANCE: row.total_resistance,
        COL_LOAD_A: row.total_load_a or None,
        COL_V_DROP_PCT: f"{row.voltage_drop_pct:.1f}%" if row.voltage_drop_pct else None,
        COL_WEIGHT_G: row.total_weight_g,
        COL_BUNDLES: ", ".join(row.bundle_names) if row.bundle_names else "—",
        COL_NOTES: row.notes,
    }
    v = m.get(col)

    return "" if v is None else str(v)


@_check_types.do
def _gauge(row: CircuitRow) -> str:
    """
    The gauges of the circuit's wires, for the Gauge column.

    :param row: The circuit's row.
    :type row: :class:`CircuitRow`

    :returns: Every distinct gauge once, comma separated, in the order the circuit
              meets them.
    :rtype: str
    """

    texts = []

    for info in row.wires:
        text = _gauge_text(info.gauge_awg, info.gauge_mm2)

        if text and text not in texts:
            texts.append(text)

    return ", ".join(texts)


@_check_types.do
def _gauge_text(awg: Any, mm2: Any) -> str:
    """
    One gauge as text, e.g. ``18 AWG / 0.75 mm²``.

    Whichever of the two the part has is included.

    :param awg: The AWG size, or ``None``.
    :type awg: :class:`~typing.Any`

    :param mm2: The size in mm², or ``None``.
    :type mm2: :class:`~typing.Any`

    :returns: The text, empty when both are ``None``.
    :rtype: str
    """

    p = []
    if awg is not None:
        p.append(f"{awg} AWG")

    if mm2 is not None:
        p.append(f"{mm2} mm²")

    return " / ".join(p)


@_check_types.do
def _cell_tooltip(row: CircuitRow, col: int) -> str:
    """
    The tooltip of a cell of the circuit table.

    :param row: The circuit's row.
    :type row: :class:`CircuitRow`

    :param col: Column number.
    :type col: int

    :returns: The tooltip text, empty when the cell has none.
    :rtype: str
    """

    if col in EDITABLE_COLS:
        return "Double-click to edit"

    if col == COL_LENGTH_MM and row.total_length_mm:
        mm = row.total_length_mm

        return (f"{mm:.1f} mm  ·  {mm/25.4:.3f} in  "
                f"·  {mm/304.8:.4f} ft  ·  {mm/1000:.4f} m")

    if col == COL_V_DROP_PCT:
        return (f"Drop: {row.voltage_drop_v:.4f} V  ({row.voltage_drop_pct:.2f} %)\n"
                f"Limit: {_design_rules.MAX_VDROP_PCT:.0f} %  on {row.volts:.1f} V")

    if col == COL_STATUS and row.issues:
        return "\n".join(f"{_design_rules.SEV_ICO[i.severity]} {i.message}" for i in row.issues)

    if col == COL_BUNDLES and row.bundle_names:
        return "Bundles traversed:\n" + "\n".join(f"  • {b}" for b in row.bundle_names)

    if col == COL_GAUGE:
        lines = []

        for info in row.wires:
            awg = _design_rules.resolve_awg(info.gauge_awg, info.gauge_mm2)
            amp = None if awg is None else _design_rules.AWG_AMPACITY.get(awg)

            if amp:
                lines.append(f"{info.part_number or 'wire'}:  {_gauge_text(info.gauge_awg, info.gauge_mm2)}\n"
                             f"    Bundled ampacity:   {amp[0]:.1f} A\n"
                             f"    Open-air ampacity:  {amp[1]:.1f} A\n"
                             f"    Currently:  {'bundled' if info.bundled else 'open air'}")

        return "\n".join(lines)

    if col == COL_WIRE_COLOR:
        lines = []

        for info in row.wires:
            colour = info.color_primary or "unknown"
            if info.color_stripe:
                colour += f" / {info.color_stripe}"

            lines.append(f"{info.part_number or 'wire'}:  {colour},  conductor {info.conductor or 'unknown'}")

        return "\n".join(lines)

    if col == COL_FROM_CONN:
        return row.from_connector or ""

    if col == COL_TO_CONNS:
        return row.to_connectors or ""

    return ""


@_check_types.do
def _find_obj(objs: _Union[list["_circuit.Circuit"], list["_wire.Wire"]], db_id: bytes) -> _Union["_circuit.Circuit", "_wire.Wire", None]:
    """
    Return the first object whose database id matches.

    :param objs: Project circuits or wires, as ``ObjectBase`` facades.
    :type objs: list[:class:`~harness_designer.objects.circuit.Circuit`] | list[:class:`~harness_designer.objects.wire.Wire`]

    :param db_id: Row id to look for.
    :type db_id: bytes

    :returns: The matching object, or ``None``, also if the search raises.
    :rtype: :class:`~harness_designer.objects.circuit.Circuit` | :class:`~harness_designer.objects.wire.Wire` | None
    """

    try:
        for obj in objs:
            if obj.db_obj.db_id == db_id:
                return obj

    except Exception:  # NOQA
        pass


