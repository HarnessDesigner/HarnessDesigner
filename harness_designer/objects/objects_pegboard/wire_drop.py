# © 2025-2026 Kevin G. Schlosser

"""Dropping a wire from a peg-board wire table onto another floating panel.

Both panels are GL textures drawn by canvas-level objects, not real widgets on
screen, so Qt's own drag and drop (which needs a real window to run its loop
in) cannot carry the drag. ``objects_pegboard.table.Table`` recognises the drag
of a wire row itself and, while it lasts, asks this module which target is
under the pointer; a target announces itself by calling :func:`register`.

A target is any object with these methods (today only
``objects_pegboard.section.Section``, the concentric section widget):

- ``wire_drop_contains(screen_pos)`` -- whether the pointer is over it (it is
  visible and the logical canvas pixel is inside its rectangle);
- ``set_wire_drop_hover(flag)`` -- show / hide its "a wire can be dropped here"
  highlight;
- ``accept_wire_drop(wire_id)`` -- take the wire, returning whether anything
  changed;
- ``render_id`` -- the stacking order, so the topmost of overlapping targets wins.

This module only finds the target; it is in its own file because ``Table`` and
``Section`` import each other's constants and may not import each other.
"""

from typing import TYPE_CHECKING, Union as _Union

import weakref

from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import section as _section
    from ...geometry import point as _point


_targets: "weakref.WeakSet[_section.Section]" = weakref.WeakSet()


@_check_types.do
def register(target: "_section.Section") -> None:
    """
    Make a widget a place a wire can be dropped.

    The registry holds it weakly.

    :param target: Widget to register.
    :type target: :class:`~harness_designer.objects.objects_pegboard.section.Section`
    """

    _targets.add(target)


@_check_types.do
def unregister(target: "_section.Section") -> None:
    """
    Stop a widget from taking wire drops.

    :param target: Widget to remove; one that is not registered is ignored.
    :type target: :class:`~harness_designer.objects.objects_pegboard.section.Section`
    """

    _targets.discard(target)


@_check_types.do
def targets() -> list["_section.Section"]:
    """
    Get every registered drop target.

    :returns: A snapshot list of the targets.
    :rtype: list[~harness_designer.objects.objects_pegboard.section.Section]
    """

    return list(_targets)


@_check_types.do
def target_at(screen_pos: "_point.Point") -> _Union["_section.Section", None]:
    """
    Find the topmost drop target under a screen position.

    :param screen_pos: Position in logical canvas pixels.
    :type screen_pos: :class:`~harness_designer.geometry.point.Point`

    :returns: The target with the highest ``render_id`` that contains the position,
              or None.
    :rtype: :class:`~harness_designer.objects.objects_pegboard.section.Section` |
            None
    """

    best = None

    for target in _targets:
        if not target.wire_drop_contains(screen_pos):
            continue

        if best is None or target.render_id > best.render_id:
            best = target

    return best
