# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a placed note.
"""

from typing import TYPE_CHECKING

from . import ObjectBase as _ObjectBase
from .objects_schematic import note as _note_schematic
from .objects_3d import note as _note_3d
from .objects_pegboard import note as _note_pegboard
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_note as _pjt_note


class Note(_ObjectBase):
    """
    A placed note and its editor views.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The note's project database row.
    """

    objschematic: _note_schematic.Note = None
    obj3d: _note_3d.Note = None
    objpegboard: _note_pegboard.Note = None
    db_obj: "_pjt_note.PJTNote" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_note.PJTNote", project_load: bool = False):
        """
        Build the views of a note and put it on the canvases.

        Unless the note's angle is locked, camera tracking is started last. It
        has to wait until ``obj3d`` is assigned and the note is registered on every
        canvas: the tracking setup registers ``self.obj3d`` with the canvas, so
        starting it from inside the 3D view's own constructor crashes.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The note's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_note.PJTNote`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _note_3d.Note(self, db_obj)
        self.objpegboard = _note_pegboard.Note(self, db_obj)
        self.objschematic = _note_schematic.Note(self, db_obj)

        self.mainframe.add_object(self)

        # Deferred until this facade is fully wired up (obj3d assigned,
        # registered on every canvas above) -- see objects_3d.note.
        # Note.__init__'s own comment for why starting this any earlier
        # (from inside that constructor call) crashes: enable_camera_
        # tracking's own refresh_canvas_registration() needs self.obj3d
        # to already be this exact, real instance, not the class-level
        # None default a not-yet-returned constructor call still leaves
        # it at.
        if not db_obj.angle3d_lock:
            self.obj3d._start_camera_tracking()  # NOQA

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the note's views, its registry entry and its database row.
        """

        super().delete()
        self.mainframe.project.delete_note(self.db_obj.db_id)
        self.db_obj.delete()

    @property
    @_check_types.do
    def is_angle_locked(self) -> bool:
        """
        Whether the note's 3D angle is locked.

        An unlocked note keeps turning to face the 3D camera. This asks
        :attr:`obj3d`: the 3D view is the only one with a camera to face, the
        schematic and peg board are locked top down projections.

        :returns: ``True`` when the angle is user locked.
        :rtype: bool
        """

        return self.obj3d.is_angle_locked

    @_check_types.do
    def lock_angle(self) -> None:
        """
        Lock the note at its current angle and stop following the camera.

        The current camera facing angle becomes the real, persisted one, see
        ``objects_3d.note.Note.lock_angle``.
        """

        self.obj3d.lock_angle()

    @_check_types.do
    def unlock_angle(self) -> None:
        """
        Clear the angle lock and follow the camera again.

        See ``objects_3d.note.Note.unlock_angle``.
        """

        self.obj3d.unlock_angle()
