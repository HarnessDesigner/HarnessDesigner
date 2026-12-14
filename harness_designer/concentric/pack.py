# © 2025-2026 Kevin G. Schlosser

"""
The layer-building solver of the concentric-twist packer (``CONCENTRIC_TWIST_DESIGN.md`` sections 8 and 14.8).

Stage A: deterministic and headless. Given the wires of a cable (a twisted or jacketed multi-conductor cable is ONE
wire), it builds the layers and returns every layout that no other layout beats, plus the questions only the user can
answer. It computes no positions (see :mod:`harness_designer.concentric.positions` for those) and writes nothing to a
database.

The user's rules, as the code applies them:

* The core is a cluster of 1 to :data:`rules.CORE_MAX` of the largest wires.
* Each layer uses the wire size of the layer inside it or a smaller one, never a bigger one.
* A layer that the wires left cannot fill is finished one of four ways, and every way is tried: a lay length between 8x
  and 12x that makes the count come out; stepping down to smaller wires inside the same layer; moving the wires into the
  gaps of the layers inside (all of them or none, never leaving a part-empty layer behind); or fillers (the last resort).
* Fillers only complete a layer; they never go into a gap.
* Among layers of one wire size the wires that break out first go outermost. The position of a wire within a layer never
  matters.
* The solver does NOT choose between layouts that differ in core size, fillers, layers or outer diameter: that is the
  user's decision (``core_tradeoff``).
"""

from typing import Any
import dataclasses
import math

from . import rules as _rules
from . import decisions as _decisions


__all__ = ['Element', 'LayerLayout', 'Layout', 'Unresolved', 'Result', 'solve', 'unresolved_for']


MAX_LAYOUTS = 12  # at most this many non-dominated layouts are returned (the closest to the best first)
_FULL = 2.0 * math.pi + 1e-9


@dataclasses.dataclass(frozen=True)
class Element:
    """
    One thing in the cable: a wire, or a cable counted as ONE wire.

    A twisted or jacketed multi-conductor cable is such a single element.

    Attributes:

    * id: Anything hashable that identifies it to the caller.
    * diameter: Overall (maximum) outer diameter, in the one unit used for
                everything.
    * breakout: How soon it leaves the cable at a branch the others do not take:
                smaller = sooner, None = it stays with the majority (or the
                caller does not know). Only the order matters.
    """

    id: Any
    diameter: float
    breakout: float | None = None


@dataclasses.dataclass
class LayerLayout:
    """
    One layer of a layout.

    ``index`` 0 is the core cluster, the rest are rings, counted outward.

    Attributes:

    * index: Layer number.
    * kind: ``'core'`` or ``'ring'``.
    * element_ids: The wires of the layer, in no particular order.
    * valley_ids: Wires of OTHER layers' sizes that sit in this layer's gaps.
    * fillers: Dummy wires that complete the ring.
    * positions: Wires plus fillers (the standard's N).
    * diameter: The layer's envelope diameter.
    * lay_ratio: Lay length over layer diameter.
    * lay_length: The lay length.
    * direction: Lay direction, ``'left'`` or ``'right'``.
    """

    index: int
    kind: str  # 'core' or 'ring'
    element_ids: list[Any]  # the wires of the layer, in no particular order
    valley_ids: list[Any]  # wires of OTHER layers' sizes that sit in this layer's gaps
    fillers: int  # dummy wires that complete the ring
    positions: int  # wires + fillers (the standard's N)
    diameter: float  # the layer's envelope diameter
    lay_ratio: float
    lay_length: float
    direction: str


@dataclasses.dataclass
class Layout:
    """
    One complete layout of the cable.

    Attributes:

    * layers: The layers, core first.
    * core_wires: Number of wires in the core cluster.
    * fillers: Total number of filler wires.
    * rings: Number of layers outside the core.
    * outer_diameter: Diameter over the outermost layer.
    * warnings: Remarks such as a long lay.
    * inversions: ``(inner wire, outer wire)`` id pairs where the inner one
                  breaks out first.
    """

    layers: list[LayerLayout]
    core_wires: int
    fillers: int
    rings: int
    outer_diameter: float
    warnings: list[str] = dataclasses.field(default_factory=list)
    inversions: list[tuple[Any, Any]] = dataclasses.field(default_factory=list)  # (inner wire, outer wire)

    @property
    def measures(self) -> tuple[int, int, int, float]:
        """
        The values layouts are compared on.

        :returns: ``(core_wires, fillers, rings, outer_diameter)``; smaller is
                  better in each.
        :rtype: tuple[int, int, int, float]
        """

        return self.core_wires, self.fillers, self.rings, self.outer_diameter

    def describe(self) -> str:
        """
        Describe the layout in one phrase.

        :returns: Core size, number of rings and fillers and outer diameter.
        :rtype: str
        """

        return (f'core of {self.core_wires}, {self.rings} ring{"s" if self.rings != 1 else ""}, '
                f'{self.fillers} filler{"s" if self.fillers != 1 else ""}, outer diameter {self.outer_diameter:.4g}')


