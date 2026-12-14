# © 2025-2026 Kevin G. Schlosser

"""Base classes and shared helpers for interactive editor handlers.
"""

from typing import TYPE_CHECKING

import math
import numpy as np

from ..geometry import point as _point
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..objects.objectsvar import base_var as _base_var
    from ..objects import ObjectBase as _ObjectBase
    from .. import ui as _ui
    from ..objects import housing as _housing
    from ..database.project_db import pjt_cavity as _pjt_cavity


class HandlerBase:
    """
    Base class for the 3D editor's interactive handlers.

    It captures the main frame, part id, 3D camera and project tables a handler
    works with, tracks the last captured position, and provides the helpers that
    align a newly placed accessory with the housing or cavity it is placed into.
    Public attributes:

    * ``mainframe``: The application's main frame.
    * ``part_id``: Database id of the selected part.
    * ``obj``: The object being placed, ``None`` until a subclass sets it.
    * ``is_active``: Starts ``False``.
    * ``camera``: The 3D editor's camera.
    * ``ptables``: The open project's tables.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", part_id: bytes | None):
        """
        Capture the state required for later interaction.

        :param mainframe: Main application frame that owns the editor and the project.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param part_id: Database id of the selected part.
        :type part_id: bytes | None
        """

        self.mainframe = mainframe
        self.part_id = part_id
        self.obj = None
        self.is_active = False
        self.camera = self.mainframe.editor3d.camera
        self.ptables = self.mainframe.project.ptables
        self._captured_position: _point.Point | None = None
        self._finalized = False

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_ObjectBase") -> "_base_var.BaseVar":
        """
        Get the view object a handler works on for a scene object.

        :param obj: The scene object.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`

        :returns: The object's 3D view object.
        :rtype: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`
        """

        return obj.obj3d

    @staticmethod
    @_check_types.do
    def obb_face_direction(
        current_obb: np.ndarray,
        local_obb: np.ndarray,
        face_idx: int
    ) -> np.ndarray | None:
        """
        Get the unit outward normal of one face of a rotated bounding box.

        Which corners belong to the face is decided by sorting the corners of the
        unrotated box (``local_obb``) along the face's axis; the face centroid is then
        taken from the same corners of the rotated box (``current_obb``).

        :param current_obb: The eight corners of the rotated box.
        :type current_obb: np.ndarray

        :param local_obb: The eight corners of the unrotated box, in the same order.
        :type local_obb: np.ndarray

        :param face_idx: Face index: ``face_idx // 2`` is the axis (x, y, z) and an
                         odd index selects the face on that axis' high side.
        :type face_idx: int

        :returns: The direction from the box centre to the face centroid, normalised,
                  or ``None`` for a degenerate box where the two coincide.
        :rtype: np.ndarray | None
        """

        center = current_obb.mean(axis=0)
        axis = face_idx // 2
        sign = face_idx % 2
        sorted_i = np.argsort(local_obb[:, axis])
        corner_i = sorted_i[4:] if sign else sorted_i[:4]
        fc = current_obb[corner_i].mean(axis=0) - center

        n = float(np.linalg.norm(fc))
        if n < 1e-8:
            return None

        return fc / n

    @staticmethod
    @_check_types.do
    def euler_from_matrix_continuous(rot_mat: np.ndarray,
                                     prev_euler_deg: tuple[float, float, float]) -> list[float]:
        """
        Convert a rotation matrix to YXZ Euler angles close to the previous angles.

        Each angle is shifted by whole turns until it is within 180 degrees of the
        matching previous angle, so it does not jump between -180 and +180.

        :param rot_mat: 3x3 rotation matrix.
        :type rot_mat: np.ndarray

        :param prev_euler_deg: Previous ``(x, y, z)`` angles in degrees.
        :type prev_euler_deg: tuple[float, float, float]

        :returns: The ``[x, y, z]`` angles in degrees.
        :rtype: list[float]
        """

        r = rot_mat
        pitch = math.degrees(math.asin(max(-1.0, min(1.0, float(-r[1][2])))))
        yaw = math.degrees(math.atan2(float(r[0][2]), float(r[2][2])))
        roll = math.degrees(math.atan2(float(r[1][0]), float(r[1][1])))
        result = [pitch, yaw, roll]

        for i in range(3):
            while result[i] - prev_euler_deg[i] > 180.0:
                result[i] -= 360.0

            while result[i] - prev_euler_deg[i] < -180.0:
                result[i] += 360.0

        return result

    @classmethod
    @_check_types.do
    def set_angle_from_housing(cls, acc_obj: "_ObjectBase", housing_obj: "_housing.Housing") -> bool:
        """
        Align an accessory's 3D angle with its housing's current world rotation.

        The housing's rotation is applied on top of the accessory's own angle (its
        baked model orientation), and the model's ``forward_up`` face indices give the
        forward and up directions of the result. Those are turned into Euler angles
        continuous with the old ones, while the angle's matrix and quaternion are set
        to the housing's.

        :param acc_obj: The accessory being placed.
        :type acc_obj: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param housing_obj: The housing it is placed on.
        :type housing_obj: :class:`~harness_designer.objects.housing.Housing`

        :returns: ``True`` when the angle was written, ``False`` when data is missing
                  (no part, model, bounding box or ``forward_up``) or the geometry is
                  degenerate.
        :rtype: bool
        """

        part = acc_obj.db_obj.part
        if part is None:
            return False

        model3d = part.model3d
        if model3d is None:
            return False

        local_obb = acc_obj.obj3d._vbo.local_obb  # NOQA
        if local_obb is None:
            return False

        fwd_face, up_face = model3d.forward_up
        if fwd_face == -1 or up_face == -1:
            return False

        q_h = housing_obj.db_obj.angle3d._q  # NOQA

        # Full world-space rotation: housing angle on top of the accessory's baked
        # model3d orientation (q_h ⊗ q_model3d), matching how pjt_housing tracks it.
        q_obj = acc_obj.obj3d.angle._q  # NOQA

        # = q_h ⊗ q_model3d
        q_obb = q_obj + q_h
        rotated = np.array([q_obb @ c for c in local_obb], dtype=np.float32)

        fwd = cls.obb_face_direction(rotated, local_obb, fwd_face)
        up = cls.obb_face_direction(rotated, local_obb, up_face)

        if fwd is None or up is None:
            return False

        right = np.cross(up, fwd)  # NOQA
        rn = float(np.linalg.norm(right))
        if rn < 1e-8:
            return False

        right /= rn
        up = np.cross(fwd, right)  # NOQA
        rot_mat = np.column_stack([right, up, fwd])

        obj_angle = acc_obj.obj3d.angle
        old_euler = obj_angle.as_euler_float
        new_euler = cls.euler_from_matrix_continuous(rot_mat, old_euler)

        with obj_angle:
            obj_angle.x = new_euler[0]
            obj_angle.y = new_euler[1]
            obj_angle.z = new_euler[2]
            obj_angle._matrix[:] = q_h.as_matrix  # NOQA

        obj_angle._q.w = q_h.w  # NOQA
        obj_angle._q.x = q_h.x  # NOQA
        obj_angle._q.y = q_h.y  # NOQA
        obj_angle._q.z = q_h.z  # NOQA

        obj_angle._process_callbacks()  # NOQA

        return True

    @classmethod
    @_check_types.do
    def set_angle_from_cavity(cls, acc_obj: "_ObjectBase", pjt_cavity: "_pjt_cavity.PJTCavity") -> bool:
        """
        Align an accessory's 3D angle with the cavity it is placed into.

        Works like :meth:`set_angle_from_housing` but uses the cavity's quaternion.

        The angle that ends up on the accessory is the cavity's own (that is the
        invariant a housing rotation keeps, see ``PJTHousing._update_angle3d``); the
        part's model only decides which Euler triple stands for it. When the model, its
        bounding box or its forward / up faces are not there yet (a part added before
        its model has loaded, or one that has not been oriented), or the geometry is
        degenerate, the angle is still copied from the cavity
        (:meth:`_mirror_cavity_angle`) instead of being left at zero: a terminal added
        into a cavity of a rotated housing would otherwise stand unrotated.

        :param acc_obj: The accessory being placed.
        :type acc_obj: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param pjt_cavity: Database row of the cavity.
        :type pjt_cavity: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`

        :returns: ``True`` when the angle was written, ``False`` only when the fallback
                  found no 3D object to write to.
        :rtype: bool
        """

        part = acc_obj.db_obj.part
        if part is None:
            return cls._mirror_cavity_angle(acc_obj, pjt_cavity)

        model3d = part.model3d
        if model3d is None:
            return cls._mirror_cavity_angle(acc_obj, pjt_cavity)

        local_obb = acc_obj.obj3d._vbo.local_obb  # NOQA
        if local_obb is None:
            return cls._mirror_cavity_angle(acc_obj, pjt_cavity)

        fwd_face, up_face = model3d.forward_up
        if fwd_face == -1 or up_face == -1:
            return cls._mirror_cavity_angle(acc_obj, pjt_cavity)

        q_c = pjt_cavity.angle3d._q  # NOQA
        q_obj = acc_obj.obj3d.angle._q  # NOQA
        q_obb = q_obj + q_c
        rotated = np.array([q_obb @ c for c in local_obb], dtype=np.float32)

        fwd = cls.obb_face_direction(rotated, local_obb, fwd_face)
        up = cls.obb_face_direction(rotated, local_obb, up_face)
        if fwd is None or up is None:
            return cls._mirror_cavity_angle(acc_obj, pjt_cavity)

        right = np.cross(up, fwd)  # NOQA
        rn = float(np.linalg.norm(right))
        if rn < 1e-8:
            return cls._mirror_cavity_angle(acc_obj, pjt_cavity)

        right /= rn
        up = np.cross(fwd, right)  # NOQA
        rot_mat = np.column_stack([right, up, fwd])

        obj_angle = acc_obj.obj3d.angle
        old_euler = obj_angle.as_euler_float
        new_euler = cls.euler_from_matrix_continuous(rot_mat, old_euler)

        with obj_angle:
            obj_angle.x = new_euler[0]
            obj_angle.y = new_euler[1]
            obj_angle.z = new_euler[2]
            obj_angle._matrix[:] = q_c.as_matrix  # NOQA

        obj_angle._q.w = q_c.w  # NOQA
        obj_angle._q.x = q_c.x  # NOQA
        obj_angle._q.y = q_c.y  # NOQA
        obj_angle._q.z = q_c.z  # NOQA
        obj_angle._process_callbacks()  # NOQA

        return True

    @classmethod
    @_check_types.do
    def _mirror_cavity_angle(cls, acc_obj: "_ObjectBase", pjt_cavity: "_pjt_cavity.PJTCavity") -> bool:
        """
        Give an object exactly the angle of a cavity.

        Copies the cavity's Euler angles, matrix and quaternion without looking at the
        object's model, which is what a housing rotation does to the terminals and
        seals in its cavities.

        :param acc_obj: The object to rotate.
        :type acc_obj: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param pjt_cavity: Database row of the cavity.
        :type pjt_cavity: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`

        :returns: ``True`` when the angle was written, ``False`` when the object has no
                  3D object yet.
        :rtype: bool
        """

        obj3d = acc_obj.obj3d
        if obj3d is None:
            return False

        cav_angle = pjt_cavity.angle3d
        q_c = cav_angle._q  # NOQA
        euler = cav_angle.as_euler_float

        obj_angle = obj3d.angle
        with obj_angle:
            obj_angle.x = euler[0]
            obj_angle.y = euler[1]
            obj_angle.z = euler[2]
            obj_angle._matrix[:] = q_c.as_matrix  # NOQA

        obj_angle._q.w = q_c.w  # NOQA
        obj_angle._q.x = q_c.x  # NOQA
        obj_angle._q.y = q_c.y  # NOQA
        obj_angle._q.z = q_c.z  # NOQA
        obj_angle._process_callbacks()  # NOQA

        return True

    @staticmethod
    @_check_types.do
    def reset_angle(acc_obj: "_ObjectBase") -> None:
        """
        Reset an object's 3D angle to the identity rotation (0, 0, 0).

        :param acc_obj: The object to reset.
        :type acc_obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        obj_angle = acc_obj.obj3d.angle

        with obj_angle:
            obj_angle.x = 0.0
            obj_angle.y = 0.0
            obj_angle.z = 0.0
            obj_angle._matrix[:] = np.eye(3, dtype=np.float32)  # NOQA

        obj_angle._q.w = 1.0  # NOQA
        obj_angle._q.x = 0.0  # NOQA
        obj_angle._q.y = 0.0  # NOQA
        obj_angle._q.z = 0.0  # NOQA

        obj_angle._process_callbacks()  # NOQA

    @_check_types.do
    def capture_position(self, position: _point.Point) -> None:
        """
        Store the latest captured position for later use by the handler.

        :param position: Position to keep.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        self._captured_position = position

    @_check_types.do
    def release_capture(self) -> None:
        """
        Place the object at the captured position.

        Subclasses must override this; the base class does not implement it.

        :raises NotImplementedError: Always, in the base class.
        """

        raise NotImplementedError

    @_check_types.do
    def ignore_next_input(self) -> None:
        """
        Drop the captured position, if there is one.
        """

        self._captured_position = None

    @_check_types.do
    def hover(self, mouse_pos: _point.Point) -> None:
        """
        Update the preview or highlight for a mouse position.

        Does nothing here; subclasses override it when they have a preview.

        :param mouse_pos: Mouse position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        pass

    @_check_types.do
    def cancel(self) -> None:
        """
        Cancel the operation by deleting the object being placed (``obj``).
        """

        self.obj.delete()

    @_check_types.do
    def finalize_at_last_point(self) -> None:
        """
        End the operation at the last confirmed point (the right-click hook).

        A not yet committed in-progress preview is to be discarded. Does nothing here:
        it only matters to handlers that place with several clicks and commit as they
        go.
        """

        pass

    @property
    @_check_types.do
    def is_finalized(self) -> bool:
        """
        Whether the handler has completed all of its work.

        :returns: ``True`` when the handler has finished.
        :rtype: bool
        """

        return self._finalized
