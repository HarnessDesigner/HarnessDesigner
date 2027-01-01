# © 2025-2026 Kevin G. Schlosser

"""
Hand editing of a concentric layout: what each layer measures, where every wire
and filler lies, and what is wrong with it. No Qt and no database.

A cable is a list of :class:`LayerState`, core first. The checks use the same
rules the solver (:mod:`~harness_designer.concentric.pack`) builds with, so a
layout it returned has no faults.
"""

from typing import Any
import dataclasses
import math

from . import pack as _pack
from . import positions as _positions
from . import rules as _rules


__all__ = ['ERROR', 'WARNING', 'LayerState', 'LayerInfo', 'Fault', 'layer_name', 'counted', 'measure', 'places', 'find_faults',
           'is_gap_wire', 'rule_directions']


ERROR = 'error'
WARNING = 'warning'

_POSITION_TOLERANCE = 1e-3  # mm; positions are stored as floats
_FULL_TURN = 2.0 * math.pi + 1e-9
_CLOSING_RATIOS = (10.0, 9.0, 11.0, 8.0, 12.0)  # tried in this order when a ring does not close


@dataclasses.dataclass
class LayerState:
    """
    What one layer holds.

    Attributes:

    * wires: The wires of the core or ring.
    * gaps: Smaller wires lying in the gaps of this layer.
    * fillers: Dummy wires that complete the ring.
    * lay_ratio: Lay length as a multiple of the layer's outer diameter.
    * direction: ``'left'`` or ``'right'``.
    """

    wires: list[Any] = dataclasses.field(default_factory=list)
    gaps: list[Any] = dataclasses.field(default_factory=list)
    fillers: int = 0
    lay_ratio: float = _rules.LAY_RATIO_DEFAULT
    direction: str = _rules.LEFT


@dataclasses.dataclass(frozen=True)
class LayerInfo:
    """
    The measurements of one layer, all diameters in millimetres.

    Attributes:

    * start_diameter: Diameter of everything inside the layer.
    * end_diameter: Diameter once the layer is on.
    * lay_length: Length of one full turn.
    * wire_count: Wires in the layer and in its gaps; fillers not counted.
    * sizes: The different wire diameters, biggest first.
    * filler_diameter: Diameter of a filler in this layer.
    """

    start_diameter: float
    end_diameter: float
    lay_length: float
    wire_count: int
    sizes: list[float]
    filler_diameter: float


@dataclasses.dataclass(frozen=True)
class Fault:
    """
    Something wrong with a cable.

    Attributes:

    * layer: Index of the layer, None for the cable as a whole.
    * severity: :data:`ERROR` or :data:`WARNING`.
    * text: What is wrong, for the user.
    * wires: The wires that cause it.
    """

    layer: int | None
    severity: str
    text: str
    wires: tuple = ()


def layer_name(index: int) -> str:
    """
    Name a layer the way the user sees it.

    :param index: Layer index, 0 is the core.
    :type index:  int

    :returns: ``'Core'`` or ``'Layer N'``.
    :rtype: str
    """

    if not index:
        return 'Core'

    return f'Layer {index}'


def counted(number: int, noun: str) -> str:
    """
    A number with its noun, singular for one.

    :param number: How many.
    :type number:  int

    :param noun: The singular noun.
    :type noun:  str

    :returns: e.g. ``'1 wire'`` or ``'3 wires'``.
    :rtype: str
    """

    if number == 1:
        return f'1 {noun}'

    return f'{number} {noun}s'


def _core_diameter(count: int, d: float) -> float:
    """
    Diameter of a core of ``count`` wires, also when there are too many of them.

    :param count: Number of wires.
    :type count:  int

    :param d: Diameter of the biggest.
    :type d:  float

    :returns: The diameter.
    :rtype: float
    """

    if not count:
        return 0.0

    if count <= _rules.CORE_MAX:
        return _rules.core_envelope(count, d)

    return d + d / math.sin(math.pi / count)