@dataclasses.dataclass
class Unresolved:
    """
    Something only the user can decide (what the decision memory is for).

    Attributes:

    * kind: ``'core_tradeoff'`` or ``'branch_grouping'``.
    * situation: The situation as the decision memory records it.
    * question: The question to ask.
    * options: The answers to choose from.
    * layouts: For ``core_tradeoff``: option ``i`` is ``layouts[i]``.
    """

    kind: str
    situation: _decisions.Situation
    question: str
    options: list[str]
    layouts: list[Layout] = dataclasses.field(default_factory=list)  # for core_tradeoff: option i is layouts[i]


@dataclasses.dataclass
class Result:
    """
    What :func:`solve` returns.

    Attributes:

    * layouts: The non-dominated layouts, fewest core wires first.
    * unresolved: The questions left for the user.
    """

    layouts: list[Layout]  # the non-dominated layouts, fewest core wires first
    unresolved: list[Unresolved]


# ---------------------------------------------------------------------------------------------------------------------
# the search

class _Plan:
    """
    A layout being built; the search copies it at every decision.

    Attributes:

    * counts: Wires still unplaced, per size group.
    * envelope: Diameter of everything laid so far.
    * rings: One dictionary per ring.
    * gaps: ``(layer index, size)`` of every gap still free.
    * valleys: ``(group, layer index)`` of wires placed in gaps.
    * core_k: Number of wires in the core.
    * core_counts: Core wires per size group.
    * core_envelope: Diameter of the core cluster.
    * uniform_size: The one size of everything so far, or None once sizes mix.
    """

    __slots__ = ('counts', 'envelope', 'rings', 'gaps', 'valleys', 'core_k', 'core_counts', 'core_envelope',
                 'uniform_size')

    def __init__(self):
        """
        Create an empty plan.
        """

        self.counts: list[int] = []
        self.envelope = 0.0
        self.rings: list[dict[str, Any]] = []
        self.gaps: list[tuple[int, float]] = []  # (layer index, size of the gap) still free
        self.valleys: list[tuple[int, int]] = []  # (group, layer index) wires placed in gaps
        self.core_k = 1
        self.core_counts: list[int] = []
        self.core_envelope = 0.0
        self.uniform_size: float | None = None  # the one size of everything so far, or None once sizes mix

    def copy(self) -> '_Plan':
        """
        Copy the plan so that one branch of the search can change it.

        :returns: A copy whose lists and ring dictionaries are new objects.
        :rtype: :class:`_Plan`
        """

        other = _Plan()
        other.counts = list(self.counts)
        other.envelope = self.envelope
        other.rings = [dict(r) for r in self.rings]
        other.gaps = list(self.gaps)
        other.valleys = list(self.valleys)
        other.core_k = self.core_k
        other.core_counts = self.core_counts
        other.core_envelope = self.core_envelope
        other.uniform_size = self.uniform_size
        return other


