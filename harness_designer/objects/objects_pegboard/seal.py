# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a seal.
"""

from typing import TYPE_CHECKING

import numpy as np

from . import base_pegboard as _base_pegboard
from ...shapes import box as _box
from ...shapes import cylinder as _cylinder
from ...gl import vbo as _vbo
from ...gl import materials as _materials
from ... import check_types as _check_types
from ... import config as _config
from ...geometry import point as _point
from ... import utils as _utils
from ... import ocp_ops as _ocp_ops
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...database.project_db import pjt_seal as _pjt_seal
    from .. import seal as _seal


Config = _config.Config.editor_pegboard


@capturable()
class Seal(_base_pegboard.BasePegboard):
    """
    Peg board view of a seal.

    It uses its own peg board position and angle. The mesh is built at once, by
    the seal's type category:

    * SWS: a mesh made for the part, pooled under the manufacturer and part number
           with a ``:pegboard`` suffix.
    * PLUG: a shared unit cylinder scaled to the part's diameter and length.
    * anything else: a shared unit box scaled to the part's size.

    When the part has a 3D model it is loaded afterwards and replaces that mesh.
    Visibility is driven only by ``is_visible_pegboard``; nothing here depends on
    whether the seal's housing is selected.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
    )

    db_obj: "_pjt_seal.PJTSeal"

    @_check_types.do
    def __init__(self, parent: "_seal.Seal", db_obj: "_pjt_seal.PJTSeal"):
        """
        Build the seal's mesh and material and start loading its model, if any.

        The position is always the seal's own ``position_pegboard``, whether it sits
        on a terminal, a cavity or a housing, as in the 3D view; a housing move
        updates that value. Y is honoured, not locked to 0.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.seal.Seal`

        :param db_obj: Project database row of the seal.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_seal.PJTSeal`
        """

        with parent.mainframe.editor_pegboard.context:
            self._part = db_obj.part

            model = self._part.model3d
            category = self._part.type.category

            if category == 'SWS':
                vbo_id = self._part.manufacturer.name
                vbo_id += ':' + self._part.part_number
                vbo_id += ':pegboard'
                length = self._part.length
                o_dia = self._part.o_dia
                scale = _point.Point(1.0, 1.0, 1.0)

                if vbo_id in _vbo.PooledVBOHandler:
                    vbo = _vbo.PooledVBOHandler(vbo_id)
                else:
                    i_dia = self._part.i_dia
                    vertices, faces = _ocp_ops.build_sws_seal_mesh(length, o_dia, i_dia)

                    packed, count = _utils.compute_normals(vertices, faces)
                    vertices = packed[:count * 3].reshape(-1, 3)

                    aabb1, aabb2 = _utils.compute_aabb(vertices)
                    obb = _utils.compute_obb(aabb1, aabb2)
                    aabb = np.array([aabb1.as_float, aabb2.as_float], dtype=np.float32)

                    vbo = _vbo.PooledVBOHandler(vbo_id, packed, count, aabb=aabb, obb=obb)

            elif category == 'PLUG':
                self._vbo_id = None
                vbo = _cylinder.create_vbo()
                length = self._part.length
                o_dia = self._part.o_dia
                scale = _point.Point(o_dia, o_dia, length)
            else:
                self._vbo_id = None
                vbo = _box.create_vbo()
                scale = _point.Point(self._part.width, self._part.height, self._part.length)

            material = _materials.Rubber(self._part.color.ui)
            angle = db_obj.angle_pegboard

            # Always this seal's OWN position_pegboard -- exactly the
            # same pattern objects_3d.seal.Seal.__init__ uses for
            # position3d (unconditionally db_obj.position3d, regardless
            # of whether it's seated on a terminal/cavity/housing). Y is
            # honored (not locked to 0 like a housing's own anchor).
            # Previously branched on db_obj.terminal/cavity/housing to
            # substitute that parent's own position_pegboard instead --
            # inconsistent with position3d's own pattern and with
            # PJTHousing._update_position_pegboard, which already
            # cascades this seal's own position_pegboard on every housing
            # move (see that method's own docstring) as if it were always
            # the authoritative value. Confirmed 2026-09-11 (Kevin).
            pegboard_position = db_obj.position_pegboard

            super().__init__(parent, db_obj, vbo, angle, pegboard_position, scale, material)

        if model is not None:
            model.load(self._part.manufacturer.name,
                       self._part.part_number, self._set_model)

        # Identity key for gl.canvas_pegboard's bundle-graph matching --
        # keyed by this seal's own peg-board point, not its 3D one (see
        # housing.py's own comment on why).
        self.point3d_id = db_obj.position_pegboard_id

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the seal is drawn smooth shaded.

        Falls back to the peg board editor's ``smooth_seals`` setting when the row has
        no value of its own.

        :returns: True for smooth shading.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_seals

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
