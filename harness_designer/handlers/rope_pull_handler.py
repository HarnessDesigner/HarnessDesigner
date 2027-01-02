# © 2025-2026 Kevin G. Schlosser

"""
Peg-board reconciliation for the ``rope_pull`` solver -- see
``BUNDLE_PLACEMENT.md`` sections 6/6b for the design, and
``rope_pull.rope_pull_py`` for the solver itself. Two entry points:

- :func:`resolve_rigid_move` -- called by a peg-board drag of anything
  that could be a wire/bundle anchor OR an interior waypoint
  (``drag_handlers.editor_pegboard.generic.Generic``). Takes EVERY real
  point the dragged object is about to move, each at its own position
  when the drag BEGAN (not the last frame), plus the one full delta the
  current mouse position implies for all of them together -- almost
  always a single point, except a Transition, which moves every one of
  its branches' own points together by the same rigid delta its own
  center moves by, and a bundle is anchored at a BRANCH's own point,
  never the transition's own center point. With rope pull on the points go
  exactly where the mouse takes them and the rest of the harness follows (see
  "Towing" below).
- :func:`realize_length_change` (for one already-known chain) and
  :func:`realize_3d_move` (for every chain anchored at one of several
  given 3D point ids -- the 3D-side counterpart of the "a Transition
  moves several points at once" case above) -- called after a 3D drag
  changes a wire's/bundle's real length, per ``BUNDLE_PLACEMENT.md``
  section 6's decided rule that a 3D length change must be realized in
  the peg-board view.

**Towing (user, 2026-12-28).** With rope pull on, a drag is what dragging a
harness across a floor is: :class:`_Tow` reads the board as rigid bodies
(connectors, transitions, cable breakouts, splices, service loops, free bundle
ends) joined by ropes (every bundle, and every piece of wire or cable outside
the bundles), and :mod:`~harness_designer.handlers.rope_tow` moves the dragged
body and lets the rest follow. A rope that would get longer than it is drags
what is at its far end along the rope's own direction, turning a connector or
transition to trail behind it, and so on outward. Nothing is anchored, so no
drag is ever refused or cut short. Pushing a connector toward its bundle puts
slack into the wires sticking out until they span half their length, then into
the first bundle, and never past it.

With rope pull off nothing but what is dragged moves: :func:`_evaluate_points`
checks that every chain touching it still reaches.

**Waypoint add/remove deferred to mouse-up (user's own spec,
2026-10-02).** A drag can run many frames a second, and the solver's
own ideal waypoint count for a span can change on almost any one of
them as the needed slack crosses a bump-count threshold -- inserting
or deleting a ``pjt_points_pegboard``/``pjt_bundle_layouts``/
``pjt_wire_layouts`` row every such frame would be real, continuous DB
churn for the whole length of a drag. So every frame of a drag runs
with :func:`_commit_points`'s ``in_progress`` on, which keeps the
database rows of every bundle and unrouted wire or cable unchanged --
:func:`_apply_mid_drag` works on an in-memory overlay of the chain's
route (:mod:`~harness_designer.rope_pull.offline_store`),
repositioning, giving up and taking back points there -- and the
release (:func:`finalize_drag`, run by
``objects.project.Project.end_gesture`` on the outermost gesture close)
writes that overlay as the route, exactly as it is drawn: nothing is
solved again, so nothing moves when the button is let go. Every OTHER
caller (:func:`realize_length_change`, a one-shot reconcile, not a
per-frame drag) always uses the real shape, same as before this existed.

**Bundles are locked on the wires (user, 2026-12-28).** Nothing of a wire or
cable slides into or out of a bundle. What sticks out of a bundle at each end,
and what runs free between two bundles, is as long as it is in the 3D view
(:func:`_stretches`); a bundle is as long as in 3D, and so is every wire that
is in none. A pull that a stretch cannot take up in bends moves what is on its
other end: the bundle's end, and with it the harness. The short straight exit a
wire leaves a bundle end or a connector by is part of that end, and turns with
it.

**Peg-board view only.** Nothing here runs for a 3D drag directly --
:func:`realize_length_change`/:func:`realize_3d_move` are triggered BY
one, but the work they do is entirely within the peg-board view's own point
graph. A bundle's/wire's real 3D length has no ceiling of its own today (3D is
the unconstrained source of truth the peg-board view must always match), so
there is nothing to tow while dragging something in 3D itself.

**Reconciling the solver's stateless output against persistent DB rows.**
``solve_chain`` recomputes a chain's ENTIRE interior waypoint list from
scratch every call (see ``rope_pull_py``'s own module docstring) -- it
has no notion of "this waypoint already existed". Naively replacing
every interior point every frame would delete and recreate the exact
``BundleLayout``/``WireLayout`` DB row (and live Python object) the user
is actively dragging in the WAYPOINT case, which would corrupt the
live drag session (the armed drag handler holds a direct reference to
that one object across every frame of the same drag). :func:`_reconcile_interior`
fixes this: the dragged point's own id (when there is one -- the
WAYPOINT case) is matched to its own exact position in the solver's
output (passed through unmodified, so an exact float match is reliable)
and kept, never deleted/recreated; every OTHER interior position reuses
an existing point row positionally where possible (just repositions it,
no DB churn for a small/typical change), only inserting a fresh
``pjt_points_pegboard`` + ``pjt_bundle_layouts``/``pjt_wire_layouts`` row
(mirroring ``handlers.wire_slack``'s own ``_add_waypoint_pegboard``
construction exactly) when the new list is longer than the old one, and
only deleting an existing layout's live facade object (via its own
``.delete()``, mirroring ``objects.bundle_layout.BundleLayout.delete``/
``objects.wire_layout.WireLayout.delete``) when the new list is shorter.
"""

from typing import TYPE_CHECKING, NamedTuple, Union as _Union
from collections.abc import Callable

import functools
import math
import uuid

import numpy as np

from .. import rope_pull as _rope_pull
from ..rope_pull import offline_store as _offline_store
from .. import config as _config
from ..geometry import point as _point
from ..geometry.angle import angle as _angle
from ..objects import bundle_layout as _bundle_layout
from ..objects import wire_layout as _wire_layout
from ..database.project_db import pjt_bundle as _pjt_bundle
from ..database.project_db import pjt_cable as _pjt_cable
from ..database.project_db import pjt_cable_path as _pjt_cable_path
from ..database.project_db import pjt_wire_path as _pjt_wire_path_runtime
from ..gl import scene_gate as _scene_gate
from . import wire_routing_handler as _wire_routing_handler
from . import rope_tow as _rope_tow
from . import rope_board as _rope_board
from .. import check_types as _check_types
from .. import debug as _debug
from .. import logger as _logger


if TYPE_CHECKING:
    from ..database.project_db.pjt_bases import PJTTables as _PJTTables
    from .. import ui as _ui
    from ..database.project_db import pjt_cable as _pjt_cable
    from ..database.project_db import pjt_wire as _pjt_wire
    from ..database.project_db import pjt_housing as _pjt_housing
    from ..database.project_db import pjt_transition as _pjt_transition
    from ..database.project_db import pjt_bundle_path as _pjt_bundle_path
    from ..database.project_db import pjt_wire_path as _pjt_wire_path
    from ..database.project_db import pjt_bundle_layout as _pjt_bundle_layout
    from ..database.project_db import pjt_wire_layout as _pjt_wire_layout


Config = _config.Config.editor_pegboard.rope_pull

# Floor on the diameter the fold limit (_fold_limit) is measured with, so a zero or missing diameter never makes a chain that cannot fold.
_MIN_FOLD_DIAMETER_MM = 1.0


def _short(point_id: bytes | None) -> str:
    """
    Shorten a point or row id to a few hex characters for the trace.

    Only the part of the id that tells two ids apart is kept.

    :param point_id: Point or row id.
    :type point_id: bytes | None

    :returns: Eight hex characters of the id, or ``'None'``.
    :rtype: str
    """

    if point_id is None:
        return 'None'

    return point_id.hex()[8:16]


def _xz(xz: tuple[float, float] | None) -> str:
    """
    Format a board position to 0.01 mm for the trace.

    :param xz: Peg-board position ``(x, z)``.
    :type xz: tuple[float, float] | None

    :returns: ``'(x, z)'``, or ``'None'``.
    :rtype: str
    """

    if xz is None:
        return 'None'

    return f'({xz[0]:.2f}, {xz[1]:.2f})'


def _label(chain_db_obj) -> str:
    """
    Describe what a chain is for the trace.

    Gives the chain's kind and short id; a lead of a cable's conductor says so
    and names the conductor.

    :param chain_db_obj: A bundle, cable or wire database row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: The label.
    :rtype: str
    """

    if isinstance(chain_db_obj, _pjt_cable.PJTCable):
        return f'cable {_short(chain_db_obj.db_id)}'

    if isinstance(chain_db_obj, _pjt_bundle.PJTBundle):
        return f'bundle {_short(chain_db_obj.db_id)}'

    if chain_db_obj.cable_conductor_id is not None:
        return f'lead {_short(chain_db_obj.db_id)} of conductor {_short(chain_db_obj.cable_conductor_id)}'

    return f'wire {_short(chain_db_obj.db_id)}'


def _trace(make_parts: Callable[[], tuple]) -> None:
    """
    Write one line of the solver's trace to the log.

    Nothing is written unless ``Config.trace`` is on. ``make_parts`` builds the
    parts of the line and is called only then, so a solve that is not traced
    pays for none of the formatting.

    :param make_parts: Returns the parts of the line.
    :type make_parts: Callable[[], tuple]
    """

    if Config.trace:
        _logger.info('[rope]', *make_parts())


@_check_types.do
def _is_wire_chain(chain_db_obj) -> bool:
    """
    Check whether a chain is a wire.

    A wire is the one kind of chain that attaches to terminals (stubs), is
    routed through bundles and transitions, and has a layout at each of its
    waypoints. A bundle has layouts but no stubs; a cable (a trunk whose ends
    are free) has none of the three, and its waypoints are bare points of
    ``pjt_cable_paths``.

    :param chain_db_obj: The chain's database row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: ``True`` for anything that is neither a bundle nor a cable.
    :rtype: bool
    """

    return not isinstance(chain_db_obj, (_pjt_bundle.PJTBundle, _pjt_cable.PJTCable))


@_check_types.do
def _route_tables(ptables: "_PJTTables", member) -> tuple:
    """
    Where the route of a wire or a cable is stored.

    :param ptables: The project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param member: The wire or cable row.
    :type member: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` |
                  :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: ``(path_table, layouts_table, layout_facade_cls)``; a cable has no
              layouts at its waypoints, so its last two are ``None``.
    :rtype: tuple
    """

    if isinstance(member, _pjt_cable.PJTCable):
        return ptables.pjt_cable_paths_table, None, None

    return ptables.pjt_wire_paths_table, ptables.pjt_wire_layouts_table, _wire_layout.WireLayout


@_check_types.do
def _read_routed_through(bundle_db_obj: "_pjt_bundle.PJTBundle") -> list:
    """
    Read from the project tables what :func:`_routed_through` returns.

    :param bundle_db_obj: The bundle row.
    :type bundle_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :returns: The wire and cable rows.
    :rtype: list
    """

    cables = [
        cable for cable in bundle_db_obj.cables
        if any(row.bundle_id == bundle_db_obj.db_id for row in cable.route_table.for_wire(cable.db_id, 'pegboard'))]

    return [*bundle_db_obj.wires, *cables]


@_check_types.do
def _routed_through(bundle_db_obj: "_pjt_bundle.PJTBundle") -> list:
    """
    The wires of a bundle, and the cables whose board routes run through it.

    A cable put in a bundle from its menu is in the bundle without running through it,
    so it has nothing here to follow the bundle.

    :param bundle_db_obj: The bundle row.
    :type bundle_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :returns: The wire and cable rows.
    :rtype: list
    """

    return _rope_board.board_for(bundle_db_obj.table.db).value(
        ('members', bundle_db_obj.db_id),
        functools.partial(_read_routed_through, bundle_db_obj))


@_debug.logfunc
@_check_types.do
def is_enabled() -> bool:
    """
    Check whether the rope-pull solver is on.

    It is ``Config.editor_pegboard.rope_pull.enabled``, toggled from the Peg
    Board toolbar. Off, drag handlers fall back to the per-edge length clamp and
    the 3D side does not re-solve the peg board.

    :returns: ``True`` when the solver is on.
    :rtype: bool
    """

    return bool(Config.enabled)


@_check_types.do
def _read_chain_diameter(
    chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire"]
) -> float:
    """
    Read from the project tables what :func:`_chain_diameter` returns.

    :param chain_db_obj: The chain.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: Diameter in millimetres.
    :rtype: float
    """

    from ..database.project_db import pjt_bundle as _pjt_bundle_runtime

    if isinstance(chain_db_obj, _pjt_bundle_runtime.PJTBundle):
        return float(chain_db_obj.diameter)

    if isinstance(chain_db_obj, _pjt_cable.PJTCable):
        # the thinner side of the trunk (a ribbon is wider than it is thick)
        return float(min(chain_db_obj.part.trunk_size))

    return float(chain_db_obj.part.od_mm)


@_debug.logfunc
@_check_types.do
def _chain_diameter(
    chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire"]
) -> float:
    """
    Get the diameter that the zig-zag rules scale by.

    This is a bundle's own effective diameter (``PJTBundle.diameter``, see
    :mod:`~harness_designer.handlers.bundle_diameter`), the thinner side of a
    cable's trunk (a ribbon is wider than it is thick), or a wire's outside
    diameter (``part.od_mm``).

    :param chain_db_obj: The chain.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: Diameter in millimetres.
    :rtype: float
    """

    return _rope_board.board_for(chain_db_obj.table.db).value(
        ('diameter', chain_db_obj.db_id),
        functools.partial(_read_chain_diameter, chain_db_obj))


@_debug.logfunc
@_check_types.do
def _structural_stub_ids(ptables: "_PJTTables", attach_point_id: bytes | None) -> list[bytes]:
    """
    Get the terminal and cavity wire-stub points at a wire's anchor.

    The real (canonical, never a per-wire clone) terminal/cavity
    wire-stub point ids anchored at *attach_point_id* -- a wire's own
    real start/stop anchor (``PJTTerminal.attach_position_pegboard_id``,
    the ONLY thing ``Terminal.add_wire`` ever uses as a wire's own
    start/stop_position, never an interior waypoint), nearest-the-
    terminal first: the terminal's own ``wire_position_pegboard``, then
    (only when seated in a cavity) that cavity's own
    ``wire_position_pegboard`` -- exactly ``Terminal.add_wire``'s own
    construction order for a 'start' attach (reversed on disk for a
    'stop' attach, but reading *backward* from a wire's own stop anchor
    lands on this same nearest-terminal-first order -- see
    :func:`_stub_boundary`, this function's only caller).

    These two points are fixed offsets from the terminal's/cavity's own
    structural geometry, already carried along rigidly whenever the
    terminal/housing moves (``Terminal._own_or_cloned_point_id``'s own
    ``parent_point_id`` -> ``PJTHousing._update_position3d``/
    ``_update_position_pegboard`` cascade) -- never something the
    rope-pull solver should reposition, or delete/recreate as an
    ordinary free zigzag waypoint, which is exactly what was happening
    before this existed: confirmed live, 2026-10-13, dragging a housing
    with only two wires attached visibly corrupted both wires' own
    near-terminal points, because ``solve_chain`` was being handed the
    terminal's raw ``attach_position_pegboard`` as its anchor and told
    these two fixed points were free interior slack, same as any
    ordinary bend. Empty when *attach_point_id* isn't a terminal's
    attach point at all (a free/dangling end, a splice, a wire-service-
    loop, ...).

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param attach_point_id: Peg-board point id of a wire's start or stop.
    :type attach_point_id: bytes | None

    :returns: The stub point ids, the terminal's first; empty when the point is
              not a terminal's attach point.
    :rtype: list[bytes]
    """

    if attach_point_id is None:
        return []

    rows = ptables.pjt_terminals_table.select('id', attach_point_pegboard_id=attach_point_id)
    if not rows:
        return []

    terminal = ptables.pjt_terminals_table[rows[0][0]]
    ids = []

    stub_id = terminal.wire_position_pegboard_id_raw
    if stub_id is not None:
        ids.append(stub_id)

    cavity_id = terminal.cavity_id
    if cavity_id is not None:
        cavity = ptables.pjt_cavities_table[cavity_id]
        cavity_stub_id = cavity.wire_position_pegboard_id_raw
        if cavity_stub_id is not None:
            ids.append(cavity_stub_id)

    return ids


@_debug.logfunc
@_check_types.do
def _canonical_point_id(points_table, point_id: bytes) -> bytes:
    """
    Get a point's canonical identity.

    That is the point itself, or the ``parent_point_id`` it was cloned from.
    Every terminal or cavity stub past the first wire on a terminal is a clone
    at the same spot, tagged this way so it still tracks the real point's future
    movement (see ``Terminal._own_or_cloned_point_id``).

    :param points_table: The peg-board points table.
    :type points_table: :class:`~harness_designer.database.project_db.pjt_point_pegboard.PJTPointsPegboardTable`

    :param point_id: Point to resolve.
    :type point_id: bytes

    :returns: The parent point's id if there is one, else ``point_id``.
    :rtype: bytes
    """

    parent_id = points_table[point_id].parent_point_id
    return parent_id if parent_id is not None else point_id


# Wires already reported by _stub_boundary as not starting with their terminal's/cavity's stub points (reported once each).
_unmatched_stub_wires: set[bytes] = set()


@_check_types.do
def _read_stub_boundary(ptables: "_PJTTables", wire_db_obj: "_pjt_wire.PJTWire") -> tuple[int, int]:
    """
    Read from the project tables what :func:`_stub_boundary` returns.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param wire_db_obj: The wire's database row.
    :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :returns: ``(leading, trailing)``: how many interior points at the start and
              at the stop are stubs.
    :rtype: tuple[int, int]
    """

    old_ids = list(ptables.pjt_wire_paths_table.point_ids(wire_db_obj.db_id, 'pegboard'))
    points_table = ptables.pjt_points_pegboard_table

    @_check_types.do
    def count(expected_ids: list[bytes], from_tail: bool) -> int:
        """
        Count how many of the expected stub points are on one end.

        Counting stops at the first point whose canonical identity is not the
        expected one.

        :param expected_ids: Stub point ids, nearest the terminal first.
        :type expected_ids: list[bytes]

        :param from_tail: Walk the route backward from its stop end.
        :type from_tail: bool

        :returns: Number of leading matches.
        :rtype: int
        """

        found = 0
        for i, expected in enumerate(expected_ids):
            index = len(old_ids) - 1 - i if from_tail else i
            if index < 0 or index >= len(old_ids):
                break
            if _canonical_point_id(points_table, old_ids[index]) != expected:
                break
            found += 1
        return found

    start_expected = _structural_stub_ids(ptables, wire_db_obj.start_position_pegboard_id)
    stop_expected = _structural_stub_ids(ptables, wire_db_obj.stop_position_pegboard_id)

    leading = count(start_expected, False)
    trailing = count(stop_expected, True)

    # The part of a wire inside a housing (its terminal's and its cavity's stub, out to the back of the cavity) is found by those
    # stub points' ids. A wire whose board route does not start with them (made before the stubs were tagged, or damaged) has that
    # part counted as free wire: it is measured from the terminal, not from the back of the cavity.
    if (leading < len(start_expected) or trailing < len(stop_expected)) and wire_db_obj.db_id not in _unmatched_stub_wires:
        _unmatched_stub_wires.add(wire_db_obj.db_id)
        _logger.warning(
            f'wire {wire_db_obj.db_id.hex()}: its board route does not start with the stub points of its terminal/cavity '
            f'(found {leading} of {len(start_expected)} at the start, {trailing} of {len(stop_expected)} at the end): the part '
            f'inside the housing is measured as free wire')

    if leading + trailing > len(old_ids):
        overlap = leading + trailing - len(old_ids)
        if trailing >= leading:
            trailing -= overlap
        else:
            leading -= overlap

    return leading, trailing


@_debug.logfunc
@_check_types.do
def _stub_boundary(ptables: "_PJTTables", wire_db_obj: "_pjt_wire.PJTWire") -> tuple[int, int]:
    """
    Count the stub points at both ends of a wire's board route.

    How many of *wire_db_obj*'s own leading (start-side) and trailing
    (stop-side) peg-board interior waypoints are terminal/cavity
    structural stubs (see :func:`_structural_stub_ids`) -- ``(0, 0)``
    for either end that isn't attached to a terminal at all.

    Verifies identity (via :func:`_canonical_point_id`) against the
    expected ids rather than just trusting the expected count, so a
    chain that somehow doesn't match ``Terminal.add_wire``'s usual
    construction order degrades to excluding nothing for that end
    instead of silently excluding the wrong points. Clamped so the two
    ends' own counts can never overlap and claim the same point twice,
    for a wire short enough that its whole interior is just these
    stubs.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param wire_db_obj: The wire's database row.
    :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :returns: ``(leading, trailing)``: how many interior points at the start and
              at the stop are stubs.
    :rtype: tuple[int, int]
    """

    return _rope_board.board_for(ptables).value(
        ('stubs', wire_db_obj.db_id),
        functools.partial(_read_stub_boundary, ptables, wire_db_obj))


@_debug.logfunc
@_check_types.do
def stub_boundary_for_chain(
    ptables: "_PJTTables", chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire", "_pjt_cable.PJTCable"]
) -> tuple[int, int]:
    """
    Count the stub points at both ends of any chain.

    A bundle or a cable never attaches through a terminal the way a wire does,
    so both counts are zero for them (see :func:`_stub_boundary`).

    Public (no leading underscore): also used by
    :meth:`~harness_designer.handlers.wire_slack_handler.WireSlackHandler.register_pegboard`
    to decide which of a wire's structural stub points are rigidly coupled
    duplicates of the SAME housing move, and so do not each need their own
    binding (see that method's docstring).

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param chain_db_obj: The chain's database row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: ``(leading, trailing)`` stub counts.
    :rtype: tuple[int, int]
    """

    if not _is_wire_chain(chain_db_obj):
        return 0, 0

    return _stub_boundary(ptables, chain_db_obj)


@_debug.logfunc
@_check_types.do
def _distance3d(a: "_point.Point", b: "_point.Point") -> float:
    """
    Get the straight-line distance between two 3D points.

    :param a: First point.
    :type a: :class:`~harness_designer.geometry.point.Point`

    :param b: Second point.
    :type b: :class:`~harness_designer.geometry.point.Point`

    :returns: The distance.
    :rtype: float
    """

    dx = float(b.x) - float(a.x)
    dy = float(b.y) - float(a.y)
    dz = float(b.z) - float(a.z)
    return math.sqrt(dx * dx + dy * dy + dz * dz)


@_check_types.do
def _read_wire_stub_length3d(wire_db_obj: "_pjt_wire.PJTWire", leading: int, trailing: int) -> float:
    """
    Read from the project tables what :func:`_wire_stub_length3d` returns.

    :param wire_db_obj: The wire's database row.
    :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :param leading: Stub points at the start end.
    :type leading: int

    :param trailing: Stub points at the stop end.
    :type trailing: int

    :returns: Length in millimetres, 0.0 when both counts are zero.
    :rtype: float
    """

    if not leading and not trailing:
        return 0.0

    points = [wire_db_obj.start_position3d, *(wp.point for wp in wire_db_obj.waypoints3d),
              wire_db_obj.stop_position3d]

    total = 0.0
    if leading:
        for a, b in zip(points[:leading], points[1:leading + 1]):
            total += _distance3d(a, b)
    if trailing:
        for a, b in zip(points[-trailing - 1:-1], points[-trailing:]):
            total += _distance3d(a, b)
    return total


@_debug.logfunc
@_check_types.do
def _wire_stub_length3d(wire_db_obj: "_pjt_wire.PJTWire", leading: int, trailing: int) -> float:
    """
    Get the 3D length of a wire's stub segments.

    Real 3D length of *wire_db_obj*'s own leading/trailing structural
    stub segment(s) -- see :func:`_stub_boundary`. Walked over
    ``waypoints3d`` (not the peg-board list) since this is subtracted
    from ``length_mm``, itself a pure 3D measurement (see
    ``PJTWire.length_mm``'s own docstring).

    :param wire_db_obj: The wire's database row.
    :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :param leading: Stub points at the start end.
    :type leading: int

    :param trailing: Stub points at the stop end.
    :type trailing: int

    :returns: Length in millimetres, 0.0 when both counts are zero.
    :rtype: float
    """

    return _rope_board.board_for(wire_db_obj.table.db).value(
        ('stub length', wire_db_obj.db_id, leading, trailing),
        functools.partial(_read_wire_stub_length3d, wire_db_obj, leading, trailing))


