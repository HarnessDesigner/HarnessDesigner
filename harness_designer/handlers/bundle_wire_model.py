# © 2025-2026 Kevin G. Schlosser

"""Peg-board model of ONE wire routed through ONE bundle, as plain geometry.

No database, no UI, no project imports -- numbers in, numbers out -- so every
rule here can be run and checked offline (``diagnostics/bundle_wire_check.py``).

The assembly (all positions are peg-board ``(x, z)``)::

    A ~~~~ G_a --stub-- E_a ======= bundle ======= E_b --stub-- G_b ~~~~ B

* ``E_a``/``E_b`` -- the bundle's two ends (:class:`BundleModel`). The bundle is
  a rope of fixed ``length``; its ends are ``free`` (movable) or anchored.
* ``G_a``/``G_b`` -- the wire's guard stubs. A stub has a fixed length
  (``guard_distance``) and leaves its bundle end along that end's outward
  direction. A stub has NO position of its own: it is always derived from its
  bundle end, so it can only move when the bundle end moves.
* ``A``/``B`` -- the wire's two ends (:class:`WireModel`); ``free`` ones can be
  pulled, anchored ones (a terminal) cannot.
* The wire's *free length* ``F`` is what is left of the wire beyond the stubs
  and the bundle. It is shared by the two stretches ``A..G_a`` and ``G_b..B``;
  how it is split between them is the wire's ``split`` (slack on either side).

:meth:`Assembly.plan` answers "what has to move, and in what order" when one
wire end (``held``, the one the user is dragging) is already at its target, or
when nothing is held (a 3D change, a bundle drag):

1. **slide** -- a stretch that needs more length takes the slack of the other
   one (the wire slides through the bundle). Nothing moves.
2. **pull the opposite end** -- no slack left: the opposite wire end is pulled
   in toward its stub, up to the stub's tip.
3. **pull the bundle** -- the opposite end is at its stub tip: the bundle (and
   the stub and wire end riding on it) is dragged toward the held end. The
   bundle's other end follows once its own length is taut.
4. **clamp the held end** -- nothing is left to move: the held end is held back
   at the limit.

The result is a :class:`MovePlan` listing each step and the final positions.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


Vec = tuple[float, float]

TOL = 1e-6


def _sub(a: Vec, b: Vec) -> Vec:
    """
    Subtract one peg-board vector from another.

    :param a: Vector ``(x, z)`` to subtract from.
    :type a: tuple[float, float]

    :param b: Vector to subtract.
    :type b: tuple[float, float]

    :returns: ``a - b``.
    :rtype: tuple[float, float]
    """

    return a[0] - b[0], a[1] - b[1]


def _add(a: Vec, b: Vec) -> Vec:
    """
    Add two peg-board vectors.

    :param a: First vector ``(x, z)``.
    :type a: tuple[float, float]

    :param b: Second vector.
    :type b: tuple[float, float]

    :returns: ``a + b``.
    :rtype: tuple[float, float]
    """

    return a[0] + b[0], a[1] + b[1]


def _scale(a: Vec, k: float) -> Vec:
    """
    Multiply a peg-board vector by a number.

    :param a: Vector ``(x, z)``.
    :type a: tuple[float, float]

    :param k: Scale factor.
    :type k: float

    :returns: ``a * k``.
    :rtype: tuple[float, float]
    """

    return a[0] * k, a[1] * k


def dist(a: Vec, b: Vec) -> float:
    """
    Get the distance between two peg-board positions.

    :param a: First position ``(x, z)``.
    :type a: tuple[float, float]

    :param b: Second position.
    :type b: tuple[float, float]

    :returns: The straight-line distance.
    :rtype: float
    """

    return math.hypot(a[0] - b[0], a[1] - b[1])


def _unit(a: Vec) -> Vec:
    """
    Get the unit vector of a peg-board vector.

    :param a: Vector ``(x, z)``.
    :type a: tuple[float, float]

    :returns: The vector scaled to length 1, or ``(0.0, 0.0)`` when it is shorter
              than ``1e-12``.
    :rtype: tuple[float, float]
    """

    length = math.hypot(a[0], a[1])
    if length < 1e-12:
        return 0.0, 0.0
    return a[0] / length, a[1] / length


def _toward(frm: Vec, target: Vec, amount: float) -> Vec:
    """
    Move a position straight toward a target, never past it.

    :param frm: Starting position ``(x, z)``.
    :type frm: tuple[float, float]

    :param target: Position to move toward.
    :type target: tuple[float, float]

    :param amount: Distance to move; capped at the distance to the target.
    :type amount: float

    :returns: The moved position, ``frm`` itself when it is already on the target.
    :rtype: tuple[float, float]
    """

    d = dist(frm, target)
    if d < 1e-12:
        return frm
    return _add(frm, _scale(_unit(_sub(target, frm)), min(amount, d)))


@dataclass
class BundleModel:
    """
    The bundle part of the model.

    Two ends, a fixed length, an outward direction at each end and the guard
    distance every stub leaving it has. Attributes:

    * ``ends``: The two end positions.
    * ``length``: Length of the bundle; its ends can never be further apart.
    * ``free``: Per end, whether it may be moved (``False`` means anchored).
    * ``directions``: Per end, the outward unit direction the stub leaves along.
    * ``guard_distance``: Stub length, one value for both ends or one per end
                          (0 means no stub).
    """

    ends: list[Vec]
    length: float
    free: tuple[bool, bool]
    directions: tuple[Vec, Vec]
    guard_distance: float | tuple[float, float]  # one value, or one per end (0 = no stub)

    def guard(self, end_index: int, ends: list[Vec] | None = None) -> Vec:
        """
        Get the guard stub tip of one bundle end.

        The tip is always derived from the bundle end and is never stored.

        :param end_index: Which bundle end, 0 or 1.
        :type end_index: int

        :param ends: End positions to derive the stub from, or ``None`` to use this
                     model's own ``ends``.
        :type ends: list[Vec] | None

        :returns: Position of the stub tip.
        :rtype: tuple[float, float]
        """

        e = (ends or self.ends)[end_index]
        g = self.guard_distance
        if isinstance(g, tuple):
            g = g[end_index]
        return _add(e, _scale(self.directions[end_index], g))


@dataclass
class WireModel:
    """
    The wire part of the model.

    Its two ends, which bundle end its ``a`` side leaves from, the free length
    shared by its two stretches and the current split. Attributes:

    * ``a``: Position of the wire's A end.
    * ``b``: Position of the wire's B end.
    * ``a_free``: Whether the A end can be pulled (a terminal cannot).
    * ``b_free``: Whether the B end can be pulled.
    * ``free_length``: Wire length left beyond the stubs and the bundle.
    * ``split``: Current ``(A stretch, B stretch)`` shares of the free length.
    * ``a_end``: Index of the bundle end behind A's stub; B uses the other one.
    """

    a: Vec
    b: Vec
    a_free: bool
    b_free: bool
    free_length: float
    split: tuple[float, float]
    a_end: int = 0  # bundle end index behind A's stub; B uses the other one


@dataclass
class Step:
    """
    One move of a plan.

    Attributes:

    * ``kind``: ``'slide'``, ``'pull_end'``, ``'pull_bundle'`` or ``'clamp_held'``.
    * ``who``: ``'a'``, ``'b'`` or ``'bundle'``.
    * ``amount``: How far the move goes.
    * ``note``: Optional human readable remark.
    """

    kind: str       # 'slide' | 'pull_end' | 'pull_bundle' | 'clamp_held'
    who: str        # 'a' | 'b' | 'bundle'
    amount: float
    note: str = ''


@dataclass
class MovePlan:
    """
    The result of :meth:`Assembly.plan`.

    Attributes:

    * ``feasible``: Whether the assembly could be made valid.
    * ``steps``: The moves, in the order they happen.
    * ``a``: Final position of the wire's A end.
    * ``b``: Final position of the wire's B end.
    * ``ends``: Final positions of the two bundle ends.
    * ``guards``: Final stub tips ``(G_a, G_b)``.
    * ``split``: Final ``(A stretch, B stretch)`` shares of the free length.
    * ``reason``: Why the plan is infeasible, empty otherwise.

    An infeasible plan leaves the positions and the split at their defaults.
    """

    feasible: bool
    steps: list[Step] = field(default_factory=list)
    a: Vec = (0.0, 0.0)
    b: Vec = (0.0, 0.0)
    ends: list[Vec] = field(default_factory=list)
    guards: tuple[Vec, Vec] = ((0.0, 0.0), (0.0, 0.0))   # (G_a, G_b)
    split: tuple[float, float] = (0.0, 0.0)              # (A stretch, B stretch)
    reason: str = ''

    def describe(self) -> str:
        """
        Describe the plan as one line of text.

        :returns: The steps as ``kind[who]amount`` joined by arrows,
                  ``'nothing moves'`` when there are none, or ``'INFEASIBLE (...)'``
                  with the reason.
        :rtype: str
        """

        if not self.feasible:
            return f'INFEASIBLE ({self.reason})'
        return ' -> '.join(f'{s.kind}[{s.who}]{s.amount:.2f}' for s in self.steps) or 'nothing moves'


class Assembly:
    """
    One wire through one bundle; :meth:`plan` is the only entry point.
    """

    def __init__(self, wire: WireModel, bundle: BundleModel):
        """
        Hold the wire and bundle to be planned.

        :param wire: The wire part of the model.
        :type wire: :class:`WireModel`

        :param bundle: The bundle part of the model.
        :type bundle: :class:`BundleModel`
        """

        self.wire = wire
        self.bundle = bundle

    # ------------------------------------------------------------------

    def _allocate(self, ds: tuple[float, float]) -> tuple[tuple[float, float], float]:
        """
        Share the wire's free length between its two stretches.

        A stretch that has to lengthen takes the slack of the other one (the wire
        slides through the bundle), starting from the current split.

        :param ds: Length each stretch needs, ``(A stretch, B stretch)``.
        :type ds: tuple[float, float]

        :returns: The new ``(A stretch, B stretch)`` shares and the deficit, the
                  length that could not be taken from either side (0.0 when the wire
                  is long enough).
        :rtype: tuple[tuple[float, float], float]
        """

        current = self.wire.split
        alloc = [max(current[0], ds[0]), max(current[1], ds[1])]
        excess = sum(alloc) - self.wire.free_length

        if excess > TOL:
            slack = [
                (i, alloc[i] - ds[i]) for i in (0, 1)
                if ds[i] <= current[i] and alloc[i] - ds[i] > TOL]
            avail = sum(s for _, s in slack)
            if avail > 0.0:
                take = min(excess, avail)
                for i, s in slack:
                    alloc[i] -= take * s / avail
                excess -= take

        return (alloc[0], alloc[1]), max(excess, 0.0)

    # ------------------------------------------------------------------

    def plan(self, held: str | None = None) -> MovePlan:
        """
        Work out what has to move so the assembly is valid again.

        The order of the moves is the one given in the module docstring. The model
        objects are not modified.

        :param held: ``'a'`` or ``'b'``, the wire end the user is dragging (it is
                     already at its target and is moved back only as a last resort);
                     ``None`` when no wire end is held (a 3D change or a bundle drag).
        :type held: str | None

        :returns: The moves and final positions; ``feasible`` is ``False`` when the
                  assembly cannot be satisfied.
        :rtype: :class:`MovePlan`
        """

        w, bd = self.wire, self.bundle
        end_of = {'a': w.a_end, 'b': 1 - w.a_end}
        free = {'a': w.a_free, 'b': w.b_free}
        pos = {'a': w.a, 'b': w.b}
        ends = list(bd.ends)
        steps: list[Step] = []

        def guard(side: str) -> Vec:
            """
            Get the stub tip that a wire end's stretch runs to.

            The tip is derived from the bundle ends as they are being planned.

            :param side: ``'a'`` or ``'b'``.
            :type side: str

            :returns: Position of the stub tip on that side.
            :rtype: tuple[float, float]
            """

            return bd.guard(end_of[side], ends)

        def ds() -> tuple[float, float]:
            """
            Get the length each stretch needs at the current positions.

            :returns: Distances from each wire end to its stub tip, ``(A, B)``.
            :rtype: tuple[float, float]
            """

            return dist(pos['a'], guard('a')), dist(pos['b'], guard('b'))

        d = ds()
        alloc, deficit = self._allocate(d)

        if deficit <= TOL:
            if alloc != tuple(w.split):
                steps.append(Step('slide', 'bundle', abs(alloc[0] - w.split[0]), 'slack moved through the bundle'))
            return self._result(True, steps, pos, ends, alloc)

        # ---- slack is used up: something has to give ---------------------
        if held is None:
            for side in ('a', 'b'):
                if deficit <= TOL or not free[side]:
                    continue
                take = min(deficit, dist(pos[side], guard(side)))
                if take > TOL:
                    pos[side] = _toward(pos[side], guard(side), take)
                    steps.append(Step('pull_end', side, take))
                    alloc, deficit = self._allocate(ds())

            if deficit > TOL:
                return MovePlan(False, steps, reason='no free wire end can absorb the shortfall')
            return self._result(True, steps, pos, ends, alloc)

        opp = 'b' if held == 'a' else 'a'

        # 2. pull the opposite end in, up to its stub tip
        if free[opp]:
            take = min(deficit, dist(pos[opp], guard(opp)))
            if take > TOL:
                pos[opp] = _toward(pos[opp], guard(opp), take)
                steps.append(Step('pull_end', opp, take, 'opposite end pulled through the bundle'))
                alloc, deficit = self._allocate(ds())

        if deficit <= TOL:
            return self._result(True, steps, pos, ends, alloc)

        # 3. drag the bundle toward the held end (the opposite end rides on its stub)
        eh = end_of[held]
        eo = 1 - eh
        heading = _unit(_sub(pos[held], guard(held)))

        def pulled(x: float) -> list[Vec] | None:
            """
            Get the bundle end positions after pulling the held side's bundle end.

            The held side's bundle end moves ``x`` toward the held wire end. When that
            would stretch the bundle, its other end follows if it is free.

            :param x: Distance to pull.
            :type x: float

            :returns: The new end positions, or ``None`` if the bundle's other end is
                      anchored and would have to move.
            :rtype: list[Vec] | None
            """

            new_ends = list(ends)
            new_ends[eh] = _add(ends[eh], _scale(heading, x))
            if dist(new_ends[eh], ends[eo]) > bd.length + TOL:
                if not bd.free[eo]:
                    return None
                new_ends[eo] = _toward(new_ends[eh], ends[eo], bd.length)
            return new_ends

        def shortfall(x: float) -> float | None:
            """
            Get how far over the free length the wire is after a bundle pull.

            :param x: Distance the bundle is pulled.
            :type x: float

            :returns: Length needed minus the free length (negative means it fits), or
                      ``None`` if the bundle cannot be pulled that far.
            :rtype: float | None
            """

            new_ends = pulled(x)
            if new_ends is None:
                return None
            g_held = bd.guard(eh, new_ends)
            g_opp = bd.guard(eo, new_ends)
            o_pos = g_opp if free[opp] else pos[opp]
            return dist(pos[held], g_held) + dist(o_pos, g_opp) - w.free_length

        # largest pull the bundle itself allows (its far end follows if free);
        # an anchored held-side bundle end cannot be pulled at all
        x_max = dist(pos[held], guard(held)) if bd.free[eh] else 0.0
        if pulled(x_max) is None:
            lo_x, hi_x = 0.0, x_max
            for _ in range(60):
                mid = (lo_x + hi_x) / 2.0
                if pulled(mid) is None:
                    hi_x = mid
                else:
                    lo_x = mid
            x_max = lo_x

        # smallest pull that makes the wire fit; if even x_max is not enough,
        # pull that far and clamp the held end below
        s_max = shortfall(x_max)
        if s_max is None or s_max > TOL:
            s_zero = shortfall(0.0)
            best = x_max if (s_max is not None and s_zero is not None and s_max < s_zero - TOL) else 0.0
        else:
            lo_x, hi_x = 0.0, x_max
            for _ in range(60):
                mid = (lo_x + hi_x) / 2.0
                s_mid = shortfall(mid)
                if s_mid is not None and s_mid <= TOL:
                    hi_x = mid
                else:
                    lo_x = mid
            best = hi_x

        new_ends = pulled(best)
        if new_ends is not None and best > 1e-4:
            ends = new_ends
            steps.append(Step('pull_bundle', 'bundle', best, 'bundle dragged toward the held end'))
            if free[opp]:
                pos[opp] = guard(opp)

        # 4. still too long: clamp the held end back at the limit
        d = ds()
        alloc, deficit = self._allocate(d)
        if deficit > TOL and not free[held]:
            return MovePlan(False, steps, reason='held end cannot be moved back')

        if deficit > TOL:
            g_held = guard(held)
            limit = max(w.free_length - dist(pos[opp], guard(opp)), 0.0)
            clamped = _add(g_held, _scale(_unit(_sub(pos[held], g_held)), limit))
            steps.append(Step('clamp_held', held, dist(pos[held], clamped), 'nothing left to pull'))
            pos[held] = clamped
            alloc, deficit = self._allocate(ds())

        if deficit > TOL:
            return MovePlan(False, steps, reason='could not satisfy the free length')

        return self._result(True, steps, pos, ends, alloc)

    # ------------------------------------------------------------------

    def _result(self, feasible: bool, steps: list[Step], pos: dict, ends: list[Vec],
                alloc: tuple[float, float]) -> MovePlan:
        """
        Build the :class:`MovePlan` for a finished calculation.

        :param feasible: Whether the assembly could be made valid.
        :type feasible: bool

        :param steps: The moves made, in order.
        :type steps: list[Step]

        :param pos: Final wire end positions, keyed ``'a'`` and ``'b'``.
        :type pos: dict

        :param ends: Final bundle end positions.
        :type ends: list[Vec]

        :param alloc: Final ``(A stretch, B stretch)`` shares of the free length.
        :type alloc: tuple[float, float]

        :returns: The plan, with the stub tips derived from ``ends``.
        :rtype: :class:`MovePlan`
        """

        bd, w = self.bundle, self.wire
        return MovePlan(
            feasible, steps, pos['a'], pos['b'], ends,
            (bd.guard(w.a_end, ends), bd.guard(1 - w.a_end, ends)), alloc)
