# © 2025-2026 Kevin G. Schlosser

"""
Database layer for the concentric-twist groups of a project.

:class:`PJTConcentricsTable` wraps ``pjt_concentrics`` and
:class:`PJTConcentric` is one concentric group, attached to a bundle, a
transition branch, or both.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable, Union as _Union

from ...ui import prop_ctrls as _prop_ctrls
from .pjt_bases import PJTEntryBase, PJTTableBase
from .mixins import NotesMixin
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_transition_branch as _pjt_transition_branches
    from . import pjt_concentric_layer as _pjt_concentric_layer
    from . import pjt_bundle as _pjt_bundle
    from . import pjt_pegboard_section as _pjt_pegboard_section
    from ...objects import boot as _boot_obj


class PJTConcentricsTable(PJTTableBase):
    """
    The ``pjt_concentrics`` table: the concentric groups of the open project.
    """

    __table_name__ = 'pjt_concentrics'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``pjt_concentrics`` table lacks any field of its schema.

        :returns: ``True`` when the table has to be updated.
        :rtype: bool
        """

        from ..create_database import concentrics

        return concentrics.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_concentrics`` table.
        """

        from ..create_database import concentrics

        concentrics.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the missing fields to the ``pjt_concentrics`` table.
        """

        from ..create_database import concentrics

        concentrics.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTConcentric"]:
        """
        Iterate over the project's concentric groups.

        :returns: A generator that yields one :class:`PJTConcentric` per row.
        :rtype: Iterable[PJTConcentric]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTConcentric(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTConcentric":
        """
        Return the concentric group with a given row id.

        :param item: Row id.
        :type item: int | bytes | str

        :returns: The row.
        :rtype: :class:`PJTConcentric`

        :raises IndexError: There is no row with that id.

        :raises KeyError: ``item`` is a string.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTConcentric or item in self:
                return PJTConcentric(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, bundle_id: bytes | None, transition_branch_id: bytes | None) -> "PJTConcentric":
        """
        Add a concentric group with empty notes.

        :param bundle_id: Bundle the group belongs to, or ``None``.
        :type bundle_id: bytes | None

        :param transition_branch_id: Transition branch the group belongs to, or
                                     ``None``.
        :type transition_branch_id: bytes | None

        :returns: The new row.
        :rtype: :class:`PJTConcentric`
        """

        db_id = PJTTableBase.insert(
            self, bundle_id=bundle_id, transition_branch_id=transition_branch_id, notes='')

        return PJTConcentric(self, db_id)