def _filler_diameter(states: list[LayerState], index: int, diameters: dict[Any, float]) -> float:
    """
    A filler is as big as the smallest wire of its layer, or of the nearest layer inside that has one.

    :param states: The cable.
    :type states:  list[:class:`LayerState`]

    :param index: The layer.
    :type index:  int

    :param diameters: Diameter of every wire.
    :type diameters:  dict[Any, float]

    :returns: The diameter, 0 when there is no wire to go by.
    :rtype: float
    """

    for state in reversed(states[:index + 1]):
        if state.wires:
            return min(diameters[wire] for wire in state.wires)

    return 0.0


def measure(states: list[LayerState], diameters: dict[Any, float]) -> list[LayerInfo]:
    """
    Measure every layer.

    :param states: The cable.
    :type states:  list[:class:`LayerState`]

    :param diameters: Diameter of every wire.
    :type diameters:  dict[Any, float]

    :returns: One :class:`LayerInfo` per layer.
    :rtype: list[:class:`LayerInfo`]
    """

    out = []
    inner = 0.0

    for index, state in enumerate(states):
        ring = [diameters[wire] for wire in state.wires]
        filler = _filler_diameter(states, index, diameters)

        if not index:
            outer = _core_diameter(len(ring), max(ring, default=0.0))
        else:
            spare = 0.0

            if state.fillers:
                spare = filler

            outer = inner + 2.0 * max(ring, default=spare)

        every = ring + [diameters[wire] for wire in state.gaps]
        out.append(LayerInfo(inner, outer, state.lay_ratio * outer, len(every), sorted(set(every), reverse=True), filler))
        inner = outer

    return out


def _unfit_gap_wires(states: list[LayerState], index: int, diameters: dict[Any, float]) -> list[Any]:
    """
    Find the gap wires of a layer that no gap of it can hold.

    :param states: The cable.
    :type states:  list[:class:`LayerState`]

    :param index: The layer.
    :type index:  int

    :param diameters: Diameter of every wire.
    :type diameters:  dict[Any, float]

    :returns: The wires with nowhere to lie.
    :rtype: list[Any]
    """

    state = states[index]

    if not state.gaps:
        return []

    ring = [diameters[wire] for wire in state.wires]

    if not ring:
        return list(state.gaps)

    if not index:
        free = _rules.core_valleys(len(ring), min(ring))
    else:
        positions = len(ring) + state.fillers
        free = [_rules.valley_factor(positions) * min(ring)] * positions

    unfit = []

    for wire in sorted(state.gaps, key=diameters.__getitem__, reverse=True):
        choices = [size for size in free if size >= diameters[wire] - 1e-9]

        if choices:
            free.remove(min(choices))
        else:
            unfit.append(wire)

    return unfit


def places(states: list[LayerState], diameters: dict[Any, float]) -> tuple[dict[Any, tuple[float, float]], list[tuple[int, float, float, float]]]:
    """
    Work out where every wire and filler lies.

    A gap wire that no gap can hold is placed with the wires of the ring, so that
    it is still seen and can be moved.

    :param states: The cable.
    :type states:  list[:class:`LayerState`]

    :param diameters: Diameter of every wire.
    :type diameters:  dict[Any, float]

    :returns: ``{wire: (x, y)}`` and ``(layer, x, y, diameter)`` for every filler,
              the bundle axis at the origin.
    :rtype: tuple[dict, list]
    """

    infos = measure(states, diameters)
    layers = []

    for index, (state, info) in enumerate(zip(states, infos)):
        unfit = _unfit_gap_wires(states, index, diameters)
        wires = state.wires + unfit
        fillers = 0
        kind = 'core'

        if index:
            fillers = state.fillers
            kind = 'ring'

        layers.append(_pack.LayerLayout(
            index=index, kind=kind, element_ids=wires,
            valley_ids=[wire for wire in state.gaps if wire not in unfit], fillers=fillers, positions=len(wires) + fillers,
            diameter=info.end_diameter, lay_ratio=state.lay_ratio, lay_length=info.lay_length, direction=state.direction))

    core_wires = 0
    outer_diameter = 0.0

    if layers:
        core_wires = len(layers[0].element_ids)
        outer_diameter = infos[-1].end_diameter

    layout = _pack.Layout(layers=layers, core_wires=core_wires, fillers=sum(layer.fillers for layer in layers),
                          rings=max(len(layers) - 1, 0), outer_diameter=outer_diameter)

    return _positions.place(layout, diameters), _positions.filler_places(layout, diameters)


