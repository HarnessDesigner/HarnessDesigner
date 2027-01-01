# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a placed transition.
"""

from typing import TYPE_CHECKING, Union as _Union

import weakref

from . import ObjectBase as _ObjectBase
from .objects_schematic import transition as _transition_schematic
from .objects_3d import transition as _transition_3d
from .objects_pegboard import transition as _transition_pegboard
from .. import check_types as _check_types
from ..crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_transition as _pjt_transition
    from ..database.project_db import pjt_transition_branch as _pjt_transition_branch
    from . import bundle as _bundle_obj
    from ..geometry import point as _point


@capturable()
class Transition(_ObjectBase):
    """
    A placed transition, its editor views and the bundles on its branches.

    At most one bundle sits on each branch slot (1 to 6).

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view object.
    * db_obj: The transition's project database row.
    """

    objschematic: _transition_schematic.Transition = None
    obj3d: _transition_3d.Transition = None
    objpegboard: _transition_pegboard.Transition = None
    db_obj: "_pjt_transition.PJTTransition" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_transition.PJTTransition", project_load: bool = False):
        """
        Build the views of a transition and put it on the canvases.

        No bundle is linked yet.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The transition's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_transition.PJTTransition`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _transition_3d.Transition(self, db_obj)
        self.objpegboard = _transition_pegboard.Transition(self, db_obj)
        self.objschematic = _transition_schematic.Transition(self, db_obj)

        # Sibling graph: at most one Bundle per branch slot (1-6), keyed by
        # branch_id -- mirrors PJTTransitionBranch.bundle's own point-id
        # match (start_point3d_id/stop_point3d_id landing on the branch's
        # own position3d_id), just as a live weakref instead of a fresh SQL
        # lookup every time. A Transition never forks a bundle's own row
        # (unlike Splice for wires) -- it's just a waypoint/branch marker
        # the bundle's trunk terminates at, so there's nothing to fork here;
        # this dict only records which bundle (if any) sits at each branch.
        self._bundle_refs: dict[int, weakref.ReferenceType] = {}

        self.mainframe.add_object(self)

    @_check_types.do
    def bundle_at(self, branch_id: int) -> _Union["_bundle_obj.Bundle", None]:
        """
        The bundle attached to a branch.

        :param branch_id: Branch slot, 1 to 6.
        :type branch_id: int

        :returns: The bundle, or ``None`` when the branch has none.
        :rtype: :class:`~harness_designer.objects.bundle.Bundle` | None
        """

        ref = self._bundle_refs.get(branch_id)
        return None if ref is None else ref()

    @_check_types.do
    def branch_id_of(self, bundle: "_bundle_obj.Bundle") -> int | None:
        """
        Which branch slot a bundle is attached at.

        :param bundle: The bundle to look for.
        :type bundle: :class:`~harness_designer.objects.bundle.Bundle`

        :returns: The branch slot (1 to 6), or ``None`` when the bundle is not
                  attached to this transition.
        :rtype: int | None
        """

        for branch_id, ref in self._bundle_refs.items():
            if ref() is bundle:
                return branch_id
        return None

    @property
    @dump_property(severity=2)
    @_check_types.do
    def bundles(self) -> list["_bundle_obj.Bundle"]:
        """
        Every bundle currently attached to a branch of this transition.

        :returns: A new list of the bundles.
        :rtype: list[:class:`~harness_designer.objects.bundle.Bundle`]
        """

        res = []
        for ref in self._bundle_refs.values():
            bundle = ref()
            if bundle is not None:
                res.append(bundle)
        return res

    @_check_types.do
    def add_bundle(self, bundle: "_bundle_obj.Bundle", end_position: "_point.Point", branch_id: int) -> None:
        """
        Attach a bundle to a branch.

        The link is recorded on both sides: this transition's slot for *branch_id*,
        and a call to ``bundle.set_sibling(self, end_position)`` so that the bundle
        knows what its own end attaches to. The branch's point gets its bundle
        layout in both views.

        :param bundle: The bundle being attached.
        :type bundle: :class:`~harness_designer.objects.bundle.Bundle`

        :param end_position: The actual ``Point`` of whichever of the bundle's two
                             ends is attaching, not a 'start' / 'stop' label.
        :type end_position: :class:`~harness_designer.geometry.point.Point`

        :param branch_id: Branch slot (1 to 6) the bundle attaches at.
        :type branch_id: int
        """

        from ..handlers import bundle_layout_handler as _bundle_layout_handler  # NOQA -- avoid a cycle at import time

        self._bundle_refs[branch_id] = weakref.ref(bundle)
        bundle.set_sibling(self, end_position)
        _bundle_layout_handler.ensure_branch_layouts(self.mainframe.project, self.db_obj.branch_in_slot(branch_id))

    @_check_types.do
    def replace_bundle(self, old: "_bundle_obj.Bundle", new: "_bundle_obj.Bundle") -> None:
        """
        Move every branch slot that holds one bundle over to another.

        Used when two bundles merge into one row (see
        ``handlers.bundle_topology.merge_bundles``) and *old* is about to be
        discarded.

        :param old: The bundle going away.
        :type old: :class:`~harness_designer.objects.bundle.Bundle`

        :param new: The bundle that takes its place.
        :type new: :class:`~harness_designer.objects.bundle.Bundle`
        """

        for branch_id, ref in list(self._bundle_refs.items()):
            if ref() is old:
                self._bundle_refs[branch_id] = weakref.ref(new)

    @_check_types.do
    def refresh_branch_diameter(self, branch_db_obj: "_pjt_transition_branch.PJTTransitionBranch") -> None:
        """
        Resize one branch in the 3D and peg board views.

        Each view takes the diameter now stored in the branch row. Called by that
        row's own ``diameter`` setter.

        :param branch_db_obj: The branch row whose diameter changed.
        :type branch_db_obj: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`
        """

        from ..handlers import bundle_layout_handler as _bundle_layout_handler  # NOQA -- avoid a cycle at import time

        self.obj3d.refresh_branch_diameter(branch_db_obj)
        self.objpegboard.refresh_branch_diameter(branch_db_obj)
        _bundle_layout_handler.resize_branch_layouts(branch_db_obj)

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the transition's views, its registry entry and its database row.
        """

        # TODO: Branches should be left dangling. layouts at each branch should
        #       be removed. Wires should be left alone.
        super().delete()
        self.mainframe.project.delete_transition(self.db_obj.db_id)
        self.db_obj.delete()
