# © 2025-2026 Kevin G. Schlosser

"""
The 3D angle lock flag of a project row and its checkbox control.

Defines :class:`Angle3DLockMixin` and :class:`Angle3DLockControl`.
"""

from typing import TYPE_CHECKING

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ....ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets


class Angle3DLockMixin(BaseMixin):
    """
    Whether an object's own ``angle3d`` is user locked or live computed.

    Currently only meaningful for
    :class:`~harness_designer.database.project_db.pjt_note.PJTNote`: an unlocked
    note continuously re-faces the 3D camera (see the camera follow batch update
    in ``objects.objects_3d.note``), while a locked one keeps whatever angle it
    was locked at, the same as any ordinary rotatable object. It is stored as an
    int column (0/1) and exposed as a bool, the same shape as
    :class:`~harness_designer.database.project_db.mixins.visible3d.Visible3DMixin`.
    """

    _stored_angle3d_lock: bool | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def angle3d_lock(self) -> bool:
        """
        Whether this object's own ``angle3d`` is locked, cached after first read.

        :returns: The stored flag, ``None`` when the row cannot be found.
        :rtype: bool
        """

        if self._stored_angle3d_lock is DefaultStoredValue:
            _rows = self._table.select('angle3d_lock', id=self._db_id)
            self._stored_angle3d_lock = bool(_rows[0][0]) if _rows else None

        return self._stored_angle3d_lock

    @angle3d_lock.setter
    @_check_types.do
    def angle3d_lock(self, value: bool) -> None:
        """
        Set whether this object's own ``angle3d`` is locked.

        :param value: The new flag.
        :type value: bool
        """

        self._stored_angle3d_lock = value

        self._table.update(self._db_id, angle3d_lock=int(value))
        self._populate('angle3d_lock')


class Angle3DLockControl(_prop_ctrls.BoolProperty):
    """
    Checkbox for :attr:`Angle3DLockMixin.angle3d_lock`.

    Checking it freezes the object's current (possibly still camera following)
    angle as its new locked value, see ``objects.objects_3d.note.Note.lock_angle``.
    It is not just a blind flag flip, because a still tracking note's own
    ``angle3d`` column can be stale: every camera follow update while unlocked
    lands on the object's own live ``Text``, never on the database row (see the
    docstring of ``shapes.text.Text.enable_camera_tracking``). So the control
    delegates to the real object (``db_obj.get_object()``) rather than writing
    ``angle3d_lock`` directly; the freeze and resume tracking behaviour lives on
    the object and rendering layer, not here.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Lock Angle" checkbox and connect its change signal.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Angle3DLockMixin | None = None

        super().__init__(parent, 'Lock Angle')

        self.propertyChanged.connect(self._on_lock_changed)

    @_check_types.do
    def _on_lock_changed(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Lock or unlock the angle when the checkbox changes.

        The live object's ``lock_angle`` / ``unlock_angle`` is called. When there is
        no live object, or it has no such methods, only the plain flag is set so the
        checkbox still does something sensible.

        :param evt: Property event carrying the new checkbox value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()

        obj = self.db_obj.get_object()
        if obj is not None and hasattr(obj, 'lock_angle') and hasattr(obj, 'unlock_angle'):
            if value:
                obj.lock_angle()
            else:
                obj.unlock_angle()
        else:
            # No live object to delegate to (or a future db_obj type
            # that never grew lock_angle/unlock_angle) -- fall back to
            # the plain flag so the checkbox still does *something*
            # sensible.
            self.db_obj.angle3d_lock = value

    @_check_types.do
    def set_obj(self, db_obj: Angle3DLockMixin | None) -> None:
        """
        Show the lock flag of an object.

        The checkbox is disabled when there is no object.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`Angle3DLockMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.SetValue(False)
            self.setEnabled(False)
        else:
            self.SetValue(db_obj.angle3d_lock)
            self.setEnabled(True)