def _fit(states: list[LayerState], index: int, info: LayerInfo, diameters: dict[Any, float],
         lay_ratio: float) -> tuple[int, int, int]:
    """
    Compare what a ring holds with what fits round the layers inside it.

    :param states: The cable.
    :type states:  list[:class:`LayerState`]

    :param index: The ring.
    :type index:  int

    :param info: The ring's measurements.
    :type info:  :class:`LayerInfo`

    :param diameters: Diameter of every wire.
    :type diameters:  dict[Any, float]

    :param lay_ratio: The lay ratio to judge at.
    :type lay_ratio:  float

    :returns: ``(wires that do not fit, fillers too many, fillers there is room for)``.
    :rtype: tuple[int, int, int]
    """

    state = states[index]
    inner = info.start_diameter
    filler = info.filler_diameter
    sizes = sorted((diameters[wire] for wire in state.wires), reverse=True)

    if all(_rules.same_size(size, filler) for size in sizes):
        below = [diameters[wire] for other in states[:index] for wire in other.wires]

        if lay_ratio == _rules.LAY_RATIO_DEFAULT and all(_rules.same_size(size, filler) for size in below):
            capacity = _rules.structural_cap(len(states[0].wires), index - 1)
        else:
            capacity = max(1, _rules.single_size_capacity(inner, filler, lay_ratio))

        total = len(sizes) + state.fillers
        excess = max(0, len(sizes) - capacity)
        return excess, max(0, total - capacity - excess), max(0, capacity - total)

    fitting = len(sizes)

    while fitting > 1 and not _rules.ring_fits(inner, [(size, 1) for size in sizes[:fitting]], lay_ratio):
        fitting -= 1

    if fitting < len(sizes):
        return len(sizes) - fitting, 0, 0

    blocks = [(size, 1) for size in sizes]
    step = _rules.pair_angle(inner / 2.0, filler, filler)
    used = _rules.ring_angle(inner, blocks, lay_ratio)

    if used + state.fillers * step > _FULL_TURN:
        return 0, state.fillers - max(0, int((_FULL_TURN - used) / step)), 0

    room = 0

    while _rules.ring_fits(inner, blocks + [(filler, state.fillers + room + 1)], lay_ratio):
        room += 1

    return 0, 0, room