@_check_types.do
def _read_tagged(ptables: "_PJTTables", wire_db_obj: "_pjt_wire.PJTWire", view: str) -> list[bool]:
    """
    Which points of a wire's or cable's route a bundle or a transition holds.

    :param ptables: The project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param wire_db_obj: The wire or cable row.
    :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :returns: One flag per route point.
    :rtype: list[bool]
    """

    rows = _route_tables(ptables, wire_db_obj)[0].for_wire(wire_db_obj.db_id, view)
    return [_is_tagged(row) for row in rows]


@_check_types.do
def _tagged_groups(tagged: list[bool], first_free: int, after_free: int) -> list[tuple[int, int, bool, bool]]:
    """
    Find each group of tagged points in a route, and whether an untagged point stands beside it.

    :param tagged: One flag per route point.
    :type tagged: list[bool]

    :param first_free: Index of the first point that is not a stub at the start end.
    :type first_free: int

    :param after_free: Index after the last point that is not a stub at the stop end.
    :type after_free: int

    :returns: ``(first_index, last_index, point_before, point_after)`` per group, in order.
    :rtype: list[tuple[int, int, bool, bool]]
    """

    groups: list[tuple[int, int, bool, bool]] = []
    n = len(tagged)
    i = 0

    while i < n:
        if not tagged[i]:
            i += 1
            continue

        start = i
        while i < n and tagged[i]:
            i += 1
        end = i - 1

        groups.append((start, end,
                       start > first_free and not tagged[start - 1],
                       end < after_free - 1 and not tagged[end + 1]))

    return groups


@_debug.logfunc
@_check_types.do
def _wire_protected_runs(
    ptables: "_PJTTables", wire_db_obj: "_pjt_wire.PJTWire", view: str,
) -> list[tuple[int, int]]:
    """
    Find the runs of a wire's route that its own solve may not touch.

    Contiguous runs of *wire_db_obj*'s own interior *view* points that
    a wire-level solve may never add, remove or reposition (user,
    2026-10-28): every point tagged ``bundle_id``/``transition_id``/
    ``transition_branch_id`` (shared with a bundle's own span, or a
    transition branch/centre -- BUNDLE_DESIGN.md 2.6/2.7, "etched in
    stone" until the wire is actually un-routed from it), plus its
    bracketing guard stub(s) -- untagged themselves, but immediately
    next to a tagged point (see ``wire_routing_handler.guard_points_at``/
    ``is_guard_point`` for the same ``bundle_id``-only check; generalized
    here to the transition tags too, since a bare transition pass-
    through -- no bundle plugged into either branch -- tags its two
    branch points and centre point but has no ``bundle_id`` anywhere).

    On the board an untagged point beside a tagged one is a guard only where
    the 3D route has one beside the same group. The other such points are bends
    this solver put there to take up slack: fixed as guards, the next solve
    would lay the whole 3D length in front of them again.

    The runs are ``(first_index, last_index)`` pairs, inclusive, indexing
    *wire_db_obj*'s own full interior point list for *view* (index 0 = its first
    interior waypoint) -- NOT adjusted for any terminal/cavity stub exclusion
    (:func:`_stub_boundary`), which the caller reconciles separately.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param wire_db_obj: The wire's database row.
    :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :param view: ``'pegboard'`` or ``'3d'``.
    :type view: str

    :returns: The runs in order, merged where they touch; empty for a wire with
              no tagged points.
    :rtype: list[tuple[int, int]]
    """

    board = _rope_board.board_for(ptables)
    if view == 'pegboard':
        tagged = [item.tagged for item in board.route(wire_db_obj.db_id, _route_tables(ptables, wire_db_obj)[0])]
    else:
        tagged = board.value(
            ('tags', view, wire_db_obj.db_id), functools.partial(_read_tagged, ptables, wire_db_obj, view))

    if not any(tagged):
        return []

    # The stub points inside a housing are never a bundle's guard, even where the route has none and they stand right next to it.
    leading, trailing = stub_boundary_for_chain(ptables, wire_db_obj)
    groups = _tagged_groups(tagged, leading, len(tagged) - trailing)

    if view == 'pegboard':
        tagged3d = board.value(('tags', '3d', wire_db_obj.db_id), functools.partial(_read_tagged, ptables, wire_db_obj, '3d'))
        groups3d = _tagged_groups(tagged3d, leading, len(tagged3d) - trailing)

        # when the two views disagree on the groups themselves, the callers refuse the wire: leave them as they are
        if len(groups3d) == len(groups):
            groups = [(first, last, before and before3d, after and after3d)
                      for (first, last, before, after), (_, _, before3d, after3d) in zip(groups, groups3d)]

    runs: list[tuple[int, int]] = []

    for first, last, before, after in groups:
        start = first
        end = last

        if before:
            start -= 1

        if after:
            end += 1

        if runs and start <= runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], max(runs[-1][1], end))
        else:
            runs.append((start, end))

    return runs


@_debug.logfunc
@_check_types.do
def _distance_sum(points: list) -> float:
    """
    Get the total 3D length walking through points in order.

    :param points: 3D points in order.
    :type points: list

    :returns: The summed length.
    :rtype: float
    """

    total = 0.0
    for a, b in zip(points, points[1:]):
        total += _distance3d(a, b)
    return total


# A point pulled exactly taut is stored as float32 (a few 1e-6 mm of error at ~50 mm),
# so re-reading it from the database can put a taut stretch a hair past its length;
# solve_chain's own default tolerance (1e-6) would then refuse it.
_STRETCH_TOLERANCE_MM = 1e-3

# Less slack than this between two things is none: a drag neither stops for it nor takes it for something to stop at.
_SLACK_MM = 1.0

# A drag that pushes is carried out in steps no longer than this, the length of an unhurried mouse move: the board is
# re-laid between steps, and one long push does not end up where the same push made a little at a time would.
_PUSH_STEP_MM = 4.0
# A connector has to come this much closer than it can to what it pushes before the move counts as a push.
_PUSH_INTO_MM = 0.05


@_check_types.do
def _read_wire_gap_lengths3d(
    ptables: "_PJTTables", wire_db_obj: "_pjt_wire.PJTWire",
    protected_runs: list[tuple[int, int]], leading: int, trailing: int,
) -> list[float] | None:
    """
    Read from the project tables what :func:`_wire_gap_lengths3d` returns.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param wire_db_obj: The wire's database row.
    :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :param protected_runs: The peg-board protected runs; only their number is
                           compared.
    :type protected_runs: list[tuple[int, int]]

    :param leading: Stub points at the start end.
    :type leading: int

    :param trailing: Stub points at the stop end.
    :type trailing: int

    :returns: The lengths in order, or ``None`` if the 3D route doesn't have the
              same number of protected runs.
    :rtype: list[float] | None
    """

    runs3d_full = _wire_protected_runs(ptables, wire_db_obj, '3d')
    if len(runs3d_full) != len(protected_runs):
        return None

    points3d_full = [wire_db_obj.start_position3d, *(wp.point for wp in wire_db_obj.waypoints3d),
                     wire_db_obj.stop_position3d]
    points3d = points3d_full[leading:len(points3d_full) - trailing]

    lengths: list[float] = []
    prev_end3d = -1
    for start3d, end3d in runs3d_full:
        start3d -= leading
        end3d -= leading
        lengths.append(_distance_sum(points3d[prev_end3d + 1:start3d + 2]))
        prev_end3d = end3d
    lengths.append(_distance_sum(points3d[prev_end3d + 1:]))
    return lengths


@_debug.logfunc
@_check_types.do
def _wire_gap_lengths3d(
    ptables: "_PJTTables", wire_db_obj: "_pjt_wire.PJTWire",
    protected_runs: list[tuple[int, int]], leading: int, trailing: int,
) -> list[float] | None:
    """
    Get the 3D length of each of a wire's free stretches.

    There are ``len(protected_runs) + 1`` stretches: start to the first run,
    between runs, and the last run to the stop, with terminal and cavity stubs
    excluded.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param wire_db_obj: The wire's database row.
    :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :param protected_runs: The peg-board protected runs; only their number is
                           compared.
    :type protected_runs: list[tuple[int, int]]

    :param leading: Stub points at the start end.
    :type leading: int

    :param trailing: Stub points at the stop end.
    :type trailing: int

    :returns: The lengths in order, or ``None`` if the 3D route doesn't have the
              same number of protected runs.
    :rtype: list[float] | None
    """

    return _rope_board.board_for(ptables).value(
        ('gap lengths', wire_db_obj.db_id, len(protected_runs), leading, trailing),
        functools.partial(_read_wire_gap_lengths3d, ptables, wire_db_obj, protected_runs, leading, trailing))


@_check_types.do
def _read_anchors(
    ptables: "_PJTTables", chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire"]
) -> tuple[bytes, bytes, float, int, int]:
    """
    The points a chain's free length runs between on the board, and that length.

    :param ptables: The project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param chain_db_obj: The bundle, wire or cable row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` |
                        :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :returns: The start and stop point ids, the length, and how many points at each end are inside a housing.
    :rtype: tuple[bytes, bytes, float, int, int]
    """

    start_id = chain_db_obj.start_position_pegboard_id
    stop_id = chain_db_obj.stop_position_pegboard_id
    length = chain_db_obj.length_mm
    leading, trailing = stub_boundary_for_chain(ptables, chain_db_obj)

    if leading or trailing:
        length -= _wire_stub_length3d(chain_db_obj, leading, trailing)
        ids = [waypoint.db_id for waypoint in chain_db_obj.waypoints_pegboard]

        if leading:
            start_id = ids[leading - 1]
        if trailing:
            stop_id = ids[-trailing]

    return start_id, stop_id, length, leading, trailing


@_debug.logfunc
@_check_types.do
def _anchors_and_length(
    ptables: "_PJTTables", chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire"]
) -> tuple[tuple[float, float], tuple[float, float], float, int, int]:
    """
    Get a chain's effective anchors and the length between them.

    *chain_db_obj*'s two EFFECTIVE peg-board anchors as plain
    ``(x, z)`` tuples, the EFFECTIVE length the rope-pull solver should
    treat as available slack between them, and the leading/trailing
    terminal-stub counts (see :func:`_stub_boundary`) every caller that
    touches this chain's own interior needs to exclude from it --
    exactly what ``rope_pull.solve_chain`` needs, plus what
    :func:`_reconcile_interior`/:func:`_apply_mid_drag` need, read fresh
    every call since ``length_mm`` has no cache/signal of its own
    (confirmed: a plain computed property, see its own docstring on
    ``PJTBundle``/``PJTWire``).

    For a bundle, or a wire whose end isn't attached to a terminal,
    "effective" is simply the chain's own real start/stop anchor and
    its real ``length_mm``, same as always. For a wire attached to a
    terminal, it instead means: past that terminal's own fixed
    wire-stub point (and, if seated, past its cavity's own wire-stub
    point too) -- see :func:`_structural_stub_ids` for why those points
    are never part of the solver's own free interior. The fixed 3D
    length of whatever stub segment(s) this excludes is subtracted from
    ``length_mm``, since that portion of the wire's real length is
    consumed by fixed housing/connector geometry, never available as 2D
    zigzag slack.

    A wire routed through a bundle or transition is not solved as one chain:
    each stretch of it outside the harness has its own length
    (:func:`_stretches`).

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param chain_db_obj: The chain's database row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: ``(start_xz, stop_xz, length, leading, trailing)``: the two
              effective anchors, the length available between them in
              millimetres and the stub counts.
    :rtype: tuple[tuple[float, float], tuple[float, float], float, int, int]
    """

    board = _rope_board.board_for(ptables)
    start_id, stop_id, length, leading, trailing = board.value(
        ('anchors', chain_db_obj.db_id), functools.partial(_read_anchors, ptables, chain_db_obj))

    return board.xz(start_id), board.xz(stop_id), length, leading, trailing


@_debug.logfunc
@_check_types.do
def _reconcile_segment(
    points_table, old_ids: list[bytes], new_interior: list[tuple[float, float]],
    pins: dict[bytes, tuple[float, float]]
) -> tuple[list[bytes], list[int], list[bytes]]:
    """
    Match one free segment's old points to its new positions.

    Resolve ONE free segment's own old point ids against its own new
    target positions -- the core reuse-by-position/insert/delete dance
    :func:`_reconcile_interior` used to do inline for a chain's WHOLE
    (single-segment) interior; factored out so
    :func:`_reconcile_wire_through_bundle` can run it once per free
    segment instead (see that function's own docstring for why a wire
    with a bundle/transition-routed run needs more than one). Each held
    bend of *pins* is matched against *new_interior* by exact value
    (never fuzzy float comparison) -- the solver echoes a held point's
    own target back unmodified, so this is reliable; see the module
    docstring's own "Reconciling..." section.

    :param points_table: The peg-board points table.
    :type points_table: :class:`~harness_designer.database.project_db.pjt_point_pegboard.PJTPointsPegboardTable`

    :param old_ids: The segment's current point ids in order.
    :type old_ids: list[bytes]

    :param new_interior: Target positions of the segment, in order.
    :type new_interior: list[tuple[float, float]]

    :param pins: Held bends and where each one is held: ``{point id: (x, z)}``.
                 Each keeps its point, wherever the solve put it in the route.
    :type pins: dict[bytes, tuple[float, float]]

    :returns: ``(final_ids, new_indexes, removed_ids)``: ``final_ids`` is
              parallel to ``new_interior``; ``new_indexes`` are the indexes into
              it that got a freshly inserted point (needing a new layout);
              ``removed_ids`` are old ids no longer used (needing their layout
              deleted).
    :rtype: tuple[list[bytes], list[int], list[bytes]]
    """

    old_ids = list(old_ids)

    held: dict[int, bytes] = {}
    for point_id, xz in pins.items():
        for index, candidate in enumerate(new_interior):
            if candidate == xz and index not in held:
                held[index] = point_id
                break

    held_ids = set(held.values())
    remaining_new_indexes = [i for i in range(len(new_interior)) if i not in held]
    remaining_old_ids = [point_id for point_id in old_ids if point_id not in held_ids]

    final_ids: list[bytes | None] = [None] * len(new_interior)

    for index, point_id in held.items():
        final_ids[index] = point_id
        point = points_table[point_id].point
        point.x = new_interior[index][0]
        point.z = new_interior[index][1]

    reuse_count = min(len(remaining_new_indexes), len(remaining_old_ids))

    for i in range(reuse_count):
        new_index = remaining_new_indexes[i]
        point_id = remaining_old_ids[i]
        x, z = new_interior[new_index]
        point = points_table[point_id].point
        point.x = x
        point.z = z
        final_ids[new_index] = point_id

    # Only the raw point rows are inserted here -- the layout row and
    # facade object for each come after set_route, in the caller. Each
    # insert()/delete() below runs inside the drag's own open gesture
    # and defers into the project's row cache rather than touching the
    # database per row -- see PJTTableBase.insert/delete's own comments.
    new_indexes = []
    for i in range(reuse_count, len(remaining_new_indexes)):
        new_index = remaining_new_indexes[i]
        x, z = new_interior[new_index]
        point_db = points_table.insert(x, 0.0, z)
        final_ids[new_index] = point_db.db_id
        new_indexes.append(new_index)

    removed_ids = remaining_old_ids[reuse_count:]
    return final_ids, new_indexes, removed_ids


@_debug.logfunc
@_check_types.do
def _reconcile_wire_through_bundle(
    mainframe: "_ui.MainFrame", wire_db_obj: _Union["_pjt_wire.PJTWire", "_pjt_cable.PJTCable"],
    path_table: _Union["_pjt_wire_path.PJTWirePathsTable", "_pjt_cable_path.PJTCablePathsTable"],
    layouts_table: _Union["_pjt_wire_layout.PJTWireLayoutsTable", None],
    layout_facade_cls: type["_wire_layout.WireLayout"] | None,
    protected_runs: list[tuple[int, int]],
    pins: dict[bytes, tuple[float, float]],
    leading: int = 0, trailing: int = 0,
) -> None:
    """
    Rewrite the board route of a wire that runs through a bundle.

    :func:`_reconcile_interior`'s own counterpart for a wire whose
    peg-board interior has one or more bundle/transition-routed
    protected runs (:func:`_wire_protected_runs`) -- splits the
    interior into ``len(protected_runs) + 1`` independent free segments
    around them and solves/applies each one separately
    (:func:`_reconcile_segment`), splicing the protected runs back in
    completely untouched.

    User's own rule, 2026-10-28: a wire-level solve may only add/remove
    waypoints in the free run after a bundle's own exit stub (or before
    its entry stub) -- anything bundle/transition-tagged, or a guard
    immediately next to it, is "etched in stone," touchable only by the
    BUNDLE's own solve (a separate call, always run first -- see
    :func:`realize_bundle_and_wires`).

    *leading*/*trailing* are :func:`_anchors_and_length`'s own terminal-
    stub exclusion counts (see :func:`_stub_boundary`), carried through
    exactly like :func:`_reconcile_interior` does -- a wire CAN be
    attached to a terminal at one or both ends AND routed through a
    bundle somewhere in the middle at the same time; the two
    protections are independent and both apply. *protected_runs* is
    expressed against the FULL interior list (see
    :func:`_wire_protected_runs`'s own docstring) and is shifted here
    to be relative to the stub-excluded slice, same as the plain
    reuse/insert/delete path already does for its own *new_interior*.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param wire_db_obj: The wire's database row.
    :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :param path_table: The wires' route table.
    :type path_table: :class:`~harness_designer.database.project_db.pjt_wire_path.PJTWirePathsTable`

    :param layouts_table: The wires' layout table.
    :type layouts_table: :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayoutsTable`

    :param layout_facade_cls: Object class made for a new layout row.
    :type layout_facade_cls: type[:class:`~harness_designer.objects.wire_layout.WireLayout`]

    :param protected_runs: Peg-board protected runs as
                           :func:`_wire_protected_runs` gives them.
    :type protected_runs: list[tuple[int, int]]

    :param pins: Held bends and where each one is held: ``{point id: (x, z)}``.
                 Each keeps its point, wherever the solve put it in the route.
    :type pins: dict[bytes, tuple[float, float]]

    :param leading: Stub points at the start end.
    :type leading: int

    :param trailing: Stub points at the stop end.
    :type trailing: int
    """

    ptables = mainframe.project.ptables
    points_table = ptables.pjt_points_pegboard_table

    old_ids_full = list(path_table.point_ids(wire_db_obj.db_id, 'pegboard'))
    runs3d_full = _wire_protected_runs(ptables, wire_db_obj, '3d')

    if len(runs3d_full) != len(protected_runs):
        _logger.error(
            f'rope_pull_handler: wire {wire_db_obj.db_id!r} has '
            f'{len(protected_runs)} peg-board protected run(s) but {len(runs3d_full)} '
            f'in 3D -- refusing to reconcile rather than guess which points correspond')
        return

    if pins and (leading or trailing):
        boundary_ids = set(old_ids_full[:leading]) | set(old_ids_full[len(old_ids_full) - trailing:])
        if any(point_id in boundary_ids for point_id in pins):
            leading = trailing = 0

    tail_start = len(old_ids_full) - trailing
    structural_lead_ids = old_ids_full[:leading]
    structural_tail_ids = old_ids_full[tail_start:]
    old_ids = old_ids_full[leading:tail_start]
    protected_runs = [(s - leading, e - leading) for s, e in protected_runs]

    diameter = _chain_diameter(wire_db_obj)

    gap_count = len(protected_runs) + 1
    gap_old_ids: list[list[bytes]] = []
    gap_length3d = _wire_gap_lengths3d(
        ptables, wire_db_obj, [(s + leading, e + leading) for s, e in protected_runs], leading, trailing)

    if gap_length3d is None:
        return

    prev_end = -1
    for start_idx, end_idx in protected_runs:
        gap_old_ids.append(old_ids[prev_end + 1:start_idx])
        prev_end = end_idx
    gap_old_ids.append(old_ids[prev_end + 1:])

    if leading:
        start_point = wire_db_obj.waypoints_pegboard[leading - 1].point
    else:
        start_point = wire_db_obj.start_position_pegboard
    if trailing:
        stop_point = wire_db_obj.waypoints_pegboard[-trailing].point
    else:
        stop_point = wire_db_obj.stop_position_pegboard
    gap_start_xz = (float(start_point.x), float(start_point.z))
    final_stop_xz = (float(stop_point.x), float(stop_point.z))

    final_segments: list[list[bytes]] = []
    new_layout_point_ids: list[bytes] = []
    removed_point_ids: list[bytes] = []

    split_start, split_stop = _split_ends(wire_db_obj)

    for i in range(gap_count):
        if i < len(protected_runs):
            run_start_idx, _run_end_idx = protected_runs[i]
            entry_point = points_table[old_ids[run_start_idx]].point
            gap_stop_xz = (float(entry_point.x), float(entry_point.z))
        else:
            gap_stop_xz = final_stop_xz

        gap_ids = gap_old_ids[i]
        gap_pins = {point_id: pins[point_id] for point_id in gap_ids if point_id in pins}

        # The solve has already found the stretch reachable; what is left over here is rounding, or the guard having turned with
        # its bundle after the solve, and the stretch is then simply straight.
        result = _solve_gap(
            gap_start_xz, gap_stop_xz, gap_length3d[i], list(gap_pins.values()), diameter,
            (split_start and i == 0, split_stop and i == gap_count - 1))

        if not result.accepted:
            _logger.error(
                f'rope_pull_handler: wire {wire_db_obj.db_id!r} free segment {i} '
                f'of {gap_count} is infeasible -- leaving its whole peg-board route untouched')
            return

        final_ids, new_indexes, removed_ids = _reconcile_segment(
            points_table, gap_ids, result.points[1:-1], gap_pins)

        final_segments.append(final_ids)
        new_layout_point_ids.extend(final_ids[idx] for idx in new_indexes)
        removed_point_ids.extend(removed_ids)

        if i < len(protected_runs):
            run_start_idx, run_end_idx = protected_runs[i]
            exit_point = points_table[old_ids[run_end_idx]].point
            gap_start_xz = (float(exit_point.x), float(exit_point.z))

    final_route: list[bytes] = list(structural_lead_ids)
    for i, segment in enumerate(final_segments):
        final_route.extend(segment)
        if i < len(protected_runs):
            run_start_idx, run_end_idx = protected_runs[i]
            final_route.extend(old_ids[run_start_idx:run_end_idx + 1])
    final_route.extend(structural_tail_ids)

    # set_route deletes and re-adds every row, losing the bundle/transition
    # tags -- put them back, or the next reconcile sees an ordinary wire and
    # collapses the whole routed run.
    if final_route != old_ids_full:
        old_tags = {
            row.point_id: (row.bundle_id, row.concentric_id, row.transition_id, row.transition_branch_id)
            for row in path_table.for_wire(wire_db_obj.db_id, 'pegboard')}

        path_table.set_route(wire_db_obj.db_id, 'pegboard', final_route)

        for row in path_table.for_wire(wire_db_obj.db_id, 'pegboard'):
            tags = old_tags.get(row.point_id)
            if tags is not None:
                row.bundle_id, row.concentric_id, row.transition_id, row.transition_branch_id = tags

    # a cable has no layouts: its waypoints are bare points
    if layouts_table is None:
        for point_id in removed_point_ids:
            _drop_waypoint(points_table, layouts_table, point_id)
    else:
        for point_id in new_layout_point_ids:
            layout_db = layouts_table.insert(point_pegboard_id=point_id)
            layout_obj = layout_facade_cls(mainframe, layout_db)
            mainframe.project.add_wire_layout(layout_obj)

        for point_id in removed_point_ids:
            layout_db = layouts_table.for_point_pegboard_id(point_id)
            if layout_db is not None:
                layout_obj = layout_db.get_object()
                if layout_obj is not None:
                    layout_obj.delete()

    wire_obj = wire_db_obj.get_object()
    if wire_obj is not None:
        wire_obj.objpegboard.refresh_waypoints()


@_debug.logfunc
@_check_types.do
def _drop_waypoint(points_table, layouts_table, point_id: bytes) -> None:
    """
    Remove a waypoint that has left its chain's route.

    For a wire or a bundle the layout on the point is deleted, which takes the
    point with it; for a cable, which has no layouts, the bare point is deleted.
    The point must already be out of the route (``set_route``).

    :param points_table: The peg-board points table.
    :type points_table: :class:`~harness_designer.database.project_db.pjt_point_pegboard.PJTPointsPegboardTable`

    :param layouts_table: The chain's layout table, ``None`` for a cable.
    :type layouts_table: :class:`~harness_designer.database.project_db.pjt_bundle_layout.PJTBundleLayoutsTable` | :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayoutsTable` | None

    :param point_id: The waypoint to remove.
    :type point_id: bytes
    """

    if layouts_table is None:
        points_table[point_id].delete()
        return

    layout_db = layouts_table.for_point_pegboard_id(point_id)
    if layout_db is not None:
        layout_obj = layout_db.get_object()
        if layout_obj is not None:
            layout_obj.delete()


