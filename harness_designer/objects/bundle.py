# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a placed bundle covering.
"""

from typing import TYPE_CHECKING, Union as _Union

import weakref

from . import ObjectBase as _ObjectBase
from .objects_schematic import bundle as _bundle_schematic
from .objects_3d import bundle as _bundle_3d
from .objects_pegboard import bundle as _bundle_pegboard
from ..handlers import bundle_diameter as _bundle_diameter
from ..geometry import point as _point
from .. import check_types as _check_types
from ..crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_bundle as _pjt_bundle
    from . import transition as _transition_obj


@capturable()
class Bundle(_ObjectBase):
    """
    A placed bundle covering and its editor views.

    A bundle is drawn in 3D and on the peg board; it has no schematic
    presence. Each end is either free or attached to a transition, which the
    sibling properties report.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view object.
    * db_obj: The bundle's project database row.
    """

    objschematic: _bundle_schematic.Bundle = None
    obj3d: _bundle_3d.Bundle = None
    objpegboard: _bundle_pegboard.Bundle = None
    db_obj: "_pjt_bundle.PJTBundle" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_bundle.PJTBundle", project_load: bool = False):
        """
        Build the views of a bundle and put it on the canvases.

        Both ends start out with no sibling.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The bundle's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _bundle_3d.Bundle(self, db_obj)
        self.objpegboard = _bundle_pegboard.Bundle(self, db_obj)
        self.objschematic = _bundle_schematic.Bundle(self, db_obj)

        # Sibling graph: whatever this bundle's own start/stop end attaches
        # to -- always a Transition (a bundle's trunk end can only ever
        # attach to a Transition, never directly to a Housing), or None for
        # a dangling/free-space end. Two bundles touching merge into one
        # row instead (see handlers.bundle_topology's bundle-to-bundle
        # join), same as two wires touching -- never a persistent sibling
        # link between two Bundles.
        self._start_sibling_ref: weakref.ReferenceType | None = None
        self._stop_sibling_ref: weakref.ReferenceType | None = None

        self.mainframe.add_object(self)

    @property
    @dump_property(severity=2)
    @_check_types.do
    def start_sibling(self) -> _Union["_transition_obj.Transition", None]:
        """
        What the bundle's start end attaches to.

        :returns: The transition at the start end, or ``None`` for a dangling,
                  free space end.
        :rtype: :class:`~harness_designer.objects.transition.Transition` | None
        """

        return None if self._start_sibling_ref is None else self._start_sibling_ref()

    @property
    @dump_property(severity=2)
    @_check_types.do
    def stop_sibling(self) -> _Union["_transition_obj.Transition", None]:
        """
        What the bundle's stop end attaches to.

        :returns: The transition at the stop end, or ``None`` for a dangling, free
                  space end.
        :rtype: :class:`~harness_designer.objects.transition.Transition` | None
        """

        return None if self._stop_sibling_ref is None else self._stop_sibling_ref()

    @_check_types.do
    def set_sibling(
        self, other: _Union["_transition_obj.Transition", None], end_position: _point.Point
    ) -> None:
        """
        Record what one end of this bundle attaches to.

        The end is named by its actual ``Point`` (this bundle's own
        ``obj3d.start_position`` or ``stop_position``), not by a 'start' / 'stop'
        label. The link is one sided: only this bundle's own side is stored. The
        reverse direction (``Transition.add_bundle``) is a separate, explicit call
        made by whichever handler wires the two objects together, see
        ``handlers.transition_handler``.

        Attaching to or detaching from a transition branch changes whether the
        branch floor of :mod:`~harness_designer.handlers.bundle_diameter` applies
        to this bundle, so its diameter is recomputed at once.

        :param other: The transition attached at that end, or ``None`` to clear it.
        :type other: :class:`~harness_designer.objects.transition.Transition` | None

        :param end_position: This bundle's own start or stop point.
        :type end_position: :class:`~harness_designer.geometry.point.Point`

        :raises ValueError: *end_position* is neither of this bundle's end points.
        """

        ref = None if other is None else weakref.ref(other)

        if end_position is self.obj3d.start_position:
            self._start_sibling_ref = ref
        elif end_position is self.obj3d.stop_position:
            self._stop_sibling_ref = ref
        else:
            raise ValueError(
                f'end_position must be this bundle\'s own start or stop position, got {end_position!r}')

        # Attaching to (or detaching from) a transition branch changes
        # whether handlers.bundle_diameter's own branch-floor applies to
        # this bundle at all -- recompute right away rather than leaving
        # the diameter set at whatever it was before this end existed.
        _bundle_diameter.refresh_diameter(self)

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the bundle's views, its registry entry and its database row.
        """

        super().delete()
        self.mainframe.project.delete_bundle(self.db_obj.db_id)
        self.db_obj.delete()
