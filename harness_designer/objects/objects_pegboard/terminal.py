# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a terminal.
"""

from typing import TYPE_CHECKING

from . import base_pegboard as _base_pegboard
# from ...gl.canvas_pegboard import flatten as _flatten
# from ...gl.canvas_pegboard import table_rows as _table_rows
from ...shapes import box as _box
from ...shapes import cylinder as _cylinder
from ...gl import materials as _materials
from ... import check_types as _check_types
from ... import config as _config
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...geometry import point as _point
    from ...geometry import angle as _angle
    from ...database.project_db import pjt_terminal as _pjt_terminal
    from .. import terminal as _terminal


Config = _config.Config.editor_pegboard


@capturable()
class Terminal(_base_pegboard.BasePegboard):
    """
    Peg board view of a terminal.

    A terminal is one of the anchors wires attach to. It is drawn as a placeholder
    box or cylinder (by the part's ``round_terminal`` flag) until its 3D model has
    loaded, then with that model, in its plating color. It has its own peg board
    position and angle, whether or not it is seated in a housing cavity.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_model', severity=2),
    )

    db_obj: "_pjt_terminal.PJTTerminal"

    @_check_types.do
    def __init__(self, parent: "_terminal.Terminal",
                 db_obj: "_pjt_terminal.PJTTerminal"):
        """
        Build the view with a placeholder mesh and start loading the real model.

        The position is always the terminal's own ``position_pegboard``, seated or
        not, as in the 3D view (a housing move updates that value), and Y is
        honoured. Scale comes from ``db_obj.scale3d`` and the material is built here;
        neither is borrowed from ``obj3d``.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.terminal.Terminal`

        :param db_obj: Project database row of the terminal.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`
        """

        self._part = db_obj.part
        self._model = self._part.model3d

        # Placeholder-then-real-model lifecycle, same as Base3D itself
        # (objects.objects_3d.terminal.Terminal.__init__): a unit box or
        # cylinder (matching the catalog part's own round_terminal flag),
        # scaled to this terminal's own real width/height/length -- never
        # vbo=None (see housing.py's own comment on this).
        #
        # scale/material are built fresh here, never borrowed from
        # obj3d -- see housing.py's own comment on why. scale comes from
        # the database (db_obj.scale3d); material is rebuilt from the
        # catalog part's own plating color, mirroring
        # objects_3d.terminal.Terminal.__init__'s own construction.
        # Always this terminal's OWN position_pegboard -- exactly the
        # same pattern objects_3d.terminal.Terminal.__init__ uses for
        # position3d (unconditionally db_obj.position3d, seated or not;
        # a seated terminal is a rigid child of its cavity there too, but
        # still gets its own real, independently-stored position). Y is
        # honored (not locked to 0 like a housing's own anchor).
        # Previously substituted the cavity's own position_pegboard for a
        # seated terminal instead -- inconsistent with position3d's own
        # pattern and with PJTHousing._update_position_pegboard, which
        # already cascades this terminal's own position_pegboard on every
        # housing move (see that method's own docstring) as if it were
        # always the authoritative value. Confirmed 2026-09-11 (Kevin).
        pegboard_position = db_obj.position_pegboard

        with parent.mainframe.editor_pegboard.context:
            if self._part.round_terminal:
                vbo = _cylinder.create_vbo()
            else:
                vbo = _box.create_vbo()

            super().__init__(
                parent, db_obj,
                vbo=vbo,
                angle=db_obj.angle_pegboard,
                position=pegboard_position,
                scale=db_obj.scale3d,
                material=_materials.Polished(self._part.plating.color.ui),
            )

        # Identity key for gl.canvas_pegboard's bundle-graph matching --
        # keyed by this terminal's own peg-board point, not its 3D one
        # (see housing.py's own comment on why).
        self.point3d_id = db_obj.position_pegboard_id

        if self._model is not None:
            self._model.load(
                self._part.manufacturer.name, self._part.part_number, self._set_model)

    @_check_types.do
    def _update_position(self, position: "_point.Point") -> None:
        """
        Move the view and carry a free standing terminal's wire points along.

        The wire point sync does nothing for a seated terminal, whose housing carries
        those points.

        :param position: The position Point that moved.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        super()._update_position(position)

        # A free-standing terminal's wire points ride along with it (no-op
        # for a seated one -- its housing carries them).
        self.db_obj.sync_free_wire_points('pegboard')

    @_check_types.do
    def _update_angle(self, angle: "_angle.Angle") -> None:
        """
        Turn the view and carry a free standing terminal's wire points along.

        :param angle: The angle that changed.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        super()._update_angle(angle)
        self.db_obj.sync_free_wire_points('pegboard')

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the terminal is drawn smooth shaded.

        Falls back to the peg board editor's ``smooth_terminals`` setting when the row
        has no value of its own.

        :returns: True for smooth shading.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_terminals

        return smooth

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        """
        Store the smooth shading choice on this object and its row.

        :param value: True or False, or None to follow the editor setting.
        :type value: bool | None
        """

        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass