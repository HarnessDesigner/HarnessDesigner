# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a text note.
"""

from typing import TYPE_CHECKING, Any, Union as _Union

from PySide6 import QtCore, QtGui, QtWidgets

from ...geometry import point as _point
from . import base_schematic as _base_schematic
from . import electrical_shape as _shape_view
from ...gl import materials as _materials
from ...shapes import text as _text
from ... import check_types as _check_types
from ... import plugins as _plugins
from ...gl.canvas_base import interaction as _interaction
from ...handlers import electrical_delete as _delete
from ... import bounds as _bounds
from ... import config as _config
from ... import ocp_ops as _ocp_ops


if TYPE_CHECKING:
    from ... import objects as _objects
    from ...ui.editor_schematic import editor_schematic as _editor_schematic
    from ...gl import shaders as _shaders
    from ...database.project_db import pjt_note as _pjt_note
    from .. import note as _note


Config = _config.Config.editor_schematic


class Note(_base_schematic.BaseSchematic):
    """
    Schematic view of a note, a text label.

    It works like the 3D and peg board notes: a
    :class:`~harness_designer.shapes.text.Text` is the object's ``_vbo``, so the
    generic ``BaseVar`` pipeline does the drawing and the bounding boxes. It uses
    the schematic's own ``position2d`` and ``angle2d`` columns and the fixed
    ``shapes.text.TOP_DOWN_TILT``. The text, ``size``, ``h_align`` and ``style``
    are shared by every view, and the binds made in :meth:`__init__` keep this view
    in step with changes made from any other.

    A note belongs to exactly one view. One that was never placed in the schematic
    is an inert, invisible placeholder here.
    """

    # the Delete key removes it
    deletable = True

    _parent: "_note.Note" = None
    db_obj: "_pjt_note.PJTNote"
    _bounds_tag = _bounds.TAG_OBSTACLE

    # Narrower than BaseVar's own generic `_vbo.VBOHandlerBase | None`
    # -- this object's only visible content is the Text label it owns
    # (see __init__), never a real mesh VBO.
    _vbo: _text.Text | None = None

    @_check_types.do
    def __init__(self, parent: "_note.Note", db_obj: "_pjt_note.PJTNote"):
        """
        Build the label, or an inert placeholder when the note is not placed here.

        ``position2d_id`` is only set when the note was placed in the schematic, and it
        is never created lazily by a read. Without it the object has no mesh, position,
        angle, scale or material, and is marked not visible by setting the in memory
        flag directly, which avoids a pointless database write of the view's own
        ``is_visible2d``.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.note.Note`

        :param db_obj: Project database row of the note.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_note.PJTNote`
        """

        self.db_obj = db_obj

        with parent.mainframe.editor2d.context:
            # A note belongs to exactly one view -- point2d_id is only
            # ever set if this note was actually placed/configured for
            # the 2D view (see PJTNotesTable.insert()'s own docstring;
            # PJTNote.position2d_id never lazily creates one just
            # because it's read). Nothing real to build otherwise --
            # construct as a fully inert placeholder (None straight
            # through, matching a vbo-less object with no position/
            # angle/scale/material at all) and mark it not-visible so
            # render() skips it. Sets the in-memory flag directly (NOT
            # the ``is_visible`` property) purely to avoid a pointless
            # DB write for a placeholder that's never read again --
            # is_visible2d is this view's own real, independent column
            # (see PJTNote's own class docstring).
            if db_obj.position2d_id is None:
                super().__init__(parent, db_obj, None, None, None, None, None)
                self._is_visible = False
                return

            angle = db_obj.angle2d
            position = db_obj.position2d
            color = db_obj.color.ui
            scale = _point.Point(1.0, 1.0, 1.0)
            material = _materials.Plastic(color)

            # No vbo of its own (None) -- this object's only visible
            # content is the Text label it owns, built/positioned below.
            vbo = self._build_label()

            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

        # notes/size/h_align/style are shared by every view -- rebuild
        # this label whenever any of them changes, regardless of which
        # view's own set_text/set_size/set_style/set_alignment actually
        # wrote it.
        for tag in ('notes', 'size', 'h_align', 'style'):
            db_obj.bind(self._on_label_changed, tag)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the text, lightened where it lies on dark boxes.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        housing_id = self._housing_under()

        if housing_id is None or not self.is_visible or self._vbo is None:
            super().render(shaders)
            return

        self._aabb_manager.mark_visible(self._aabb_index)
        self._obb_manager.mark_visible(self._obb_index)

        source = self.db_obj.color.ui

        if self._is_selected:
            source = self._selected_color

        color = (*(float(value) for value in source.rgba_scalar[:3]), 1.0)

        with shaders.ink:
            _shape_view.set_ink(shaders, housing_id, color)
            self._render_geometry(shaders.ink)

    @_check_types.do
    def _housing_under(self) -> bytes | None:
        """
        The housing the middle of the text lies on.

        :returns: Its row id, or ``None``.
        :rtype: bytes | None
        """

        if self._position is None:
            return None

        min_x, min_z, max_x, max_z = self.get_bounds()
        x, z = (min_x + max_x) / 2.0, (min_z + max_z) / 2.0

        for housing in tuple(self.mainframe.project.housings):
            view = housing.objschematic

            if view is None:
                continue

            low_x, low_z, high_x, high_z = view.get_bounds()

            if low_x <= x <= high_x and low_z <= z <= high_z:
                return housing.db_obj.db_id

        return None

    @_check_types.do
    def handle_interaction(self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
                           interaction_type: _interaction.MouseInteraction,
                           clicked_object: _Union["_objects.ObjectBase", None]) -> bool:
        """
        Show the menu on a right click of the selected text; the canvas asks for the
        others itself.

        :param last_pos: Where the pointer was.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Where the pointer is.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the pointer moved while the button was held.
        :type had_motion: bool

        :param interaction_type: What the mouse did.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: What is under the pointer.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: Whether the event was used.
        :rtype: bool
        """

        if (self._active_handler is None and clicked_object is self.parent and not had_motion and
                interaction_type is _interaction.MouseInteraction.RIGHT_UP and
                self.mainframe.get_selected() is self.parent):
            QtCore.QTimer.singleShot(0, self._show_menu)
            return True

        return super().handle_interaction(last_pos, current_pos, had_motion, interaction_type, clicked_object)

    @_check_types.do
    def _show_menu(self) -> None:
        """
        Show the menu at the pointer.
        """

        menu = self.get_context_menu()
        self.mainframe.plugin_host.extend_context_menu(menu, self.parent, _plugins.VIEW_SCHEMATIC)
        menu.exec(QtGui.QCursor.pos())

    @_check_types.do
    def get_context_menu(self) -> "NoteMenu":
        """
        Build the right click menu.

        :returns: The menu.
        :rtype: :class:`NoteMenu`
        """

        return NoteMenu(self.editor2d.editor, self)

    @_check_types.do
    def _on_label_changed(self, *_: tuple[Any], **__: dict[str, Any]) -> None:
        """
        Rebuild the label and redraw after a text or style field changed.

        :param _: Ignored callback arguments.
        :type _: tuple

        :param __: Ignored callback keyword arguments.
        :type __: dict
        """

        with self.editor2d.context:
            self._rebuild()
        self.editor2d.Refresh()

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the text is drawn with smooth shading.

        :returns: The row's setting, or the configured default for notes when it has
                  none.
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
        Set the smooth shading flag and save it to the database row if it can be.

        :param value: True for smooth shading, None for the configured default.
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
        Build the text mesh from the note's current database fields.

        The depth is a fixed 1.0 unit, as in the 3D note. ``h_align`` is handled per
        line by ``Text`` (it only matters with more than one line). The label is center
        anchored so the stored position, which a drag moves, is the middle of the text
        whatever its length.

        :returns: A new text.
        :rtype: :class:`~harness_designer.shapes.text.Text`
        """

        return _text.Text(
            self.db_obj.notes, self.db_obj.size,
            _ocp_ops.FontStyle(self.db_obj.style),
            _ocp_ops.TextAlign(self.db_obj.h_align),
            local_tilt=_text.TOP_DOWN_TILT, center_anchor=True)

    @_check_types.do
    def _rebuild(self) -> None:
        """
        Rebuild the label and recompute its bounding boxes.
        """

        self._vbo = self._build_label()
        self._compute_obb()
        self._compute_aabb()

    @_check_types.do
    def set_size(self, size: int) -> None:
        """
        Set the note's font size, which every view shares.

        The label is rebuilt by the callback bound in :meth:`__init__`.

        :param size: Font size.
        :type size: int
        """

        self.db_obj.size = size

    @_check_types.do
    def set_style(self, style: int) -> None:
        """
        Set the note's font style, which every view shares.

        :param style: Value of a font style enum member.
        :type style: int
        """

        self.db_obj.style = style

    @_check_types.do
    def set_alignment(self, alignment: int) -> None:
        """
        Set the note's horizontal text alignment, which every view shares.

        :param alignment: Value of a text alignment enum member.
        :type alignment: int
        """

        self.db_obj.h_align = alignment

    @_check_types.do
    def set_text(self, text: str) -> None:
        """
        Set the note's text, which every view shares.

        :param text: New text of the note.
        :type text: str
        """

        self.db_obj.notes = text


class NoteMenu(QtWidgets.QMenu):
    """
    Right click menu of a note in the schematic.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_schematic.EditorSchematicPanel", selected: "Note"):
        """
        Build the menu actions and submenus.

        :param canvas: The schematic editor panel.
        :type canvas: :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematicPanel`

        :param selected: The note's schematic view.
        :type selected: :class:`Note`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Set Text')
        action.triggered.connect(self.on_set_text)

        self.addSeparator()
        action = self.addAction('Delete')
        action.triggered.connect(self.on_delete)

    @_check_types.do
    def on_set_text(self) -> None:
        """
        Ask for new note text in a dialog, deferred to the event loop.
        """

        @_check_types.do
        def _do() -> None:
            """
            Show the multi line input dialog and apply the text if it changed.

            Cancelling, or entering nothing, leaves the note as it was.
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
    def on_delete(self) -> None:
        """
        Delete the text.
        """

        _delete.remove(self.selected)
