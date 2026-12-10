# © 2025-2026 Kevin G. Schlosser

"""Pseudo ``PJTBundleLayout`` row for an in-memory bundle waypoint.

Mirrors :mod:`.pseudo_wire_layout` (``PseudoPJTWireLayout``) -- the two row
types are structurally near-identical, so this is the same pattern: a real
``PJTBundleLayout`` subclass that never touches the database. Its positions
and visibility come from :meth:`PseudoPJTBundleLayout.configure` and live
only in memory.

Used while a peg-board drag needs a waypoint that does not have a real row
yet. The drag creates these, shows them, and the real rows are written only
when the drag releases.

Unlike the wire probe version, visibility is configurable: a drag waypoint
is meant to be seen, whereas a snap probe must stay hidden.
"""

from typing import TYPE_CHECKING, Union as _Union

from .pjt_bundle_layout import PJTBundleLayout
from ...geometry import point as _point
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...database.global_db import bundle_cover as _global_bundle_cover


class _PseudoAttachedBundle:
    """
    Stand-in for a ``PJTBundle`` row on an in-memory bundle layout.

    It exposes only what a bundle layout's marker reads from
    ``attached_bundles[0]``:

    * part: The cover part, for sizing and colour.
    * part_id: Row id of the cover part.
    * diameter: Diameter of the bundle.
    """

    __slots__ = ('part', 'part_id', 'diameter')

    @_check_types.do
    def __init__(
        self, part: "_global_bundle_cover.BundleCover", diameter: float
    ):
        """
        Record the cover part and diameter the marker is drawn with.

        :param part: The bundle cover part.
        :type part: :class:`~harness_designer.database.global_db.bundle_cover.BundleCover`

        :param diameter: Diameter of the bundle.
        :type diameter: float
        """

        self.part = part
        self.part_id = part.db_id
        self.diameter = diameter