class _Solver:
    """
    The search over core sizes and ways of finishing each layer.

    Attributes:

    * groups: Elements grouped by wire size, biggest first.
    * sizes: The diameter of each group.
    * total: Number of elements.
    * plans: Every completed plan.
    """

    def __init__(self, elements: list[Element]):
        """
        Sort the elements into size groups.

        :param elements: The wires of the cable.
        :type elements:  list[:class:`Element`]
        """

        ordered = sorted(elements, key=lambda e: -e.diameter)
        self.groups: list[list[Element]] = []

        for element in ordered:
            if self.groups and _rules.same_size(self.groups[-1][0].diameter, element.diameter):
                self.groups[-1].append(element)
            else:
                self.groups.append([element])

        self.sizes = [max(e.diameter for e in g) for g in self.groups]
        self.total = len(elements)
        self.plans: list[_Plan] = []

    # -- capacity ------------------------------------------------------------------------------------------------

    def _capacity(self, plan: _Plan, gi: int, lay_ratio: float) -> int:
        """
        Number of wires of a size group that fill the next ring.

        Equal wires round an equal-wire core at the default lay use the standard's
        own count (Table XXI), whatever the formula says.

        :param plan: The plan the ring would be added to.
        :type plan:  :class:`_Plan`

        :param gi: Size group index.
        :type gi:  int

        :param lay_ratio: Lay length over layer diameter.
        :type lay_ratio:  float

        :returns: The ring's capacity, at least 1.
        :rtype: int
        """

        d = self.sizes[gi]

        # equal wires round an equal-wire core: the standard's own count (Table XXI), whatever the formula says
        if plan.uniform_size is not None and _rules.same_size(plan.uniform_size, d) and lay_ratio == _rules.LAY_RATIO_DEFAULT:
            return _rules.structural_cap(plan.core_k, len(plan.rings))

        return max(1, _rules.single_size_capacity(plan.envelope, d, lay_ratio))

    # -- the layer builders -------------------------------------------------------------------------------------

    def _add_ring(self, plan: _Plan, blocks: list[tuple[int, int]], fillers: int, lay_ratio: float) -> _Plan:
        """
        Copy a plan and add one ring to the copy.

        The ring's wires are taken off the unplaced counts, the envelope grows by
        twice the biggest wire and the ring's outer valleys are added to the free
        gaps.

        :param plan: The plan to extend; not changed.
        :type plan:  :class:`_Plan`

        :param blocks: ``(group index, count)`` pairs making up the ring.
        :type blocks:  list[tuple[int, int]]

        :param fillers: Number of dummy wires.
        :type fillers:  int

        :param lay_ratio: Lay length over layer diameter of the ring.
        :type lay_ratio:  float

        :returns: The extended copy.
        :rtype: :class:`_Plan`
        """

        new = plan.copy()
        biggest = max(self.sizes[gi] for gi, _ in blocks)
        smallest = min(self.sizes[gi] for gi, _ in blocks)
        wires = sum(count for _, count in blocks)
        positions = wires + fillers

        for gi, count in blocks:
            new.counts[gi] -= count

        if new.uniform_size is not None and not (len(blocks) == 1 and _rules.same_size(new.uniform_size, biggest)):
            new.uniform_size = None

        new.envelope = plan.envelope + 2.0 * biggest
        index = len(new.rings) + 1
        new.rings.append({'blocks': blocks, 'fillers': fillers, 'positions': positions, 'lay_ratio': lay_ratio,
                          'diameter': new.envelope, 'index': index})
        gap = _rules.valley_factor(positions) * smallest
        new.gaps.extend((index, gap) for _ in range(positions))
        return new

    def _fit_in_gaps(self, plan: _Plan, gi: int, count: int) -> list[int] | None:
        """
        Pick free gaps big enough for wires of a size group.

        The smallest gaps that fit are taken first.

        :param plan: The plan whose gaps are searched.
        :type plan:  :class:`_Plan`

        :param gi: Size group index.
        :type gi:  int

        :param count: Number of wires to place.
        :type count:  int

        :returns: Indices into ``plan.gaps``, or None when there are not enough.
        :rtype: list[int] | None
        """

        d = self.sizes[gi]
        order = sorted((i for i, (_, g) in enumerate(plan.gaps) if g >= d - 1e-9), key=lambda i: plan.gaps[i][1])
        return order[:count] if len(order) >= count else None

    def _expand(self, plan: _Plan) -> None:
        """
        Recursively complete a plan, recording every way of doing so.

        The biggest size left is laid next. A full ring is simply added; otherwise
        each way of finishing the ring is tried: another lay length, putting the
        wires into gaps, stepping down to smaller wires, and fillers. A plan with no
        wires left is stored in ``plans``.

        :param plan: The partial plan.
        :type plan:  :class:`_Plan`
        """

        gi = next((i for i, c in enumerate(plan.counts) if c > 0), None)

        if gi is None:
            self.plans.append(plan)
            return

        remaining = plan.counts[gi]
        full = self._capacity(plan, gi, _rules.LAY_RATIO_DEFAULT)

        if remaining >= full:
            self._expand(self._add_ring(plan, [(gi, full)], 0, _rules.LAY_RATIO_DEFAULT))
            return

        # The wires of this size cannot fill a ring. Every way of finishing it is tried; the user's rules decide
        # between the results afterwards (and where they cannot, the user does).

        # 1. a lay length between 8x and 12x at which exactly these wires fill the ring
        for lay in sorted((8.0, 9.0, 11.0, 12.0), key=lambda v: abs(v - _rules.LAY_RATIO_DEFAULT)):
            if self._capacity(plan, gi, lay) == remaining:
                self._expand(self._add_ring(plan, [(gi, remaining)], 0, lay))
                break

        # 2. all of them into the gaps of the layers inside (no part-empty layer is built)
        chosen = self._fit_in_gaps(plan, gi, remaining)

        if chosen is not None:
            new = plan.copy()
            new.counts[gi] = 0

            for i in chosen:
                new.valleys.append((gi, new.gaps[i][0]))

            for i in sorted(chosen, reverse=True):
                del new.gaps[i]

            self._expand(new)

        # 3. step down to smaller wires inside the same ring
        later = [j for j in range(gi + 1, len(plan.counts)) if plan.counts[j] > 0]

        if later:
            blocks = [(gi, remaining)]
            closed = False

            for gj in later:
                best = 0

                for take in range(1, plan.counts[gj] + 1):
                    trial = [(self.sizes[g], c) for g, c in blocks] + [(self.sizes[gj], take)]

                    if _rules.ring_fits(plan.envelope, trial, _rules.LAY_RATIO_DEFAULT):
                        best = take
                    else:
                        break

                if best:
                    blocks.append((gj, best))

                if best < plan.counts[gj]:
                    closed = True
                    break

            if len(blocks) > 1:
                angle = _rules.ring_angle(plan.envelope, [(self.sizes[g], c) for g, c in blocks],
                                          _rules.LAY_RATIO_DEFAULT)
                small = self.sizes[blocks[-1][0]]
                step = _rules.pair_angle(plan.envelope / 2.0, small, small)
                fillers = 0 if closed else max(0, int((_FULL - angle) / step))
                self._expand(self._add_ring(plan, blocks, fillers, _rules.LAY_RATIO_DEFAULT))

        # 4. fillers (the last resort): complete the ring with dummy wires of the same size
        self._expand(self._add_ring(plan, [(gi, remaining)], full - remaining, _rules.LAY_RATIO_DEFAULT))

    def run(self) -> None:
        """
        Search every core cluster of 1 to ``CORE_MAX`` of the largest wires.

        A hexagonal core of 7 equal wires is skipped, because it is exactly 1 plus a
        ring of 6 and is built that way once.
        """

        flat = []

        for gi, group in enumerate(self.groups):
            flat.extend([gi] * len(group))

        for k in range(1, min(_rules.CORE_MAX, self.total) + 1):
            first = flat[:k]
            core_sizes = [self.sizes[gi] for gi in first]

            # a hexagonal core of 7 equal wires is exactly "1 + a ring of 6": it is built that way, once
            if k == 7 and all(_rules.same_size(core_sizes[0], s) for s in core_sizes):
                continue

            plan = _Plan()
            plan.counts = [len(g) for g in self.groups]
            plan.core_counts = [first.count(gi) for gi in range(len(self.groups))]

            for gi in first:
                plan.counts[gi] -= 1

            plan.core_k = k
            plan.core_envelope = _rules.core_envelope(k, max(core_sizes))
            plan.envelope = plan.core_envelope
            plan.gaps = [(0, g) for g in _rules.core_valleys(k, min(core_sizes))]
            plan.uniform_size = core_sizes[0] if all(_rules.same_size(core_sizes[0], s) for s in core_sizes) else None
            self._expand(plan)


