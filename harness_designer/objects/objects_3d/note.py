# © 2025-2026 Kevin G. Schlosser

"""
The 3D view of a note and its context menu.
"""

from typing import TYPE_CHECKING, Union as _Union, Any

from PySide6 import QtWidgets
from PySide6 import QtCore

from ...geometry import point as _point
from ...ui.widgets import context_menus as _context_menus
from . import base_3d as _base_3d
from . import menu_ops as _menu_ops
from ...gl.canvas_base import interaction as _interaction
from ...gl import materials as _materials
from ...shapes import text as _text
from ... import check_types as _check_types
from ... import config as _config
from ... import ocp_ops as _ocp_ops


if TYPE_CHECKING:
    from ...ui.editor_3d import editor_3d as _editor_3d
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_note as _pjt_note
    from .. import note as _note
    from ... import ui as _ui


Config = _config.Config.editor_3d


class Note(_base_3d.Base3D):
    """
    The 3D view of a note: a text label placed in the scene.

    The only visible content is the :class:`~harness_designer.shapes.text.Text`
    label the view owns, held in ``_vbo`` (narrower than the base class's vertex
    buffer type; there is never a real mesh). A note belongs to exactly one view,
    so for a note that was not placed in the 3D editor this is an inert
    placeholder with no geometry.

    Unless its angle is locked, a note keeps turning to face the camera. The text,
    size, style and alignment are columns shared by every view.
    """

    parent: "_note.Note" = None
    db_obj: "_pjt_note.PJTNote" = None

    # Narrower than BaseVar's own generic `_vbo.VBOHandlerBase | None`
    # -- this object's only visible content is the Text label it owns
    # (see __init__), never a real mesh VBO.
    _vbo: _text.Text | None = None

    @_check_types.do
    def __init__(self, parent: "_note.Note", db_obj: "_pjt_note.PJTNote"):
        """
        Build the note's label, or an inert placeholder.

        A placeholder is built when the row has no ``position3d_id``, and the label is
        rebuilt whenever the text, size, alignment or style columns change.

        :param parent: The note wrapper object this view belongs to.
        :type parent: :class:`~harness_designer.objects.note.Note`

        :param db_obj: The note's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_note.PJTNote`
        """

        self.db_obj = db_obj

        with parent.mainframe.editor3d.context:
            # A note belongs to exactly one view -- point3d_id is only
            # ever set if this note was actually placed/configured for
            # the 3D view (see PJTNotesTable.insert()'s own docstring;
            # PJTNote.position3d_id never lazily creates one just
            # because it's read). Nothing real to build otherwise --
            # construct as a fully inert placeholder (None straight
            # through, matching a vbo-less object with no position/
            # angle/scale/material at all) and mark it not-visible so
            # render() skips it. Sets the in-memory flag directly (NOT
            # the ``is_visible`` property) purely to avoid a pointless
            # DB write for a placeholder that's never read again --
            # is_visible3d is this view's own real, independent column
            # (see PJTNote's own class docstring).
            if db_obj.position3d_id is None:
                super().__init__(parent, db_obj, None, None, None, None, None)
                self._is_visible = False
                return

            angle = db_obj.angle3d
            position = db_obj.position3d
            color = db_obj.color.ui
            scale = _point.Point(1.0, 1.0, 1.0)
            material = _materials.Plastic(color)

            # No vbo of its own (None) -- this object's only visible
            # content is the Text label it owns, built/positioned below.

            vbo = self._build_label()

            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

        # notes/size/h_align/style are shared by every view (see
        # pjt_note.PJTNotesTable.insert()'s own docstring) -- rebuild
        # this label whenever any of them changes, regardless of which
        # view's own set_text/set_size/set_style/set_alignment actually
        # wrote it.
        db_obj.bind(self._on_label_changed, 'notes')
        db_obj.bind(self._on_label_changed, 'size')
        db_obj.bind(self._on_label_changed, 'h_align')
        db_obj.bind(self._on_label_changed, 'style')

        # Camera tracking is NOT started here, even for an unlocked note
        # -- see objects.note.Note.__init__, which starts it right after
        # this constructor returns instead. enable_camera_tracking's own
        # refresh_canvas_registration() reads self.parent.obj3d.aabb
        # (via CanvasBase.add_object), but self.parent.obj3d is only
        # ever assigned once THIS __init__ call returns -- starting
        # tracking from in here would read that attribute while it's
        # still None, straight from the object's own constructor.

    @_check_types.do
    def _delete(self) -> None:
        """
        Release the label's camera tracking row, then do the base teardown.

        ``_CameraTrackingArena.update`` would only notice that the note is gone the
        next time the camera moves (it prunes dead owners lazily, see its own
        docstring), which is harmless but holds the row longer than needed.
        """

        if self._vbo is not None and self._vbo._tracking_angle is not None:  # NOQA
            self._vbo.disable_camera_tracking(self)

        super()._delete()

    @_check_types.do
    def _on_label_changed(self, *_: tuple[Any], **__: dict[str, Any]) -> None:
        """
        Rebuild the label after one of its database columns changed.

        :param _: Positional arguments of the database callback, which are ignored.
        :type _: tuple[Any]

        :param __: Keyword arguments of the database callback, which are ignored.
        :type __: dict[str, Any]
        """

        with self.editor3d.context:
            self._rebuild()

        self.editor3d.Refresh()

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the note is drawn with smooth shading.

        :returns: The row's own setting, or the editor's ``smooth_notes`` default when
                  the row has none.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_notes

        return smooth

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        """
        Store the smoothing setting on the view and on the database row.

        :param value: ``True`` or ``False``, or ``None`` to follow the editor's
                      default.
        :type value: bool | None
        """

        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass

    @_check_types.do
    def _build_label(self) -> _text.Text:
        """
        Build the text label from the row's current values.

        One behaviour change from the old ``create()`` / ``create_vbo()`` API: every
        glyph is pre-extruded at a fixed 1.0 world unit (see ``build_chars()`` in
        ``shapes/text.py``), not the old ``depth=0.25``, so notes render thicker than
        they used to. A real per-instance depth setting would need a change to
        ``shapes/text.py`` itself.

        ``h_align`` is passed straight through to ``Text``, which aligns each line
        left, centre or right on its own (it only shows when the note has more than
        one line). ``center_anchor=True`` makes the note's stored position (what a
        drag actually moves) the centre of the label, not its bottom left corner, which
        is what a mouse dragging it expects to be holding, however long the text is.

        :returns: A new label.
        :rtype: :class:`~harness_designer.shapes.text.Text`
        """

        return _text.Text(
            self.db_obj.notes, self.db_obj.size,
            _ocp_ops.FontStyle(self.db_obj.style),
            _ocp_ops.TextAlign(self.db_obj.h_align),
            center_anchor=True)

    @property
    @_check_types.do
    def is_angle_locked(self) -> bool:
        """
        Whether the note's angle is locked by the user.

        An unlocked note keeps re-facing the camera; see :meth:`lock_angle` and
        :meth:`unlock_angle`.

        :returns: The row's ``angle3d_lock`` value.
        :rtype: bool
        """

        return self.db_obj.angle3d_lock

    @_check_types.do
    def refresh_canvas_registration(self) -> None:
        """
        Register the note with the 3D canvas again after its boxes were replaced.

        This is a duck-typed hook, called by ``shapes.text.Text``'s
        ``enable_camera_tracking`` / ``disable_camera_tracking`` (and the growth fixup
        of ``_CameraTrackingArena``) right after one of them assigns a new array to the
        note's ``_obb`` / ``_aabb``. ``CanvasBase.add_object`` captures a live
        reference to whichever array those attributes point to exactly once, when the
        note is added to the scene, and never reads them again, so any later change of
        identity needs this or the canvas's culling data goes stale.

        ``remove_object`` and ``add_object`` are each a linear scan over the canvas's
        object list and neither triggers a repaint. That cost is acceptable because
        this only runs at the rare, user triggered lock / unlock points (or an
        occasional arena growth), never on the frequent camera move update.
        """

        self.editor3d.editor.remove_object(self.parent)
        self.editor3d.editor.add_object(self.parent)

    @_check_types.do
    def _start_camera_tracking(self) -> None:
        """
        Begin, or resume, turning the note to face the camera.

        Called by the note wrapper's ``__init__`` for a note that starts out unlocked
        (not from this class's own ``__init__``, where the wrapper has no ``obj3d``
        yet), by :meth:`unlock_angle`, and by :meth:`_rebuild` for a label rebuilt
        while it was tracking. Does nothing for a placeholder note.
        """

        if self._vbo is None:
            return

        self._vbo.enable_camera_tracking(self)

    @_check_types.do
    def lock_angle(self) -> None:
        """
        Keep the note at its current camera facing angle.

        The angle being tracked is saved as the row's ``angle3d``, tracking stops and
        the lock is set.

        Called from the Angle lock checkbox in the property panel (through the
        wrapper's own :meth:`~harness_designer.objects.note.Note.lock_angle`) and when
        a rotation ring session comes up for the note. ``RotationRings`` is duck-typed
        on this method plus :attr:`is_angle_locked` and :meth:`unlock_angle`, so it
        does not need to know that notes exist.
        """

        if self._vbo is not None and self._vbo._tracking_angle is not None:  # NOQA
            tracked = self._vbo._tracking_angle  # NOQA
            angle = self.db_obj.angle3d
            angle.x = tracked.x
            angle.y = tracked.y
            angle.z = tracked.z

            self._vbo.disable_camera_tracking(self)

        self.db_obj.angle3d_lock = True

    @_check_types.do
    def unlock_angle(self) -> None:
        """
        Clear the angle lock and resume facing the camera.

        See :meth:`lock_angle` for who calls this.
        """

        self.db_obj.angle3d_lock = False
        self._start_camera_tracking()

    @_check_types.do
    def _rebuild(self) -> None:
        """
        Rebuild the label from the row and work out its OBB and AABB again.

        A label that is tracking the camera gives up its arena row first and the new
        label claims one (the free list hands back the row just released, since
        nothing else runs in between) rather than carrying the old registration over:
        the row's local OBB and AABB are keyed to the old glyph layout, which is
        exactly what is changing.
        """

        was_tracking = self._vbo is not None and self._vbo._tracking_angle is not None  # NOQA
        if was_tracking:
            self._vbo.disable_camera_tracking(self)

        self._vbo = self._build_label()
        self._compute_obb()
        self._compute_aabb()

        if was_tracking:
            self._start_camera_tracking()

    @_check_types.do
    def set_size(self, size: int) -> None:
        """
        Set the note's font size, which is shared by every view.

        The labels are rebuilt through the callbacks bound in each view's
        ``__init__``, not just this one.

        :param size: New font size.
        :type size: int
        """

        self.db_obj.size = size

    @_check_types.do
    def set_style(self, style: int) -> None:
        """
        Set the note's font style, which is shared by every view.

        See :meth:`set_size`.

        :param style: Value of an :class:`~harness_designer.ocp_ops.FontStyle` member.
        :type style: int
        """

        self.db_obj.style = style

    @_check_types.do
    def set_alignment(self, alignment: int) -> None:
        """
        Set the note's horizontal alignment, which is shared by every view.

        See :meth:`set_size`.

        :param alignment: Value of a :class:`~harness_designer.ocp_ops.TextAlign`
                          member.
        :type alignment: int
        """

        self.db_obj.h_align = alignment

    @_check_types.do
    def set_text(self, text: str) -> None:
        """
        Set the note's text, which is shared by every view.

        See :meth:`set_size`.

        :param text: New text; it may hold more than one line.
        :type text: str
        """

        self.db_obj.notes = text

    @classmethod
    @_check_types.do
    def start_add(cls, mainframe: "_ui.MainFrame") -> _Union["_note.Note", None]:
        """
        Ask for the text and formatting of a new note and arm its placement.

        The dialog is always shown (unlike a part search there is no preselected value
        to use). The note is created in the 3D view only, at a placeholder position,
        shown in the preview material, and a single click places it (see
        ``add_handlers.editor_3d.note.Note``).

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :returns: The new note wrapper object.
        :rtype: :class:`~harness_designer.objects.note.Note` | None
        """

        from ...ui.dialogs import add_note as _add_note
        from ...gl import materials as _materials_local
        from ... import color as _color

        dlg = _add_note.AddNoteDialog(mainframe)
        dlg.exec()
        note, align, style, color_id, size = dlg.GetValue()
        dlg.deleteLater()

        ptables = mainframe.project.ptables
        position = ptables.pjt_points3d_table.insert(0.0, 0.0, 0.0)

        # Placed via the 3D editor -- this note belongs to the 3D view
        # only (point2d_id/point_pegboard_id both left None; see
        # PJTNotesTable.insert()'s own docstring).
        db_obj = ptables.pjt_notes_table.insert(
            position.db_id, None, None, note, size, align, style,
            color_id=color_id)

        from .. import note as _note_facade

        facade = _note_facade.Note(mainframe, db_obj)

        preview_material = _materials_local.Plastic(
            _color.Color(*_config.Config.colors.add_object.preview_color))
        facade.identify(preview_material)

        canvas = mainframe.editor3d.editor

        from ...add_handlers.editor_3d import note as _add_note_handler

        handler = _add_note_handler.Note(canvas, facade)
        facade.obj3d._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.obj3d

        return facade

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Route a mouse event to the placement session or to the base handling.

        While a session armed by :meth:`start_add` is active the event goes to it, and
        the session is dropped once it has finished. Otherwise the generic drag and
        rotation handling of
        :class:`~harness_designer.objects.objects_3d.base_3d.Base3D` applies.

        Locking the note when its rotation rings come up (so it is not turned from a
        still camera following angle), and undoing that lock if the rings close without
        the angle having changed, both happen generically in
        ``RotationRings.__init__`` and ``delete``, through the wrapper's
        ``is_angle_locked``, ``lock_angle`` and ``unlock_angle``. Nothing extra is
        needed here.

        :param last_pos: Mouse position at the previous event.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Mouse position of this event.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse moved since the button went down.
        :type had_motion: bool

        :param interaction_type: Which mouse event this is.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Wrapper object under the mouse, or ``None``.
        :type clicked_object: :class:`~harness_designer.objects.ObjectBase` | None

        :returns: ``True`` when the event was consumed.
        :rtype: bool
        """

        from ...add_handlers.editor_3d import note as _add_note_handler  # NOQA -- avoid a cycle at import time

        if isinstance(self._active_handler, _add_note_handler.Note):
            # A local reference, not another read of self._active_handler
            # below -- a CANCEL can delete this object's own facade,
            # whose generic delete() sees self._active_handler is this
            # same handler and clears it right there, before this call
            # even returns (see objects_3d.wire.Wire.handle_interaction).
            handler = self._active_handler
            handled = handler(
                last_pos, current_pos, had_motion, interaction_type, clicked_object)

            if handler.is_finished and self._active_handler is handler:
                self._active_handler = None

            return handled

        return super().handle_interaction(
            last_pos, current_pos, had_motion, interaction_type, clicked_object)

    @_check_types.do
    def get_context_menu(self) -> "NoteMenu":
        """
        Build the right click menu for this note.

        :returns: A new menu bound to this view.
        :rtype: :class:`NoteMenu`
        """

        return NoteMenu(self.mainframe.editor3d.editor, self)


class NoteMenu(QtWidgets.QMenu):
    """
    The right click menu of a note in the 3D editor.

    Offers the rotate and mirror submenus, then Set Text, Clone, Delete and
    Properties.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", selected: "Note"):
        """
        Build the menu entries.

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param selected: The note view the menu was opened on.
        :type selected: :class:`Note`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        rotate_menu = _context_menus.Rotate3DMenu(canvas, selected.parent)
        self.addMenu(rotate_menu)

        mirror_menu = _context_menus.Mirror3DMenu(canvas, selected.parent)
        self.addMenu(mirror_menu)

        action = self.addAction('Set Text')
        action.triggered.connect(self.on_set_text)

        self.addSeparator()

        action = self.addAction('Clone')
        action.triggered.connect(self.on_clone)

        self.addSeparator()
        action = self.addAction('Delete')
        action.triggered.connect(self.on_delete)

        self.addSeparator()
        action = self.addAction('Properties')
        action.triggered.connect(self.on_properties)

    @_check_types.do
    def on_set_text(self) -> None:
        """
        Ask for new note text and store it.

        The input dialog is opened after the menu has closed.
        """

        @_check_types.do
        def _do() -> None:
            """
            Show the text input dialog and apply a changed, non-empty answer.
            """

            mainframe = self.selected.mainframe
            current = self.selected.db_obj.notes

            text, ok = QtWidgets.QInputDialog.getMultiLineText(
                mainframe, 'Set Text', 'Note:', current)

            if not ok or not text or text == current:
                return

            self.selected.set_text(text)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_clone(self) -> None:
        """
        Arm clone mode using this note as the template.
        """

        _menu_ops.clone_object(self.selected)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this note from the project.
        """

        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Open the properties dialog for this note.
        """

        _menu_ops.show_properties(self.selected)
