# © 2025-2026 Kevin G. Schlosser

"""The peg-board rope-pull solver's single public entry point.

Prefers the compiled extension (:mod:`.rope_pull`) when it's been built,
falling back to the pure-Python reference (:mod:`.rope_pull_py`) when
it hasn't -- same pattern ``wire_routing.routing`` uses for ``astar``.
Both implementations take/return the exact same shapes; this module's
own :func:`solve_chain` is what translates the compiled extension's
plain ``(accepted, points)`` tuple (it has no Python-level objects at
its boundary at all, see :mod:`.rope_pull`'s own docstring) back into a
:class:`~.rope_pull_py.ChainResult`, so every caller sees one consistent
return type regardless of which implementation actually ran.
"""

from . import rope_pull_py as _rope_pull_py
from .rope_pull_py import ChainResult, DragEnd  # NOQA -- re-exported, this module is the public surface


try:
    from . import rope_pull as _rope_pull_ext
except ImportError:
    # The compiled extension hasn't been built in this environment -- the
    # pure Python one (same rules, same results, much slower) takes over.
    _rope_pull_ext = None


_DRAG_END_TO_INT = {
    DragEnd.START: 0,
    DragEnd.STOP: 1,
    DragEnd.WAYPOINT: 2,
}


def solve_chain(
    start: tuple[float, float],
    stop: tuple[float, float],
    required_length: float,
    drag_end: DragEnd,
    target: tuple[float, float],
    diameter_mm: float,
    zigzag_length_factor: float,
    threshold_factor: float,
    tolerance: float = 1e-6,
) -> ChainResult:
    """
    Recompute a peg-board chain after one point of it is dragged.

    See :func:`~harness_designer.rope_pull.rope_pull_py.solve_chain` for the full
    contract; the inputs and outputs are the same for a wire or a bundle chain.
    The compiled extension is run when it is available, the pure-Python reference
    otherwise.

    :param start: The chain's current start anchor, ``(x, z)``.
    :type start: tuple[float, float]

    :param stop: The chain's current stop anchor, ``(x, z)``.
    :type stop: tuple[float, float]

    :param required_length: Total length the returned chain must have.
    :type required_length: float

    :param drag_end: Which point is being dragged.
    :type drag_end: :class:`~harness_designer.rope_pull.rope_pull_py.DragEnd`

    :param target: Where that point is being dragged to, ``(x, z)``.
    :type target: tuple[float, float]

    :param diameter_mm: Diameter of the wire or bundle.
    :type diameter_mm: float

    :param zigzag_length_factor: Diameters of straight length per allowed
                                 zig-zag.
    :type zigzag_length_factor: float

    :param threshold_factor: Height, in diameters, every zig-zag must reach
                             before another is created.
    :type threshold_factor: float

    :param tolerance: Length tolerance.
    :type tolerance: float

    :returns: Whether the move was accepted, and the new chain.
    :rtype: :class:`~harness_designer.rope_pull.rope_pull_py.ChainResult`
    """

    if _rope_pull_ext is None:
        return _rope_pull_py.solve_chain(
            start, stop, required_length, drag_end, target,
            diameter_mm, zigzag_length_factor, threshold_factor, tolerance)

    accepted, points = _rope_pull_ext.solve_chain(
        start, stop, required_length, _DRAG_END_TO_INT[drag_end], target,
        diameter_mm, zigzag_length_factor, threshold_factor, tolerance)

    return ChainResult(accepted, points)