# ---------------------------------------------------------------------------------------------------------------------
# turning a plan into a layout

def _layout(solver: _Solver, plan: _Plan) -> Layout:
    """
    Turn a finished plan into a full :class:`Layout`.

    Wires of one size are assigned so that those breaking out first sit
    outermost, and breakout inversions and long-lay warnings are collected.

    :param solver: The solver that made the plan.
    :type solver:  :class:`_Solver`

    :param plan: A completed plan.
    :type plan:  :class:`_Plan`

    :returns: The layout.
    :rtype: :class:`Layout`
    """

    rings = plan.rings
    groups = solver.groups
    count = len(groups)

    # slots: (depth, group) for every place a wire of a group can sit
    slots: list[list[tuple[int, str, int]]] = [[] for _ in range(count)]  # (depth, role, ring index)

    for gi, n in enumerate(plan.core_counts):
        slots[gi].extend([(0, 'core', 0)] * n)

    for ring in rings:
        for gi, n in ring['blocks']:
            slots[gi].extend([(ring['index'], 'ring', ring['index'])] * n)

    for gi, layer_index in plan.valleys:
        slots[gi].append((layer_index, 'valley', layer_index))

    layers: dict[int, LayerLayout] = {}
    outer = len(rings)

    def make(index: int, kind: str, positions: int, fillers: int, diameter: float, lay: float) -> LayerLayout:
        """
        Create one empty layer and record it by index.

        :param index: Layer number.
        :type index:  int

        :param kind: ``'core'`` or ``'ring'``.
        :type kind:  str

        :param positions: Wires plus fillers.
        :type positions:  int

        :param fillers: Number of dummy wires.
        :type fillers:  int

        :param diameter: Envelope diameter of the layer.
        :type diameter:  float

        :param lay: Lay ratio.
        :type lay:  float

        :returns: The new layer.
        :rtype: :class:`LayerLayout`
        """

        layer = LayerLayout(index=index, kind=kind, element_ids=[], valley_ids=[], fillers=fillers, positions=positions,
                            diameter=diameter, lay_ratio=lay, lay_length=lay * diameter,
                            direction=_rules.lay_direction(outer - index))
        layers[index] = layer
        return layer

    make(0, 'core', plan.core_k, 0, plan.core_envelope, _rules.LAY_RATIO_DEFAULT)

    for ring in rings:
        make(ring['index'], 'ring', ring['positions'], ring['fillers'], ring['diameter'], ring['lay_ratio'])

    # within a size, the wires that break out last sit deepest (the first slots); the wires that never break out, or
    # whose breakout is not known, are not moved outward for it
    depth_of: dict[Any, int] = {}

    for gi, group in enumerate(groups):
        ordered = sorted(group, key=lambda e: (e.breakout is not None, -(e.breakout if e.breakout is not None else 0.0)))
        places = sorted(slots[gi], key=lambda s: (s[0], s[1] != 'core'))

        for element, (depth, role, index) in zip(ordered, places):
            depth_of[element.id] = depth

            if role == 'valley':
                layers[index].valley_ids.append(element.id)
            else:
                layers[index].element_ids.append(element.id)

    elements = {e.id: e for g in groups for e in g}
    inversions = []
    leaving = [e for e in elements.values() if e.breakout is not None]

    for a in leaving:
        for b in leaving:
            if depth_of[a.id] < depth_of[b.id] and a.breakout < b.breakout:
                inversions.append((a.id, b.id))

    ordered_layers = [layers[i] for i in sorted(layers)]
    fillers = sum(layer.fillers for layer in ordered_layers)
    warnings = []

    for layer in ordered_layers:
        if layer.lay_ratio > _rules.LAY_RATIO_WARN:
            warnings.append(f'layer {layer.index} is laid at {layer.lay_ratio:g}x')

    return Layout(layers=ordered_layers, core_wires=plan.core_k, fillers=fillers, rings=len(rings),
                  outer_diameter=plan.envelope, warnings=warnings, inversions=inversions)


