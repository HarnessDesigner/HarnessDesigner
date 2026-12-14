# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a text note.
"""

from typing import TYPE_CHECKING, Any

from . import base_pegboard as _base_pegboard
from ...geometry import point as _point
from ...gl import materials as _materials
from ...shapes import text as _text
from ... import check_types as _check_types
from ... import config as _config
from ... import ocp_ops as _ocp_ops


if TYPE_CHECKING:
    from ...database.project_db import pjt_note as _pjt_note
    from .. import note as _note


Config = _config.Config.editor_pegboard


class Note(_base_pegboard.BasePegboard):
    """
    Peg board view of a note.

    As in the 3D and schematic views, the ``Text`` label is used as the
    ``_vbo`` (see the "VBOHandlerBase-compatible interface" section of
    ``shapes/text.py``), so this class needs no ``render()``, ``_compute_obb`` or
    ``_compute_aabb`` of its own. It uses the peg board position and angle, the
    fixed ``shapes.text.TOP_DOWN_TILT`` and its own material, never one borrowed
    from ``obj3d`` (see :meth:`BasePegboard.__init__`).

    The text, size, style and horizontal alignment are shared by every view (see
    ``PJTNotesTable.insert``), and this note follows changes made from any view
    through the row bindings made in :meth:`__init__`.

    A note belongs to one view only. One that was never placed on the peg board is
    built as an inert, hidden placeholder.
    """

    _parent: "_note.Note" = None
    db_obj: "_pjt_note.PJTNote"

    # Narrower than BaseVar's own generic `_vbo.VBOHandlerBase | None`
    # -- this object's only visible content is the Text label it owns
    # (see __init__), never a real mesh VBO.
    _vbo: _text.Text | None = None

    @_check_types.do
    def __init__(self, parent: "_note.Note", db_obj: "_pjt_note.PJTNote"):
        """
        Build the label, or a hidden placeholder for a note not on the board.

        ``position_pegboard_id`` is only set for a note placed on the peg board and is
        never created just by being read.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.note.Note`

        :param db_obj: Project database row of the note.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_note.PJTNote`
        """

        self.db_obj = db_obj

        with parent.mainframe.editor_pegboard.context:
            # A note belongs to exactly one view -- point_pegboard_id is
            # only ever set if this note was actually placed/configured
            # for the peg-board view (see PJTNotesTable.insert()'s own
            # docstring; PJTNote.position_pegboard_id never lazily
            # creates one just because it's read). Nothing real to
            # build otherwise -- construct as a fully inert placeholder
            # (None straight through, matching a vbo-less object with
            # no position/angle/scale/material at all) and mark it
            # not-visible so render() skips it. Sets the in-memory flag
            # directly (NOT the ``is_visible`` property) purely to avoid
            # a pointless DB write for a placeholder that's never read
            # again -- is_visible_pegboard is this view's own real,
            # independent column (see PJTNote's own class docstring), so
            # unlike a single shared column this can't clobber any other
            # view's own visibility either way.
            if db_obj.position_pegboard_id is None:
                super().__init__(parent, db_obj, None, None, None, None, None)
                self._is_visible = False
                return

            angle = db_obj.angle_pegboard
            position = db_obj.position_pegboard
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
        db_obj.bind(self._on_label_changed, 'notes')
        db_obj.bind(self._on_label_changed, 'size')
        db_obj.bind(self._on_label_changed, 'h_align')
        db_obj.bind(self._on_label_changed, 'style')

    @_check_types.do
    def _on_label_changed(self, *_: tuple[Any], **__: dict[str, Any]) -> None:
        """
        Rebuild the label after a shared text property changed, and redraw.

        :param _: Positional callback arguments, not used.
        :type _: tuple

        :param __: Keyword callback arguments, not used.
        :type __: dict
        """

        with self.pegboard.context:
            self._rebuild()
        self.pegboard.Refresh()

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the note is drawn smooth shaded.

        Falls back to the peg board editor's ``smooth_notes`` setting when the row has
        no value of its own.

        :returns: True for smooth shading.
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
        Store the smooth shading choice on this object and its row.

        :param value: True or False, or None to follow the editor setting.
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
        Build the text label from the row's current fields.

        The label is tilted to be read from above (``TOP_DOWN_TILT``) and anchored at
        its center, so the stored position, which is what a drag moves, is where the
        user holds it however many lines it has and however long they are.
        ``h_align`` goes to ``Text``, which aligns each line itself.

        :returns: The new label.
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
        Replace the label and recompute the bounding boxes.
        """

        self._vbo = self._build_label()
        self._compute_obb()
        self._compute_aabb()

    @_check_types.do
    def set_size(self, size: int) -> None:
        """
        Set the note's font size, which every view shares.

        The bound row callback rebuilds the label in each view.

        :param size: Font size.
        :type size: int
        """

        self.db_obj.size = size

    @_check_types.do
    def set_style(self, style: int) -> None:
        """
        Set the note's font style, see :meth:`set_size`.

        :param style: Value of an ``ocp_ops.FontStyle``.
        :type style: int
        """

        self.db_obj.style = style

    @_check_types.do
    def set_alignment(self, alignment: int) -> None:
        """
        Set the note's horizontal alignment, see :meth:`set_size`.

        :param alignment: Value of an ``ocp_ops.TextAlign``.
        :type alignment: int
        """

        self.db_obj.h_align = alignment

    @_check_types.do
    def set_text(self, text: str) -> None:
        """
        Set the note's text, see :meth:`set_size`.

        :param text: New text.
        :type text: str
        """

        self.db_obj.notes = text