class PseudoPJTBundleLayout(PJTBundleLayout):
    """
    Pseudo ``PJTBundleLayout`` row for an in-memory bundle waypoint.

    Constructed directly with ``table=None`` and a throwaway ``db_id``, never
    through ``PJTBundleLayoutsTable``. Every database backed property is
    overridden to return in-memory state set by :meth:`configure`. Setters do
    not write anything to the database.
    """

    _table = None

    _position3d: _point.Point | None = None
    _position_pegboard: _point.Point | None = None
    _bundle_part: _Union["_global_bundle_cover.BundleCover", None] = None
    _bundle_diameter: float = 0.0
    _visible_pegboard: bool = True

    @_check_types.do
    def configure(
        self,
        bundle_part: "_global_bundle_cover.BundleCover | None" = None,
        bundle_diameter: float = 0.0,
        position3d: _point.Point | None = None,
        position_pegboard: _point.Point | None = None,
        visible_pegboard: bool = True,
    ) -> None:
        """
        Set the in-memory state this stand-in reports.

        :param bundle_part: Cover part of the bundle the waypoint is on, ``None``
                            for no attached bundle.
        :type bundle_part: :class:`~harness_designer.database.global_db.bundle_cover.BundleCover` | None

        :param bundle_diameter: Diameter of the bundle.
        :type bundle_diameter: float

        :param position3d: The waypoint's 3D point, or ``None``.
        :type position3d: :class:`~harness_designer.geometry.point.Point` | None

        :param position_pegboard: The waypoint's peg board point, or ``None``.
        :type position_pegboard: :class:`~harness_designer.geometry.point.Point` | None

        :param visible_pegboard: Whether the waypoint is shown on the peg board.
        :type visible_pegboard: bool
        """

        self._bundle_part = bundle_part
        self._bundle_diameter = bundle_diameter
        self._position3d = position3d
        self._position_pegboard = position_pegboard
        self._visible_pegboard = visible_pegboard

    @property
    @_check_types.do
    def attached_bundles(self) -> list:
        """
        The bundle this waypoint stands on.

        :returns: One stand-in bundle, or an empty list when no cover part was
                  configured.
        :rtype: list
        """

        if self._bundle_part is None:
            return []

        return [_PseudoAttachedBundle(self._bundle_part, self._bundle_diameter)]

    @property
    @_check_types.do
    def diameter(self) -> float:
        """
        Diameter of the waypoint marker.

        :returns: The configured bundle diameter.
        :rtype: float
        """

        return self._bundle_diameter

    @property
    @_check_types.do
    def table(self) -> None:
        """
        A stand-in has no table.

        :returns: Always ``None``.
        :rtype: None
        """

        return None

    @_check_types.do
    def delete(self) -> None:
        """
        Do nothing.

        No real row backs this instance; the drag tears these down itself.
        """

        # No real row backs this instance -- the drag tears these down itself.
        pass

    @_check_types.do
    def get_object(self) -> None:
        """
        No scene object is kept for a stand-in.

        :returns: Always ``None``.
        :rtype: None
        """

        return None

    @_check_types.do
    def set_object(self, obj: object) -> None:
        """
        Ignore the scene object.

        :param obj: Unused.
        :type obj: object
        """

        pass

    @property
    @_check_types.do
    def position3d(self) -> _point.Point | None:
        """
        The configured 3D point.

        :returns: The point, or ``None``.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        return self._position3d

    @property
    @_check_types.do
    def position3d_id(self) -> bytes | None:
        """
        Row id behind the configured 3D point.

        :returns: The point's ``db_id`` without its two byte view suffix, or
                  ``None``.
        :rtype: bytes | None
        """

        if self._position3d is None:
            return None

        db_id = self._position3d.db_id
        return db_id[:-2] if db_id is not None else None

    @position3d_id.setter
    @_check_types.do
    def position3d_id(self, value: bytes | None) -> None:
        """
        Ignore the value; a stand-in is never written.

        :param value: Unused.
        :type value: bytes | None
        """

        pass

    @property
    @_check_types.do
    def position_pegboard(self) -> _point.Point | None:
        """
        The configured peg board point.

        :returns: The point, or ``None``.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        return self._position_pegboard

    @property
    @_check_types.do
    def position_pegboard_id(self) -> bytes | None:
        """
        Row id behind the configured peg board point.

        :returns: The point's ``db_id`` without its two byte view suffix, or
                  ``None``.
        :rtype: bytes | None
        """

        if self._position_pegboard is None:
            return None

        db_id = self._position_pegboard.db_id
        return db_id[:-2] if db_id is not None else None

    @position_pegboard_id.setter
    @_check_types.do
    def position_pegboard_id(self, value: bytes | None) -> None:
        """
        Ignore the value; a stand-in is never written.

        :param value: Unused.
        :type value: bytes | None
        """

        pass

    @property
    @_check_types.do
    def is_visible3d(self) -> bool:
        """
        A drag waypoint is not shown in the 3D view.

        :returns: Always ``False``.
        :rtype: bool
        """

        return False

    @is_visible3d.setter
    @_check_types.do
    def is_visible3d(self, value: bool) -> None:
        """
        Ignore the value.

        :param value: Unused.
        :type value: bool
        """

        pass

    @property
    @_check_types.do
    def is_visible_pegboard(self) -> bool:
        """
        Whether the waypoint is shown on the peg board.

        :returns: The in-memory flag.
        :rtype: bool
        """

        return self._visible_pegboard

    @is_visible_pegboard.setter
    @_check_types.do
    def is_visible_pegboard(self, value: bool) -> None:
        """
        Show or hide the waypoint, in memory only.

        The object level visibility is what the renderer reads, and it must not
        write a database row mid-drag.

        :param value: The new flag.
        :type value: bool
        """

        # Memory only: the object-level visibility is what the renderer reads,
        # and it must not write a database row mid-drag.
        self._visible_pegboard = bool(value)

    @property
    @_check_types.do
    def smooth(self) -> bool | None:
        """
        Smooth flag of the stand-in.

        :returns: Always ``True``.
        :rtype: bool | None
        """

        return True

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        """
        Ignore the value.

        :param value: Unused.
        :type value: bool | None
        """

        pass
