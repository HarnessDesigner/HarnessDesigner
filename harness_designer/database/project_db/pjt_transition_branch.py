# © 2025-2026 Kevin G. Schlosser

"""
The branches of the placed transitions (``pjt_transition_branches``).
"""

from typing import TYPE_CHECKING, Iterable as _Iterable, Union as _Union

from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import (
    Position3DMixin, PositionPegboardMixin, VisiblePegboardMixin, PartMixin
)
from ...ui import prop_ctrls as _prop_ctrls
from ..global_db import transition_branch as _transition_branch
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_transition as _pjt_transition
    from . import pjt_wire as _pjt_wire
    from . import pjt_concentric as _pjt_concentric
    from . import pjt_bundle as _pjt_bundle


class PJTTransitionBranchesTable(PJTTableBase):
    """
    Table of the placed transition branches (``pjt_transition_branches``).
    """

    __table_name__ = 'pjt_transition_branches'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import transition_branches

        return transition_branches.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_transition_branches`` table in the database.
        """

        from ..create_database import transition_branches

        transition_branches.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the existing table's fields up to the current schema.
        """

        from ..create_database import transition_branches

        transition_branches.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTTransitionBranch"]:
        """
        Iterate over the transition branches of the open project.

        :returns: Yields one :class:`PJTTransitionBranch` per row.
        :rtype: Iterable[PJTTransitionBranch]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTTransitionBranch(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTTransitionBranch":
        """
        Return the branch row with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTTransitionBranch`

        :raises KeyError: ``item`` is not an ``int`` or ``bytes``.

        :raises IndexError: No row has that id.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTTransitionBranch or item in self:
                return PJTTransitionBranch(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, part_id: bytes, transition_id: bytes, point_id: bytes,
               branch_id: int, diameter: float) -> "PJTTransitionBranch":
        """
        Add one branch of a placed transition.

        The branch gets no peg-board point and no data table of its own (unlike a
        housing, bundle or transition): a transition has ONE table, listing the wires
        of all its branches.

        :param part_id: Catalog transition branch this row represents.
        :type part_id: bytes

        :param transition_id: Placed transition that owns the branch.
        :type transition_id: bytes

        :param point_id: 3D point row id of the branch.
        :type point_id: bytes

        :param branch_id: Number of the branch on its transition, 1 to 6.
        :type branch_id: int

        :param diameter: Diameter of the branch.
        :type diameter: float

        :returns: The new row.
        :rtype: :class:`PJTTransitionBranch`

        :raises RuntimeError: ``branch_id`` is outside 1 to 6.
        """

        if branch_id < 1 or branch_id > 6:
            raise RuntimeError('sanity check')

        db_id = PJTTableBase.insert(
            self, part_id=part_id, transition_id=transition_id,
            point3d_id=point_id, branch_id=branch_id, diameter=float(diameter),
            point_pegboard_id=None, table_point_peg_id=None, table_hidden=0)

        # No peg-board data table of its own (unlike housing/bundle/
        # transition) -- a transition has ONE table, listing the wires of
        # all its branches.
        return PJTTransitionBranch(self, db_id)


@capturable()
class PJTTransitionBranch(PJTEntryBase, Position3DMixin, PositionPegboardMixin, PartMixin,
                          VisiblePegboardMixin):
    """
    One branch of a placed transition.
    """

    _table: PJTTransitionBranchesTable = None

    @property
    @_check_types.do
    def table(self) -> PJTTransitionBranchesTable:
        """
        Return the table this row belongs to.

        :returns: The owning table.
        :rtype: :class:`PJTTransitionBranchesTable`
        """

        return self._table

    @property
    @dump_property(severity=1)
    @_check_types.do
    def wires(self) -> list["_pjt_wire.PJTWire"]:
        """
        Return every wire routed through this branch.

        Read from ``pjt_wire_paths`` (one row per point per wire per view -- see that
        table's own docstring), NOT from concentric twisting.

        Concentric twisting is being redesigned (not every harness is
        concentric-twisted), so a transition branch carries no attachment to it at
        all any more -- ``pjt_wire_paths`` is the new, general "which wires pass
        through this point" mechanism, and works whether or not this branch (or its
        transition) is part of any concentric grouping.

        :returns: Every distinct wire with a route row tagged
                  ``transition_branch_id=self.db_id``, across every view.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_wire.PJTWire`]
        """

        rows = self.table.db.pjt_wire_paths_table.for_transition_branch(self.db_id)

        seen = set()
        res = []
        for row in rows:
            wire = row.wire
            if wire.db_id not in seen:
                seen.add(wire.db_id)
                res.append(wire)

        return res

    @property
    @dump_property(severity=2)
    @_check_types.do
    def bundle(self) -> _Union["_pjt_bundle.PJTBundle", None]:
        """
        Return the bundle attached to this branch.

        A bundle is attached when its start or stop 3D point is this branch's own 3D
        point. A brand-new branch has no bundle row referencing its position at all.

        :returns: The bundle, or ``None`` when nothing is attached yet.
        :rtype: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | None
        """

        position_id = self.position3d_id
        bundles_table = self.table.db.pjt_bundles_table

        # A brand-new branch (nothing attached yet) has no bundle row
        # referencing its position at all -- the previous version of
        # this indexed [0][0] straight into the (possibly empty)
        # row list, crashing with IndexError, and its own fallback
        # confused "a list of rows" with "a single id" (indexing
        # [0][0] into a bytes id on the way out, which would itself
        # have failed the moment this branch actually got a bundle).
        rows = bundles_table.select('id', start_point3d_id=position_id)
        if not rows:
            rows = bundles_table.select('id', stop_point3d_id=position_id)

        if rows:
            return bundles_table[rows[0][0]]

    @property
    @dump_property(severity=2)
    @_check_types.do
    def concentric(self) -> _Union["_pjt_concentric.PJTConcentric", None]:
        """
        Return this branch's own concentric.

        A plain transition branch has no ``pjt_concentrics`` row at all (see
        :attr:`wires`, which does not need one either): an empty result means "not
        concentric-twisted", not an error.

        :returns: The concentric, or ``None`` when the branch has none.
        :rtype: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric` | None
        """

        rows = self.table.db.pjt_concentrics_table.select('id', transition_branch_id=self.db_id)
        # A plain transition branch has no pjt_concentrics row at all
        # any more (see .wires, which no longer needs one either) --
        # an empty result means "not concentric-twisted", not an
        # error, so this no longer indexes [0] blindly.
        if rows:
            return self.table.db.pjt_concentrics_table[rows[0][0]]

    @property
    @dump_property(severity=2)
    @_check_types.do
    def transition(self) -> "_pjt_transition.PJTTransition":
        """
        Return the placed transition that owns this branch.

        :returns: The transition row.
        :rtype: :class:`~harness_designer.database.project_db.pjt_transition.PJTTransition`
        """

        return self._table.db.pjt_transitions_table[self.transition_id]

    @property
    @_check_types.do
    def transition_id(self) -> bytes:
        """
        Return the id of the placed transition that owns this branch.

        :returns: The transition row id.
        :rtype: bytes
        """

        return self._table.select('transition_id', id=self._db_id)[0][0]

    @transition_id.setter
    @_check_types.do
    def transition_id(self, value: bytes) -> None:
        """
        Store the id of the owning transition.

        :param value: The transition row id.
        :type value: bytes
        """

        self._table.update(self._db_id, transition_id=value)
        self._populate('transition_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def branch_id(self) -> int:
        """
        Return the number of this branch on its transition (1 to 6 on insert).

        :returns: The branch number.
        :rtype: int
        """

        return self._table.select('branch_id', id=self._db_id)[0][0]

    @branch_id.setter
    @_check_types.do
    def branch_id(self, value: int) -> None:
        """
        Store the number of this branch on its transition.

        :param value: The branch number.
        :type value: int
        """

        self._table.update(self._db_id, branch_id=value)
        self._populate('branch_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def diameter(self) -> float:
        """
        Return the diameter of this branch.

        :returns: The diameter.
        :rtype: float
        """

        return self._table.select('diameter', id=self._db_id)[0][0]

    @diameter.setter
    @_check_types.do
    def diameter(self, value: float) -> None:
        """
        Store the diameter and resize the branch on the live transition.

        While a project is loading and this branch's transition has no object yet,
        only the value is stored -- the views read it when they are made.

        :param value: The new diameter.
        :type value: float
        """

        self._table.update(self._db_id, diameter=value)
        self._populate('diameter')

        # None while the project is loading and this branch's transition has
        # no object yet -- its views read the stored value when they are made.
        transition = self.transition.get_object()
        if transition is not None:
            transition.refresh_branch_diameter(self)

    _stored_part: _transition_branch.TransitionBranch | DefaultStoredValueType = DefaultStoredValue

    @_check_types.do
    def reload_from_db(self) -> None:
        """
        Have the owning transition's scene objects reload themselves.
        """

        self.transition.update_objects()

    @property
    @dump_property(severity=2)
    @_check_types.do
    def part(self) -> _transition_branch.TransitionBranch:
        """
        Return the catalog transition branch of this row.

        Looked up once and cached; this row is registered with the part at that time.

        :returns: The catalog part.
        :rtype: :class:`~harness_designer.database.global_db.transition_branch.TransitionBranch`
        """

        if self._stored_part is DefaultStoredValue:
            part_id = self.part_id
            self._stored_part = self._table.db.global_db.transition_branches_table[part_id]
            self._stored_part.add_object(self)

        return self._stored_part

    @property
    @_check_types.do
    def propgrid(self) -> tuple[_prop_ctrls.Category, _prop_ctrls.Category]:
        """
        Build the property-grid groups for this branch.

        Collects the diameter and 3D position properties in a "Project" category and
        returns it with the part's own property group.

        :returns: The project category and the part category.
        :rtype: tuple[:class:`~harness_designer.ui.prop_ctrls.category.Category`, :class:`~harness_designer.ui.prop_ctrls.category.Category`]
        """

        group = _prop_ctrls.Category('Project')

        position_prop = self._position3d_propgrid
        diameter_prop = _prop_ctrls.FloatProperty('Diameter', 'diameter', self.diameter,
                                                  min_value=0.01, max_value=99.99, increment=0.01, units='mm')

        group.Append(diameter_prop)
        group.Append(position_prop)

        part_prop = self._part_propgrid

        return group, part_prop