@_debug.logfunc
@_check_types.do
def _reconcile_interior(
    mainframe: "_ui.MainFrame",
    chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire"],
    path_table: _Union["_pjt_bundle_path.PJTBundlePathsTable", "_pjt_wire_path.PJTWirePathsTable"],
    layouts_table: _Union["_pjt_bundle_layout.PJTBundleLayoutsTable", "_pjt_wire_layout.PJTWireLayoutsTable"],
    layout_facade_cls: _Union[type["_bundle_layout.BundleLayout"], type["_wire_layout.WireLayout"]],
    new_interior: list[tuple[float, float]],
    pins: dict[bytes, tuple[float, float]],
    leading: int = 0,
    trailing: int = 0
) -> None:
    """
    Rewrite a chain's peg-board interior waypoints to a new shape.

    The interior waypoints become *new_interior*, preserving the held bends of
    *pins* (the bends being dragged -- none for an anchor drag) -- see the module
    docstring's own "Reconciling..." section for why and how.

    A wire with one or more bundle/transition-routed protected runs
    along its interior (see :func:`_wire_protected_runs`) is NOT
    handled here at all -- :func:`_reconcile_wire_through_bundle` takes
    over for it instead (user, 2026-10-28: those points are "etched in
    stone," touchable only by the bundle's own solve, never a wire's),
    since the reuse-by-position algorithm below has no concept of a
    fixed run sitting in the MIDDLE of the interior -- only
    *leading*/*trailing* at the two ends.

    **Ordering matters here.** ``path_table.set_route(...)`` -- which
    establishes which bundle/wire a given point id belongs to -- runs
    BEFORE any new ``BundleLayout``/``WireLayout`` facade object is
    constructed for a brand-new point, not after. A facade's own
    ``__init__`` reads ``attached_bundles``/``attached_wires`` (backed
    by this exact path table) to derive its real diameter/color;
    constructing it first and calling ``set_route`` afterward (an
    earlier version of this function did exactly that) left every
    newly-added waypoint looking permanently unattached at the moment
    it mattered, falling through to the neutral-gray "no bundle"
    fallback color instead of the bundle's own -- confirmed live by the
    user (2026-10-01): "spheres... not the same color as the bundle."

    *leading*/*trailing* (``_anchors_and_length``'s own terminal-stub
    exclusion counts, see :func:`_stub_boundary`) are how many of this
    chain's own real interior point ids -- read fresh below, before
    anything else happens -- are fixed terminal/cavity structural stubs
    carved out before the reuse/insert/delete dance runs and spliced
    back verbatim at the very end: never reused, repositioned, or
    deleted here, same as *new_interior* itself never includes them
    (the caller's own *start_xz*/*stop_xz* already stopped short of
    them). Without this, collapsing a wire's free interior to zero
    (a straight, taut run) could delete these two points outright,
    which doesn't just mis-place them -- a wire with no interior
    waypoints at a Terminal end renders as one single bare-conductor
    segment end to end (``objects_pegboard.wire.Wire.render``'s own
    ``_conductor_segment_ends``), losing its insulation color AND its
    stripe, confirmed live, 2026-10-13, alongside the position
    corruption this same gap caused.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param chain_db_obj: The chain's database row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :param path_table: The chain's route table.
    :type path_table: :class:`~harness_designer.database.project_db.pjt_bundle_path.PJTBundlePathsTable` | :class:`~harness_designer.database.project_db.pjt_wire_path.PJTWirePathsTable`

    :param layouts_table: The chain's layout table; ``None`` is passed for a
                          cable.
    :type layouts_table: :class:`~harness_designer.database.project_db.pjt_bundle_layout.PJTBundleLayoutsTable` | :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayoutsTable`

    :param layout_facade_cls: Object class made for a new layout row.
    :type layout_facade_cls: type[:class:`~harness_designer.objects.bundle_layout.BundleLayout`] | type[:class:`~harness_designer.objects.wire_layout.WireLayout`]

    :param new_interior: The new interior positions, stubs not included.
    :type new_interior: list[tuple[float, float]]

    :param pins: Held bends and where each one is held: ``{point id: (x, z)}``.
    :type pins: dict[bytes, tuple[float, float]]

    :param leading: Stub points at the start end.
    :type leading: int

    :param trailing: Stub points at the stop end.
    :type trailing: int
    """

    ptables = mainframe.project.ptables

    project = mainframe.project
    points_table = ptables.pjt_points_pegboard_table

    old_ids = list(path_table.point_ids(chain_db_obj.db_id, 'pegboard'))

    if pins and (leading or trailing):
        boundary_ids = set(old_ids[:leading]) | set(old_ids[len(old_ids) - trailing:])
        if any(point_id in boundary_ids for point_id in pins):
            leading = trailing = 0

    tail_start = len(old_ids) - trailing
    structural_lead_ids = old_ids[:leading]
    structural_tail_ids = old_ids[tail_start:]
    old_ids = old_ids[leading:tail_start]

    final_ids, new_indexes, removed_ids = _reconcile_segment(
        points_table, old_ids, new_interior, pins)

    path_table.set_route(
        chain_db_obj.db_id, 'pegboard', structural_lead_ids + final_ids + structural_tail_ids)

    # a cable has no layouts: its waypoints are bare points
    if layouts_table is not None:
        for new_index in new_indexes:
            layout_db = layouts_table.insert(point_pegboard_id=final_ids[new_index])
            layout_obj = layout_facade_cls(mainframe, layout_db)
            if layout_facade_cls is _bundle_layout.BundleLayout:
                project.add_bundle_layout(layout_obj)
            else:
                project.add_wire_layout(layout_obj)

    for point_id in removed_ids:
        _drop_waypoint(points_table, layouts_table, point_id)

    # The waypoint markers (the layouts just inserted/moved/deleted
    # above) are independent GL objects with their own live Point, so
    # they already render in their new positions for free -- but the
    # CHAIN's own rendered strand (its mesh, cached from the waypoint
    # list) does not re-derive itself just because the DB rows changed.
    # Confirmed live by the user (2026-10-01): waypoint spheres moved/
    # appeared correctly, but "no rope pull effect" on the bundle's own
    # strand -- exactly this gap. Mirrors handlers.wire_slack's own
    # closing call for the same reason.
    chain_obj = chain_db_obj.get_object()
    if chain_obj is not None:
        chain_obj.objpegboard.refresh_waypoints()


@_check_types.do
def _read_anchor_index(ptables: "_PJTTables") -> dict[bytes, list[tuple]]:
    """
    Read from the project tables what :func:`_anchor_index` returns.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :returns: For each anchor point id, a list of ``(chain_db_obj, path_table,
              layouts_table, layout_facade_cls, drag_end)``.
    :rtype: dict[bytes, list[tuple]]
    """

    index: dict[bytes, list[tuple]] = {}

    @_check_types.do
    def add(chain_db_obj, path_table, layouts_table, layout_facade_cls) -> None:
        """
        Put one chain into the index under its start and stop points.

        A chain whose start and stop are the same point is entered once, as the
        start.

        :param chain_db_obj: The chain's database row.
        :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

        :param path_table: The chain's route table.
        :type path_table: :class:`~harness_designer.database.project_db.pjt_bundle_path.PJTBundlePathsTable` | :class:`~harness_designer.database.project_db.pjt_wire_path.PJTWirePathsTable`

        :param layouts_table: The chain's layout table, ``None`` for a cable.
        :type layouts_table: :class:`~harness_designer.database.project_db.pjt_bundle_layout.PJTBundleLayoutsTable` | :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayoutsTable`

        :param layout_facade_cls: Object class of its layouts, ``None`` for a cable.
        :type layout_facade_cls: type[:class:`~harness_designer.objects.bundle_layout.BundleLayout`] | type[:class:`~harness_designer.objects.wire_layout.WireLayout`]
        """

        start_id = chain_db_obj.start_position_pegboard_id
        stop_id = chain_db_obj.stop_position_pegboard_id
        index.setdefault(start_id, []).append((
            chain_db_obj, path_table, layouts_table, layout_facade_cls, _rope_pull.DragEnd.START))
        if stop_id != start_id:
            index.setdefault(stop_id, []).append((
                chain_db_obj, path_table, layouts_table, layout_facade_cls, _rope_pull.DragEnd.STOP))

    for bundle_db_obj in ptables.pjt_bundles_table:
        add(bundle_db_obj, ptables.pjt_bundle_paths_table, ptables.pjt_bundle_layouts_table, _bundle_layout.BundleLayout)

    for wire_db_obj in ptables.pjt_wires_table:
        add(wire_db_obj, ptables.pjt_wire_paths_table, ptables.pjt_wire_layouts_table, _wire_layout.WireLayout)

    # a cable is a chain like a wire, over its own route table and with no layouts
    for cable_db_obj in ptables.pjt_cables_table:
        add(cable_db_obj, ptables.pjt_cable_paths_table, None, None)

    return index


@_debug.logfunc
@_check_types.do
def _anchor_index(ptables: "_PJTTables") -> dict[bytes, list[tuple]]:
    """
    Index every chain by the point ids it is anchored on.

    Every bundle, wire and cable in *ptables*, indexed by the point id(s) it
    anchors (its start and/or stop) -- the reverse of the one-chain-at-
    a-time scan :func:`_chains_for_point` used to do per call. Built
    once and reused across every :func:`_chains_for_point` lookup that
    shares the same *cache* (see its own docstring) -- a resolve's whole
    binary search re-asks this question up to 34 times per mouse move
    (:func:`resolve_rigid_move`/:func:`resolve_local_move`/
    :func:`_resolve_pinned_move`) without the DB changing in between
    (``_evaluate_points`` is a pure, read-only solve), so the
    bundles+wires scan this builds from need happen only once per
    resolve instead of once per lookup.

    START-before-STOP precedence: a chain whose start and stop anchor
    the SAME point (a degenerate zero-length chain) gets exactly one
    entry there, tagged START, not two -- matching what the old
    per-chain scan (START checked, then STOP only if different) would
    have produced for that one chain.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :returns: For each anchor point id, a list of ``(chain_db_obj, path_table,
              layouts_table, layout_facade_cls, drag_end)``.
    :rtype: dict[bytes, list[tuple]]
    """

    return _rope_board.board_for(ptables).value(
        ('anchor index',),
        functools.partial(_read_anchor_index, ptables))


@_check_types.do
def _read_chains_for_point(
    ptables: "_PJTTables", point_id: bytes, cache: dict | None = None
) -> list[tuple]:
    """
    Read from the project tables what :func:`_chains_for_point` returns.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param point_id: Peg-board point id.
    :type point_id: bytes

    :param cache: Holds the anchor index between calls; ``None`` rebuilds it.
    :type cache: dict | None

    :returns: The ``(chain_db_obj, path_table, layouts_table, layout_facade_cls,
              drag_end)`` tuples, empty when the point is on no chain.
    :rtype: list[tuple]
    """

    bundle_ids = ptables.pjt_bundle_paths_table.bundle_ids_for_point('pegboard', point_id)
    if bundle_ids:
        bundle_db_obj = ptables.pjt_bundles_table[bundle_ids[0]]
        return [(
            bundle_db_obj, ptables.pjt_bundle_paths_table,
            ptables.pjt_bundle_layouts_table, _bundle_layout.BundleLayout,
            _rope_pull.DragEnd.WAYPOINT)]

    cable_ids = ptables.pjt_cable_paths_table.wire_ids_for_point('pegboard', point_id)
    wire_ids = ptables.pjt_wire_paths_table.wire_ids_for_point('pegboard', point_id)
    if cable_ids or wire_ids:
        # A bundle END sits in the route of every wire and cable through the bundle, but it is
        # the bundle that anchors there: solve it first, they follow (see _evaluate_points).
        if cache is None:
            index = _anchor_index(ptables)
        else:
            index = cache.get('anchor_index')
            if index is None:
                index = cache['anchor_index'] = _anchor_index(ptables)

        bundles = [entry for entry in index.get(point_id, ()) if isinstance(entry[0], _pjt_bundle.PJTBundle)]
        if bundles:
            return bundles

        if cable_ids:
            return [(
                ptables.pjt_cables_table[cable_ids[0]], ptables.pjt_cable_paths_table, None, None,
                _rope_pull.DragEnd.WAYPOINT)]

        wire_db_obj = ptables.pjt_wires_table[wire_ids[0]]
        return [(
            wire_db_obj, ptables.pjt_wire_paths_table,
            ptables.pjt_wire_layouts_table, _wire_layout.WireLayout,
            _rope_pull.DragEnd.WAYPOINT)]

    if cache is None:
        index = _anchor_index(ptables)
    else:
        index = cache.get('anchor_index')
        if index is None:
            index = cache['anchor_index'] = _anchor_index(ptables)

    return list(index.get(point_id, ()))


@_debug.logfunc
@_check_types.do
def _chains_for_point(
    ptables: "_PJTTables", point_id: bytes, cache: dict | None = None
) -> list[tuple]:
    """
    Find every chain that a peg-board point is part of.

    Every chain (bundle or wire) that *point_id* is part of, each as
    ``(chain_db_obj, path_table, layouts_table, layout_facade_cls,
    drag_end)`` -- ``drag_end`` is :attr:`rope_pull.DragEnd.WAYPOINT` if
    *point_id* is an interior waypoint (at most one chain, by
    construction -- a waypoint belongs to exactly one bundle/wire), or
    :attr:`~rope_pull.DragEnd.START`/:attr:`~rope_pull.DragEnd.STOP` for
    every chain *point_id* anchors (zero or more -- e.g. several wires
    entering the same housing, or a bundle plugged into one of a
    transition's branches).

    *cache*: an optional dict a caller making several of these calls
    against the same (unwritten) *ptables* state can pass in to share
    the anchor-side lookup's one-time index (:func:`_anchor_index`)
    across all of them instead of rebuilding it per call -- see that
    function's own docstring. ``None`` (the default) rebuilds it fresh
    every call, exactly like the old unconditional per-call scan.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param point_id: Peg-board point id.
    :type point_id: bytes

    :param cache: Holds the anchor index between calls; ``None`` rebuilds it.
    :type cache: dict | None

    :returns: The ``(chain_db_obj, path_table, layouts_table, layout_facade_cls,
              drag_end)`` tuples, empty when the point is on no chain.
    :rtype: list[tuple]
    """

    return list(_rope_board.board_for(ptables).value(
        ('chains', point_id),
        functools.partial(_read_chains_for_point, ptables, point_id, cache)))


@_debug.logfunc
@_check_types.do
def chains_bound_to_point(point: "_point.Point") -> list:
    """
    Find the peg-board view objects that are bound to a point.

    Every chain's own peg-board facade (``Wire.objpegboard``/
    ``Bundle.objpegboard``) with ``suspend_updates()``/
    ``resume_updates()`` bound to *point* right now (see
    ``objects_pegboard.wire.Wire.suspend_updates``'s own docstring) --
    found by inspecting *point*'s own already-bound callbacks (the
    exact weakref list ``CallbackMixin._process_callbacks`` itself
    fires from), not by looking up which chain owns this point's id
    through the peg-board path tables (:func:`_chains_for_point`'s own
    job, for a different purpose).

    That distinction matters: a structural stub point
    (``terminal.wire_position_pegboard``/``cavity.wire_position_pegboard``)
    can be a per-wire CLONE whose own id a path-table lookup never
    resolves back to the wire actually bound to it (see
    :func:`_structural_stub_ids`'s own docstring -- "every terminal/
    cavity stub past the first wire on that terminal is a clone at
    the same spot"). Confirmed live, 2026-10-17: a path-table lookup
    by point id silently found nothing for several of
    ``PJTHousing._update_position_pegboard``'s own moved points,
    leaving their wires' geometry rebuild unsuspended. Inspecting the
    point's own bindings directly has no such gap -- whatever object
    actually bound itself to THIS exact ``Point`` instance is exactly
    what needs suspending, no id resolution involved at all.

    Skips a dead weakref (its owner already collected) and any bound
    callback whose owner isn't chain-like (``WireSlackHandler``'s own
    ``_on_pegboard_changed``, bound to some of the same points, has no
    ``suspend_updates`` of its own and is correctly skipped here).

    :param point: The point whose callbacks are inspected.
    :type point: :class:`~harness_designer.geometry.point.Point`

    :returns: The owners of the bound callbacks that have ``suspend_updates()``.
    :rtype: list
    """

    result = []
    for ref in list(point.__callbacks__):
        cb = ref()
        if cb is None:
            continue

        owner = getattr(cb, '__self__', None)
        if owner is not None and hasattr(owner, 'suspend_updates'):
            result.append(owner)

    return result


