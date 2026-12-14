# © 2025-2026 Kevin G. Schlosser

"""
The 3D view version of the wire snap probe set.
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
    from ...objects.objects_3d import base_3d as _base_3d


class SnapProbeSet(_snap_probe_set.SnapProbeSet):
    """
    Snap probes placed at the 3D positions.

    Supplies the view specific accessors of
    :class:`~harness_designer.handlers.snap_probe_set.SnapProbeSet`. The position
    accessors return keyword arguments for ``_make_probe``.
    """

    @staticmethod
    @_check_types.do
    def _get_start_position(db_obj: "_pjt_wire.PJTWire") -> dict[str, _point.Point]:
        """
        The probe position for a wire's start end.

        :param db_obj: The wire row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: ``position3d`` set to the 3D start point.
        :rtype: dict[str, :class:`~harness_designer.geometry.point.Point`]
        """

        return dict(position3d=db_obj.start_position3d)

    @staticmethod
    @_check_types.do
    def _get_stop_position(db_obj: "_pjt_wire.PJTWire") -> dict[str, _point.Point]:
        """
        The probe position for a wire's stop end.

        :param db_obj: The wire row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: ``position3d`` set to the 3D stop point.
        :rtype: dict[str, :class:`~harness_designer.geometry.point.Point`]
        """

        return dict(position3d=db_obj.stop_position3d)

    @staticmethod
    @_check_types.do
    def _get_branch_position(db_obj: "_pjt_wire.PJTWire") -> dict[str, _point.Point]:
        """
        The probe position for a splice's branch point.

        :param db_obj: The splice row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_splice.PJTSplice`

        :returns: ``position3d`` set to the 3D branch point.
        :rtype: dict[str, :class:`~harness_designer.geometry.point.Point`]
        """

        return dict(position3d=db_obj.branch_position3d)

    @staticmethod
    @_check_types.do
    def _get_wire_position(db_obj: _Union["_pjt_wire.PJTWire", "_pjt_cavity.PJTCavity"]) -> dict[str, _point.Point]:
        """
        The probe position for a terminal or cavity wire connection.

        :param db_obj: The terminal or cavity row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal` | :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`

        :returns: ``position3d`` set to the 3D wire point.
        :rtype: dict[str, :class:`~harness_designer.geometry.point.Point`]
        """

        return dict(position3d=db_obj.wire_position3d)

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_wire_object.Wire") -> "_base_3d.Base3D":
        """
        The 3D view object of a wire.

        :param obj: The wire.
        :type obj: :class:`~harness_designer.objects.wire.Wire`

        :returns: ``obj.obj3d``.
        :rtype: :class:`~harness_designer.objects.objects_3d.base_3d.Base3D`
        """

        return obj.obj3d

    @staticmethod
    @_check_types.do
    def _wire_end_anchors(project: "_project.Project", wire_obj: "_wire_object.Wire") -> tuple[bool, bool]:
        """
        Whether each end of a wire is anchored to a terminal or cavity.

        :param project: The project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param wire_obj: The wire.
        :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

        :returns: ``(start anchored, stop anchored)``.
        :rtype: tuple[bool, bool]
        """

        from . import wire as _wire_3d  # NOQA -- avoid a cycle at import time
        return _wire_3d.Wire.wire_end_anchors(project, wire_obj)