@capturable()
class PJTConcentric(PJTEntryBase, NotesMixin):
    """
    One concentric-twist group: a set of layers of wires.

    A connected bundle and transition branch share one row.
    """

    _table: PJTConcentricsTable = None

    # def get_object(self) -> "_boot_obj.Boot":
    #     if self._obj is not None:
    #         return self._obj()
    #
    #     return self._obj
    #
    # def __release_obj_ref(self, _):
    #     self._obj = None
    #
    # def set_object(self, obj: "_boot_obj.Boot"):
    #     if obj is not None:
    #         self._obj = weakref.ref(obj, self.__release_obj_ref)
    #     else:
    #         self._obj = obj

    @property
    @dump_property(severity=2)
    @_check_types.do
    def layers(self) -> list["_pjt_concentric_layer.PJTConcentricLayer"]:
        """
        The layers of this group, ordered by their ``idx``.

        :returns: The layer rows.
        :rtype: list[PJTConcentricLayer]
        """

        layers = []

        db_ids = self.table.db.pjt_concentric_layers_table.select("id", concentric_id=self.db_id)
        for db_id in db_ids:
            layers.append(self.table.db.pjt_concentric_layers_table[db_id[0]])

        return sorted(layers, key=lambda x: x.idx)

    @property
    @_check_types.do
    def table(self) -> PJTConcentricsTable:
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTConcentricsTable`
        """

        return self._table

    @property
    @dump_property(severity=2)
    @_check_types.do
    def pegboard_section(self) -> _Union["_pjt_pegboard_section.PJTPegboardSection", None]:
        """
        This concentric's peg-board widget row (its position and size).

        There is at most ONE per concentric (a connected bundle and transition branch
        share the concentric, so they share the widget), and ``None`` until the widget
        has been placed.

        :returns: The widget row, or ``None``.
        :rtype: :class:`~harness_designer.database.project_db.pjt_pegboard_section.PJTPegboardSection` | None
        """

        return self.table.db.pjt_pegboard_sections_table.for_concentric(self.db_id)

    @_check_types.do
    def delete(self) -> None:
        """
        Delete this concentric's peg-board widget first, then the concentric itself.

        The widget is meaningless without its concentric. The delete goes through the
        live facade when one exists (``PegboardSection.delete()`` also frees its GL
        textures and its hidden host, and deletes the row), and only deletes the bare
        row when no view was ever built for it this session, the same shape as
        ``TablePositionPegMixin.delete_table_overlay``.

        The layers and their wires are not deleted.
        """

        section = self.pegboard_section
        if section is not None:
            section_obj = section.get_object()
            if section_obj is not None:
                section_obj.delete()
            else:
                section.delete()

        super().delete()

    @property
    @dump_property(severity=2)
    @_check_types.do
    def bundle(self) -> "_pjt_bundle.PJTBundle":
        """
        The bundle this group belongs to.

        :returns: The bundle row, or ``None``.
        :rtype: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | None
        """

        bundle_id = self.bundle_id
        if bundle_id is not None:
            return self._table.db.pjt_bundles_table[bundle_id]

    @property
    @_check_types.do
    def bundle_id(self) -> bytes:
        """
        Row id of the bundle this group belongs to.

        :returns: The id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('bundle_id', id=self._db_id)[0][0]

    @bundle_id.setter
    @_check_types.do
    def bundle_id(self, value: bytes) -> None:
        """
        Attach the group to a bundle.

        :param value: Row id of the bundle.
        :type value: bytes
        """

        self._table.update(self._db_id, bundle_id=value)
        self._populate('bundle_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def transition_branch(self) -> "_pjt_transition_branches.PJTTransitionBranch":
        """
        The transition branch this group belongs to.

        :returns: The branch row, or ``None``.
        :rtype: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch` | None
        """

        transition_branch_id = self.transition_branch_id
        if transition_branch_id is not None:
            return self._table.db.pjt_transition_branches_table[transition_branch_id]

    @property
    @_check_types.do
    def transition_branch_id(self) -> bytes:
        """
        Row id of the transition branch this group belongs to.

        :returns: The id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('transition_branch_id', id=self._db_id)[0][0]

    @transition_branch_id.setter
    @_check_types.do
    def transition_branch_id(self, value: bytes) -> None:
        """
        Attach the group to a transition branch.

        :param value: Row id of the transition branch.
        :type value: bytes
        """

        self._table.update(self._db_id, transition_branch_id=value)
        self._populate('transition_branch_id')

    @property
    @_check_types.do
    def propgrid(self) -> _prop_ctrls.Category:
        """
        Build a property-grid group describing this concentric.

        It is meant to hold the notes, every layer, and the properties of the
        transition branch and the bundle the group is attached to.

        :returns: The group.
        :rtype: :class:`~harness_designer.ui.prop_ctrls.category.Category`
        """

        group = _prop_ctrls.Category('Concentric')

        notes_prop = self._notes_propgrid

        group.Append(notes_prop)
        layers_group = _prop_ctrls.Property('Layers')

        for layer in self.layers:
            layers_group.Append(layer.propgrid)

        if self.transition_branch is not None:
            t_group, t_part_prop = self.transition_branch.propgrid
            attach_group = _prop_ctrls.Property('Transition Branch')
            project_group = _prop_ctrls.Property('Project')
            part_group = _prop_ctrls.Property('Part')

            for child in t_group._children:  # NOQA
                project_group.Append(child)

            for child in t_part_prop._children:  # NOQA
                part_group.Append(child)

            attach_group.Append(project_group)
            attach_group.Append(part_group)

            group.Append(attach_group)

        if self.bundle is not None:
            b_group, b_part_prop = self.bundle.propgrid
            attach_group = _prop_ctrls.Property('Bundle')
            project_group = _prop_ctrls.Property('Project')
            part_group = _prop_ctrls.Property('Part')

            for child in b_group._children:  # NOQA
                project_group.Append(child)

            for child in b_part_prop._children:  # NOQA
                part_group.Append(child)

            attach_group.Append(project_group)
            attach_group.Append(part_group)

            group.Append(attach_group)

        return group
