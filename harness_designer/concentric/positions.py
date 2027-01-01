# © 2025-2026 Kevin G. Schlosser

"""Where every wire of a solved layout sits in the cross-section (closed form; Stage B's relaxation pass is not built).

From a :class:`harness_designer.concentric.pack.Layout` this works out an (x, y) for each wire, in the unit of the
diameters, with the bundle axis at the origin (design 5.3):

* the core cluster: one wire at the origin, two side by side, 3 to 5 on a circle, 6 on a circle round a hole, 7 as a
  hexagon (the biggest wire in the middle);
* every ring: its wires touch the layer inside, spread over the circle; a ring of one size is spaced evenly (its fillers
  are spread among its wires), a ring that steps down in size is laid biggest to smallest with each wire touching the
  next, then stretched to close; each ring is turned half a step from the one inside it so the wires nest;
* a wire in a gap: in the valley between two neighbouring wires of its layer, touching the layer's outer envelope.

Fillers get no position: they are not wires (a layer only records how many it needs).
"""

from typing import Any
import math

from . import rules as _rules
from . import pack as _pack


__all__ = ['place', 'filler_places']


def _core(layer: _pack.LayerLayout, diameters: dict[Any, float], out: dict[Any, tuple[float, float]]) -> list[float]:
    """
    Place the wires of the core cluster.

    :param layer: The core layer.
    :type layer:  :class:`~harness_designer.concentric.pack.LayerLayout`

    :param diameters: Diameter of every wire, keyed by wire id.
    :type diameters:  dict[Any, float]

    :param out: Receives the ``(x, y)`` of each placed wire.
    :type out:  dict[Any, tuple[float, float]]

    :returns: The angle of each wire round the cluster, for the gaps between
              them; empty for a single wire.
    :rtype: list[float]
    """

    ids = sorted(layer.element_ids, key=lambda i: -diameters[i])
    k = len(ids)

    if not k:
        return []

    d = max(diameters[i] for i in ids)

    if k == 1:
        out[ids[0]] = (0.0, 0.0)
        return []

    if k == 2:
        out[ids[0]] = (-d / 2.0, 0.0)
        out[ids[1]] = (d / 2.0, 0.0)
        return [math.pi, 0.0]

    if k == 7:
        out[ids[0]] = (0.0, 0.0)
        around = ids[1:]
        radius = d
    elif k == 6:
        around = ids
        radius = d
    else:
        around = ids
        radius = d / (2.0 * math.sin(math.pi / k))

    angles = []

    for n, wire in enumerate(around):
        angle = 2.0 * math.pi * n / len(around)
        angles.append(angle)
        out[wire] = (radius * math.cos(angle), radius * math.sin(angle))

    return angles


def _ring(layer: _pack.LayerLayout, inside: float, diameters: dict[Any, float],
          out: dict[Any, tuple[float, float]]) -> tuple[list[float], list[float], list[int]]:
    """
    Place a ring's wires round the layers inside it.

    :param layer: The ring layer.
    :type layer:  :class:`~harness_designer.concentric.pack.LayerLayout`

    :param inside: Diameter of everything inside the ring.
    :type inside:  float

    :param diameters: Diameter of every wire, keyed by wire id.
    :type diameters:  dict[Any, float]

    :param out: Receives the ``(x, y)`` of each placed wire.
    :type out:  dict[Any, tuple[float, float]]

    :returns: The angle and the diameter of every position of the ring (wires
              and fillers), in order round the ring, and which positions are
              fillers.
    :rtype: tuple[list[float], list[float], list[int]]
    """

    ids = sorted(layer.element_ids, key=lambda i: -diameters[i])
    sizes = [diameters[i] for i in ids]
    positions = layer.positions
    offset = (layer.index % 2) * math.pi / max(positions, 1)
    rho = inside / 2.0

    if len(set(round(s, 9) for s in sizes)) <= 1:
        # one size: even spacing, the fillers spread among the wires
        d = sizes[0] if sizes else 0.0
        angles = [offset + 2.0 * math.pi * n / positions for n in range(positions)]
        filler_slots = set()

        for n in range(layer.fillers):
            filler_slots.add(int(n * positions / layer.fillers))

        wires = iter(ids)

        for n, angle in enumerate(angles):
            if n in filler_slots:
                continue

            wire = next(wires)
            r = rho + d / 2.0
            out[wire] = (r * math.cos(angle), r * math.sin(angle))

        return angles, [d] * positions, sorted(filler_slots)

    # a ring that steps down: biggest to smallest, each touching the next, stretched to close the ring
    items = sizes + [sizes[-1]] * layer.fillers
    steps = [_rules.pair_angle(rho, items[n], items[(n + 1) % len(items)]) for n in range(len(items))]
    total = sum(steps)
    scale = (2.0 * math.pi) / total if total > 0 else 1.0
    angles = []
    angle = offset

    for n, step in enumerate(steps):
        angles.append(angle)
        angle += step * scale

    for n, wire in enumerate(ids):
        r = rho + items[n] / 2.0
        out[wire] = (r * math.cos(angles[n]), r * math.sin(angles[n]))

    return angles, items, list(range(len(ids), len(items)))