def find_faults(states: list[LayerState], diameters: dict[Any, float]) -> list[Fault]:
    """
    Check a cable against the rules of concentric twisting.

    :param states: The cable.
    :type states:  list[:class:`LayerState`]

    :param diameters: Diameter of every wire.
    :type diameters:  dict[Any, float]

    :returns: What is wrong, layer by layer; empty when nothing is.
    :rtype: list[:class:`Fault`]
    """

    faults: list[Fault] = []
    infos = measure(states, diameters)
    smallest_inside = None

    for index, (state, info) in enumerate(zip(states, infos)):
        if not index:
            if not state.wires and len(states) > 1:
                faults.append(Fault(index, ERROR, 'The core is empty, so the layers outside it have nothing to lie on.'))
            elif len(state.wires) > _rules.CORE_MAX:
                over = len(state.wires) - _rules.CORE_MAX
                faults.append(Fault(index, ERROR, f'Too many wires: a core holds at most {_rules.CORE_MAX}. Move {over} out.',
                                    tuple(state.wires[_rules.CORE_MAX:])))

            if state.fillers:
                faults.append(Fault(index, ERROR, 'The core takes no filler wires.'))

        elif states[0].wires and info.filler_diameter:
            excess, extra, room = _fit(states, index, info, diameters, state.lay_ratio)

            if excess:
                ordered = sorted(state.wires, key=diameters.__getitem__, reverse=True)
                faults.append(Fault(
                    index, ERROR,
                    f'Too many wires: {len(ordered) - excess} fit round the {info.start_diameter:.2f} mm inside, '
                    f'{excess} do not.', tuple(ordered[-excess:])))
            elif extra:
                faults.append(Fault(index, ERROR, f'Too many filler wires: remove {extra}.'))
            elif room:
                text = f'Not packed: the ring has a gap. Add {counted(room, "filler wire")}'
                closing = next((ratio for ratio in _CLOSING_RATIOS
                                if _fit(states, index, info, diameters, ratio) == (0, 0, 0)), None)

                if closing is not None:
                    text += f', or lay it at {closing:g}x'

                faults.append(Fault(index, ERROR, text + '.'))

        if smallest_inside is not None:
            big = tuple(wire for wire in state.wires
                        if diameters[wire] > smallest_inside and not _rules.same_size(diameters[wire], smallest_inside))

            if big:
                faults.append(Fault(index, ERROR, 'Bigger than a wire in a layer inside: sizes must not grow outward.', big))

        if state.wires:
            smallest = min(diameters[wire] for wire in state.wires)

            if smallest_inside is None or smallest < smallest_inside:
                smallest_inside = smallest

        unfit = _unfit_gap_wires(states, index, diameters)

        if unfit:
            faults.append(Fault(index, ERROR, 'No gap of this layer is big enough for these wires.', tuple(unfit)))

        if index or len(state.wires) > 1:
            expected = _rules.lay_direction(len(states) - 1 - index)

            if state.direction != expected:
                faults.append(Fault(index, ERROR, f'Lay direction should be {expected} hand: layers alternate and the '
                                                  f'outermost is left hand.'))

            if not _rules.LAY_RATIO_MIN <= state.lay_ratio <= _rules.LAY_RATIO_MAX:
                faults.append(Fault(index, WARNING, f'Laid at {state.lay_ratio:g}x; the usual range is '
                                                    f'{_rules.LAY_RATIO_MIN:g}x to {_rules.LAY_RATIO_MAX:g}x.'))

    return faults


def is_gap_wire(diameter: float, biggest: float, x: float, y: float, layer_diameter: float, core: bool) -> bool:
    """
    Tell from where a stored wire lies whether it is in a gap of its layer.

    A layer's row does not say which of its wires are in gaps; their place does:
    a gap wire is smaller than the layer's biggest and lies against the outside of
    the layer (or in the hole of a core), not against the layer inside.

    :param diameter: The wire's diameter.
    :type diameter:  float

    :param biggest: The biggest diameter of the layer.
    :type biggest:  float

    :param x: Stored position.
    :type x:  float

    :param y: Stored position.
    :type y:  float

    :param layer_diameter: The layer's stored outer diameter.
    :type layer_diameter:  float

    :param core: True for the core.
    :type core:  bool

    :returns: True for a gap wire.
    :rtype: bool
    """

    if diameter >= biggest or _rules.same_size(diameter, biggest):
        return False

    radius = math.hypot(x, y)

    if core and radius < _POSITION_TOLERANCE:
        return True

    return abs(radius - (layer_diameter - diameter) / 2.0) < _POSITION_TOLERANCE


def rule_directions(states: list[LayerState]) -> None:
    """
    Give every layer the lay direction the rules ask for.

    :param states: The cable, changed in place.
    :type states:  list[:class:`LayerState`]
    """

    for index, state in enumerate(states):
        state.direction = _rules.lay_direction(len(states) - 1 - index)