def _dominates_key(a: tuple, b: tuple) -> bool:
    """
    Whether one set of measures beats another.

    :param a: Measures of the first layout.
    :type a:  tuple

    :param b: Measures of the second layout.
    :type b:  tuple

    :returns: True when *a* is no worse than *b* on every measure and better on
              at least one.
    :rtype: bool
    """

    no_worse = all(x <= y + 1e-9 for x, y in zip(a, b))
    better = any(x < y - 1e-9 for x, y in zip(a, b))
    return no_worse and better


def solve(elements: list[Element]) -> Result:
    """
    Lay out a cable.

    :param elements: Every wire (a cable counts as one wire) of the cable. At
                     least one.
    :type elements:  list[:class:`Element`]

    :returns: Every layout no other layout beats (fewest core wires first, at
              most ``MAX_LAYOUTS``), and what only the user can decide: when
              there is more than one layout, a ``core_tradeoff`` whose option
              ``i`` is ``layouts[i]``.
    :rtype: :class:`Result`

    :raises ValueError: There are no wires, a diameter is not above zero or the
                        ids are not unique.
    """

    if not elements:
        raise ValueError('a cable needs at least one wire')

    if any(e.diameter <= 0 for e in elements):
        raise ValueError('every wire needs a diameter above zero')

    if len({e.id for e in elements}) != len(elements):
        raise ValueError('wire ids must be unique')

    solver = _Solver(list(elements))
    solver.run()

    # Many plans have the same measures (they differ only in arrangement, which never matters): keep one of each, drop
    # the ones another beats, and only then build the full layouts.
    distinct: dict[tuple, _Plan] = {}

    for plan in solver.plans:
        key = (plan.core_k, sum(r['fillers'] for r in plan.rings), len(plan.rings), round(plan.envelope, 9))
        distinct.setdefault(key, plan)

    keys = list(distinct)
    keep = [key for key in keys if not any(_dominates_key(other, key) for other in keys)]
    keep.sort()
    best = [_layout(solver, distinct[key]) for key in keep[:MAX_LAYOUTS]]
    return Result(layouts=best, unresolved=_questions(elements, best))