def filler_places(layout: _pack.Layout, diameters: dict[Any, float]) -> list[tuple[int, float, float, float]]:
    """
    Compute where the fillers of a layout lie, so that they can be drawn.

    :param layout: The layout.
    :type layout:  :class:`~harness_designer.concentric.pack.Layout`

    :param diameters: The diameter of each wire id.
    :type diameters:  dict[Any, float]

    :returns: ``(layer index, x, y, diameter)`` for every filler, with the
              bundle axis at the origin.
    :rtype: list[tuple[int, float, float, float]]
    """

    out: list[tuple[int, float, float, float]] = []

    for layer in layout.layers:
        if layer.kind == 'core' or not layer.fillers:
            continue

        inside = layout.layers[layer.index - 1].diameter
        angles, items, slots = _ring(layer, inside, diameters, {})

        for n in slots:
            r = inside / 2.0 + items[n] / 2.0
            out.append((layer.index, r * math.cos(angles[n]), r * math.sin(angles[n]), items[n]))

    return out


def place(layout: _pack.Layout, diameters: dict[Any, float]) -> dict[Any, tuple[float, float]]:
    """
    Compute the position of every wire of a layout.

    :param layout: A layout from
                   :func:`~harness_designer.concentric.pack.solve`.
    :type layout:  :class:`~harness_designer.concentric.pack.Layout`

    :param diameters: The diameter of each wire id (the diameters the layout was
                      solved with).
    :type diameters:  dict[Any, float]

    :returns: ``{wire id: (x, y)}`` for every wire in a layer or in a gap, with
              the bundle axis at the origin; fillers have no position.
    :rtype: dict[Any, tuple[float, float]]

    :raises ValueError: A wire assigned to a gap finds no gap large enough.
    """

    out: dict[Any, tuple[float, float]] = {}
    gaps: dict[int, list[tuple[float, float, float]]] = {}  # layer index -> (size, x, y) of each free gap

    for layer in layout.layers:
        if layer.kind == 'core':
            angles = _core(layer, diameters, out)
            d_min = min((diameters[i] for i in layer.element_ids), default=0.0)
            sizes = _rules.core_valleys(len(layer.element_ids), d_min)
            spots = []
            radius = layer.diameter / 2.0

            for n, size in enumerate(sizes):
                if n < len(angles):
                    nxt = angles[(n + 1) % len(angles)]
                    cur = angles[n]

                    if nxt <= cur:
                        nxt += 2.0 * math.pi

                    mid = (cur + nxt) / 2.0
                    # a valley wire touches the envelope round the cluster
                    spots.append((size, mid, radius - 0.0))
                else:
                    spots.append((size, None, 0.0))  # the hole in the middle

            gaps[0] = [(size, mid, r) for size, mid, r in spots]
        else:
            inside = layout.layers[layer.index - 1].diameter
            angles, items, _fillers = _ring(layer, inside, diameters, out)
            smallest = min((diameters[i] for i in layer.element_ids), default=items[0] if items else 0.0)
            size = _rules.valley_factor(layer.positions) * smallest
            spots = []

            for n in range(len(angles)):
                nxt = angles[(n + 1) % len(angles)]
                cur = angles[n]

                if nxt <= cur:
                    nxt += 2.0 * math.pi

                spots.append((size, (cur + nxt) / 2.0, layer.diameter / 2.0))

            gaps[layer.index] = spots

    for layer in layout.layers:
        if not layer.valley_ids:
            continue

        free = list(gaps.get(layer.index, []))

        for wire in sorted(layer.valley_ids, key=lambda i: -diameters[i]):
            d = diameters[wire]
            choices = [g for g in free if g[0] >= d - 1e-9]

            if not choices:
                raise ValueError(f'no gap left in layer {layer.index} for wire {wire!r}')

            size, angle, radius = min(choices, key=lambda g: g[0])
            free.remove((size, angle, radius))

            if angle is None:
                out[wire] = (0.0, 0.0)
            else:
                r = radius - d / 2.0
                out[wire] = (r * math.cos(angle), r * math.sin(angle))

    return out