@_debug.logfunc
@_check_types.do
def _fold_limit(chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire"], required_length: float) -> float:
    """
    Get the closest a chain's two ends can come without folding.

    The limit is one zig-zag's worth of spacing (``zigzag_length_factor``
    diameters, the same spacing the solver gives a zig-zag its room with), never
    more than the chain's own length. A free bundle end that a connector pushes
    is kept at least this far from the bundle's other end.

    :param chain_db_obj: The chain's database row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :param required_length: Length of the chain.
    :type required_length: float

    :returns: The minimum span in millimetres.
    :rtype: float
    """

    return min(Config.zigzag_length_factor * max(_chain_diameter(chain_db_obj), _MIN_FOLD_DIAMETER_MM), max(required_length, 0.0))


@_debug.logfunc
@_check_types.do
def _lead_pieces(ptables: "_PJTTables", conductor_id: bytes | None, point_id: bytes) -> tuple[list[bytes], bytes]:
    """
    Follow a cable end's lead over its wires and service loops.

    :param ptables: The project's database tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param conductor_id: The cable conductor the lead's wires belong to; ``None``
                         for a solder sleeve's pigtail, which is followed from
                         point to point.
    :type conductor_id: bytes | None

    :param point_id: The board point the lead starts at.
    :type point_id: bytes

    :returns: The lead's wire ids in order, and the point it ends at (*point_id*
              itself when no wire starts or stops there).
    :rtype: tuple[list[bytes], bytes]
    """
    wires_table = ptables.pjt_wires_table
    loops_table = ptables.pjt_wire_service_loops_table
    rows = []

    if conductor_id is not None:
        rows = wires_table.select('id', 'start_point_pegboard_id', 'stop_point_pegboard_id', cable_conductor_id=conductor_id)

    pieces: list[bytes] = []
    current = point_id

    while True:
        found = None

        if conductor_id is None:
            rows = wires_table.select(
                'id', 'start_point_pegboard_id', 'stop_point_pegboard_id', OR=True,
                start_point_pegboard_id=current, stop_point_pegboard_id=current)

        for wire_id, start_id, stop_id in rows:
            if wire_id in pieces:
                continue

            if start_id == current:
                found = (wire_id, stop_id)
            elif stop_id == current:
                found = (wire_id, start_id)

            if found is not None:
                break

        if found is None:
            return pieces, current

        pieces.append(found[0])
        current = found[1]

        loop_rows = loops_table.select('id', OR=True, start_point_pegboard_id=current, stop_point_pegboard_id=current)
        if not loop_rows:
            return pieces, current

        loop = loops_table[loop_rows[0][0]]

        if loop.start_position_pegboard_id == current:
            current = loop.stop_position_pegboard_id
        else:
            current = loop.start_position_pegboard_id


@_debug.logfunc
@_check_types.do
def _is_owned_end(ptables: "_PJTTables", point_id: bytes) -> bool:
    """
    Check whether a wire end belongs to another object.

    Such a point is a terminal's attach point or a point of a splice or wire
    service loop, rather than a bare wire end.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param point_id: Peg-board point id.
    :type point_id: bytes

    :returns: ``True`` when the point is owned.
    :rtype: bool
    """

    if ptables.pjt_terminals_table.select('id', attach_point_pegboard_id=point_id):
        return True

    for table in (ptables.pjt_splices_table, ptables.pjt_wire_service_loops_table):
        if table.select('id', OR=True, start_point_pegboard_id=point_id, stop_point_pegboard_id=point_id):
            return True

    return False


@_check_types.do
def _read_cable_node(ptables: "_PJTTables", point_id: bytes) -> tuple[str, list[bytes]] | None:
    """
    Read from the project tables what :func:`_cable_node` returns.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param point_id: Peg-board point id.
    :type point_id: bytes

    :returns: ``('rigid', point ids)`` with the cable's end point first, or
              ``None`` when no cable end group holds the point.
    :rtype: tuple[str, list[bytes]] | None
    """

    for cable in ptables.pjt_cables_table:
        owned: dict[bool, list[bytes]] = {True: [], False: []}

        for conductor in cable.conductors:
            for start in (True, False):
                split_id = (
                    conductor.start_split_point_pegboard_id if start else conductor.stop_split_point_pegboard_id)
                if split_id is None:
                    continue

                owned[start].append(split_id)
                end_id = conductor.start_position_pegboard_id if start else conductor.stop_position_pegboard_id

                # The lead's free end goes with the cable only when nothing is on it: a terminal's attach point, a splice's or a loop's
                # point belongs to that object (and its housing), and moving it here would tear it off. That lead is simply pulled
                # on, as any wire is, when the cable moves away from it.
                if end_id is not None and not _is_owned_end(ptables, end_id):
                    owned[start].append(end_id)

        # A solder sleeve on a split end lies on the split plane and goes with the end: its three board points, which are also the
        # end of its pigtail (the lead's end on the sleeve is the sleeve's branch point), so the pigtail is solved as a wire of the end.
        for start in (True, False):
            sleeve_id = cable.start_shield_splice_id if start else cable.stop_shield_splice_id

            if sleeve_id is None or not owned[start]:
                continue

            sleeve = ptables.pjt_splices_table[sleeve_id]
            owned[start].extend(
                point for point in (sleeve.start_position_pegboard_id, sleeve.stop_position_pegboard_id,
                                    sleeve.branch_position_pegboard_id) if point is not None)

            # The pigtail is a lead of the end like the conductors': its free end goes with the end when nothing is on it, and is
            # pulled on, as any lead is, when something is (a terminal, a splice, a loop).
            if sleeve.branch_position_pegboard_id is not None:
                pigtail_end_id = _lead_pieces(ptables, None, sleeve.branch_position_pegboard_id)[1]

                if pigtail_end_id not in owned[start] and not _is_owned_end(ptables, pigtail_end_id):
                    owned[start].append(pigtail_end_id)

        ends = {True: cable.start_position_pegboard_id, False: cable.stop_position_pegboard_id}

        for start in (True, False):
            if owned[start] and (point_id == ends[start] or point_id in owned[start]):
                return 'rigid', [ends[start], *owned[start]]

    return None


@_debug.logfunc
@_check_types.do
def _cable_node(ptables: "_PJTTables", point_id: bytes) -> tuple[str, list[bytes]] | None:
    """
    Get the part of a cable that moves as one piece with a point.

    The answer is ``(kind, points)``: ``'rigid'`` and every point of the piece.

    A conductor's split point or free end (where a lead comes out of the trunk,
    or the lead's end when nothing is attached to it) is the END of the cable it
    comes out of, translated together with the cable's own end point and the
    other conductors' split points and free ends: something pulling on a lead
    drags that end of the cable. The rest of the cable is not part of it: the
    cable is a rope between its two ends, so its own slack is used up before
    its far end is towed, and the far end's conductors only move when the cable
    is taut.

    The cable's own end point answers the same group when the end is split. An
    end that is not split is a lone point (``None``): its conductors' points are
    children of the end's and follow by themselves.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param point_id: Peg-board point id.
    :type point_id: bytes

    :returns: ``('rigid', point ids)`` with the cable's end point first, or
              ``None`` when no cable end group holds the point.
    :rtype: tuple[str, list[bytes]] | None
    """

    return _rope_board.board_for(ptables).value(
        ('cable node', point_id),
        functools.partial(_read_cable_node, ptables, point_id))


def _stored_xz(points_table, point_id: bytes) -> tuple[float, float]:
    """
    Get where the database has a peg board point.

    :param points_table: The peg board points table.
    :type points_table: :class:`~harness_designer.database.project_db.pjt_point_pegboard.PJTPointsPegboardTable`

    :param point_id: The point.
    :type point_id: bytes

    :returns: ``(x, z)`` in millimetres.
    :rtype: tuple[float, float]
    """

    return _rope_board.board_for(points_table.db).xz(point_id)


def _is_tagged(row) -> bool:
    """
    Whether a row of a route belongs to a bundle or a transition.

    :param row: A wire path or cable path row.

    :returns: ``True`` when the row is tagged.
    :rtype: bool
    """

    return row.bundle_id is not None or row.transition_id is not None or row.transition_branch_id is not None


class _Side:
    """
    One end of a free stretch of a routed wire or cable.

    The stretch starts from a board point a solve can move (*point_id*) with a fixed *offset* from it. For the chain's own end that
    is its end point and the way out to the back of the terminal's or cavity's stub. For an end on the harness it is the bundle end
    and the short straight exit (guard) the wire leaves it by. *stub_ids* are the board points that make up that way out; on the
    board they keep their place on whatever *point_id* belongs to.
    """

    __slots__ = ('point_id', 'offset', 'stub_ids')

    def __init__(self, point_id: bytes, offset: tuple[float, float] = (0.0, 0.0), stub_ids: list[bytes] | None = None):
        self.point_id = point_id
        self.offset = offset
        self.stub_ids = list(stub_ids or [])

    def anchor(self, position: Callable) -> tuple[float, float]:
        """
        Get where the stretch ends.

        :param position: ``point_id -> (x, z)`` to measure with.
        :type position: Callable

        :returns: ``(x, z)`` in millimetres.
        :rtype: tuple[float, float]
        """

        x, z = position(self.point_id)
        return x + self.offset[0], z + self.offset[1]


class _Stretch:
    """
    A part of a routed wire or cable that is outside the harness.

    It has its own length, the one it has in the 3D view: nothing of it can be taken into or out of a bundle.
    """

    __slots__ = ('first', 'second', 'length', 'waypoints')

    def __init__(self, first: _Side, second: _Side, length: float, waypoints: list):
        self.first = first
        self.second = second
        self.length = length
        self.waypoints = waypoints


@_debug.logfunc
@_check_types.do
def _stretches(
    ptables: "_PJTTables", chain_db_obj: _Union["_pjt_wire.PJTWire", "_pjt_cable.PJTCable"]
) -> list | None:
    """
    Get the free stretches of a wire or cable that goes through bundles.

    A bundle is locked on the wires in it (user, 2026-12-28): what sticks out
    of it at each end, and what runs free between two bundles, is as long as
    it is in the 3D view.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param chain_db_obj: The wire or cable's database row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: ``None`` for a chain that goes through no bundle or transition;
              else its :class:`_Stretch` list from start to stop, empty when
              the board route and the 3D route do not match (it is then left
              as it is).
    :rtype: list | None
    """

    runs = _wire_protected_runs(ptables, chain_db_obj, 'pegboard')
    if not runs:
        return None

    leading, trailing = stub_boundary_for_chain(ptables, chain_db_obj)
    lengths = _wire_gap_lengths3d(ptables, chain_db_obj, runs, leading, trailing)

    if lengths is None:
        _logger.error(
            f'rope_pull_handler: {chain_db_obj.db_id.hex()} goes through a different number of bundles on the board than in the '
            f'3D view: its board route is left as it is')
        return []

    board = _rope_board.board_for(ptables)
    # as a drag has it now: the bends it has made and taken out so far are in it
    nodes = board.route(chain_db_obj.db_id, _route_tables(ptables, chain_db_obj)[0])
    ids = [item.point_id for item in nodes]

    @_check_types.do
    def chain_end(raw_id: bytes, anchor_id: bytes, stub_ids: list[bytes]) -> _Side:
        raw_x, raw_z = board.xz(raw_id)
        anchor_x, anchor_z = board.xz(anchor_id)
        return _Side(raw_id, (anchor_x - raw_x, anchor_z - raw_z), stub_ids)

    @_check_types.do
    def harness_end(index: int, step: int) -> _Side:
        # *step* points into the run: +1 at the run's first row, -1 at its last
        if nodes[index].tagged:
            return _Side(ids[index])

        guard = nodes[index].point
        end = nodes[index + step].point
        return _Side(ids[index + step], (float(guard.x) - float(end.x), float(guard.z) - float(end.z)), [ids[index]])

    start_id, stop_id = board.ends(chain_db_obj)
    start_anchor_id = start_id
    stop_anchor_id = stop_id

    if leading:
        start_anchor_id = ids[leading - 1]

    if trailing:
        stop_anchor_id = ids[len(ids) - trailing]

    stretches: list = []
    side = chain_end(start_id, start_anchor_id, ids[:leading])
    previous_last = leading - 1

    for number, (first, last) in enumerate(runs):
        stretches.append(_Stretch(side, harness_end(first, 1), lengths[number], nodes[previous_last + 1:first]))
        side = harness_end(last, -1)
        previous_last = last

    stretches.append(_Stretch(
        side, chain_end(stop_id, stop_anchor_id, ids[len(ids) - trailing:]), lengths[-1],
        nodes[previous_last + 1:len(ids) - trailing]))

    return stretches


@_check_types.do
def _read_split_ends(chain_db_obj) -> tuple[bool, bool]:
    """
    Read from the project tables what :func:`_split_ends` returns.

    :param chain_db_obj: A bundle, wire or cable.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: ``(start, stop)``; both ``False`` for anything but a cable.
    :rtype: tuple[bool, bool]
    """

    if not isinstance(chain_db_obj, _pjt_cable.PJTCable):
        return False, False

    conductors = chain_db_obj.conductors

    return (
        any(conductor.start_split_point_pegboard_id is not None for conductor in conductors),
        any(conductor.stop_split_point_pegboard_id is not None for conductor in conductors))


@_check_types.do
def _split_ends(chain_db_obj) -> tuple[bool, bool]:
    """
    Which ends of a chain are split cable ends.

    :param chain_db_obj: A bundle, wire or cable.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: ``(start, stop)``; both ``False`` for anything but a cable.
    :rtype: tuple[bool, bool]
    """

    return _rope_board.board_for(chain_db_obj.table.db).value(
        ('split ends', chain_db_obj.db_id),
        functools.partial(_read_split_ends, chain_db_obj))


class _Solved(NamedTuple):
    """A laid piece of a chain: whether it could be solved, and its points from one end to the other."""

    accepted: bool
    points: list


@_check_types.do
def _solve_loose(
    start_xz: tuple[float, float], stop_xz: tuple[float, float], length: float, drag_end: "_rope_pull.DragEnd",
    target_xz: tuple[float, float], diameter: float, split: tuple[bool, bool]
) -> _Solved:
    """
    ``solve_chain``, leaving a split cable end by a short straight exit toward the other end.

    The split points and leads of a split end are laid square to the cable's
    last segment (``Cable.sync_board_split_ends``), so that segment has to point
    where the tow turned the end to, not along whichever bend comes first: toward
    the held bend when there is one, else toward the other end.

    :param start_xz: One end.
    :type start_xz: tuple[float, float]

    :param stop_xz: The other end.
    :type stop_xz: tuple[float, float]

    :param length: Length of the piece; never taken as less than its span.
    :type length: float

    :param drag_end: What of the piece is being moved.
    :type drag_end: :class:`~harness_designer.rope_pull.DragEnd`

    :param target_xz: Where that is.
    :type target_xz: tuple[float, float]

    :param diameter: Diameter the bends are spaced by.
    :type diameter: float

    :param split: Whether the start and the stop of this piece are split ends.
    :type split: tuple[bool, bool]

    :returns: The solved piece, ends included.
    :rtype: :class:`_Solved`
    """

    held = drag_end is _rope_pull.DragEnd.WAYPOINT
    ends = [start_xz, stop_xz]
    aims = [stop_xz, start_xz]
    extra: list[list] = [[], []]

    if held:
        aims = [target_xz, target_xz]

    for side in (0, 1):
        if not split[side]:
            continue

        x, z = ends[side]
        distance = math.dist((x, z), aims[side])
        if distance <= 1e-6:
            continue

        reach = min(_wire_routing_handler.guard_distance(diameter), distance / 4.0)
        extra[side] = [(x, z)]
        ends[side] = (x + (aims[side][0] - x) * reach / distance, z + (aims[side][1] - z) * reach / distance)
        length -= reach

    start_xz, stop_xz = ends
    head, tail = extra

    if held:
        shortest = math.dist(start_xz, target_xz) + math.dist(target_xz, stop_xz)
    else:
        shortest = math.dist(start_xz, stop_xz)

    if drag_end is _rope_pull.DragEnd.START:
        target_xz = start_xz

    result = _rope_pull.solve_chain(
        start_xz, stop_xz, max(length, shortest), drag_end, target_xz,
        diameter, Config.zigzag_length_factor, Config.threshold_factor, _STRETCH_TOLERANCE_MM)

    return _Solved(result.accepted, [*head, *result.points, *tail])


@_check_types.do
def _solve_gap(
    start_xz: tuple[float, float], stop_xz: tuple[float, float], length: float, held: list, diameter: float,
    split: tuple[bool, bool]
) -> _Solved:
    """
    Solve one loose stretch of a routed wire or cable through its held bends.

    With no held bend or one the solver shares the slack out itself. With more,
    the stretch is solved piece by piece between them, each piece taking the
    share of the slack its own span calls for.

    :param start_xz: One end.
    :type start_xz: tuple[float, float]

    :param stop_xz: The other end.
    :type stop_xz: tuple[float, float]

    :param length: Length of the stretch; never taken as less than the way through its held bends.
    :type length: float

    :param held: Where the held bends are, in route order.
    :type held: list

    :param diameter: Diameter the bends are spaced by.
    :type diameter: float

    :param split: Whether the start and the stop of the stretch are split ends.
    :type split: tuple[bool, bool]

    :returns: The solved stretch, ends included.
    :rtype: :class:`_Solved`
    """

    line = [start_xz, *held, stop_xz]
    straight = sum(math.dist(first, second) for first, second in zip(line, line[1:]))
    length = max(length, straight)

    if not held:
        return _solve_loose(start_xz, stop_xz, length, _rope_pull.DragEnd.START, start_xz, diameter, split)

    if len(held) == 1:
        return _solve_loose(start_xz, stop_xz, length, _rope_pull.DragEnd.WAYPOINT, held[0], diameter, split)

    points = [start_xz]
    accepted = True

    for index, (first, second) in enumerate(zip(line, line[1:])):
        piece = math.dist(first, second) * length / max(straight, 1e-9)
        solved = _solve_loose(
            first, second, piece, _rope_pull.DragEnd.START, first, diameter,
            (split[0] and index == 0, split[1] and index == len(line) - 2))
        accepted = accepted and solved.accepted
        points += solved.points[1:]

    return _Solved(accepted, points)


@_debug.logfunc
@_check_types.do
def _cached_stretches(
    ptables: "_PJTTables", chain_db_obj: _Union["_pjt_wire.PJTWire", "_pjt_cable.PJTCable"], cache: dict
) -> list | None:
    """
    :func:`_stretches`, built once per search (the database does not change during one).

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param chain_db_obj: The wire or cable's database row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :param cache: The search's shared cache.
    :type cache: dict

    :returns: See :func:`_stretches`.
    :rtype: list | None
    """

    built = cache.setdefault('stretches', {})

    if chain_db_obj.db_id not in built:
        built[chain_db_obj.db_id] = _stretches(ptables, chain_db_obj)

    return built[chain_db_obj.db_id]


@_debug.logfunc
@_check_types.do
def _members_at(ptables: "_PJTTables", point_id: bytes, cache: dict) -> list:
    """
    Get the routed wires and cables with a stretch ending on a point.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param point_id: A bundle end, a transition branch point or a wire's own end.
    :type point_id: bytes

    :param cache: The search's shared cache.
    :type cache: dict

    :returns: Their database rows.
    :rtype: list
    """

    index = cache.get('members_at')

    if index is None:
        index = cache['members_at'] = {}

        for member in (*ptables.pjt_wires_table, *ptables.pjt_cables_table):
            for stretch in _cached_stretches(ptables, member, cache) or ():
                for side in (stretch.first, stretch.second):
                    index.setdefault(side.point_id, {})[member.db_id] = member

    return list(index.get(point_id, {}).values())


@_debug.logfunc
@_check_types.do
def stretch_limits(
    ptables: "_PJTTables", point_ids: list[bytes]
) -> list[tuple[float, float, float, float, float]]:
    """
    Get how far board points may travel before a wire or cable sticks out of a bundle further than it does in 3D.

    For a drag that moves those points with the rope pull off, where nothing else gives.

    :param ptables: The project's database tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param point_ids: The board points that move together.
    :type point_ids: list[bytes]

    :returns: For every free stretch with one end on a moving point: where that end is, where the other end is and the most
              they may be apart, ``(x, z, other_x, other_z, length)`` in millimetres.
    :rtype: list[tuple[float, float, float, float, float]]
    """
    position = functools.partial(_stored_xz, ptables.pjt_points_pegboard_table)
    moving = set(point_ids)
    cache: dict = {}
    limits = []

    for point_id in moving:
        for member in _members_at(ptables, point_id, cache):
            for stretch in _cached_stretches(ptables, member, cache):
                for near, far in ((stretch.first, stretch.second), (stretch.second, stretch.first)):
                    if near.point_id != point_id or far.point_id in moving:
                        continue

                    near_x, near_z = near.anchor(position)
                    far_x, far_z = far.anchor(position)
                    length = max(stretch.length, math.dist((near_x, near_z), (far_x, far_z)))
                    limits.append((near_x, near_z, far_x, far_z, length))

    return limits


class _Shape(NamedTuple):
    """
    The board shape of a chain laid out by :class:`_Tow`, with what :func:`_commit_points` reads of a ``solve_chain`` result.
    """

    points: list[tuple[float, float]]


class PullStop:
    """
    What one drag has to stop at (user, 2026-12-28).

    A drag takes out the slack it finds and no more: it stops the moment any
    stretch that had slack when the button was pressed, or that the drag has
    pushed slack into, is pulled straight. Nothing further along moves until the
    button is let go and pressed again. A drag that finds no slack never stops.

    A push further than one short step is made a step at a time (see
    :func:`resolve_rigid_move`), so that one mouse jump stops where a slow drag
    would. ``behind`` is ``True`` while there is more of the way to go.

    A handler makes one per gesture with :func:`pull_stop` and hands it to
    :func:`resolve_rigid_move` on every frame.
    """

    @_check_types.do
    def __init__(self, loose: set) -> None:
        """
        Start a drag's stop.

        :param loose: Pairs of connected things with slack between them, see :meth:`_Tow.loose_pairs`.
        :type loose: set
        """

        self.loose: set[tuple[bytes, bytes]] = loose
        self.reached: tuple[float, float] = (0.0, 0.0)
        self.stopped: bool = False
        self.behind: bool = False


@_check_types.do
def _read_body_points(ptables: "_PJTTables") -> tuple[list, list, list, list, list]:
    """
    The points of everything rigid on the board.

    :param ptables: The project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :returns: Per housing its point and its terminals' attach points; per transition its point and its branch points; the
              board points of the cables' ends; per splice its three points; per service loop its two.
    :rtype: tuple[list, list, list, list, list]
    """

    housings = []
    for housing in ptables.pjt_housings_table:
        center_id = housing.position_pegboard_id
        if center_id is None:
            continue

        points = [center_id]
        for cavity in housing.cavities:
            terminal = cavity.terminal
            if terminal is not None:
                points.append(terminal.attach_position_pegboard_id_raw)

        housings.append(points)

    transitions = []
    for transition in ptables.pjt_transitions_table:
        center_id = transition.position_pegboard_id
        if center_id is not None:
            transitions.append([center_id, *[branch.position_pegboard_id for branch in transition.branches]])

    cable_ends = [
        end_id
        for cable in ptables.pjt_cables_table
        for end_id in (cable.start_position_pegboard_id, cable.stop_position_pegboard_id)
        if end_id is not None]

    splices = [
        [splice.start_position_pegboard_id, splice.stop_position_pegboard_id, splice.branch_position_pegboard_id]
        for splice in ptables.pjt_splices_table]

    loops = [
        [loop.start_position_pegboard_id, loop.stop_position_pegboard_id]
        for loop in ptables.pjt_wire_service_loops_table]

    return housings, transitions, cable_ends, splices, loops


@_check_types.do
def _read_chain_ends(tables: tuple) -> list[tuple]:
    """
    The chains of some tables that have both board ends.

    :param tables: The tables: bundles, or wires and cables.
    :type tables: tuple

    :returns: ``(row, start point id, stop point id)`` for each.
    :rtype: list[tuple]
    """

    found = []

    for table in tables:
        for member in table:
            start_id = member.start_position_pegboard_id
            stop_id = member.stop_position_pegboard_id

            if start_id is not None and stop_id is not None:
                found.append((member, start_id, stop_id))

    return found


class _Tow:
    """
    The peg board of the open project as the bodies and ropes of one :func:`~harness_designer.handlers.rope_tow.tow`.

    Connectors, transitions, cable breakouts, splices and service loops are rigid bodies; a bundle end that is on
    none of them is a body of its own. Every bundle is a rope of its 3D length, and so is every piece of wire or
    cable outside the bundles.
    """

    @_check_types.do
    def __init__(self, ptables: "_PJTTables", grabbed: set[bytes], changed_id: bytes | None) -> None:
        """
        Read the board.

        :param ptables: The open project's tables.
        :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

        :param grabbed: Points being dragged; a chain with one among its waypoints is broken there.
        :type grabbed: set[bytes]

        :param changed_id: A chain whose length has just changed: it is held to its length exactly. Every other rope that is
                           already longer on the board than it should be is left at that.
        :type changed_id: bytes | None

        :returns: Nothing.
        :rtype: None
        """

        self._ptables = ptables
        self._points = ptables.pjt_points_pegboard_table
        self._grabbed = grabbed
        self._changed_id = changed_id
        self._cache: dict = {}
        self._body_at: dict[bytes, _rope_tow.Body] = {}
        self._housings: dict[_rope_tow.Body, bytes] = {}
        self._transitions: dict[_rope_tow.Body, bytes] = {}
        self._breakouts: set[_rope_tow.Body] = set()
        self._ropes: list[_rope_tow.Rope] = []
        self._tethers: dict[_rope_tow.Body, list[_rope_tow.Rope]] = {}
        # (body, body) -> the wire sticking out between them: where it leaves each and how long it is
        self._free: dict[tuple, list[tuple[tuple[float, float], tuple[float, float], float]]] = {}
        self._chains: list[tuple] = []

        self._read_bodies()
        self._read_bundles()
        self._read_wires()

    @_check_types.do
    def _xz(self, point_id: bytes) -> tuple[float, float]:
        """
        Where the database has a peg board point.

        :param point_id: The point.
        :type point_id: bytes

        :returns: ``(x, z)`` in millimetres.
        :rtype: tuple[float, float]
        """

        return _stored_xz(self._points, point_id)

    @_check_types.do
    def _claim(self, body: _rope_tow.Body, point_ids: list) -> None:
        """
        Make points part of a body. A point that is already on one stays there.

        :param body: The body.
        :type body: :class:`~harness_designer.handlers.rope_tow.Body`
        :param point_ids: Board point ids; ``None`` entries are skipped.
        :type point_ids: list

        :returns: Nothing.
        :rtype: None
        """

        for point_id in point_ids:
            if point_id is None or point_id in self._body_at:
                continue

            body.offsets[point_id] = body.offset_of(self._xz(point_id))
            self._body_at[point_id] = body

    @_check_types.do
    def _new_body(self, point_ids: list, can_turn: bool) -> _rope_tow.Body:
        """
        A body around its first point.

        :param point_ids: Board point ids, the one to turn about first.
        :type point_ids: list
        :param can_turn: Whether pulling on it turns it.
        :type can_turn: bool

        :returns: The body.
        :rtype: :class:`~harness_designer.handlers.rope_tow.Body`
        """

        x, z = self._xz(point_ids[0])
        body = _rope_tow.Body(x, z, can_turn)
        self._claim(body, point_ids)
        return body

    @_check_types.do
    def _body(self, point_id: bytes) -> _rope_tow.Body:
        """
        The body a point is on; a point on nothing becomes a body of its own.

        :param point_id: Board point id.
        :type point_id: bytes

        :returns: The body.
        :rtype: :class:`~harness_designer.handlers.rope_tow.Body`
        """

        body = self._body_at.get(point_id)
        if body is None:
            body = self._new_body([point_id], False)

        return body

    @_check_types.do
    def _read_bodies(self) -> None:
        """
        Make the rigid bodies: connectors, transitions, cable breakouts, splices and service loops.

        :returns: Nothing.
        :rtype: None
        """

        housings, transitions, cable_ends, splices, loops = _rope_board.board_for(self._ptables).value(
            ('bodies',), functools.partial(_read_body_points, self._ptables))

        for points in housings:
            self._housings[self._new_body(points, True)] = points[0]

        for points in transitions:
            self._transitions[self._new_body(points, True)] = points[0]

        for end_id in cable_ends:
            if end_id in self._body_at:
                continue

            node = _cable_node(self._ptables, end_id)
            if node is not None:
                self._breakouts.add(self._new_body(node[1], True))

        for points in splices:
            if points[0] is not None and points[0] not in self._body_at:
                self._new_body(points, True)

        for points in loops:
            if points[0] is not None and points[0] not in self._body_at:
                self._new_body(points, True)

    @_check_types.do
    def _rope(
        self, a: _rope_tow.Body, a_xz: tuple[float, float], b: _rope_tow.Body, b_xz: tuple[float, float],
        length: float, strict: bool
    ) -> _rope_tow.Rope:
        """
        A rope between two places; one with both ends on the same body constrains nothing and is not kept.

        :param a: The body at one end.
        :type a: :class:`~harness_designer.handlers.rope_tow.Body`
        :param a_xz: Where the rope leaves it.
        :type a_xz: tuple[float, float]
        :param b: The body at the other end.
        :type b: :class:`~harness_designer.handlers.rope_tow.Body`
        :param b_xz: Where the rope leaves it.
        :type b_xz: tuple[float, float]
        :param length: Its length.
        :type length: float
        :param strict: Hold it to that length even if the board already has its ends farther apart.
        :type strict: bool

        :returns: The rope.
        :rtype: :class:`~harness_designer.handlers.rope_tow.Rope`
        """

        longest = length
        if not strict:
            longest = max(length, math.dist(a_xz, b_xz))

        rope = _rope_tow.Rope(a, a.offset_of(a_xz), b, b.offset_of(b_xz), longest)
        if a is not b:
            self._ropes.append(rope)

        return rope

    @_check_types.do
    def _tie(
        self, a_id: bytes, a_xz: tuple[float, float], b_id: bytes, b_xz: tuple[float, float],
        between: list, length: float, strict: bool
    ) -> list[_rope_tow.Rope]:
        """
        Tie two anchors: one rope, or one per piece when a waypoint between them is being dragged, the pieces sharing the length the way they share the drawn route.

        :param a_id: Point the rope starts on.
        :type a_id: bytes
        :param a_xz: Where it leaves it.
        :type a_xz: tuple[float, float]
        :param b_id: Point the rope ends on.
        :type b_id: bytes
        :param b_xz: Where it leaves it.
        :type b_xz: tuple[float, float]
        :param between: The waypoints in between, in order.
        :type between: list[bytes]
        :param length: The whole length.
        :type length: float
        :param strict: See :meth:`_rope`.
        :type strict: bool

        :returns: The ropes, from the start on.
        :rtype: list[:class:`~harness_designer.handlers.rope_tow.Rope`]
        """

        pins = [item for item in between if item.point_id in self._grabbed]
        if not pins:
            return [self._rope(self._body(a_id), a_xz, self._body(b_id), b_xz, length, strict)]

        line = [a_xz, *[(float(item.point.x), float(item.point.z)) for item in between], b_xz]
        along = [0.0]
        for first, second in zip(line, line[1:]):
            along.append(along[-1] + math.dist(first, second))

        ends = [(self._body(a_id), a_xz), *[(self._body(pin.point_id), self._xz(pin.point_id)) for pin in pins],
                (self._body(b_id), b_xz)]
        breaks = [0, *[between.index(pin) + 1 for pin in pins], len(line) - 1]

        ropes = []
        for number in range(len(ends) - 1):
            share = (along[breaks[number + 1]] - along[breaks[number]]) / max(along[-1], 1e-9)
            ropes.append(self._rope(*ends[number], *ends[number + 1], length * share, strict))

        return ropes

    @_check_types.do
    def _read_bundles(self) -> None:
        """
        Tie every bundle, and note which bodies are free bundle ends.

        :returns: Nothing.
        :rtype: None
        """

        board = _rope_board.board_for(self._ptables)
        bundles = board.value(('bundles',), functools.partial(_read_chain_ends, (self._ptables.pjt_bundles_table,)))

        for bundle, start_id, stop_id in bundles:
            start_xz, stop_xz, length, _, _ = _anchors_and_length(self._ptables, bundle)
            nodes = board.stored_route(bundle.db_id, self._ptables.pjt_bundle_paths_table)
            ropes = self._tie(start_id, start_xz, stop_id, stop_xz, nodes, length, bundle.db_id == self._changed_id)
            between = [item.point_id for item in nodes]
            self._chains.append((bundle, ropes, start_id, stop_id, between, 0, 0, True))

            fold = _fold_limit(bundle, length)
            for point_id, rope in ((start_id, ropes[0]), (stop_id, ropes[-1])):
                body = self._body(point_id)
                if body in self._housings or body in self._transitions or body in self._breakouts or rope.a is rope.b:
                    continue

                # a free bundle end: a push can move it, and the exits on it turn with the bundle
                rope.shortest = min(fold, rope.span())
                if body not in self._tethers and point_id not in self._grabbed:
                    _, other, other_offset = rope.ends_from(body)
                    body.aim_at(other, other_offset)

                self._tethers.setdefault(body, []).append(rope)

    @_check_types.do
    def _read_wires(self) -> None:
        """
        Tie every wire and cable: whole when it is in no bundle, else each piece of it outside the bundles.

        :returns: Nothing.
        :rtype: None
        """

        board = _rope_board.board_for(self._ptables)
        members = board.value(
            ('wires and cables',),
            functools.partial(_read_chain_ends, (self._ptables.pjt_wires_table, self._ptables.pjt_cables_table)))

        for member, start_id, stop_id in members:
            strict = member.db_id == self._changed_id
            stretches = _cached_stretches(self._ptables, member, self._cache)
            if stretches is None:
                start_xz, stop_xz, length, leading, trailing = _anchors_and_length(self._ptables, member)
                nodes = board.stored_route(member.db_id, _route_tables(self._ptables, member)[0])
                ids = [item.point_id for item in nodes]
                self._claim(self._body(start_id), ids[:leading])
                self._claim(self._body(stop_id), ids[len(ids) - trailing:])
                between = ids[leading:len(ids) - trailing]
                ropes = self._tie(
                    start_id, start_xz, stop_id, stop_xz, nodes[leading:len(nodes) - trailing], length, strict)
                self._chains.append((member, ropes, start_id, stop_id, between, leading, trailing, True))
                self._sticks_out(start_id, stop_id, length)
            else:
                ropes = []
                between = []
                for stretch in stretches:
                    for side in (stretch.first, stretch.second):
                        self._claim(self._body(side.point_id), side.stub_ids)

                    ropes += self._tie(
                        stretch.first.point_id, stretch.first.anchor(self._xz),
                        stretch.second.point_id, stretch.second.anchor(self._xz),
                        stretch.waypoints, stretch.length, strict)
                    between += [item.point_id for item in stretch.waypoints if item.point_id is not None]
                    # all of it, from the bundle end to the terminal: the piece between the exits and the exits themselves
                    self._sticks_out(
                        stretch.first.point_id, stretch.second.point_id,
                        stretch.length + math.hypot(*stretch.first.offset) + math.hypot(*stretch.second.offset))

                self._chains.append((member, ropes, start_id, stop_id, between, 0, 0, False))

            if isinstance(member, _pjt_cable.PJTCable) and ropes:
                # a split end points the way its cable leaves it, as the split points are laid
                for end_id, rope in ((start_id, ropes[0]), (stop_id, ropes[-1])):
                    body = self._body(end_id)
                    if body in self._breakouts and rope.a is not rope.b:
                        _, other, other_offset = rope.ends_from(body)
                        body.aim_at(other, other_offset)

    @_check_types.do
    def _sticks_out(self, a_id: bytes, b_id: bytes, length: float) -> None:
        """
        Note a piece of wire sticking out between two bodies, for :meth:`_pushes`.

        :param a_id: Point it leaves one body by.
        :type a_id: bytes
        :param b_id: Point it leaves the other by.
        :type b_id: bytes
        :param length: All of it, from one point to the other.
        :type length: float

        :returns: Nothing.
        :rtype: None
        """

        a = self._body(a_id)
        b = self._body(b_id)
        if a is b:
            return

        a_xz = self._xz(a_id)
        b_xz = self._xz(b_id)
        self._free.setdefault((a, b), []).append((a_xz, b_xz, length))
        self._free.setdefault((b, a), []).append((b_xz, a_xz, length))

    @_check_types.do
    def _push_rope(self, a: _rope_tow.Body, b: _rope_tow.Body, stiff: bool) -> _rope_tow.Rope:
        """
        One rope standing for all the wire sticking out between two bodies, that pushes the second.

        :param a: The body that pushes.
        :type a: :class:`~harness_designer.handlers.rope_tow.Body`
        :param b: The body pushed.
        :type b: :class:`~harness_designer.handlers.rope_tow.Body`
        :param stiff: Push at once (the leads holding a cable breakout to its connector) rather than once the two are half the wire's length apart.
        :type stiff: bool

        :returns: The rope.
        :rtype: :class:`~harness_designer.handlers.rope_tow.Rope`
        """

        found = self._free[(a, b)]
        a_xz = (sum(item[0][0] for item in found) / len(found), sum(item[0][1] for item in found) / len(found))
        b_xz = (sum(item[1][0] for item in found) / len(found), sum(item[1][1] for item in found) / len(found))
        length = sum(item[2] for item in found) / len(found)

        shortest = math.dist(a_xz, b_xz)
        if not stiff:
            shortest = min(shortest, length / 2.0)

        return _rope_tow.Rope(a, a.offset_of(a_xz), b, b.offset_of(b_xz), length, shortest)

    @_check_types.do
    def _pushes(self, held: set[_rope_tow.Body]) -> list[_rope_tow.Rope]:
        """
        What dragged connectors push: the free end of the bundle their own wires come out of, never anything beyond. A cable breakout between the two is carried ahead of the connector on its short leads.

        :param held: The dragged bodies.
        :type held: set[:class:`~harness_designer.handlers.rope_tow.Body`]

        :returns: The pushing ropes, in the order to apply them.
        :rtype: list[:class:`~harness_designer.handlers.rope_tow.Rope`]
        """

        carried = []
        pushed = []
        for body, other in self._free:
            if body not in held or body not in self._housings or other in held:
                continue

            if other in self._tethers:
                pushed.append(self._push_rope(body, other, False))

            elif other in self._breakouts:
                carried.append(self._push_rope(body, other, True))
                pushed += [
                    self._push_rope(start, end, False)
                    for start, end in self._free
                    if start is other and end in self._tethers and end not in held]

        return carried + pushed

    @_check_types.do
    def center(self, chain_id: bytes) -> bytes:
        """
        The point to hold when nothing was dragged: on what the chain's part of the harness hangs around.

        Of everything tied, however far, to the chain, the transition with the most ropes on it, else the body
        with the most. So a length that got shorter pulls the outer end in toward the harness, never the harness
        out toward the end.

        :param chain_id: A wire, cable or bundle.
        :type chain_id: bytes

        :returns: A point of that body.
        :rtype: bytes
        """

        hanging: dict[_rope_tow.Body, list[_rope_tow.Rope]] = {}
        for rope in self._ropes:
            hanging.setdefault(rope.a, []).append(rope)
            hanging.setdefault(rope.b, []).append(rope)

        found = [rope.a for chain, ropes, *_ in self._chains if chain.db_id == chain_id for rope in ropes]
        queue = found[:1]
        for body in queue:
            for rope in hanging.get(body, []):
                other = rope.ends_from(body)[1]
                if other not in queue:
                    queue.append(other)

        heaviest = max(queue, key=lambda body: (body in self._transitions, len(hanging.get(body, []))))
        return next(iter(heaviest.offsets))

    @staticmethod
    @_check_types.do
    def _pair(rope: _rope_tow.Rope) -> tuple[bytes, bytes]:
        """
        Name the two things a rope joins, the same way on every frame of a drag.

        :param rope: The rope.
        :type rope: :class:`~harness_designer.handlers.rope_tow.Rope`

        :returns: The oldest point id of each of the two bodies, in order.
        :rtype: tuple[bytes, bytes]
        """

        a = min(rope.a.offsets)
        b = min(rope.b.offsets)

        if b < a:
            return b, a

        return a, b

    @_check_types.do
    def loose_pairs(self) -> set:
        """
        Get the pairs of connected things that have slack between them.

        A pair is loose only when every rope between the two is: one straight
        wire is enough to pull the other thing.

        :returns: The loose pairs, see :meth:`_pair`.
        :rtype: set
        """

        loose: dict[tuple[bytes, bytes], bool] = {}

        for rope in self._ropes:
            if rope.a is rope.b:
                continue

            pair = self._pair(rope)
            loose[pair] = loose.get(pair, True) and rope.longest - rope.span() > _SLACK_MM

        return {pair for pair, is_loose in loose.items() if is_loose}

    @_check_types.do
    def pushed_loose(self) -> set:
        """
        Get the pairs this move has pushed slack into.

        :returns: The loose pairs among those a push works on.
        :rtype: set
        """

        return {self._pair(rope) for rope in self._pushed if rope.a is not rope.b} & self.loose_pairs()

    @_check_types.do
    def pushes_into(self, targets: list[tuple[bytes, tuple[float, float]]]) -> bool:
        """
        Whether dragging straight to the targets takes a dragged connector into what it pushes.

        :param targets: Dragged points and where each goes.
        :type targets: list[tuple[bytes, tuple[float, float]]]

        :returns: ``True`` when somewhere on the way a connector gets closer than it can without pushing.
        :rtype: bool
        """

        moves: dict[_rope_tow.Body, tuple[float, float]] = {}
        for point_id, (x, z) in targets:
            body = self._body(point_id)
            old_x, old_z = body.place(body.offsets[point_id])
            moves[body] = (x - old_x, z - old_z)

        for rope in self._pushes(set(moves)):
            # a push that starts at a cable breakout follows from the one that carries the breakout
            if rope.a not in moves:
                continue

            dx, dz = moves[rope.a]
            ax, az = rope.a.place(rope.a_offset)
            bx, bz = rope.b.place(rope.b_offset)

            squared = dx * dx + dz * dz
            if not squared:
                continue

            along = max(0.0, min(1.0, ((bx - ax) * dx + (bz - az) * dz) / squared))
            if math.hypot(ax + dx * along - bx, az + dz * along - bz) < rope.shortest - _PUSH_INTO_MM:
                return True

        return False

    @_check_types.do
    def solve(
        self, targets: list[tuple[bytes, tuple[float, float]]], roots: list[bytes], watch: set
    ) -> tuple[list[tuple], dict[bytes, tuple[float, float]], dict[bytes, float], dict[bytes, tuple]]:
        """
        Drag and report what has to be written.

        :param targets: Dragged points and where each goes.
        :type targets: list[tuple[bytes, tuple[float, float]]]

        :param roots: Points held still.
        :type roots: list[bytes]

        :param watch: Loose pairs the move stops at, see :meth:`loose_pairs`. How much
                      of the move was made is left in ``fraction``.
        :type watch: set

        :returns: ``(entries, write_points, write_yaws, routed)`` for :func:`_commit_points`. ``write_yaws`` has the
                  turn of every connector and transition that turned, by its center point.
        :rtype: tuple[list[tuple], dict[bytes, tuple[float, float]], dict[bytes, float], dict[bytes, tuple]]
        """

        moves: dict[_rope_tow.Body, tuple[float, float]] = {}
        for point_id, (x, z) in targets:
            body = self._body(point_id)
            old_x, old_z = body.place(body.offsets[point_id])
            moves[body] = (x - old_x, z - old_z)

        for point_id in roots:
            moves.setdefault(self._body(point_id), (0.0, 0.0))

        watched = [rope for rope in self._ropes if rope.a is not rope.b and self._pair(rope) in watch]
        self._pushed = self._pushes(set(moves))
        self.fraction = _rope_tow.tow(
            [(body, dx, dz) for body, (dx, dz) in moves.items()],
            self._ropes, self._pushed, self._tethers, watched)

        write_points: dict[bytes, tuple[float, float]] = {}
        moved: set[_rope_tow.Body] = set()
        for body in set(self._body_at.values()):
            placed = {point_id: body.place(offset) for point_id, offset in body.offsets.items()}
            if body in moves or any(math.dist(xz, self._xz(point_id)) > 1e-6 for point_id, xz in placed.items()):
                moved.add(body)
                write_points.update(placed)

        write_yaws = {
            center_id: body.turn
            for body, center_id in (*self._housings.items(), *self._transitions.items())
            if abs(body.turn) > 1e-6}

        entries = []
        routed: dict[bytes, tuple] = {}
        for chain, ropes, start_id, stop_id, between, leading, trailing, laid_whole in self._chains:
            if chain.db_id != self._changed_id and not any(rope.a in moved or rope.b in moved for rope in ropes):
                continue

            pins = {point_id: write_points[point_id] for point_id in between if point_id in self._grabbed}

            if not laid_whole:
                routed[chain.db_id] = (chain, pins)
                continue

            entries.append(self._lay(chain, ropes, start_id, leading, trailing, pins))

        # whatever runs through a bundle that is being re-laid is laid with it, so the commit does not solve again for it
        for entry in list(entries):
            if isinstance(entry[0], _pjt_bundle.PJTBundle):
                for member in _routed_through(entry[0]):
                    routed.setdefault(member.db_id, (member, {}))

        return entries, write_points, write_yaws, routed

    @_check_types.do
    def _lay(
        self, chain, ropes: list[_rope_tow.Rope], start_id: bytes, leading: int, trailing: int,
        pins: dict[bytes, tuple[float, float]]
    ) -> tuple:
        """
        Lay a chain between where the tow left its ends (and any dragged waypoint): straight when taut, bends otherwise.

        :param chain: The bundle, or a wire or cable in no bundle.
        :type chain: object
        :param ropes: Its ropes.
        :type ropes: list[:class:`~harness_designer.handlers.rope_tow.Rope`]
        :param start_id: Its start point.
        :type start_id: bytes
        :param leading: Stub waypoints at the start, left alone.
        :type leading: int
        :param trailing: Stub waypoints at the stop, left alone.
        :type trailing: int
        :param pins: Held bends of the chain and where each one is.
        :type pins: dict[bytes, tuple[float, float]]

        :returns: An entry for :func:`_commit_points`.
        :rtype: tuple
        """

        _, _, length, _, _ = _anchors_and_length(self._ptables, chain)

        split_start, split_stop = _split_ends(chain)
        points = [ropes[0].a.place(ropes[0].a_offset)]
        for index, rope in enumerate(ropes):
            first = rope.a.place(rope.a_offset)
            second = rope.b.place(rope.b_offset)
            piece = rope.longest
            if len(ropes) == 1:
                piece = length

            result = _solve_loose(
                first, second, piece, _rope_pull.DragEnd.START, first, _chain_diameter(chain),
                (split_start and index == 0, split_stop and index == len(ropes) - 1))
            points += result.points[1:]

        start_xz = points[0]
        stop_xz = points[-1]
        drag_end = _rope_pull.DragEnd.START
        point_id = start_id
        target_xz = start_xz
        if pins:
            drag_end = _rope_pull.DragEnd.WAYPOINT
            point_id, target_xz = next(iter(pins.items()))

        if isinstance(chain, _pjt_bundle.PJTBundle):
            tables = (self._ptables.pjt_bundle_paths_table, self._ptables.pjt_bundle_layouts_table,
                      _bundle_layout.BundleLayout)
        else:
            tables = _route_tables(self._ptables, chain)

        return (
            chain, *tables, drag_end, point_id, target_xz, _Shape(points), start_xz, stop_xz, length,
            leading, trailing, pins)


@_check_types.do
def _evaluate_points(
    ptables: "_PJTTables", point_targets: list[tuple[bytes, tuple[float, float]]],
    chain_cache: dict | None = None, seed_chains: list[tuple] | None = None, tolerate_stretch: bool = False,
) -> tuple[list[tuple], dict[bytes, tuple[float, float]], dict[bytes, float], dict[bytes, tuple]] | None:
    """
    Check and shape a set of point moves where nothing else may move, writing nothing.

    This is the move with rope pull off (and the settling of a drag's overlay): every chain touching a moved point
    has to reach from there to wherever its other end already is. With rope pull on, drags go through
    :class:`_Tow` instead.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param point_targets: Point ids with the position each is moving to.
    :type point_targets: list[tuple[bytes, tuple[float, float]]]

    :param chain_cache: Shared anchor-index cache (see :func:`_chains_for_point`); a caller making several of
                        these calls against the same unwritten *ptables* passes its own.
    :type chain_cache: dict | None

    :param seed_chains: ``(chain_db_obj, path_table, layouts_table, layout_facade_cls, drag_end)`` tuples
                        evaluated even though no point of theirs moves.
    :type seed_chains: list[tuple] | None

    :param tolerate_stretch: Take a chain whose ends are already further apart than its length as taut at the
                             span it has.
    :type tolerate_stretch: bool

    :returns: ``(entries, write_points, write_yaws, routed)``, or ``None`` if some chain cannot reach.

              A wire or cable that goes through a bundle or transition is not in ``entries``: each stretch of it
              outside the harness keeps its 3D length (:func:`_stretches`), and ``routed`` maps its id to
              ``(chain_db_obj, pins)``.

              * ``entries``: per chain, ``(chain_db_obj, path_table, layouts_table, layout_facade_cls, drag_end,
                point_id, target_xz, result, start_xz, stop_xz, required_length, leading, trailing)``, which
                :func:`_commit_points` needs to reconcile the chain's interior.
              * ``write_points``: ``point_id -> (x, z)`` for the wire exits that travel with a moved bundle end.
              * ``write_yaws``: always empty here.
    :rtype: tuple[list[tuple], dict[bytes, tuple[float, float]], dict[bytes, float], dict[bytes, tuple]] | None
    """

    points_table = ptables.pjt_points_pegboard_table
    if chain_cache is None:
        chain_cache = {}

    fixed: dict[bytes, tuple[float, float]] = dict(point_targets)
    write_points: dict[bytes, tuple[float, float]] = {}
    pending: list[bytes] = [point_id for point_id, _ in point_targets]
    seen_chains: set[bytes] = set()
    entries = []
    routed: dict[bytes, tuple] = {}

    def stored(point_id: bytes) -> tuple[float, float]:
        """
        Where the database has a point.

        :param point_id: The point.
        :type point_id: bytes

        :returns: ``(x, z)``.
        :rtype: tuple[float, float]
        """

        return _stored_xz(points_table, point_id)

    def position(point_id: bytes) -> tuple[float, float]:
        """
        Where a point is going, or is.

        :param point_id: The point.
        :type point_id: bytes

        :returns: ``(x, z)``.
        :rtype: tuple[float, float]
        """

        if point_id in fixed:
            return fixed[point_id]

        return _stored_xz(points_table, point_id)

    def carried(point_id: bytes, xz: tuple[float, float]) -> tuple[float, float]:
        """
        Take an anchor along with its end when the end is one being moved.

        :param point_id: The end.
        :type point_id: bytes
        :param xz: Its anchor as stored.
        :type xz: tuple[float, float]

        :returns: ``(x, z)``.
        :rtype: tuple[float, float]
        """

        # an anchor of an end that is itself being moved goes with it
        if point_id not in fixed:
            return xz

        x, z = stored(point_id)
        return xz[0] + fixed[point_id][0] - x, xz[1] + fixed[point_id][1] - z

    def eval_stretches(member, stretches: list, drag_end, point_id: bytes | None, target_xz) -> bool:
        """
        Check every stretch of a routed wire or cable reaches, and note how to lay it.

        :param member: The wire or cable.
        :type member: object
        :param stretches: Its free stretches.
        :type stretches: list
        :param drag_end: What is being moved.
        :type drag_end: DragEnd
        :param point_id: The moved point.
        :type point_id: bytes | None
        :param target_xz: Where it goes.
        :type target_xz: tuple[float, float] | None

        :returns: Whether they all reach.
        :rtype: bool
        """

        pins: dict[bytes, tuple[float, float]] = {}

        for stretch in stretches:
            if drag_end is _rope_pull.DragEnd.WAYPOINT and any(item.point_id == point_id for item in stretch.waypoints):
                pins = {point_id: target_xz}
                first_xz, second_xz = stretch.first.anchor(position), stretch.second.anchor(position)

                if math.dist(first_xz, target_xz) + math.dist(target_xz, second_xz) > stretch.length + _STRETCH_TOLERANCE_MM:
                    return False

                continue

            length = stretch.length
            if tolerate_stretch:
                length = max(length, math.dist(stretch.first.anchor(stored), stretch.second.anchor(stored)))

            if math.dist(stretch.first.anchor(position), stretch.second.anchor(position)) > length + _STRETCH_TOLERANCE_MM:
                return False

        routed[member.db_id] = (member, pins)
        return True

    seed_queue = list(seed_chains or [])

    # a bundle end the move itself carries takes its wire exits with it
    for point_id, (x, z) in point_targets:
        if not any(
                isinstance(chain[0], _pjt_bundle.PJTBundle) and chain[4] is not _rope_pull.DragEnd.WAYPOINT
                for chain in _chains_for_point(ptables, point_id, chain_cache)):
            continue

        end_x, end_z = _stored_xz(points_table, point_id)

        guard_ids = _rope_board.board_for(ptables).value(
            ('guards at', point_id),
            functools.partial(_wire_routing_handler.guard_points_at, ptables, 'pegboard', point_id))

        for guard_id in guard_ids:
            if guard_id not in fixed:
                guard_x, guard_z = _stored_xz(points_table, guard_id)
                write_points[guard_id] = (guard_x + x - end_x, guard_z + z - end_z)

    while pending or seed_queue:
        if pending:
            point_id = pending.pop()
            target_xz = fixed[point_id]
            chains = _chains_for_point(ptables, point_id, chain_cache)
            chains += [
                (member, *_route_tables(ptables, member), _rope_pull.DragEnd.START)
                for member in _members_at(ptables, point_id, chain_cache)]
        else:
            point_id = target_xz = None
            chains = [seed_queue.pop()]

        for chain_db_obj, path_table, layouts_table, layout_facade_cls, drag_end in chains:
            if chain_db_obj.db_id in seen_chains:
                continue

            seen_chains.add(chain_db_obj.db_id)

            stretches = None
            if not isinstance(chain_db_obj, _pjt_bundle.PJTBundle):
                stretches = _cached_stretches(ptables, chain_db_obj, chain_cache)

            if stretches is not None:
                if not eval_stretches(chain_db_obj, stretches, drag_end, point_id, target_xz):
                    _trace(lambda: ('  REFUSED:', _label(chain_db_obj), 'cannot keep a stretch outside its bundles at its length',))
                    return None

                continue

            start_xz, stop_xz, required_length, leading, trailing = _anchors_and_length(
                ptables, chain_db_obj)

            if tolerate_stretch:
                required_length = max(required_length, math.hypot(stop_xz[0] - start_xz[0], stop_xz[1] - start_xz[1]))

            start_id, stop_id = _rope_board.board_for(ptables).ends(chain_db_obj)
            effective_target = target_xz
            if drag_end is _rope_pull.DragEnd.START:
                stop_xz = carried(stop_id, stop_xz)
                if leading:
                    raw_x, raw_z = stored(start_id)
                    effective_target = (start_xz[0] + target_xz[0] - raw_x, start_xz[1] + target_xz[1] - raw_z)

            elif drag_end is _rope_pull.DragEnd.STOP:
                start_xz = carried(start_id, start_xz)
                if trailing:
                    raw_x, raw_z = stored(stop_id)
                    effective_target = (stop_xz[0] + target_xz[0] - raw_x, stop_xz[1] + target_xz[1] - raw_z)

            result = _rope_pull.solve_chain(
                start_xz, stop_xz, required_length, drag_end, effective_target,
                _chain_diameter(chain_db_obj), Config.zigzag_length_factor, Config.threshold_factor)

            _trace(lambda: (' ', _label(chain_db_obj), drag_end.name, 'start', _xz(start_xz), 'stop', _xz(stop_xz), 'near', _xz(effective_target),
                   'length', round(required_length, 2), 'accepted', result.accepted, 'bends', max(len(result.points) - 2, 0),))

            if not result.accepted:
                _trace(lambda: ('  REFUSED:', _label(chain_db_obj), 'cannot reach even straight: the move is infeasible',))
                return None

            pins = {}
            if drag_end is _rope_pull.DragEnd.WAYPOINT:
                pins = {point_id: target_xz}

            entries.append((
                chain_db_obj, path_table, layouts_table, layout_facade_cls,
                drag_end, point_id, target_xz, result, start_xz, stop_xz, required_length,
                leading, trailing, pins))

    _trace(lambda: ('  done:', len(entries), 'chains,', len(write_points), 'points moved', {_short(p): _xz(xz) for p, xz in write_points.items()},))

    return entries, write_points, {}, routed


# Bundles whose wires are being re-fitted by _commit_points_body right now,
# so a pull that reaches the same bundle again can't loop.
_bundle_followups: set[bytes] = set()

# How many _commit_points calls are on the stack right now -- see
# is_committing(). Module level on purpose: the slack handler it protects
# is per wire, but a commit moves points belonging to several wires at once.
_commit_depth: int = 0


@_debug.logfunc
@_check_types.do
def is_committing() -> bool:
    """
    Check whether a commit of this module is running right now.

    Every peg-board write this module makes goes through
    :func:`_commit_points`, and it already reconciles every chain its
    move touched. ``Point +=`` fires bound callbacks synchronously, so
    without this the per-wire ``WireSlackHandler`` safety net re-entered
    ``realize_length_change`` -> ``_apply_mid_drag`` from inside the
    ``_place_active`` loop of an outer commit, on the very same overlay
    list and offline store, with the outer call's ``tail_start`` already
    stale -- which drops or reorders a both-ends-terminal-attached wire's
    far-end stub entries (a free end has no trailing stubs, so it
    survived). The slack handler checks this and stays out of a commit.

    :returns: ``True`` while :func:`_commit_points` is on the stack.
    :rtype: bool
    """

    return _commit_depth > 0


@_debug.logfunc
@_check_types.do
def _commit_points(
    mainframe: "_ui.MainFrame", entries: list[tuple], write_points: dict[bytes, tuple[float, float]],
    write_yaws: dict[bytes, float], routed: dict[bytes, tuple], in_progress: bool = False
) -> None:
    """
    Write the result of a solve, marking that a commit is running.

    Runs :func:`_commit_points_body` with :func:`is_committing` true, so nothing
    it moves can re-enter a wire's own slack handler (see
    :func:`is_committing`). Exception-safe: the depth is always restored.

    The frames are held back and the peg board's GL context is taken once for
    the whole write. Every point that moves would otherwise wait for the frame
    being drawn and make the context current again, which was over a third of
    the time of a big tow (measured 2026-12-28). The order matters: the gate
    first, as a render thread takes it before the context.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param entries: Chain entries from :func:`_evaluate_points`.
    :type entries: list[tuple]

    :param write_points: Points a pull moved, with their positions.
    :type write_points: dict[bytes, tuple[float, float]]

    :param write_yaws: Rotation in radians by transition centre id.
    :type write_yaws: dict[bytes, float]

    :param in_progress: Whether this is a mid-drag frame.
    :type in_progress: bool
    """

    global _commit_depth

    ptables = mainframe.project.ptables
    if in_progress and ptables.gesture_depth:
        # a drag: positions and angles go into the caches once, when it ends
        ptables.hold_geometry()

    _trace(lambda: ('commit', len(entries), 'chains', f'in_progress={in_progress}', [(_label(entry[0]), len(entry[7].points) - 2) for entry in entries],))

    _commit_depth += 1
    try:
        with _scene_gate.SCENE.change(), mainframe.editor_pegboard.context:
            _commit_points_body(mainframe, entries, write_points, write_yaws, routed, in_progress)
    finally:
        _commit_depth -= 1


@_check_types.do
def _lay_entry(mainframe: "_ui.MainFrame", entry: tuple, in_progress: bool, followup_bundles: list) -> None:
    """
    Write the route of one solved chain.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param entry: A chain entry, see :func:`_commit_points_body`.
    :type entry: tuple

    :param in_progress: Whether this is a mid-drag frame.
    :type in_progress: bool

    :param followup_bundles: A bundle whose real route was written is appended.
    :type followup_bundles: list
    """

    (chain_db_obj, path_table, layouts_table, layout_facade_cls, drag_end, _, _,
     result, start_xz, stop_xz, _, leading, trailing, pins) = entry

    interior = result.points[1:-1]

    if in_progress or _offline_store.overlay(chain_db_obj.db_id) is not None:
        _apply_mid_drag(
            mainframe, chain_db_obj, path_table, layouts_table,
            drag_end, interior, start_xz, stop_xz, pins, leading, trailing)

        if not in_progress:
            _commit_overlay(mainframe, chain_db_obj, path_table, layouts_table, layout_facade_cls)
    else:
        _reconcile_interior(
            mainframe, chain_db_obj, path_table, layouts_table, layout_facade_cls,
            interior, pins, leading, trailing)

    # A bundle's own peg-board interior just got its REAL (not overlay) shape
    # written -- the 3D-side counterpart of this is
    # drag_handlers.editor_3d.generic.py's own guard-reposition hooks; this is
    # the one shared place every peg-board path that changes a bundle's interior
    # (a genuine peg-board drag's own release frame, or a 3D-triggered
    # realize_length_change) ends up, so one hook here covers all of them.
    # Skipped while in_progress=True (an ordinary mid-drag frame): that writes
    # only the in-memory overlay, never real pjt_bundle_paths rows, so
    # recomputing from bundle.waypoints_pegboard here would read stale pre-drag
    # positions -- the guard catches up once this runs for real, at release or a
    # non-dragging realize.
    if not in_progress and isinstance(chain_db_obj, _pjt_bundle.PJTBundle):
        # The bundle's waypoint count may have changed: every wire through it
        # follows (before any wire entry runs).
        for member in _routed_through(chain_db_obj):
            _resync_wire_bundle_span(mainframe, member, chain_db_obj)

        followup_bundles.append(chain_db_obj)


@_check_types.do
def _fit_nodes(
    chain_db_obj: _Union["_pjt_wire.PJTWire", "_pjt_cable.PJTCable"],
    layouts_table: _Union["_pjt_wire_layout.PJTWireLayoutsTable", None], nodes: list,
    interior: list[tuple[float, float]], pins: dict[bytes, tuple[float, float]]
) -> list:
    """
    Give one free run of a routed wire the bends a solve found, moving, adding and hiding route nodes.

    :param chain_db_obj: The wire or cable row.

    :param layouts_table: Where the chain's layouts are; ``None`` for a cable.

    :param nodes: The run's route nodes now.
    :type nodes: list

    :param interior: Where the run's bends go.
    :type interior: list[tuple[float, float]]

    :param pins: ``point_id -> (x, z)`` of the bends a drag holds.
    :type pins: dict[bytes, tuple[float, float]]

    :returns: The run's route nodes afterwards.
    :rtype: list
    """

    held: dict[int, object] = {}
    by_id = {item.point_id: item for item in nodes if item.point_id is not None}

    for point_id, xz in pins.items():
        for index, candidate in enumerate(interior):
            if candidate == xz and index not in held:
                held[index] = by_id[point_id]
                break

    spare = [item for item in nodes if item.point_id is None or item.point_id not in pins]
    store = _offline_store.for_chain(chain_db_obj.db_id)
    fitted = []

    for index, (x, z) in enumerate(interior):
        item = held.get(index)

        if item is None:
            if spare:
                item = spare.pop(0)
            elif store:
                item = _offline_store.pop_front(chain_db_obj.db_id)
                _set_layout_visible(layouts_table, item.point_id, True)
            else:
                position = _point.Point(x, 0.0, z)
                item = _rope_board.RouteNode(None, position, pseudo_layout=_make_pseudo_layout(chain_db_obj, position))

        _move_point(item.point, x, z)
        fitted.append(item)

    for item in spare:
        _offline_store.push(chain_db_obj.db_id, item)
        _set_layout_visible(layouts_table, item.point_id, False)

    return fitted


@_check_types.do
def _fit_routed(
    mainframe: "_ui.MainFrame", member: _Union["_pjt_wire.PJTWire", "_pjt_cable.PJTCable"],
    pins: dict[bytes, tuple[float, float]]
) -> None:
    """
    Fit a wire or cable that runs through bundles to where a drag has its ends, without storing anything.

    The same fit as :func:`_reconcile_wire_through_bundle`, made to the drag's own copy of the route (the chain's overlay,
    which the views draw from). :func:`_commit_overlay` stores it when the drag ends.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param member: The wire or cable row.

    :param pins: ``point_id -> (x, z)`` of the bends a drag holds.
    :type pins: dict[bytes, tuple[float, float]]

    :returns: Nothing.
    :rtype: None
    """

    ptables = mainframe.project.ptables
    path_table, layouts_table, _ = _route_tables(ptables, member)
    board = _rope_board.board_for(ptables)
    overlay = _overlay_for(ptables.pjt_points_pegboard_table, member, path_table)

    leading, trailing = stub_boundary_for_chain(ptables, member)
    runs = _wire_protected_runs(ptables, member, 'pegboard')
    runs3d = _wire_protected_runs(ptables, member, '3d')

    if len(runs3d) != len(runs):
        _logger.error(
            f'rope_pull_handler: wire {member.db_id!r} has {len(runs)} peg-board protected run(s) but {len(runs3d)} '
            f'in 3D -- refusing to reconcile rather than guess which points correspond')
        return

    if pins and (leading or trailing):
        boundary = overlay[:leading] + overlay[len(overlay) - trailing:]
        if any(item.point_id in pins for item in boundary):
            leading = trailing = 0

    gap_length3d = _wire_gap_lengths3d(ptables, member, runs, leading, trailing)
    if gap_length3d is None:
        return

    head = overlay[:leading]
    tail = overlay[len(overlay) - trailing:]
    middle = overlay[leading:len(overlay) - trailing]
    runs = [(first - leading, last - leading) for first, last in runs]

    start_id, stop_id = board.ends(member)

    if leading:
        start_id = overlay[leading - 1].point_id

    if trailing:
        stop_id = overlay[-trailing].point_id

    start_xz = board.xz(start_id)
    stop_xz = board.xz(stop_id)

    diameter = _chain_diameter(member)
    split_start, split_stop = _split_ends(member)
    route = list(head)
    gap_start_xz = start_xz
    done = 0

    for number in range(len(runs) + 1):
        if number < len(runs):
            first, last = runs[number]
            entry = middle[first].point
            gap_stop_xz = (float(entry.x), float(entry.z))
        else:
            first, last = len(middle), len(middle) - 1
            gap_stop_xz = stop_xz

        gap = middle[done:first]
        gap_pins = {item.point_id: pins[item.point_id] for item in gap if item.point_id in pins}
        result = _solve_gap(
            gap_start_xz, gap_stop_xz, gap_length3d[number], list(gap_pins.values()), diameter,
            (split_start and number == 0, split_stop and number == len(runs)))

        if not result.accepted:
            _logger.error(
                f'rope_pull_handler: wire {member.db_id!r} free segment {number} of {len(runs) + 1} is infeasible -- '
                f'leaving the rest of its peg-board route as it is')
            route += middle[done:]
            break

        route += _fit_nodes(member, layouts_table, gap, result.points[1:-1], gap_pins)
        route += middle[first:last + 1]
        done = last + 1

        if number < len(runs):
            leaving = middle[last].point
            gap_start_xz = (float(leaving.x), float(leaving.z))

    route += tail

    if len(route) == len(overlay) and all(first is second for first, second in zip(route, overlay)):
        return

    overlay[:] = route

    chain_obj = member.get_object()
    if chain_obj is not None:
        chain_obj.objpegboard.refresh_waypoints()


@_check_types.do
def _lay_routed(
    mainframe: "_ui.MainFrame", member, pins: dict[bytes, tuple[float, float]], in_progress: bool
) -> None:
    """
    Write the loose stretches of a wire or cable that goes through bundles.

    It is never held in the overlay, which would spread the bundle's own points
    along with its own and drop their tags.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param member: The wire or cable.
    :type member: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :param pins: Held bends and where each one is held: ``{point id: (x, z)}``.
                 Each keeps its point, wherever the solve put it in the route.
    :type pins: dict[bytes, tuple[float, float]]

    :param in_progress: A drag is going on: the new shape is kept in memory and stored when the drag ends.
    :type in_progress: bool
    """

    if in_progress and mainframe.project.ptables.gesture_depth:
        _fit_routed(mainframe, member, pins)
        return

    if _offline_store.overlay(member.db_id) is not None:
        _offline_store.release_overlay(member.db_id)
        _offline_store.release(member.db_id)

    ptables = mainframe.project.ptables
    leading, trailing = stub_boundary_for_chain(ptables, member)

    _reconcile_wire_through_bundle(
        mainframe, member, *_route_tables(ptables, member),
        _wire_protected_runs(ptables, member, 'pegboard'), pins, leading, trailing)


@_check_types.do
def _read_turning_row(
    ptables: "_PJTTables", center_id: bytes
) -> _Union["_pjt_transition.PJTTransition", "_pjt_housing.PJTHousing"]:
    """
    The transition or housing whose board point this is.

    :param ptables: The project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param center_id: The board point id.
    :type center_id: bytes

    :returns: The transition or housing row.
    """

    table = ptables.pjt_transitions_table
    rows = table.select('id', point_pegboard_id=center_id)

    if not rows:
        table = ptables.pjt_housings_table
        rows = table.select('id', point_pegboard_id=center_id)

    return table[rows[0][0]]


@_check_types.do
def _read_bundle_ends(ptables: "_PJTTables") -> set[bytes]:
    """
    The board points bundles end on.

    :param ptables: The project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :returns: The point ids.
    :rtype: set[bytes]
    """

    return {
        point_id
        for bundle in ptables.pjt_bundles_table
        for point_id in (bundle.start_position_pegboard_id, bundle.stop_position_pegboard_id)
        if point_id is not None}


@_debug.logfunc
@_check_types.do
def _commit_points_body(
    mainframe: "_ui.MainFrame", entries: list[tuple], write_points: dict[bytes, tuple[float, float]],
    write_yaws: dict[bytes, float], routed: dict[bytes, tuple], in_progress: bool = False
) -> None:
    """
    Reconcile every solved chain and write every pulled point.

    The entries and points are those :class:`_Tow` or :func:`_evaluate_points`
    worked out (see those for both). Writes *write_points*
    first: every chain's own interior reconcile below reads anchor
    positions fresh from the DB again (``_reconcile_interior`` ->
    ``get_object()``'s live render, and any OTHER chain touching one of
    these same pulled points that a later call resolves), so the pulled
    positions must already be real by the time any of that runs.

    **in_progress (user's own spec, 2026-10-02).** When ``True``, a chain
    goes through :func:`_apply_mid_drag`, which shapes an in-memory overlay
    of its route (the solver's point count can and does change frame to
    frame), so a mid-drag frame does not insert or delete layout rows.
    ``False`` (every caller OTHER than a per-frame peg-board drag, plus that
    drag's own very last frame) writes the solver's real, height-cap-derived
    shape, letting the count catch up to whatever it actually needs. A wire
    routed through a bundle or transition is the exception: it is rewritten
    with :func:`_reconcile_interior` on every frame (unless the drag is of
    one of its waypoints).

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param entries: Chain entries from :func:`_evaluate_points`.
    :type entries: list[tuple]

    :param write_points: Points a pull moved, with their positions.
    :type write_points: dict[bytes, tuple[float, float]]

    :param write_yaws: Rotation in radians by transition centre id.
    :type write_yaws: dict[bytes, float]

    :param in_progress: Whether this is a mid-drag frame.
    :type in_progress: bool
    """

    ptables = mainframe.project.ptables
    board = _rope_board.board_for(ptables)

    # Every chain's own pegboard facade this whole commit could touch, so
    # each one's own geometry rebuild (Wire/Bundle._recalculate_geometry)
    # can be suspended for the WHOLE commit below instead of once per
    # point moved -- see Wire.suspend_updates's own docstring. Covers
    # every chain _evaluate_points already found (entries) AND every
    # chain actually bound to a write_points anchor (chains_bound_to_
    # point -- not a path-table lookup by id, see its own docstring for
    # why: a towed body can belong to a chain that doesn't
    # otherwise appear in entries).
    suspended: dict[int, object] = {}

    for entry in entries:
        chain_obj = entry[0].get_object()
        if chain_obj is not None:
            suspended[id(chain_obj.objpegboard)] = chain_obj.objpegboard

    for member, _ in routed.values():
        chain_obj = member.get_object()
        if chain_obj is not None:
            suspended[id(chain_obj.objpegboard)] = chain_obj.objpegboard

    for point_id in write_points:
        for objpegboard in chains_bound_to_point(board.point(point_id)):
            suspended[id(objpegboard)] = objpegboard

    for objpegboard in suspended.values():
        objpegboard.suspend_updates()

    try:
        # Yaw first, then points: the transition's own angle callback rebuilds
        # its branch tips from whatever position/angle it holds at that moment,
        # so the point writes below must run last to leave the cached Points
        # and the DB rows agreeing with the new pose.
        for center_id, phi in write_yaws.items():
            owner = board.value(('turns', center_id), functools.partial(_read_turning_row, ptables, center_id))
            angle = owner.angle_pegboard
            angle += _angle.Angle.from_axis_angle(np.array([0.0, 1.0, 0.0]), phi)

        # An exit (guard) stub only ever sits next to a bundle's end point, so
        # only the moved ends are looked up, all in one pass over the routes.
        bundle_ends = board.value(('bundle ends',), functools.partial(_read_bundle_ends, ptables))
        all_guards = board.value(
            ('guards',), functools.partial(_wire_routing_handler.guard_points_beside, ptables, 'pegboard', bundle_ends))
        guards = {point_id: all_guards[point_id] for point_id in write_points if point_id in all_guards}

        # Apply each move as a delta with += on the cached Point: plain x/z
        # assignment never fires the bound callbacks that write the row back
        # to the DB and refresh every live view holding this Point.
        for point_id, (x, z) in write_points.items():
            # A guard stub rides rigidly with the bundle end it is attached
            # to, every frame (the exact tangent-based placement runs on the
            # bundle's own commit) -- so a wire reconcile never sees a stale
            # stub, mid-drag included.
            old_point = board.point(point_id)
            move_dx, move_dz = x - float(old_point.x), z - float(old_point.z)
            if move_dx != 0.0 or move_dz != 0.0:
                for guard_id in guards.get(point_id, ()):
                    if guard_id not in write_points:
                        guard = board.point(guard_id)
                        _move_point(guard, float(guard.x) + move_dx, float(guard.z) + move_dz)

            # _move_point's own no-op short-circuit applies here too: a
            # point of a towed body that doesn't actually
            # need to move (it sits where the body turned about) shouldn't fire every one of its bound callbacks --
            # WireSlackHandler among them, for a wire/bundle anchor -- for
            # a write that changes nothing.
            _move_point(board.point(point_id), x, z)

        # Bundles first (user, 2026-10-29): a wire's reconcile reads its guard
        # stubs, which only a finished bundle commit has repositioned. Cables
        # next: the split points of a split end are laid square to the cable's
        # route, and its conductors' wires start from them, so the wires go last.
        bundle_entries = [e for e in entries if isinstance(e[0], _pjt_bundle.PJTBundle)]
        cable_entries = [e for e in entries if isinstance(e[0], _pjt_cable.PJTCable)]
        wire_entries = [e for e in entries if not isinstance(e[0], (_pjt_bundle.PJTBundle, _pjt_cable.PJTCable))]
        cables = [item for item in routed.values() if isinstance(item[0], _pjt_cable.PJTCable)]
        wires = [item for item in routed.values() if not isinstance(item[0], _pjt_cable.PJTCable)]
        followup_bundles: list = []
        committed_wire_ids = {e[0].db_id for e in (*cable_entries, *wire_entries)} | set(routed)

        for entry in (*bundle_entries, *cable_entries):
            _lay_entry(mainframe, entry, in_progress, followup_bundles)

        for item in cables:
            _lay_routed(mainframe, *item, in_progress)

        # once, now that the cables' points and routes are in
        for objpegboard in suspended.values():
            if objpegboard.parent.is_cable:
                objpegboard.settle_split_ends()

        for entry in wire_entries:
            _lay_entry(mainframe, entry, in_progress, followup_bundles)

        for item in wires:
            _lay_routed(mainframe, *item, in_progress)
    finally:
        for objpegboard in suspended.values():
            objpegboard.resume_updates()

    # Wires through a bundle that just moved/reshaped but were not part of
    # this commit still have to be fitted to it. With rope pull on the tow
    # already included every one of them.
    if is_enabled():
        followup_bundles = []

    for bundle_db_obj in followup_bundles:
        if bundle_db_obj.db_id in _bundle_followups:
            continue

        _bundle_followups.add(bundle_db_obj.db_id)
        try:
            for member in _routed_through(bundle_db_obj):
                if member.db_id not in committed_wire_ids:
                    realize_length_change(mainframe, member, in_progress=False)
        finally:
            _bundle_followups.discard(bundle_db_obj.db_id)


@_debug.logfunc
@_check_types.do
def _make_pseudo_layout(chain_db_obj, position: "_point.Point") -> object:
    """
    Make a pseudo layout for a new in-memory waypoint.

    A pseudo layout is never a database row. It carries the position and is
    built on the same template as the wire probe layout.

    :param chain_db_obj: The chain's database row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :param position: The new waypoint's point.
    :type position: :class:`~harness_designer.geometry.point.Point`

    :returns: A pseudo bundle or wire layout, or ``None`` for a cable, whose
              waypoint is a bare point.
    :rtype: 
    """

    from ..database.project_db import pjt_bundle as _pjt_bundle_runtime
    from ..database.project_db import pseudo_bundle_layout as _pseudo_bundle_layout
    from ..database.project_db import pseudo_wire_layout as _pseudo_wire_layout

    # a cable's waypoint is a bare point: there is no layout to stand in for
    if isinstance(chain_db_obj, _pjt_cable.PJTCable):
        return None

    db_id = uuid.uuid4().bytes

    if isinstance(chain_db_obj, _pjt_bundle_runtime.PJTBundle):
        layout = _pseudo_bundle_layout.PseudoPJTBundleLayout(None, db_id)
        layout.configure(
            bundle_part=chain_db_obj.part,
            bundle_diameter=_chain_diameter(chain_db_obj),
            position_pegboard=position)
    else:
        layout = _pseudo_wire_layout.PseudoPJTWireLayout(None, db_id)
        layout.configure(wire_part=chain_db_obj.part, position_pegboard=position)

    return layout


@_debug.logfunc
@_check_types.do
def _move_point(point: "_point.Point", x: float, z: float) -> bool:
    """
    Move a cached peg-board point by a delta so callbacks fire.

    The point is moved to ``(x, z)`` with ``+=``, so its bound callbacks
    fire; plain assignment would not fire them.

    No-ops (skips the ``+=`` entirely) when *point* is already exactly at
    (x, z) -- a real case, not a hypothetical one: a drag's own solve
    settles a chain's interior once, but something else touching one of
    this SAME chain's own points (:class:`~handlers.wire_slack_handler.
    WireSlackHandler`'s per-point safety net, chief among them -- see its
    own module docstring) can re-run this exact reconcile again
    immediately after, recomputing the identical already-correct
    positions. Firing every bound callback (each one potentially a real
    GL rebuild) for a move that doesn't actually move anything is pure
    waste -- confirmed live, 2026-10-16: a single housing+wire drag spent
    multiple seconds re-settling the same wire several times a frame.
    Exact equality, not a tolerance -- this only ever skips a call whose
    inputs are bit-identical to the point's current value, never one that
    merely rounds close.

    :param point: The point to move.
    :type point: :class:`~harness_designer.geometry.point.Point`

    :param x: New x position.
    :type x: float

    :param z: New z position.
    :type z: float

    :returns: Whether the point's position actually changed.
    :rtype: bool
    """

    dx = x - float(point.x)
    dz = z - float(point.z)
    if dx == 0.0 and dz == 0.0:
        return False

    point += _point.Point(dx, 0.0, dz)
    return True


@_debug.logfunc
@_check_types.do
def _overlay_for(
    points_table,
    chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire"],
    path_table: _Union["_pjt_bundle_path.PJTBundlePathsTable", "_pjt_wire_path.PJTWirePathsTable"],
) -> list[_rope_board.RouteNode]:
    """
    Get a chain's drag overlay, creating it on first use.

    A new overlay is built from the database waypoints and kept in
    :mod:`~harness_designer.rope_pull.offline_store`.

    :param points_table: The peg-board points table.
    :type points_table: :class:`~harness_designer.database.project_db.pjt_point_pegboard.PJTPointsPegboardTable`

    :param chain_db_obj: The chain's database row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :param path_table: The chain's route table.
    :type path_table: :class:`~harness_designer.database.project_db.pjt_bundle_path.PJTBundlePathsTable` | :class:`~harness_designer.database.project_db.pjt_wire_path.PJTWirePathsTable`

    :returns: The overlay list itself.
    :rtype: list[_rope_board.RouteNode]
    """

    chain_id = chain_db_obj.db_id
    existing = _offline_store.overlay(chain_id)
    if existing is not None:
        return existing

    # the drag's own list; the nodes are the board's, and a drag only moves their points
    entries = list(_rope_board.board_for(points_table.db).stored_route(chain_id, path_table))
    _offline_store.set_overlay(chain_id, entries)
    return entries


@_debug.logfunc
@_check_types.do
def _on_stored_route_changed(table, chain_id: bytes, view: str | None) -> None:
    """
    Drop a chain's drag state when its stored route is changed.

    The stored board route was changed by something other than this module's
    own commit.

    A drag keeps the chain's board route in memory (the overlay: the points in
    service, in order, plus the store of points given up) and writes it back
    over the stored route when the drag releases (:func:`_commit_overlay`).
    Anything that edits the stored route in between -- a terminal attached to
    the wire (``Terminal.add_wire`` puts the terminal's and the cavity's
    wire-side points in front of the route), a waypoint added, the route re-laid
    -- leaves that copy stale, and writing it back erases the edit: the
    terminal's stub points left the route and the slack was bowed in from the
    terminal's crimp point instead of from the cavity's wire-side point. The
    route in the database is the truth, so the copy is dropped and the next drag
    frame builds a new one from it. Points the drag had given up are still in
    the stored route (only hidden), so their markers are shown again.

    This module's own commits release the overlay and the store before they
    write (:func:`_commit_overlay`), so they find nothing to drop here.

    :param table: The route table that changed.
    :type table: :class:`~harness_designer.database.project_db.pjt_wire_path.PJTWirePathsTable` | :class:`~harness_designer.database.project_db.pjt_cable_path.PJTCablePathsTable`

    :param chain_id: Id of the chain whose route changed.
    :type chain_id: bytes

    :param view: The view that changed; ``None`` means every view.
    :type view: str | None
    """

    if view is not None and view != 'pegboard':
        return

    if not _offline_store.has_state(chain_id):
        return

    if isinstance(table, _pjt_cable_path.PJTCablePathsTable):
        layouts_table = None
    else:
        layouts_table = table.db.pjt_wire_layouts_table

    given_up = _offline_store.release(chain_id)
    _offline_store.release_overlay(chain_id)

    for entry in given_up:
        if entry.point_id is not None:
            _set_layout_visible(layouts_table, entry.point_id, True)


_pjt_wire_path_runtime.add_route_listener(_on_stored_route_changed)


@_debug.logfunc
@_check_types.do
def _set_layout_visible(
    layouts_table: _Union["_pjt_bundle_layout.PJTBundleLayoutsTable", "_pjt_wire_layout.PJTWireLayoutsTable"],
    point_id: bytes, visible: bool
) -> None:
    """
    Show or hide the layout marker on a board point.

    Only the peg-board object is changed, with no database write (see
    ``BasePegboard.set_visible_cache``). Nothing happens when there is no layout
    table or no layout on the point.

    :param layouts_table: The chain's layout table, ``None`` for a cable.
    :type layouts_table: :class:`~harness_designer.database.project_db.pjt_bundle_layout.PJTBundleLayoutsTable` | :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayoutsTable`

    :param point_id: Point the marker sits on.
    :type point_id: bytes

    :param visible: Whether to show it.
    :type visible: bool
    """

    if layouts_table is None or point_id is None:
        return

    layout_db = _rope_board.board_for(layouts_table.db).value(
        ('layout', layouts_table.__table_name__, point_id),
        functools.partial(layouts_table.for_point_pegboard_id, point_id))
    if layout_db is None:
        return

    layout_obj = layout_db.get_object()
    if layout_obj is not None:
        layout_obj.objpegboard.set_visible_cache(visible)


@_debug.logfunc
@_check_types.do
def _apply_mid_drag(
    mainframe: "_ui.MainFrame",
    chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire"],
    path_table: _Union["_pjt_bundle_path.PJTBundlePathsTable", "_pjt_wire_path.PJTWirePathsTable"],
    layouts_table: _Union["_pjt_bundle_layout.PJTBundleLayoutsTable", "_pjt_wire_layout.PJTWireLayoutsTable"],
    drag_end: "_rope_pull.DragEnd",
    interior: list[tuple[float, float]],
    start_xz: tuple[float, float],
    stop_xz: tuple[float, float],
    pins: dict[bytes, tuple[float, float]],
    leading: int = 0,
    trailing: int = 0
) -> None:
    """
    Apply one mid-drag frame to a chain through its overlay.

    No database row is inserted or deleted here.

    The solver's waypoint count decides the overlay's size. A surplus is given
    up from the anchor end (the end not being moved) into the store. A shortfall
    takes the store's most recent entries back first, and only creates new
    in-memory points when the store is empty. The overlay is then placed on the
    solver's shape (see :func:`_place_active`).

    *leading*/*trailing* exclude the chain's own terminal/cavity
    structural-stub entries (see :func:`_stub_boundary`) from all of
    that -- they're never grown, shrunk, given up to the store, or
    repositioned by :func:`_place_active`, only carved out of the
    overlay before this runs and spliced back verbatim after, same
    reasoning as :func:`_reconcile_interior`'s own identical guard.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param chain_db_obj: The chain's database row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :param path_table: The chain's route table.
    :type path_table: :class:`~harness_designer.database.project_db.pjt_bundle_path.PJTBundlePathsTable` | :class:`~harness_designer.database.project_db.pjt_wire_path.PJTWirePathsTable`

    :param layouts_table: The chain's layout table; ``None`` is passed for a
                          cable.
    :type layouts_table: :class:`~harness_designer.database.project_db.pjt_bundle_layout.PJTBundleLayoutsTable` | :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayoutsTable`

    :param drag_end: Which part of the chain is being moved.
    :type drag_end: :class:`~harness_designer.rope_pull.rope_pull_py.DragEnd`

    :param interior: The solver's interior positions.
    :type interior: list[tuple[float, float]]

    :param start_xz: Effective start anchor.
    :type start_xz: tuple[float, float]

    :param stop_xz: Effective stop anchor.
    :type stop_xz: tuple[float, float]

    :param pins: Held bends and where each one is held: ``{point id: (x, z)}``.
                 Each keeps its point, wherever the solve put it in the route.
    :type pins: dict[bytes, tuple[float, float]]

    :param leading: Stub points at the start end.
    :type leading: int

    :param trailing: Stub points at the stop end.
    :type trailing: int
    """

    chain_id = chain_db_obj.db_id
    points_table = mainframe.project.ptables.pjt_points_pegboard_table
    overlay = _overlay_for(points_table, chain_db_obj, path_table)
    store = _offline_store.for_chain(chain_id)
    from_tail = drag_end is not _rope_pull.DragEnd.STOP
    wanted = len(interior)

    if pins and (leading or trailing):
        boundary_ids = (
            {e.point_id for e in overlay[:leading]}
            | {e.point_id for e in overlay[len(overlay) - trailing:]})
        if any(point_id in boundary_ids for point_id in pins):
            leading = trailing = 0

    tail_start = len(overlay) - trailing
    active = overlay[leading:tail_start]
    original_count = len(active)

    if wanted < len(active):
        for _ in range(len(active) - wanted):
            # the held bend is never the one given up
            spare = [index for index, item in enumerate(active) if item.point_id not in pins]
            if not spare:
                break

            if from_tail:
                entry = active.pop(spare[-1])
            else:
                entry = active.pop(spare[0])

            _offline_store.push(chain_id, entry)
            if entry.point_id is not None:
                _set_layout_visible(layouts_table, entry.point_id, False)

    elif wanted > len(active):
        for _ in range(wanted - len(active)):
            if store:
                entry = _offline_store.pop_front(chain_id)
                if entry.point_id is not None:
                    _set_layout_visible(layouts_table, entry.point_id, True)
            else:
                position = _point.Point(0.0, 0.0, 0.0)
                entry = _rope_board.RouteNode(None, position, pseudo_layout=_make_pseudo_layout(chain_db_obj, position))

            if from_tail:
                active.append(entry)
            else:
                active.insert(0, entry)

    # Suspend the chain's own geometry rebuild for the duration of the move
    # loop below -- _place_active moves every active waypoint one at a
    # time, and each one left unsuspended would otherwise trigger its own
    # full _recalculate_geometry()/GL-stripe-capacity rebuild (confirmed
    # live, 2026-10-16: this was the dominant per-point cost of a drag).
    # suspend_updates/resume_updates (Wire/Bundle) turn that into at most
    # one rebuild for the whole batch -- see suspend_updates's own
    # docstring. Always resumed in the finally, so a raised exception
    # never leaves this chain's own recalculation suspended forever.
    chain_obj = chain_db_obj.get_object()
    if chain_obj is not None:
        chain_obj.objpegboard.suspend_updates()

    try:
        _place_active(active, interior, start_xz, stop_xz, pins)
    finally:
        overlay[:] = overlay[:leading] + active + overlay[tail_start:]

        if chain_obj is not None:
            if original_count != len(active):
                # The waypoint SET itself changed -- resume_updates
                # (recalculate=False) just closes this suspend level
                # without acting on it; refresh_waypoints() below
                # re-derives the set, rebinds everything (this chain's
                # own geometry callback AND WireSlackHandler's, for a
                # wire), recalculates, and repaints regardless, so
                # resuming with its own recalculation first would only
                # be immediately redone there.
                chain_obj.objpegboard.resume_updates(recalculate=False)
                chain_obj.objpegboard.refresh_waypoints()
            else:
                # Same count: resume_updates() alone recalculates
                # exactly once if anything in this batch actually
                # moved, or does nothing at all if the whole call was a
                # true no-op (nothing was ever marked pending, since
                # _move_point's own no-op short-circuit means a point
                # that didn't move never fired _update_position in the
                # first place). This is what makes a redundant
                # reconcile (WireSlackHandler's own per-point safety
                # net firing on points a housing/transition move
                # rigidly carries along -- see its own module
                # docstring) cheap end to end: by the time it runs,
                # this chain is already exactly where the real pass
                # just put it.
                chain_obj.objpegboard.resume_updates()


@_debug.logfunc
@_check_types.do
def _place_active(
    overlay: list[_rope_board.RouteNode],
    interior: list[tuple[float, float]],
    start_xz: tuple[float, float],
    stop_xz: tuple[float, float],
    pins: dict[bytes, tuple[float, float]]
) -> None:
    """
    Move the overlay's points onto the solver's shape.

    The pinned (dragged) point is kept on its own target. When the counts
    disagree, the others are spread evenly on the straight line between the
    anchors (a transient state that only lasts until the drag releases).

    Whether any point actually moved doesn't need tracking here --
    :func:`_move_point`'s own no-op short-circuit means a point that
    didn't move never fires a callback at all, and the chain-level
    ``Wire``/``Bundle.suspend_updates``/``resume_updates`` bracketing
    this call (see :func:`_apply_mid_drag`) already turns "did anything
    in this whole batch actually move" into "was anything left
    pending," with no help needed from this function.

    :param overlay: The waypoints in service, in order.
    :type overlay: list[_rope_board.RouteNode]

    :param interior: The solver's interior positions.
    :type interior: list[tuple[float, float]]

    :param start_xz: Effective start anchor.
    :type start_xz: tuple[float, float]

    :param stop_xz: Effective stop anchor.
    :type stop_xz: tuple[float, float]

    :param pins: Held bends and where each one is held: ``{point id: (x, z)}``.
                 Each keeps its point, wherever the solve put it in the route.
    :type pins: dict[bytes, tuple[float, float]]
    """

    pinned = {entry.point_id: entry for entry in overlay if entry.point_id in pins}
    others = [entry for entry in overlay if entry.point_id not in pins]

    held: dict[int, _rope_board.RouteNode] = {}
    for point_id, entry in pinned.items():
        for index, xz in enumerate(interior):
            if xz == pins[point_id] and index not in held:
                held[index] = entry
                break

    other_xz = [xz for index, xz in enumerate(interior) if index not in held]

    if len(others) == len(other_xz):
        targets = list(zip(others, other_xz))

        # the overlay is kept in route order: each held bend moves to where the solve put it
        if held and len(held) == len(pinned):
            spare = iter(others)
            ordered = []
            for index in range(len(interior)):
                if index in held:
                    ordered.append(held[index])
                else:
                    ordered.append(next(spare))

            overlay[:] = ordered
    else:
        count = len(others)
        targets = []
        for i, entry in enumerate(others):
            fraction = (i + 1) / (count + 1)
            x = start_xz[0] + (stop_xz[0] - start_xz[0]) * fraction
            z = start_xz[1] + (stop_xz[1] - start_xz[1]) * fraction
            targets.append((entry, (x, z)))

    targets += [(entry, pins[point_id]) for point_id, entry in pinned.items()]

    for entry, (x, z) in targets:
        _move_point(entry.point, x, z)


@_debug.logfunc
@_check_types.do
def _commit_overlay(
    mainframe: "_ui.MainFrame",
    chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire"],
    path_table: _Union["_pjt_bundle_path.PJTBundlePathsTable", "_pjt_wire_path.PJTWirePathsTable"],
    layouts_table: _Union["_pjt_bundle_layout.PJTBundleLayoutsTable", "_pjt_wire_layout.PJTWireLayoutsTable"],
    layout_facade_cls: _Union[type["_bundle_layout.BundleLayout"], type["_wire_layout.WireLayout"]],
) -> None:
    """
    Write a chain's drag overlay to the database in one pass.

    Used when the drag is released.

    New in-memory points get real rows, the route is set in the overlay's
    order (database-backed points keep their rows), new layouts are created
    after the route is set (see :func:`_reconcile_interior`'s ordering note),
    and every layout that is no longer in the route is deleted. The store is
    discarded, so nothing given up mid-drag survives unless it is in the route.

    Every insert()/delete() here runs inside the drag's own open gesture
    (opened by the concrete drag handler, e.g. ``drag_handlers.
    editor_pegboard.generic.Generic``) -- see ``PJTTableBase.insert``/
    ``delete``'s own comments: both defer into the project's row cache
    rather than touching the database per row, and the gesture's own
    outermost close flushes everything accumulated in one transaction.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param chain_db_obj: The chain's database row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :param path_table: The chain's route table.
    :type path_table: :class:`~harness_designer.database.project_db.pjt_bundle_path.PJTBundlePathsTable` | :class:`~harness_designer.database.project_db.pjt_wire_path.PJTWirePathsTable`

    :param layouts_table: The chain's layout table; ``None`` is passed for a
                          cable.
    :type layouts_table: :class:`~harness_designer.database.project_db.pjt_bundle_layout.PJTBundleLayoutsTable` | :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayoutsTable`

    :param layout_facade_cls: Object class made for a new layout row.
    :type layout_facade_cls: type[:class:`~harness_designer.objects.bundle_layout.BundleLayout`] | type[:class:`~harness_designer.objects.wire_layout.WireLayout`]
    """

    project = mainframe.project
    points_table = project.ptables.pjt_points_pegboard_table
    chain_id = chain_db_obj.db_id

    overlay = _offline_store.release_overlay(chain_id) or []
    _offline_store.release(chain_id)

    final_ids: list[bytes] = []
    created: list[_rope_board.RouteNode] = []
    for entry in overlay:
        if entry.point_id is None:
            point_db = points_table.insert(float(entry.point.x), 0.0, float(entry.point.z))
            entry.point_id = point_db.db_id
            created.append(entry)

        final_ids.append(entry.point_id)

    old_ids = list(path_table.point_ids(chain_id, 'pegboard'))

    if final_ids != old_ids:
        path_table.set_route(chain_id, 'pegboard', final_ids)

        # set_route makes every row anew: put back which bundle or transition holds it
        tagged = {entry.point_id: entry for entry in overlay if entry.tagged}
        if tagged:
            for row in path_table.for_wire(chain_id, 'pegboard'):
                entry = tagged.get(row.point_id)
                if entry is not None:
                    row.bundle_id, row.concentric_id = entry.bundle_id, entry.concentric_id
                    row.transition_id, row.transition_branch_id = entry.transition_id, entry.transition_branch_id

    if layouts_table is not None:
        for entry in created:
            layout_db = layouts_table.insert(point_pegboard_id=entry.point_id)
            layout_obj = layout_facade_cls(mainframe, layout_db)
            if layout_facade_cls is _bundle_layout.BundleLayout:
                project.add_bundle_layout(layout_obj)
            else:
                project.add_wire_layout(layout_obj)

    for point_id in old_ids:
        if point_id in final_ids:
            continue

        _drop_waypoint(points_table, layouts_table, point_id)

    chain_obj = chain_db_obj.get_object()
    if chain_obj is not None:
        chain_obj.objpegboard.refresh_waypoints()


@_debug.logfunc
@_check_types.do
def clamp_to_length_from_anchor(
    anchor_xz: tuple[float, float], target_xz: tuple[float, float], length: float
) -> tuple[float, float]:
    """
    Limit a target position to a distance from an anchor.

    A target farther than ``length`` from the anchor is pulled back onto the
    circle of that radius, along the line from the anchor through the target.

    :param anchor_xz: Centre of the circle.
    :type anchor_xz: tuple[float, float]

    :param target_xz: Wanted position.
    :type target_xz: tuple[float, float]

    :param length: Largest allowed distance.
    :type length: float

    :returns: The target, unchanged when it is within reach.
    :rtype: tuple[float, float]
    """

    dx = target_xz[0] - anchor_xz[0]
    dz = target_xz[1] - anchor_xz[1]
    dist = math.hypot(dx, dz)

    if dist <= length or dist < 1e-9:
        return target_xz

    scale = length / dist
    return anchor_xz[0] + dx * scale, anchor_xz[1] + dz * scale


@_debug.logfunc
@_check_types.do
def _pinned_chain(
    ptables: "_PJTTables", point_starts: list[tuple[bytes, _point.Point]]
) -> _Union[tuple[_Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire"], _point.Point,
                  tuple[float, float], float], None]:
    """
    Find the one chain that a drag group is pinned to.

    A drag group is pinned by a start/stop anchor
    belonging to exactly one chain, whose other end is not part of this
    drag. A group with no pinned point or several (a transition with two
    bundles, say) is left to the general solve.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param point_starts: Dragged point ids with their positions when the drag
                         began.
    :type point_starts: list[tuple[bytes, :class:`~harness_designer.geometry.point.Point`]]

    :returns: ``(chain_db_obj, anchor_start, far_xz, length)``, or ``None`` when
              no point is pinned or several are.
    :rtype: tuple | None
    """

    pinned = []

    for point_id, start in point_starts:
        chains = _chains_for_point(ptables, point_id)
        if len(chains) != 1:
            continue

        chain_db_obj, _path_table, _layouts_table, _layout_facade_cls, drag_end = chains[0]
        if drag_end is _rope_pull.DragEnd.WAYPOINT:
            continue

        stretches = None

        if not isinstance(chain_db_obj, _pjt_bundle.PJTBundle):
            stretches = _stretches(ptables, chain_db_obj)

        if stretches is None:
            start_xz, stop_xz, length, _leading, _trailing = _anchors_and_length(ptables, chain_db_obj)
            far_xz = stop_xz if drag_end is _rope_pull.DragEnd.START else start_xz
            pinned.append((chain_db_obj, start, far_xz, length))
            continue

        position = functools.partial(_stored_xz, ptables.pjt_points_pegboard_table)

        for stretch in stretches:
            for near, far in ((stretch.first, stretch.second), (stretch.second, stretch.first)):
                if near.point_id == point_id:
                    far_x, far_z = far.anchor(position)
                    pinned.append((chain_db_obj, start, (far_x - near.offset[0], far_z - near.offset[1]), stretch.length))

    if len(pinned) != 1:
        return None

    return pinned[0]


@_debug.logfunc
@_check_types.do
def _chain_is_tight(chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire"]) -> bool:
    """
    Check whether a chain's view object reports it is tight.

    This is the live ``is_tight`` of the peg-board bundle or wire. A chain with
    no loaded view object counts as tight, so the move takes the cast path,
    which always respects the chain's length.

    :param chain_db_obj: The chain's database row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: ``True`` when the chain is tight.
    :rtype: bool
    """

    chain_obj = chain_db_obj.get_object()
    if chain_obj is None:
        return True

    return bool(chain_obj.objpegboard.is_tight)


@_debug.logfunc
@_check_types.do
def _resolve_pinned_move(
    mainframe: "_ui.MainFrame",
    point_starts: list[tuple[bytes, _point.Point]],
    chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire"],
    anchor_start: _point.Point,
    far_xz: tuple[float, float],
    length: float,
    full_delta: tuple[float, float],
    iterations: int,
    in_progress: bool,
) -> tuple[float, float]:
    """
    Move a drag group that is pinned to one chain, rope pull off.

    The dragged group's own center
    (``point_starts[0]``) is placed by the cursor while the chain is slack,
    and by a cast once it is tight.

    The chain's anchor sits at a fixed offset from the center (``off``).
    Slack: the center goes straight under the cursor, provided the anchor
    still fits within the chain length. Tight: the anchor is projected onto
    the chain-length circle around the far anchor, along the line from the
    far anchor through where the anchor would be if the center were under
    the cursor, and the center is then placed ``off`` back from that point.
    The anchor therefore always lands exactly ``length`` from the far
    anchor, so the bundle is limited at its own length. The slack check is
    attempted first with the cursor's own position.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param point_starts: Dragged point ids with their positions when the drag
                         began; the first is the center.
    :type point_starts: list[tuple[bytes, :class:`~harness_designer.geometry.point.Point`]]

    :param chain_db_obj: The chain the group is pinned to.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :param anchor_start: The chain's anchor in the group, where the drag began.
    :type anchor_start: :class:`~harness_designer.geometry.point.Point`

    :param far_xz: The chain's other anchor.
    :type far_xz: tuple[float, float]

    :param length: Length available between the anchors.
    :type length: float

    :param full_delta: Whole ``(dx, dz)`` the mouse position implies.
    :type full_delta: tuple[float, float]

    :param iterations: Binary search steps.
    :type iterations: int

    :param in_progress: Whether this is a mid-drag frame.
    :type in_progress: bool

    :returns: The ``(dx, dz)`` applied to the group.
    :rtype: tuple[float, float]
    """

    ptables = mainframe.project.ptables
    _center_id, center_start = point_starts[0]
    center_x = float(center_start.x)
    center_z = float(center_start.z)
    off_x = float(anchor_start.x) - center_x
    off_z = float(anchor_start.z) - center_z
    dx, dz = full_delta

    @_check_types.do
    def center_at(s: float, cast: bool) -> tuple[float, float]:
        """
        Get the center position for a fraction of the drag.

        :param s: Fraction of the full delta.
        :type s: float

        :param cast: Whether to keep the anchor within the chain length.
        :type cast: bool

        :returns: Center position ``(x, z)``.
        :rtype: tuple[float, float]
        """

        cursor_x = center_x + dx * s
        cursor_z = center_z + dz * s
        if not cast:
            return cursor_x, cursor_z

        anchor_desired = (cursor_x + off_x, cursor_z + off_z)
        anchor_x, anchor_z = clamp_to_length_from_anchor(far_xz, anchor_desired, length)
        return anchor_x - off_x, anchor_z - off_z

    @_check_types.do
    def candidate(s: float, cast: bool) -> list[tuple[bytes, tuple[float, float]]]:
        """
        Get every point's target for a fraction of the drag.

        The points of the group move rigidly with the center.

        :param s: Fraction of the full delta.
        :type s: float

        :param cast: Whether to keep the anchor within the chain length.
        :type cast: bool

        :returns: ``(point id, target)`` pairs.
        :rtype: list[tuple[bytes, tuple[float, float]]]
        """

        # Every point of the group moves rigidly with the center.
        center_placed_x, center_placed_z = center_at(s, cast)
        ddx = center_placed_x - center_x
        ddz = center_placed_z - center_z
        return [
            (point_id, (float(start.x) + ddx, float(start.z) + ddz))
            for point_id, start in point_starts]

    @_check_types.do
    def displacement_at(s: float, cast: bool) -> tuple[float, float]:
        """
        Get the center's displacement for a fraction of the drag.

        :param s: Fraction of the full delta.
        :type s: float

        :param cast: Whether to keep the anchor within the chain length.
        :type cast: bool

        :returns: ``(dx, dz)`` from where the drag began.
        :rtype: tuple[float, float]
        """

        center_placed_x, center_placed_z = center_at(s, cast)
        return center_placed_x - center_x, center_placed_z - center_z

    # Shared across every _evaluate_points call this resolve makes below --
    # all read-only against the same unwritten ptables state (nothing here
    # commits until the winning candidate is found), so the anchor-side
    # chain lookup's one-time index (_anchor_index, via _chains_for_point)
    # only needs building once for the whole search instead of once per
    # candidate. See _evaluate_points' own chain_cache docstring.
    chain_cache: dict = {}

    if not _chain_is_tight(chain_db_obj):
        free_result = _evaluate_points(ptables, candidate(1.0, False), chain_cache=chain_cache)
        if free_result is not None:
            _commit_points(mainframe, *free_result, in_progress=in_progress)
            return displacement_at(1.0, False)

    full_result = _evaluate_points(ptables, candidate(1.0, True), chain_cache=chain_cache)
    if full_result is not None:
        _commit_points(mainframe, *full_result, in_progress=in_progress)
        return displacement_at(1.0, True)

    lo, hi = 0.0, 1.0
    best_s = 0.0
    best_result = _evaluate_points(ptables, candidate(0.0, True), chain_cache=chain_cache)

    for _ in range(iterations):
        mid = (lo + hi) / 2.0
        mid_result = _evaluate_points(ptables, candidate(mid, True), chain_cache=chain_cache)

        if mid_result is not None:
            lo = mid
            best_s = mid
            best_result = mid_result
        else:
            hi = mid

    if best_result is not None:
        _commit_points(mainframe, *best_result, in_progress=in_progress)

    return displacement_at(best_s, True)


@_debug.logfunc
@_check_types.do
def resolve_local_move(
    mainframe: "_ui.MainFrame",
    point_starts: list[tuple[bytes, _point.Point]],
    full_delta: tuple[float, float],
    iterations: int = 32,
    in_progress: bool = True
) -> tuple[float, float]:
    """
    Move the dragged points without pulling anything else.

    This is the drag with the rope pull OFF. When the drag is pinned to one
    chain (see :func:`_pinned_chain`), the center is placed by
    :func:`_resolve_pinned_move` so the chain's own length is respected.
    Otherwise the largest fraction of the drag line every touching chain accepts
    is taken. Either way the touching chains' own slack is re-solved locally (no
    far end is pulled), and the result is committed.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param point_starts: Every point the drag moves, with its position when the
                         drag began.
    :type point_starts: list[tuple[bytes, :class:`~harness_designer.geometry.point.Point`]]

    :param full_delta: Whole ``(dx, dz)`` the mouse position implies.
    :type full_delta: tuple[float, float]

    :param iterations: Binary search steps.
    :type iterations: int

    :param in_progress: Whether this is a mid-drag frame.
    :type in_progress: bool

    :returns: The ``(dx, dz)`` actually applied to the points, measured from
              their positions when the drag began.
    :rtype: tuple[float, float]
    """

    ptables = mainframe.project.ptables

    pinned = _pinned_chain(ptables, point_starts)
    if pinned is not None:
        chain_db_obj, anchor_start, far_xz, length = pinned
        return _resolve_pinned_move(
            mainframe, point_starts, chain_db_obj, anchor_start, far_xz, length,
            full_delta, iterations, in_progress)

    dx, dz = full_delta

    @_check_types.do
    def candidate(t: float) -> list[tuple[bytes, tuple[float, float]]]:
        """
        Get every point's target for a fraction of the drag.

        :param t: Fraction of the full delta.
        :type t: float

        :returns: ``(point id, target)`` pairs.
        :rtype: list[tuple[bytes, tuple[float, float]]]
        """

        return [
            (point_id, (float(start.x) + dx * t, float(start.z) + dz * t))
            for point_id, start in point_starts]

    # See _resolve_pinned_move's identical comment -- shared across this
    # whole search since every call below is a read-only solve against
    # the same unwritten ptables state.
    chain_cache: dict = {}

    full_result = _evaluate_points(ptables, candidate(1.0), chain_cache=chain_cache)
    if full_result is not None:
        _commit_points(mainframe, *full_result, in_progress=in_progress)
        return dx, dz

    lo, hi = 0.0, 1.0
    best_t = 0.0
    best_result = _evaluate_points(ptables, candidate(0.0), chain_cache=chain_cache)

    for _ in range(iterations):
        mid = (lo + hi) / 2.0
        mid_result = _evaluate_points(ptables, candidate(mid), chain_cache=chain_cache)

        if mid_result is not None:
            lo = mid
            best_t = mid
            best_result = mid_result
        else:
            hi = mid

    if best_result is not None:
        _commit_points(mainframe, *best_result, in_progress=in_progress)

    return dx * best_t, dz * best_t


@_debug.logfunc
@_check_types.do
def resolve_rigid_move(
    mainframe: "_ui.MainFrame",
    point_starts: list[tuple[bytes, _point.Point]],
    full_delta: tuple[float, float],
    stop: PullStop
) -> tuple[float, float]:
    """
    Drag points with rope pull on: they go where the mouse takes them and the harness follows.

    The drag goes no further than *stop* allows: once it has taken out the slack
    it found, the points stay where that happened.

    A move that pushes goes at most ``_PUSH_STEP_MM`` per call and leaves
    ``stop.behind`` set; calling again with the same *full_delta* goes on from there.

    Every chain the tow moved is re-laid and everything that moved is written (:class:`_Tow`,
    :func:`_commit_points`). The dragged points themselves are written too, so the caller's own move of them to the
    same place changes nothing.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param point_starts: Every point this drag moves, each at its own position when the drag began (not the last
                         frame): the whole drag is applied from there every frame.
    :type point_starts: list[tuple[bytes, :class:`~harness_designer.geometry.point.Point`]]

    :param full_delta: ``(dx, dz)`` from where the drag began to where the mouse is, applied to every point.
    :type full_delta: tuple[float, float]

    :param stop: This gesture's stop, from :func:`pull_stop`.
    :type stop: :class:`PullStop`

    :returns: ``(dx, dz)`` from where the drag began to where the points now are.
    :rtype: tuple[float, float]
    """

    if stop.stopped:
        stop.behind = False
        return stop.reached

    ptables = mainframe.project.ptables
    tow = _Tow(ptables, {point_id for point_id, _ in point_starts}, None)

    goal = full_delta
    targets = _moved_by(point_starts, goal)
    ahead = math.dist(stop.reached, full_delta)
    short_of_it = ahead > _PUSH_STEP_MM and tow.pushes_into(targets)

    if short_of_it:
        share = _PUSH_STEP_MM / ahead
        goal = (
            stop.reached[0] + (full_delta[0] - stop.reached[0]) * share,
            stop.reached[1] + (full_delta[1] - stop.reached[1]) * share)
        targets = _moved_by(point_starts, goal)

    result = tow.solve(targets, [], stop.loose)
    _commit_points(mainframe, *result, in_progress=True)

    if tow.fraction < 1.0:
        stop.stopped = True
        stop.reached = (
            stop.reached[0] + (goal[0] - stop.reached[0]) * tow.fraction,
            stop.reached[1] + (goal[1] - stop.reached[1]) * tow.fraction)
    else:
        stop.reached = goal
        stop.loose |= tow.pushed_loose()

    stop.behind = short_of_it and not stop.stopped

    return stop.reached


@_check_types.do
def _moved_by(point_starts: list[tuple[bytes, _point.Point]], delta: tuple[float, float]) -> list[tuple[bytes, tuple[float, float]]]:
    """
    Where each dragged point goes for a move measured from where the drag began.

    :param point_starts: Every point the drag moves, each at its position when the drag began.
    :type point_starts: list[tuple[bytes, :class:`~harness_designer.geometry.point.Point`]]

    :param delta: ``(dx, dz)`` of the move.
    :type delta: tuple[float, float]

    :returns: Point ids with their targets.
    :rtype: list[tuple[bytes, tuple[float, float]]]
    """

    return [(point_id, (float(start.x) + delta[0], float(start.z) + delta[1])) for point_id, start in point_starts]


@_debug.logfunc
@_check_types.do
def pull_stop(mainframe: "_ui.MainFrame", point_starts: list[tuple[bytes, _point.Point]]) -> PullStop:
    """
    Note the slack a drag that is just starting finds, which is where it will stop.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param point_starts: Every point the drag moves, as :func:`resolve_rigid_move` takes them.
    :type point_starts: list[tuple[bytes, :class:`~harness_designer.geometry.point.Point`]]

    :returns: The gesture's stop.
    :rtype: :class:`PullStop`
    """

    tow = _Tow(mainframe.project.ptables, {point_id for point_id, _ in point_starts}, None)

    return PullStop(tow.loose_pairs())


@_check_types.do
def _too_far_apart(
    ptables: "_PJTTables", chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire"]
) -> bool:
    """
    Whether the board has any part of a chain stretched past its length.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param chain_db_obj: A bundle, wire or cable.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: ``True`` when its ends, or the ends of a stretch of it outside the bundles, are farther apart than it is long.
    :rtype: bool
    """

    stretches = None
    if not isinstance(chain_db_obj, _pjt_bundle.PJTBundle):
        stretches = _stretches(ptables, chain_db_obj)

    if stretches is None:
        start_xz, stop_xz, length, _, _ = _anchors_and_length(ptables, chain_db_obj)
        return math.dist(start_xz, stop_xz) > length + _STRETCH_TOLERANCE_MM

    position = functools.partial(_stored_xz, ptables.pjt_points_pegboard_table)
    return any(
        math.dist(stretch.first.anchor(position), stretch.second.anchor(position)) > stretch.length + _STRETCH_TOLERANCE_MM
        for stretch in stretches)


@_debug.logfunc
@_check_types.do
def realize_length_change(
    mainframe: "_ui.MainFrame",
    chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire"],
    in_progress: bool = False,
    held_point_id: bytes | None = None,
    tolerate_stretch: bool = False
) -> bool:
    """
    Re-solve a chain's peg-board route after its 3D length changed.

    Used when the chain's real 3D length
    changed (a ``BundleLayout``/``WireLayout`` marker was dragged
    in the 3D view) -- see the module docstring.

    With rope pull on, a change that leaves part of the chain stretched past its
    length on the board is towed in (:class:`_Tow`) around the middle of the
    harness (:meth:`_Tow.center`). Otherwise, and always after a move on the
    board (which has already done whatever towing it does), the chain is only
    laid out again. With rope pull off nothing else moves, and a change that
    does not fit is refused.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param chain_db_obj: The chain's database row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :param in_progress: Passed straight through to :func:`_commit_points`.
                        ``True`` while a gesture or drag is still open works on
                        the in-memory overlay, so a caller that re-runs this
                        every frame (e.g. a point-bound callback) never creates
                        or destroys a layout on every frame. ``False`` (every
                        call site that runs once per real change, plus the
                        drag's last frame) lets the waypoint count catch up.
    :type in_progress: bool

    :param held_point_id: The board point the user moved. It stays where it is and
                          the rest gives; ``None`` for a change made in 3D.
    :type held_point_id: bytes | None

    :param tolerate_stretch: See :func:`_evaluate_points`; only rope pull off
                             uses it. The slack handler's safety net after a
                             point moved passes ``True``; a change of a wire's
                             own 3D length (the reason this function exists)
                             does not.
    :type tolerate_stretch: bool

    :returns: Whether the change could be laid out. Always ``True`` with rope
              pull on; with it off, ``False`` means the chain no longer
              reaches, and the peg-board side is left untouched.
    :rtype: bool
    """

    ptables = mainframe.project.ptables
    if is_enabled() and held_point_id is None and _too_far_apart(ptables, chain_db_obj):
        tow = _Tow(ptables, set(), chain_db_obj.db_id)
        # nothing is being dragged, so there is no slack to stop at
        _commit_points(mainframe, *tow.solve([], [tow.center(chain_db_obj.db_id)], set()), in_progress=in_progress)
        return True

    if not isinstance(chain_db_obj, _pjt_bundle.PJTBundle) and _wire_protected_runs(
            ptables, chain_db_obj, 'pegboard'):
        result = _evaluate_points(
            ptables, [], tolerate_stretch=tolerate_stretch, seed_chains=[(
                chain_db_obj, *_route_tables(ptables, chain_db_obj), _rope_pull.DragEnd.START)])
        if result is None:
            return False

        _commit_points(mainframe, *result, in_progress=in_progress)
        return True

    # The end the user is dragging (the slack handler passes the point that moved) stays where it is and the chain pulls whatever is
    # on its other end; otherwise it is the start that stays and the stop that gives.
    board = _rope_board.board_for(ptables)
    start_id, held_end_id = board.ends(chain_db_obj)

    if held_point_id is None or held_point_id != held_end_id or held_end_id == start_id:
        held_end_id = start_id

    raw_start_xz = board.xz(held_end_id)

    _trace(lambda: ('realize', _label(chain_db_obj), 'held end', _short(held_end_id), f'(moved point: {_short(held_point_id)})', _xz(raw_start_xz),))

    # The RAW anchor's own current position, not _anchors_and_length's
    # EFFECTIVE one -- _evaluate_points' own main loop now derives the
    # effective target from a raw-position delta (see its own comment),
    # so a genuine no-move target has to be expressed in the same raw
    # terms, or that delta math reads a nonzero "move" (the stub
    # segment's own fixed offset) out of what should be a pure no-op.
    result = _evaluate_points(ptables, [(held_end_id, raw_start_xz)], tolerate_stretch=tolerate_stretch)
    if result is None:
        return False

    _commit_points(mainframe, *result, in_progress=in_progress)
    return True


@_debug.logfunc
@_check_types.do
def _resync_wire_bundle_span(
    mainframe: "_ui.MainFrame", wire_db_obj: "_pjt_wire.PJTWire", bundle_db_obj: "_pjt_bundle.PJTBundle",
) -> None:
    """
    Make a wire's run through a bundle match the bundle's waypoints.

    Called after *bundle_db_obj*'s own solve may have changed its interior
    peg-board waypoint COUNT, to re-sync *wire_db_obj*'s own protected run
    for this SPECIFIC bundle (BUNDLE_DESIGN.md 2.7 point-sharing) to
    match it -- MANDATORY, per the user's own rule, 2026-10-28: "if the
    waypoint count changes in the bundle those changes need to be
    reflected in every single wire in the bundle." Repositioning the
    SAME points is already automatic (the literal same shared row, see
    ``RouteWalk._advance``'s own construction in ``wire_routing_
    handler.py``) -- this is only needed when the COUNT itself
    changes, so a run that already matches the bundle's current
    waypoint list exactly is left alone, no DB writes at all.

    The run's own two END points (the bundle's start/stop) never
    change identity -- they are anchors, protected from every solve,
    the bundle's own included -- so only the INTERIOR entries between
    them are ever replaced here. Uses the same whole-route read/
    rebuild/``set_route``/reapply-tags dance
    ``wire_routing_handler._commit_route`` already uses for the
    initial routing, rather than a hand-rolled partial insert/delete --
    ``PJTWirePathsTable.add``'s own docstring is explicit that ``idx``
    should never be written by hand anywhere else, and deleting from
    the middle of a route has the same problem in reverse.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param wire_db_obj: A wire routed through the bundle.
    :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :param bundle_db_obj: The bundle's database row.
    :type bundle_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`
    """

    ptables = mainframe.project.ptables
    path_table = _route_tables(ptables, wire_db_obj)[0]

    rows = path_table.for_wire(wire_db_obj.db_id, 'pegboard')
    bundle_id = bundle_db_obj.db_id
    run_indices = [i for i, row in enumerate(rows) if row.bundle_id == bundle_id]
    if not run_indices:
        return

    run_start, run_end = run_indices[0], run_indices[-1]
    if run_indices != list(range(run_start, run_end + 1)):
        _logger.error(
            f'rope_pull_handler: wire {wire_db_obj.db_id!r} own bundle_id run for bundle '
            f'{bundle_id!r} is not contiguous -- refusing to resync')
        return

    first_point_id = rows[run_start].point_id
    if first_point_id == bundle_db_obj.start_position_pegboard_id:
        from_start = True
    elif first_point_id == bundle_db_obj.stop_position_pegboard_id:
        from_start = False
    else:
        _logger.error(
            f'rope_pull_handler: wire {wire_db_obj.db_id!r} own run for bundle {bundle_id!r} '
            f'does not start at either of the bundle\'s own ends -- refusing to resync')
        return

    waypoint_ids = [wp.db_id for wp in bundle_db_obj.waypoints_pegboard]
    if not from_start:
        waypoint_ids = list(reversed(waypoint_ids))

    old_interior_ids = [rows[i].point_id for i in range(run_start + 1, run_end)]
    if old_interior_ids == waypoint_ids:
        return

    old_tags = {
        row.point_id: {
            'bundle_id': row.bundle_id, 'concentric_id': row.concentric_id,
            'transition_id': row.transition_id, 'transition_branch_id': row.transition_branch_id,
        }
        for row in rows}

    old_ids = [row.point_id for row in rows]
    new_ids = old_ids[:run_start + 1] + waypoint_ids + old_ids[run_end:]

    path_table.set_route(wire_db_obj.db_id, 'pegboard', new_ids)

    for row in path_table.for_wire(wire_db_obj.db_id, 'pegboard'):
        tags = old_tags.get(row.point_id)
        if tags is None:
            # A genuinely new bundle waypoint, not previously on this
            # wire's own route at all -- an ordinary interior point of
            # the bundle's own span, never itself a transition branch
            # (only the bundle's END points ever carry those tags).
            tags = {'bundle_id': bundle_id, 'concentric_id': None,
                     'transition_id': None, 'transition_branch_id': None}

        row.bundle_id = tags.get('bundle_id')
        row.concentric_id = tags.get('concentric_id')
        row.transition_id = tags.get('transition_id')
        row.transition_branch_id = tags.get('transition_branch_id')

    wire_obj = wire_db_obj.get_object()
    if wire_obj is not None:
        wire_obj.objpegboard.refresh_waypoints()


@_debug.logfunc
@_check_types.do
def realize_bundle_and_wires(
    mainframe: "_ui.MainFrame", bundle_db_obj: "_pjt_bundle.PJTBundle", in_progress: bool = False
) -> None:
    """
    Reconcile a bundle's board shape, then every wire through it.

    The bundle goes first (user's own rule, 2026-10-28): a bundle's
    own waypoints can only ever be added/removed by the BUNDLE's own
    solve, never a wire's (:func:`_reconcile_wire_through_bundle` never
    touches them) -- a bundle obeys the exact same "peg-board length
    conforms to 3D" rule a wire does, so it is just another
    :func:`realize_length_change` call -- so the bundle must be settled
    before any wire sharing its points can be reconciled against a
    final shape. Once the bundle's own shape is written, every wire
    through it sees REPOSITIONED points for free (the literal same
    point rows, shared via ``RouteWalk``'s own construction -- see
    ``wire_routing_handler.py``) -- but a waypoint COUNT change is not
    automatic, so :func:`_resync_wire_bundle_span` runs for every wire
    first (mandatory, user's own rule, 2026-10-28), before that wire's
    own length reconciliation runs against the now-current shape.

    A wire is always longer than the bundle segment it passes through,
    so there is no equivalent ordering concern between several wires
    sharing one bundle (dropped per user instruction, 2026-10-28) --
    each wire's own call is independent once the bundle itself is done.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param bundle_db_obj: The bundle's database row.
    :type bundle_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :param in_progress: Passed to :func:`realize_length_change`.
    :type in_progress: bool
    """

    realize_length_change(mainframe, bundle_db_obj, in_progress=in_progress)

    for member in _routed_through(bundle_db_obj):
        _resync_wire_bundle_span(mainframe, member, bundle_db_obj)
        realize_length_change(mainframe, member, in_progress=in_progress)


@_debug.logfunc
@_check_types.do
def realize_3d_move(
        mainframe: "_ui.MainFrame", point3d_ids: list[bytes], in_progress: bool = False) -> None:
    """
    Re-solve every chain anchored on any of some 3D points.

    :func:`realize_length_change` is called for every bundle, wire and cable
    whose own start or stop 3D point is one of *point3d_ids*. This is the
    3D-side counterpart of :func:`resolve_rigid_move` for every anchor
    type OTHER than a ``BundleLayout``/``WireLayout`` marker (those are
    interior waypoints, found via :func:`_chains_for_point`'s
    path-table lookup instead, not a start/stop scan -- see
    ``drag_handlers.editor_3d.generic.Generic._realize_pegboard_length``,
    which calls whichever of the two actually applies).

    *point3d_ids* is plural for exactly the same reason
    :func:`resolve_rigid_move` takes several points: a Transition
    moves ALL of its branches' own points together, rigidly, and a
    bundle is anchored at a BRANCH's own point, never the transition's
    own center point -- the caller is responsible for gathering every
    one of a moved object's own real 3D point ids (one for a
    Housing/BundleLayout/WireLayout, two for a Splice/WireServiceLoop's
    start/stop, one per branch for a Transition).

    Each matched chain starts its own independent call to
    :func:`realize_length_change`, resolved and committed before the next
    one's. With rope pull off, a chain that no longer reaches is left alone
    while every other matched chain still updates.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param point3d_ids: Ids of the 3D points that moved.
    :type point3d_ids: list[bytes]

    :param in_progress: Passed to every :func:`realize_length_change` call.
    :type in_progress: bool
    """

    ptables = mainframe.project.ptables
    ids = set(point3d_ids)

    for bundle_db_obj in ptables.pjt_bundles_table:
        if bundle_db_obj.start_position3d_id in ids or bundle_db_obj.stop_position3d_id in ids:
            realize_length_change(mainframe, bundle_db_obj, in_progress=in_progress)

    for wire_db_obj in ptables.pjt_wires_table:
        if wire_db_obj.start_position3d_id in ids or wire_db_obj.stop_position3d_id in ids:
            realize_length_change(mainframe, wire_db_obj, in_progress=in_progress)

    for cable_db_obj in ptables.pjt_cables_table:
        if cable_db_obj.start_position3d_id in ids or cable_db_obj.stop_position3d_id in ids:
            realize_length_change(mainframe, cable_db_obj, in_progress=in_progress)


@_check_types.do
def _write_overlay(
    mainframe: "_ui.MainFrame",
    chain_db_obj: _Union["_pjt_bundle.PJTBundle", "_pjt_wire.PJTWire", "_pjt_cable.PJTCable"]
) -> None:
    """
    Write one chain's overlay as its route, and tell what runs through it.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param chain_db_obj: A chain holding an overlay.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`
    """

    ptables = mainframe.project.ptables

    if not isinstance(chain_db_obj, _pjt_bundle.PJTBundle):
        _commit_overlay(mainframe, chain_db_obj, *_route_tables(ptables, chain_db_obj))
        return

    _commit_overlay(
        mainframe, chain_db_obj, ptables.pjt_bundle_paths_table, ptables.pjt_bundle_layouts_table,
        _bundle_layout.BundleLayout)

    members = _routed_through(chain_db_obj)

    # the bundle's bends are each member's too
    for member in members:
        _resync_wire_bundle_span(mainframe, member, chain_db_obj)

    # without the rope pull nothing has fitted them to the bundle's new shape yet
    if not is_enabled():
        for member in members:
            realize_length_change(mainframe, member, in_progress=False)


@_debug.logfunc
@_check_types.do
def finalize_drag(mainframe: "_ui.MainFrame") -> None:
    """
    Write every chain route still held as a drag overlay.

    This is the release-time commit of a drag (see the module docstring's
    "Waypoint add/remove deferred to mouse-up" section). Called by
    ``objects.project.Project.end_gesture`` on the outermost gesture close, so
    it covers every drag/rotate handler (peg-board, 3D through the slack
    handler's own in-gesture reconciles, schematic).

    Every frame of a drag runs with ``in_progress=True``, which only repositions
    each chain's in-memory overlay (:mod:`rope_pull.offline_store`) and never
    touches its real route. Without this call the overlay is never written: the
    database path keeps every waypoint the drag gave up, each frozen where it
    last was and still in the old order, interleaved with the live ones.

    The overlay is what was on screen at the last frame, so it is written as it
    is. Solving again here would give the bends a new shape: a dragged bend
    handle jumped on release, and a bend a cable drag was holding could be taken
    out from under it. Found from the overlay store rather than from the dragged
    points: the tow (a far housing dragged along, and whatever hangs off it)
    overlays chains no dragged point touches.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
    """

    global _commit_depth

    ptables = mainframe.project.ptables
    # wires and cables first: storing a bundle then lines their routes up with the bundle's new one
    chains = (*ptables.pjt_wires_table, *ptables.pjt_cables_table, *ptables.pjt_bundles_table)
    live_ids = {chain_db_obj.db_id for chain_db_obj in chains}
    held = [chain_db_obj for chain_db_obj in chains if _offline_store.overlay(chain_db_obj.db_id) is not None]

    if held:
        _commit_depth += 1
        try:
            with _scene_gate.SCENE.change(), mainframe.editor_pegboard.context:
                for chain_db_obj in held:
                    _write_overlay(mainframe, chain_db_obj)
        finally:
            _commit_depth -= 1

    # An overlay whose chain no longer exists (deleted mid-drag) has nothing
    # to write -- just drop the dead state.
    for chain_id in _offline_store.overlay_chain_ids():
        if chain_id not in live_ids:
            _offline_store.release_overlay(chain_id)
            _offline_store.release(chain_id)
