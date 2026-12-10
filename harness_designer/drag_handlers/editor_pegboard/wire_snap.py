# © 2025-2026 Kevin G. Schlosser

"""
Snap probes for wire drags in the peg-board editor.

Supplies the peg-board accessors of
:class:`~harness_designer.handlers.snap_probe_set.SnapProbeSet`, so that the
probes are built at the ``*_position_pegboard`` points.
"""

from typing import TYPE_CHECKING, Union as _Union

from ...geometry import point as _point
from ...handlers import snap_probe_set as _snap_probe_set
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...database.project_db import pjt_wire as _pjt_wire
    from ...database.project_db import pjt_cavity as _pjt_cavity
    from ...objects import project as _project
    from ...objects import wire as _wire_object
    from ...objects.objects_pegboard import base_pegboard as _base_pegboard


class SnapProbeSet(_snap_probe_set.SnapProbeSet):
    """
    Peg-board view's set of wire snap probes.

    Every position accessor returns a one-entry dict keyed ``'position_pegboard'``.
    """

    @staticmethod
    @_check_types.do
    def _get_start_position(db_obj: "_pjt_wire.PJTWire") -> dict[str, _point.Point]:
        """
        Return a wire's peg-board start position.

        :param db_obj: The wire's database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: ``{'position_pegboard': point}``.
        :rtype: dict[str, :class:`~harness_designer.geometry.point.Point`]
        """

        return dict(position_pegboard=db_obj.start_position_pegboard)

    @staticmethod
    @_check_types.do
    def _get_stop_position(db_obj: "_pjt_wire.PJTWire") -> dict[str, _point.Point]:
        """
        Return a wire's peg-board stop position.

        :param db_obj: The wire's database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: ``{'position_pegboard': point}``.
        :rtype: dict[str, :class:`~harness_designer.geometry.point.Point`]
        """

        return dict(position_pegboard=db_obj.stop_position_pegboard)

    @staticmethod
    @_check_types.do
    def _get_branch_position(db_obj: "_pjt_wire.PJTWire") -> dict[str, _point.Point]:
        """
        Return a branch's peg-board position.

        :param db_obj: The row holding the branch position. The base class passes a
                       transition branch row here, although the annotation names a
                       wire row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`

        :returns: ``{'position_pegboard': point}``.
        :rtype: dict[str, :class:`~harness_designer.geometry.point.Point`]
        """

        return dict(position_pegboard=db_obj.branch_position_pegboard)

    @staticmethod
    @_check_types.do
    def _get_wire_position(db_obj: _Union["_pjt_wire.PJTWire", "_pjt_cavity.PJTCavity"]) -> dict[str, _point.Point]:
        """
        Return the peg-board point where a wire is routed into an object.

        :param db_obj: The row holding the wire position.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`

        :returns: ``{'position_pegboard': point}``.
        :rtype: dict[str, :class:`~harness_designer.geometry.point.Point`]
        """

        return dict(position_pegboard=db_obj.wire_position_pegboard)

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_wire_object.Wire") -> "_base_pegboard.BasePegboard":
        """
        Return the peg-board view object of a wire.

        :param obj: The wire.
        :type obj: :class:`~harness_designer.objects.wire.Wire`

        :returns: The wire's peg-board view object.
        :rtype: :class:`~harness_designer.objects.objects_pegboard.base_pegboard.BasePegboard`
        """

        return obj.objpegboard

    @staticmethod
    @_check_types.do
    def _wire_end_anchors(project: "_project.Project", wire_obj: "_wire_object.Wire") -> tuple[bool, bool]:
        """
        Tell which ends of a wire are anchored.

        Always answered by the 3D editor's concrete ``Wire`` drag class: whether an end
        sits on a cavity or terminal is a project-wide topology fact, not a per-view
        rendering detail (see
        :meth:`~harness_designer.handlers.snap_probe_set.SnapProbeSet._wire_end_anchors`).

        :param project: The project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param wire_obj: The wire.
        :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

        :returns: ``(start_anchored, stop_anchored)``.
        :rtype: tuple[bool, bool]
        """

        # Always the 3D concrete Wire -- see
        # snap_probe_set.SnapProbeSet._wire_end_anchors's own docstring
        # (a project-wide topology fact, not a per-view rendering detail).
        from ...drag_handlers.editor_3d import wire as _wire_3d  # NOQA -- avoid a cycle at import time
        return _wire_3d.Wire.wire_end_anchors(project, wire_obj)