def _signature(elements: list[Element], **numbers: float) -> dict[str, Any]:
    """
    Build the decision-memory signature of a set of wires.

    :param elements: The wires of the cable.
    :type elements:  list[:class:`Element`]

    :param numbers: Extra numbers describing the question.
    :type numbers:  float

    :returns: The signature.
    :rtype: dict[str, Any]
    """

    return _decisions.make_signature([e.diameter for e in elements], kinds={'wire': len(elements)}, numbers=numbers)


def unresolved_for(elements: list[Element], layout: Layout) -> list[Unresolved]:
    """
    Return the questions that remain once a layout is chosen.

    The only one is ``branch_grouping``: a wire that leaves early sits inside one
    that leaves later because the size order forced it.

    :param elements: The wires of the cable.
    :type elements:  list[:class:`Element`]

    :param layout: The chosen layout.
    :type layout:  :class:`Layout`

    :returns: Empty, or one question.
    :rtype: list[:class:`Unresolved`]
    """

    if not layout.inversions:
        return []

    shown = layout.inversions[:5]
    names = '; '.join(f'{a} (leaves first) is inside {b}' for a, b in shown)
    more = '' if len(layout.inversions) <= 5 else f' (and {len(layout.inversions) - 5} more)'
    situation = _decisions.Situation(
        'branch_grouping', _signature(elements, inversions=len(layout.inversions), core=layout.core_wires),
        f'Larger wires have to sit inside smaller ones, so some wires cannot be where their breakout needs them: '
        f'{names}{more}.')
    return [Unresolved('branch_grouping', situation,
                       'Wires that break out early are inside wires that break out later. Accept this layout?',
                       ['Accept the layout', 'Choose another layout'])]


def _questions(elements: list[Element], layouts: list[Layout]) -> list[Unresolved]:
    """
    Return what the user has to decide about a set of layouts.

    :param elements: The wires of the cable.
    :type elements:  list[:class:`Element`]

    :param layouts: The non-dominated layouts.
    :type layouts:  list[:class:`Layout`]

    :returns: A ``core_tradeoff`` question, or for a single layout whatever
              :func:`unresolved_for` reports.
    :rtype: list[:class:`Unresolved`]
    """

    if len(layouts) == 1:
        return unresolved_for(elements, layouts[0])

    low = [min(m) for m in zip(*(l.measures for l in layouts))]
    high = [max(m) for m in zip(*(l.measures for l in layouts))]
    signature = _signature(elements, options=len(layouts), core_min=low[0], core_max=high[0], fillers_min=low[1],
                           fillers_max=high[1], rings_min=low[2], rings_max=high[2], od_min=low[3], od_max=high[3])
    options = [layout.describe() for layout in layouts]
    situation = _decisions.Situation(
        'core_tradeoff', signature,
        'These layouts are all valid and none is better on every measure: ' + ' | '.join(options) + '.')
    return [Unresolved('core_tradeoff', situation, 'Which layout do you want?', options, list(layouts))]
