# © 2025-2026 Kevin G. Schlosser

"""
The main window's toolbars.

It also defines the ``ID_*`` constants naming the editor's placement modes and
``VIEW_MODE_IDS``, the modes each editor view supports. The toolbars are
global: all of them are built by the main frame, whichever editor has focus.
"""

from typing import TYPE_CHECKING, Union as _Union
from collections.abc import Callable

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from ... import gl as _gl
from ... import image as _image
from ...objects import note as _note
from . import float_spin_button as _fsb
from . import snap_angle_button as _sab
from . import pegboard_snap_button as _psb
from . import pegboard_drag_mode_button as _pdmb
from ... import config as _config
from ... import ocp_ops as _ocp_ops
from ...objects import project_model as _project_model
from ...objects import bundle as _bundle
from ...objects import wire as _wire
from ...objects import cable as _cable
from ...objects import cavity as _cavity
from ...objects import wire_marker as _wire_marker
from ...objects import housing as _housing
from ...objects import terminal as _terminal
from ...objects import transition as _transition
from ...objects import splice as _splice
from ...objects import wire_layout as _wire_layout
from ...objects import bundle_layout as _bundle_layout
from ...objects import wire_service_loop as _wire_service_loop
from ...objects import pegboard_table as _pegboard_table
from ...objects import pegboard_section as _pegboard_section
from ... import check_types as _check_types

if TYPE_CHECKING:
    from .. import mainframe as _mainframe
    from ... import objects as _objects
    from ...geometry import point as _point
    from ...geometry import angle as _angle

# ---------------------------------------------------------------------------
# Tool IDs — plain ints replace wx.NewIdRef().  Unique sentinel values used
# throughout mainframe.py to identify the active editor mode.
# ---------------------------------------------------------------------------

_id_counter = iter(range(1, 1000))


@_check_types.do
def _new_id() -> int:
    """
    Return the next unique toolbar ID.

    :returns: An ID, counting up from 1.
    :rtype: int
    """

    return next(_id_counter)


ID_SELECT = _new_id()
ID_CONNECTOR = _new_id()
ID_TERMINAL = _new_id()
ID_WIRE = _new_id()
ID_SPLICE = _new_id()
ID_NOTE = _new_id()
ID_WIRE_SERVICE_LOOP = _new_id()
ID_COVER = _new_id()

ID_ZOOM_IN = _new_id()
ID_ZOOM_OUT = _new_id()

ID_CIRCLE = _new_id()
ID_SQUARE = _new_id()

ID_TRANSITION = _new_id()
ID_SEAL = _new_id()
ID_BUNDLE_COVER = _new_id()
ID_TPA_LOCK = _new_id()
ID_CPA_LOCK = _new_id()

# Which "Add X" toolbar modes each editor view actually supports -- see
# EditorToolbar.set_active_view, called by mainframe.py whenever the
# active editor pane changes. Per the user's own scoping: pegboard only
# ever supports placing a Housing; schematic supports Housing, Terminal,
# Wire, and Splice; 3D supports everything. ID_SELECT is always allowed,
# handled separately below rather than listed in every set.
VIEW_MODE_IDS = {
    'editor3d': {
        ID_CONNECTOR, ID_TERMINAL, ID_WIRE, ID_SPLICE, ID_NOTE, ID_TRANSITION,
        ID_SEAL, ID_BUNDLE_COVER, ID_TPA_LOCK, ID_CPA_LOCK, ID_COVER,
    },
    'editor2d': {ID_CONNECTOR, ID_TERMINAL, ID_WIRE, ID_SPLICE},
    'editor_pegboard': {ID_CONNECTOR},
}


@_check_types.do
def _make_icon(img_attr: "_image.Image", size: int = 32) -> QtGui.QIcon:
    """
    Turn an application image into a square icon.

    :param img_attr: Source image.
    :type img_attr: :class:`~harness_designer.image.Image`

    :param size: Width and height in pixels.
    :type size: int

    :returns: The icon.
    :rtype: :class:`~PySide6.QtGui.QIcon`
    """

    return QtGui.QIcon(img_attr.resize(size, size).pixmap)


# ---------------------------------------------------------------------------
# EditorToolbar
# ---------------------------------------------------------------------------

class EditorToolbar(QtWidgets.QToolBar):
    """
    Toolbar of the mutually exclusive placement modes.

    One button selects objects and the others add an object of one kind. Which
    buttons are enabled depends on the active editor view and, in the 3D view,
    on the selected object.

    Public attributes and signals:

    * mainframe: The main application window.
    * modeChanged: Signal carrying the ``ID_*`` of the mode the user picked.
    """

    modeChanged: QtCore.SignalInstance = QtCore.Signal(int)

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Build the mode buttons and follow the 3D editor's selection.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self.mainframe = mainframe
        self._mode: int | None = None

        super().__init__('Editor', mainframe)
        self.setObjectName('editor_toolbar')
        self.setMovable(True)
        self.setFloatable(True)
        self.setIconSize(QtCore.QSize(32, 32))

        # Radio group for mode buttons
        self._mode_group = QtGui.QActionGroup(self)
        self._mode_group.setExclusive(True)

        @_check_types.do
        def _radio(id_: int, label: str, icon: QtGui.QIcon) -> QtGui.QAction:
            """
            Create one button of the exclusive mode group.

            :param id_: Mode ID the button selects.
            :type id_: int

            :param label: Text and tooltip.
            :type label: str

            :param icon: Button icon.
            :type icon: :class:`~PySide6.QtGui.QIcon`

            :returns: The added action.
            :rtype: :class:`~PySide6.QtGui.QAction`
            """

            act_ = QtGui.QAction(icon, label, self)
            act_.setCheckable(True)
            act_.setToolTip(label)
            act_.setData(id_)
            act_.triggered.connect(lambda checked=False, i=id_: self._on_mode(i))
            self._mode_group.addAction(act_)
            self.addAction(act_)
            return act_

        icons = _image.icons
        self._select = _radio(ID_SELECT, 'Select', _make_icon(icons.select_object))
        self._housing = _radio(ID_CONNECTOR, 'Add Housing', _make_icon(icons.connector))
        self._terminal = _radio(ID_TERMINAL, 'Add Terminal', _make_icon(icons.terminal))
        self._wire = _radio(ID_WIRE, 'Add Wire', _make_icon(icons.wire))
        self._splice = _radio(ID_SPLICE, 'Add Splice', _make_icon(icons.splice))
        self._note = _radio(ID_NOTE, 'Add Note', _make_icon(icons.notes))
        self._transition = _radio(ID_TRANSITION, 'Add Transition', _make_icon(icons.transition))
        self._seal = _radio(ID_SEAL, 'Add Seal', _make_icon(icons.seal))
        self._bundle = _radio(ID_BUNDLE_COVER, 'Add Bundle', _make_icon(icons.bundle_cover))
        self._tpa_lock = _radio(ID_TPA_LOCK, 'Add TPA Lock', _make_icon(icons.tpa_lock))
        self._cpa_lock = _radio(ID_CPA_LOCK, 'Add CPA Lock', _make_icon(icons.cpa_lock))
        self._cover = _radio(ID_COVER, 'Add Cover', _make_icon(icons.cover))

        # Initially disabled (context-dependent) — mirrors AUI_BUTTON_STATE_DISABLED
        self._select.setChecked(True)
        self._mode = ID_SELECT
        self._selected = None

        self._mode_actions = {
            ID_CONNECTOR: self._housing, ID_TERMINAL: self._terminal, ID_WIRE: self._wire,
            ID_SPLICE: self._splice, ID_NOTE: self._note, ID_TRANSITION: self._transition,
            ID_SEAL: self._seal, ID_BUNDLE_COVER: self._bundle, ID_TPA_LOCK: self._tpa_lock,
            ID_CPA_LOCK: self._cpa_lock, ID_COVER: self._cover,
        }
        self._active_view = 'editor3d'

        mainframe.addToolBar(QtCore.Qt.ToolBarArea.TopToolBarArea, self)

        # GL object selection drives button enable/disable
        mainframe.editor3d.bind(_gl.EVT_GL_OBJECT_SELECTED, self._on_obj_selected)
        mainframe.editor3d.bind(_gl.EVT_GL_OBJECT_UNSELECTED, self._on_obj_unselected)

    @_check_types.do
    def get_mode(self) -> int | None:
        """
        Return the current placement mode.

        :returns: The ``ID_*`` of the mode.
        :rtype: int | None
        """

        return self._mode

    @_check_types.do
    def select_mode_select(self) -> None:
        """
        Go back to the select button.

        ``modeChanged`` is emitted, which cancels whatever is being placed.
        """

        self._select.setChecked(True)
        self._on_mode(ID_SELECT)

    @_check_types.do
    def deselect_mode(self) -> None:
        """
        Leave no mode button down, for a tool of another toolbar.

        ``modeChanged`` is not emitted.
        """

        checked = self._mode_group.checkedAction()

        if checked is not None:
            # an exclusive group does not let its checked button be released
            self._mode_group.setExclusive(False)
            checked.setChecked(False)
            self._mode_group.setExclusive(True)

        self._mode = None

    @_check_types.do
    def _on_mode(self, id_: int) -> None:
        """
        Record the picked mode and emit ``modeChanged``.

        :param id_: Mode ID of the clicked button.
        :type id_: int
        """

        self._mode = id_

        self.modeChanged.emit(id_)

    @_check_types.do
    def _apply_selection_filter(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Enable the "Add" buttons that suit the selected object.

        This only applies to the 3D view, the only one whose selection drives it. It
        is layered on top of (after) the view level gate of
        :meth:`set_active_view`, never the other way round. An object of no listed
        kind enables all of the filtered buttons.

        :param obj: The selected object, or ``None``.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        # Reset everything to disabled first, then selectively enable.
        for act in (self._cpa_lock, self._tpa_lock, self._bundle, self._seal,
                    self._transition, self._splice, self._terminal, self._cover,
                    self._wire):
            act.setEnabled(False)

        if isinstance(obj, _housing.Housing):
            for act in (self._cpa_lock, self._tpa_lock, self._seal, self._terminal, self._cover):
                act.setEnabled(True)

        elif isinstance(obj, _wire.Wire):
            for act in (self._bundle, self._splice, self._transition, self._wire):
                act.setEnabled(True)

        elif isinstance(obj, _bundle.Bundle):
            for act in (self._bundle, self._transition):
                act.setEnabled(True)

        elif isinstance(obj, _terminal.Terminal):
            for act in (self._seal, self._wire):
                act.setEnabled(True)

        elif isinstance(obj, _transition.Transition):
            for act in (self._bundle,):
                act.setEnabled(True)

        elif isinstance(obj, _splice.Splice):
            for act in (self._wire,):
                act.setEnabled(True)
        else:
            for act in (self._cpa_lock, self._tpa_lock, self._bundle, self._seal,
                        self._transition, self._splice, self._terminal, self._cover,
                        self._wire):

                act.setEnabled(True)

    @_check_types.do
    def _on_obj_selected(self, evt: _gl.GLObjectEvent) -> None:
        """
        Remember the 3D selection and filter the buttons for it.

        A selected project model is ignored and its event stopped. Only the object
        kinds the filter knows are remembered.

        :param evt: Selection event.
        :type evt: :class:`~harness_designer.gl.events.GLObjectEvent`
        """

        obj = evt.GetGLObject()
        if isinstance(obj, _project_model.ProjectModel):
            evt.StopPropagation()
            return

        # Matches the original's own quirk: an object that doesn't match
        # any of the specific isinstance branches below clears
        # self._selected back to None (treated the same as "nothing
        # selected" for is_selected's own purposes), even though evt
        # itself did carry a real object.
        self._selected = obj if isinstance(
            obj, (_housing.Housing, _wire.Wire, _bundle.Bundle, _terminal.Terminal,
                  _transition.Transition, _splice.Splice)) else None

        if self._active_view == 'editor3d':
            self._apply_selection_filter(obj)

    @_check_types.do
    def _on_obj_unselected(self, _: _gl.GLObjectEvent) -> None:
        """
        Forget the selection and enable the filtered buttons.

        :param _: Unselection event; not used.
        :type _: :class:`~harness_designer.gl.events.GLObjectEvent`
        """

        self._selected = None

        if self._active_view == 'editor3d':
            for act in (self._cpa_lock, self._tpa_lock, self._bundle, self._seal,
                        self._transition, self._splice, self._terminal, self._cover,
                        self._wire):

                act.setEnabled(True)

    @_check_types.do
    def set_active_view(self, view_key: str) -> None:
        """
        Enable only the "Add" buttons an editor view supports.

        Called by the main frame whenever the active editor pane changes. Switching
        back to the 3D editor re-applies the selection filter on top of the view
        gate; the other views have no such refinement, so the gate is final.

        :param view_key: Key of ``VIEW_MODE_IDS``, for example ``'editor3d'``.
        :type view_key: str
        """

        self._active_view = view_key
        allowed = VIEW_MODE_IDS.get(view_key, set())

        for id_, act in self._mode_actions.items():
            act.setEnabled(id_ in allowed)

        if view_key == 'editor3d' and self._selected is not None:
            self._apply_selection_filter(self._selected)

    @property
    @_check_types.do
    def is_selected(self) -> bool:
        """
        Whether an object the filter knows is selected in the 3D view.

        :returns: ``True`` if one is.
        :rtype: bool
        """

        return self._selected is not None

    # --- passthrough helpers used by mainframe ---

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        """
        Repaint the toolbar.

        :param _: Ignored.

        :param __: Ignored.
        """

        self.repaint()

    @_check_types.do
    def Destroy(self) -> None:
        """
        Schedule the toolbar for deletion.
        """

        self.deleteLater()


# ---------------------------------------------------------------------------
# NoteToolbar
# ---------------------------------------------------------------------------

class NoteToolbar(QtWidgets.QToolBar):
    """
    Text alignment toolbar for the selected note.

    The buttons are enabled while a note is selected in one of the editors, and
    the current alignment is marked with a checkbox.

    Public attributes:

    * mainframe: The main application window.
    * align_left, align_center, align_right: The ``QAction`` buttons.
    """

    ID_ALIGN_HORIZ_CENTER = _new_id()
    ID_ALIGN_HORIZ_LEFT = _new_id()
    ID_ALIGN_HORIZ_RIGHT = _new_id()

    ID_ALIGN_VERT_CENTER = _new_id()
    ID_ALIGN_VERT_TOP = _new_id()
    ID_ALIGN_VERT_BOTTOM = _new_id()

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Build the buttons and follow the selection of the editors.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self.mainframe = mainframe

        super().__init__('Note', mainframe)
        self.setObjectName('note_toolbar')
        self.setMovable(True)
        self.setFloatable(True)
        self.setIconSize(QtCore.QSize(32, 32))

        self._obj = None

        icons = _image.icons

        icn = self._get_icon(False, icons.align_left_edge)

        self.align_left = QtGui.QAction(icn, 'Align Left', self)
        self.align_left.setCheckable(False)
        self.align_left.triggered.connect(self.on_align_left)
        self.align_left.setEnabled(False)
        self.addAction(self.align_left)

        icn = self._get_icon(False, icons.align_horizontal_center)

        self.align_center = QtGui.QAction(icn, 'Align Center', self)
        self.align_center.setCheckable(False)
        self.align_center.triggered.connect(self.on_align_center)
        self.align_center.setEnabled(False)
        self.addAction(self.align_center)

        icn = self._get_icon(False, icons.align_right_edge)

        self.align_right = QtGui.QAction(icn, 'Align Right', self)
        self.align_right.setCheckable(False)
        self.align_right.triggered.connect(self.on_align_right)
        self.align_right.setEnabled(False)
        self.addAction(self.align_right)

        mainframe.addToolBar(QtCore.Qt.ToolBarArea.TopToolBarArea, self)

        mainframe.editor_pegboard.bind(_gl.EVT_GL_OBJECT_SELECTED, self.on_obj_selected)
        mainframe.editor_pegboard.bind(_gl.EVT_GL_OBJECT_UNSELECTED, self.on_obj_unselected)
        mainframe.editor2d.bind(_gl.EVT_GL_OBJECT_SELECTED, self.on_obj_selected)
        mainframe.editor2d.bind(_gl.EVT_GL_OBJECT_UNSELECTED, self.on_obj_unselected)
        mainframe.editor3d.bind(_gl.EVT_GL_OBJECT_SELECTED, self.on_obj_selected)
        mainframe.editor3d.bind(_gl.EVT_GL_OBJECT_UNSELECTED, self.on_obj_unselected)

    @_check_types.do
    def set_buttons(self, align: int) -> None:
        """
        Mark the active alignment and enable or disable the buttons.

        :param align: A ``TextAlign`` value; any other number disables the buttons.
        :type align: int
        """

        icons = _image.icons
        left_icn = self._get_icon(False, icons.align_left_edge)
        center_icn = self._get_icon(False, icons.align_horizontal_center)
        right_icn = self._get_icon(False, icons.align_right_edge)

        state = True

        if align == _ocp_ops.TextAlign.LEFT.value:
            left_icn = self._get_icon(True, icons.align_left_edge)
        elif align == _ocp_ops.TextAlign.CENTER.value:
            center_icn = self._get_icon(True, icons.align_horizontal_center)
        elif align == _ocp_ops.TextAlign.RIGHT.value:
            right_icn = self._get_icon(True, icons.align_right_edge)
        else:
            state = False

        self.align_left.setIcon(left_icn)
        self.align_center.setIcon(center_icn)
        self.align_right.setIcon(right_icn)

        self.align_left.setEnabled(state)
        self.align_center.setEnabled(state)
        self.align_right.setEnabled(state)

    @_check_types.do
    def on_align_left(self) -> None:
        """
        Align the selected note's text to the left.
        """

        self._obj.set_alignment(_ocp_ops.TextAlign.LEFT.value)
        self.set_buttons(_ocp_ops.TextAlign.LEFT.value)

    @_check_types.do
    def on_align_center(self) -> None:
        """
        Align the selected note's text to the centre.
        """

        self._obj.set_alignment(_ocp_ops.TextAlign.CENTER.value)
        self.set_buttons(_ocp_ops.TextAlign.CENTER.value)

    @_check_types.do
    def on_align_right(self) -> None:
        """
        Align the selected note's text to the right.
        """

        self._obj.set_alignment(_ocp_ops.TextAlign.RIGHT.value)
        self.set_buttons(_ocp_ops.TextAlign.RIGHT.value)

    @staticmethod
    @_check_types.do
    def _get_icon(state: bool, icon: "_image.Image") -> QtGui.QIcon:
        """
        Build a button icon with a checked or unchecked box on it.

        :param state: ``True`` for the checked box.
        :type state: bool

        :param icon: Base image.
        :type icon: :class:`~harness_designer.image.Image`

        :returns: The icon.
        :rtype: :class:`~PySide6.QtGui.QIcon`
        """

        if state:
            icon = icon + _image.icons.checkbox
        else:
            icon = icon + _image.icons.uncheckbox

        return _make_icon(icon)

    @_check_types.do
    def on_obj_selected(self, evt: _gl.GLObjectEvent) -> None:
        """
        Show the alignment of a newly selected note.

        Any other object disables the buttons. A selected project model is ignored
        and its event stopped.

        :param evt: Selection event.
        :type evt: :class:`~harness_designer.gl.events.GLObjectEvent`
        """

        obj = evt.GetGLObject()
        if isinstance(obj, _project_model.ProjectModel):
            evt.StopPropagation()
            return

        if isinstance(obj, _note.Note):
            self._obj = obj.objschematic
            self.set_buttons(obj.db_obj.h_align)
        else:
            self._obj = None
            self.set_buttons(-1)

    @_check_types.do
    def on_obj_unselected(self, _: _gl.GLObjectEvent) -> None:
        """
        Forget the note and disable the buttons.

        :param _: Unselection event; not used.
        :type _: :class:`~harness_designer.gl.events.GLObjectEvent`
        """

        self._obj = None
        self.set_buttons(-1)

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        """
        Repaint the toolbar.

        :param _: Ignored.

        :param __: Ignored.
        """

        self.repaint()

    @_check_types.do
    def Destroy(self) -> None:
        """
        Schedule the toolbar for deletion.
        """

        self.deleteLater()


# ---------------------------------------------------------------------------
# EditorObjectToolbar
# ---------------------------------------------------------------------------

class EditorObjectToolbar(QtWidgets.QToolBar):
    """
    Numeric rotate, scale and move controls for the selected object.

    It binds to the position, angle and scale of the object selected in the 3D,
    schematic or peg board editor, keeping the buttons and the object in step.
    It also holds the rotation snap button.

    Public attributes:

    * mainframe: The main application window.
    * rotate_x, rotate_y, rotate_z: Angle buttons.
    * scale_x, scale_y, scale_z: Scale buttons.
    * move_x, move_y, move_z: Position buttons.
    * snap_angle: The
                  :class:`~harness_designer.ui.toolbar.snap_angle_button.SnapAngleButton`.
    """

    ID_ROTATE_X = _new_id()
    ID_ROTATE_Y = _new_id()
    ID_ROTATE_Z = _new_id()

    ID_SCALE_X = _new_id()
    ID_SCALE_Y = _new_id()
    ID_SCALE_Z = _new_id()

    ID_MOVE_X = _new_id()
    ID_MOVE_Y = _new_id()
    ID_MOVE_Z = _new_id()

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Build the buttons and follow the selection of the editors.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self.mainframe = mainframe

        super().__init__('Object', mainframe)

        self.setObjectName('object_toolbar')
        self.setMovable(True)
        self.setFloatable(True)
        self.setIconSize(QtCore.QSize(32, 32))

        self._selected = None
        self._position: "_point.Point" = None
        self._angle: "_angle.Angle" = None
        self._scale: "_point.Point" = None

        icons = _image.icons
        self.rotate_x = _fsb.FloatSpinButton(
            self, 'X Axis', _make_icon(icons.rotate_x),
            -180.0, 180.0, 0.01, 2, '°')

        self.rotate_x.valueChanged.connect(self.on_rotate_x)
        self.addWidget(self.rotate_x)
        self.rotate_x.setEnabled(False)

        self.rotate_y = _fsb.FloatSpinButton(
            self, 'Y Axis', _make_icon(icons.rotate_y),
            -180.0, 180.0, 0.01, 2, '°')

        self.rotate_y.valueChanged.connect(self.on_rotate_y)
        self.addWidget(self.rotate_y)
        self.rotate_y.setEnabled(False)

        self.rotate_z = _fsb.FloatSpinButton(
            self, 'Z Axis', _make_icon(icons.rotate_z),
            -180.0, 180.0, 0.01, 2, '°')

        self.rotate_z.valueChanged.connect(self.on_rotate_z)
        self.addWidget(self.rotate_z)
        self.rotate_z.setEnabled(False)

        # Rotation-drag snap: left click toggles (checkbox overlay shows the
        # state), right click opens the angle popup. Always enabled — it is
        # a mode setting, not an object property.
        ring_config = _config.Config.editor_3d.rotation_handler

        self.snap_angle = _sab.SnapAngleButton(
            self, 'Rotation Snap',
            _make_icon(icons.rotation_snap + icons.checkbox),
            _make_icon(icons.rotation_snap + icons.uncheckbox))

        self.snap_angle.SetValue(ring_config.snap_angle)
        self.snap_angle.SetSnapEnabled(ring_config.snap_enable)

        self.snap_angle.snapEnabledChanged.connect(self._on_snap_enabled)
        self.snap_angle.snapAngleChanged.connect(self._on_snap_angle)
        self.addWidget(self.snap_angle)

        self.scale_x = _fsb.FloatSpinButton(
            self, 'X Axis', _make_icon(icons.scale_x),
            0.01, 10.0, 0.01, 2, 'x')

        self.scale_x.valueChanged.connect(self.on_scale_x)
        self.addWidget(self.scale_x)
        self.scale_x.setEnabled(False)

        self.scale_y = _fsb.FloatSpinButton(
            self, 'Y Axis', _make_icon(icons.scale_y),
            0.01, 10.0, 0.01, 2, 'x')

        self.scale_y.valueChanged.connect(self.on_scale_y)
        self.addWidget(self.scale_y)
        self.scale_y.setEnabled(False)

        self.scale_z = _fsb.FloatSpinButton(
            self, 'Z Axis', _make_icon(icons.scale_z),
            0.01, 10.0, 0.01, 2, 'x')

        self.scale_z.valueChanged.connect(self.on_scale_z)
        self.addWidget(self.scale_z)
        self.scale_z.setEnabled(False)

        self.move_x = _fsb.FloatSpinButton(
            self, 'X Axis', _make_icon(icons.move_x),
            -9999.99, 9999.99, 0.01, 2, 'mm')

        self.move_x.valueChanged.connect(self.on_move_x)
        self.addWidget(self.move_x)
        self.move_x.setEnabled(False)

        self.move_y = _fsb.FloatSpinButton(
            self, 'Y Axis', _make_icon(icons.move_y),
            -9999.99, 9999.99, 0.01, 2, 'mm')

        self.move_y.valueChanged.connect(self.on_move_y)
        self.addWidget(self.move_y)
        self.move_y.setEnabled(False)

        self.move_z = _fsb.FloatSpinButton(
            self, 'Z Axis', _make_icon(icons.move_z),
            -9999.99, 9999.99, 0.01, 2, 'mm')

        self.move_z.valueChanged.connect(self.on_move_z)
        self.addWidget(self.move_z)
        self.move_z.setEnabled(False)

        mainframe.addToolBar(QtCore.Qt.ToolBarArea.TopToolBarArea, self)

        mainframe.editor_pegboard.bind(_gl.EVT_GL_OBJECT_SELECTED, self._on_obj_pegboard_selected)
        mainframe.editor_pegboard.bind(_gl.EVT_GL_OBJECT_UNSELECTED, self._on_obj_pegboard_unselected)

        mainframe.editor2d.bind(_gl.EVT_GL_OBJECT_SELECTED, self._on_obj_schematic_selected)
        mainframe.editor2d.bind(_gl.EVT_GL_OBJECT_UNSELECTED, self._on_obj_schematic_unselected)

        # GL object selection drives button enable/disable
        mainframe.editor3d.bind(_gl.EVT_GL_OBJECT_SELECTED, self._on_obj_3d_selected)
        mainframe.editor3d.bind(_gl.EVT_GL_OBJECT_UNSELECTED, self._on_obj_3d_unselected)

    @_check_types.do
    def _on_obj_pegboard_selected(self, evt: _gl.GLObjectEvent) -> None:
        """
        Bind to the object selected on the peg board.

        Only the position and the rotation about Y are offered. Wires, cables,
        cavities, layout points, bundles, service loops, splices, peg board tables
        and section widgets get no numeric entry: they lack a peg board position or
        angle of their own.

        :param evt: Selection event.
        :type evt: :class:`~harness_designer.gl.events.GLObjectEvent`
        """

        obj = evt.GetGLObject()

        if isinstance(obj, _project_model.ProjectModel):
            evt.StopPropagation()
            return

        if self._position is not None:
            self._position.unbind(self.on_position)
            self._position = None

        if self._angle is not None:
            self._angle.unbind(self.on_angle)
            self._angle = None

        if self._scale is not None:
            self._scale.unbind(self.on_scale)
            self._scale = None

        if self._selected is not None:
            self._selected = None

        for act in (self.rotate_x, self.rotate_z, self.scale_x,
                    self.scale_y, self.scale_z):
            act.setEnabled(False)

        if isinstance(obj,
                      (_wire.Wire, _cable.Cable, _cavity.Cavity, _wire_layout.WireLayout,
                       _bundle_layout.BundleLayout, _bundle.Bundle,
                       _wire_service_loop.WireServiceLoop,
                       # a splice (a solder sleeve is one) has no position_pegboard / angle_pegboard of its own
                       _splice.Splice,
                       # A peg-board table has no angle_pegboard at all --
                       # its quad is always screen-axis-aligned (the
                       # mouse-dispatch math in objects_pegboard.
                       # table.Table assumes this), so
                       # rotating it would be actively wrong even if it
                       # had one. Excluded the same way Wire/Bundle are,
                       # for its own different "doesn't fit this single
                       # position+rotation toolbar model" reason -- its
                       # position is still user-draggable directly, just
                       # not through this numeric entry. A peg-board
                       # section widget is the same: its row has a
                       # position_pegboard but no angle_pegboard.
                       _pegboard_table.PegboardTable,
                       _pegboard_section.PegboardSection)
        ):

            for act in (self.rotate_y, self.move_x, self.move_y, self.move_z):
                act.setEnabled(False)
        else:
            for act in (self.rotate_y, self.move_x, self.move_y, self.move_z):
                act.setEnabled(True)

            self._selected = obj

            self._position = obj.db_obj.position_pegboard  # NOQA
            self._position.bind(self.on_position)

            self._angle = obj.db_obj.angle_pegboard  # NOQA
            self._angle.bind(self.on_angle)

            x, y, z = self._position.as_float
            self.move_x.SetValue(x)
            self.move_y.SetValue(y)
            self.move_z.SetValue(z)

            x, y, z = self._angle.as_euler_float
            self.rotate_x.SetValue(0.0)
            self.rotate_y.SetValue(y)
            self.rotate_z.SetValue(0.0)

    @_check_types.do
    def _on_obj_pegboard_unselected(self, _: "_gl.GLObjectEvent") -> None:
        """
        Unbind and disable all the value buttons.

        :param _: Unselection event; not used.
        :type _: :class:`~harness_designer.gl.events.GLObjectEvent`
        """

        if self._position is not None:
            self._position.unbind(self.on_position)
            self._position = None

        if self._angle is not None:
            self._angle.unbind(self.on_angle)
            self._angle = None

        if self._scale is not None:
            self._scale.unbind(self.on_scale)
            self._scale = None

        if self._selected is not None:
            self._selected = None

        for act in (self.rotate_x, self.rotate_y, self.rotate_z, self.scale_x,
                    self.scale_y, self.scale_z, self.move_x, self.move_y,
                    self.move_z):

            act.setEnabled(False)
            act.SetValue(0.0)

    @_check_types.do
    def _on_obj_schematic_selected(self, evt: _gl.GLObjectEvent) -> None:
        """
        Bind to the object selected in the schematic.

        The position and, when the object has a 2D angle, the rotation about Y are
        offered. Wires, cavities, terminals, wire layout points and objects without
        a 2D position get no numeric entry.

        :param evt: Selection event.
        :type evt: :class:`~harness_designer.gl.events.GLObjectEvent`
        """

        obj = evt.GetGLObject()

        if isinstance(obj, _project_model.ProjectModel):
            evt.StopPropagation()
            return

        if self._position is not None:
            self._position.unbind(self.on_position)
            self._position = None

        if self._angle is not None:
            self._angle.unbind(self.on_angle)
            self._angle = None

        if self._scale is not None:
            self._scale.unbind(self.on_scale)
            self._scale = None

        if self._selected is not None:
            self._selected = None

        for act in (self.rotate_x, self.rotate_z,
                    self.scale_x, self.scale_y, self.scale_z):

            act.setEnabled(False)

        # a drawn conductor of a cable (its row is a cable conductor) has no position of its own in the schematic, like a wire
        if isinstance(obj,
                      (_wire.Wire, _cavity.Cavity, _terminal.Terminal,
                       _wire_layout.WireLayout)
        ) or not hasattr(obj.db_obj, 'position2d'):

            for act in (self.rotate_y, self.move_x, self.move_y, self.move_z):
                act.setEnabled(False)

        else:
            for act in (self.rotate_y, self.move_x, self.move_y, self.move_z):
                act.setEnabled(True)

            self._selected = obj

            self._position = obj.db_obj.position2d  # NOQA
            self._position.bind(self.on_position)

            x, y, z = self._position.as_float
            self.move_x.SetValue(x)
            self.move_y.SetValue(y)
            self.move_z.SetValue(z)

            # a splice (a solder sleeve is one) has a position in the schematic but no angle2d: no rotation entry for it
            angle = getattr(obj.db_obj, 'angle2d', None)

            if angle is None:
                self.rotate_y.setEnabled(False)
                self.rotate_y.SetValue(0.0)
            else:
                self._angle = angle  # NOQA
                self._angle.bind(self.on_angle)

                x, y, z = self._angle.as_euler_float
                self.rotate_x.SetValue(0.0)
                self.rotate_y.SetValue(y)
                self.rotate_z.SetValue(0.0)

    @_check_types.do
    def _on_obj_schematic_unselected(self, _: "_gl.GLObjectEvent") -> None:
        """
        Unbind and disable all the value buttons.

        :param _: Unselection event; not used.
        :type _: :class:`~harness_designer.gl.events.GLObjectEvent`
        """

        if self._position is not None:
            self._position.unbind(self.on_position)
            self._position = None

        if self._angle is not None:
            self._angle.unbind(self.on_angle)
            self._angle = None

        if self._scale is not None:
            self._scale.unbind(self.on_scale)
            self._scale = None

        if self._selected is not None:
            self._selected = None

        for act in (self.rotate_x, self.rotate_y, self.rotate_z, self.scale_x,
                    self.scale_y, self.scale_z, self.move_x, self.move_y,
                    self.move_z):

            act.setEnabled(False)
            act.SetValue(0.0)

    @_check_types.do
    def _on_obj_3d_selected(self, evt: _gl.GLObjectEvent) -> None:
        """
        Bind to the object selected in the 3D editor.

        Bundles, wires, cables, cavities, wire markers, layout points and splices
        get no numeric entry. A wire service loop is moved (by its start point) and
        rotated but not scaled. Anything else gets all nine buttons.

        :param evt: Selection event.
        :type evt: :class:`~harness_designer.gl.events.GLObjectEvent`
        """

        obj = evt.GetGLObject()

        if isinstance(obj, _project_model.ProjectModel):
            evt.StopPropagation()
            return

        if self._position is not None:
            self._position.unbind(self.on_position)
            self._position = None

        if self._angle is not None:
            self._angle.unbind(self.on_angle)
            self._angle = None

        if self._scale is not None:
            self._scale.unbind(self.on_scale)
            self._scale = None

        if self._selected is not None:
            self._selected = None

        if isinstance(obj,
                      (_bundle.Bundle, _wire.Wire, _cable.Cable, _cavity.Cavity, _wire_marker.WireMarker,
                       _wire_layout.WireLayout, _bundle_layout.BundleLayout,
                       # a splice (a solder sleeve is one) is placed by its start / stop / branch points: no position3d / angle3d / scale3d
                       _splice.Splice)):

            for act in (self.rotate_x, self.rotate_y, self.rotate_z,
                        self.scale_x, self.scale_y, self.scale_z,
                        self.move_x, self.move_y, self.move_z):

                act.setEnabled(False)
        elif isinstance(obj, _wire_service_loop.WireServiceLoop):

            for act in (self.scale_x, self.scale_y, self.scale_z):
                act.setEnabled(False)

            for act in (self.rotate_x, self.rotate_y, self.rotate_z,
                        self.move_x, self.move_y,  self.move_z):

                act.setEnabled(True)

            self._selected = obj

            self._position = obj.db_obj.start_position3d  # NOQA
            self._position.bind(self.on_position)

            self._angle = obj.db_obj.angle3d  # NOQA
            self._angle.bind(self.on_angle)

            x, y, z = self._position.as_float
            self.move_x.SetValue(x)
            self.move_y.SetValue(y)
            self.move_z.SetValue(z)

            x, y, z = self._angle.as_euler_float
            self.rotate_x.SetValue(x)
            self.rotate_y.SetValue(y)
            self.rotate_z.SetValue(z)

        else:
            for act in (self.rotate_x, self.rotate_y, self.rotate_z,
                        self.scale_x, self.scale_y, self.scale_z,
                        self.move_x, self.move_y, self.move_z):

                act.setEnabled(True)

            self._selected = obj

            self._position = obj.db_obj.position3d  # NOQA
            self._position.bind(self.on_position)

            self._angle = obj.db_obj.angle3d  # NOQA
            self._angle.bind(self.on_angle)

            self._scale = obj.db_obj.scale3d  # NOQA
            self._scale.bind(self.on_scale)

            x, y, z = self._position.as_float
            self.move_x.SetValue(x)
            self.move_y.SetValue(y)
            self.move_z.SetValue(z)

            x, y, z = self._angle.as_euler_float
            self.rotate_x.SetValue(x)
            self.rotate_y.SetValue(y)
            self.rotate_z.SetValue(z)

            x, y, z = self._scale.as_float
            self.scale_x.SetValue(x)
            self.scale_y.SetValue(y)
            self.scale_z.SetValue(z)

    @_check_types.do
    def _on_obj_3d_unselected(self, _: "_gl.GLObjectEvent") -> None:
        """
        Unbind and disable all the value buttons.

        :param _: Unselection event; not used.
        :type _: :class:`~harness_designer.gl.events.GLObjectEvent`
        """

        if self._position is not None:
            self._position.unbind(self.on_position)
            self._position = None

        if self._angle is not None:
            self._angle.unbind(self.on_angle)
            self._angle = None

        if self._scale is not None:
            self._scale.unbind(self.on_scale)
            self._scale = None

        if self._selected is not None:
            self._selected = None

        for act in (self.rotate_x, self.rotate_y, self.rotate_z, self.scale_x,
                    self.scale_y, self.scale_z, self.move_x, self.move_y,
                    self.move_z):

            act.setEnabled(False)
            act.SetValue(0.0)

    @staticmethod
    @_check_types.do
    def _on_snap_enabled(enabled: bool) -> None:
        """
        Save the rotation snap on/off state to the configuration.

        :param enabled: New state.
        :type enabled: bool
        """

        _config.Config.editor_3d.rotation_handler.snap_enable = bool(enabled)

    @staticmethod
    @_check_types.do
    def _on_snap_angle(value: float) -> None:
        """
        Save the rotation snap angle to the configuration.

        :param value: Angle in degrees.
        :type value: float
        """

        _config.Config.editor_3d.rotation_handler.snap_angle = float(value)

    @_check_types.do
    def on_rotate_x(self, value: float) -> None:
        """
        Write a new X angle into the selected object.

        The angle callback is unbound during the write so the change is not
        echoed back.

        :param value: Value of the X rotate button.
        :type value: float
        """

        if self._angle is not None:
            self._angle.unbind(self.on_angle)
            self._angle.x = value
            self._angle.bind(self.on_angle)

    @_check_types.do
    def on_rotate_y(self, value: float) -> None:
        """
        Write a new Y angle into the selected object.

        The angle callback is unbound during the write so the change is not
        echoed back.

        :param value: Value of the Y rotate button.
        :type value: float
        """

        if self._angle is not None:
            self._angle.unbind(self.on_angle)
            self._angle.y = value
            self._angle.bind(self.on_angle)

    @_check_types.do
    def on_rotate_z(self, value: float) -> None:
        """
        Write a new Z angle into the selected object.

        The angle callback is unbound during the write so the change is not
        echoed back.

        :param value: Value of the Z rotate button.
        :type value: float
        """

        if self._angle is not None:
            self._angle.unbind(self.on_angle)
            self._angle.z = value
            self._angle.bind(self.on_angle)

    @_check_types.do
    def on_angle(self, angle: "_angle.Angle") -> None:
        """
        Refresh the rotate buttons after the bound angle changed.

        :param angle: The bound angle.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        self.rotate_x.SetValue(angle.x)
        self.rotate_y.SetValue(angle.y)
        self.rotate_z.SetValue(angle.z)

    @_check_types.do
    def on_scale_x(self, value: float) -> None:
        """
        Write a new X scale into the selected object.

        The scale callback is unbound during the write so the change is not
        echoed back.

        :param value: Value of the X scale button.
        :type value: float
        """

        if self._scale is not None:
            self._scale.unbind(self.on_scale)
            self._scale.x = value
            self._scale.bind(self.on_scale)

    @_check_types.do
    def on_scale_y(self, value: float) -> None:
        """
        Write a new Y scale into the selected object.

        The scale callback is unbound during the write so the change is not
        echoed back.

        :param value: Value of the Y scale button.
        :type value: float
        """

        if self._scale is not None:
            self._scale.unbind(self.on_scale)
            self._scale.y = value
            self._scale.bind(self.on_scale)

    @_check_types.do
    def on_scale_z(self, value: float) -> None:
        """
        Write a new Z scale into the selected object.

        The scale callback is unbound during the write so the change is not
        echoed back.

        :param value: Value of the Z scale button.
        :type value: float
        """

        if self._scale is not None:
            self._scale.unbind(self.on_scale)
            self._scale.z = value
            self._scale.bind(self.on_scale)

    @_check_types.do
    def on_scale(self, scale: "_point.Point") -> None:
        """
        Refresh the scale buttons after the bound scale changed.

        :param scale: The bound scale.
        :type scale: :class:`~harness_designer.geometry.point.Point`
        """

        self.scale_x.SetValue(scale.x)
        self.scale_y.SetValue(scale.y)
        self.scale_z.SetValue(scale.z)

    @_check_types.do
    def on_move_x(self, value: float) -> None:
        """
        Write a new X position into the selected object.

        The position callback is unbound during the write so the change is not
        echoed back.

        :param value: Value of the X move button.
        :type value: float
        """

        if self._position is not None:
            self._position.unbind(self.on_position)
            self._position.x = value
            self._position.bind(self.on_position)

    @_check_types.do
    def on_move_y(self, value: float) -> None:
        """
        Write a new Y position into the selected object.

        The position callback is unbound during the write so the change is not
        echoed back.

        :param value: Value of the Y move button.
        :type value: float
        """

        if self._position is not None:
            self._position.unbind(self.on_position)
            self._position.y = value
            self._position.bind(self.on_position)

    @_check_types.do
    def on_move_z(self, value: float) -> None:
        """
        Write a new Z position into the selected object.

        The position callback is unbound during the write so the change is not
        echoed back.

        :param value: Value of the Z move button.
        :type value: float
        """

        if self._position is not None:
            self._position.unbind(self.on_position)
            self._position.z = value
            self._position.bind(self.on_position)

    @_check_types.do
    def on_position(self, position: "_point.Point") -> None:
        """
        Refresh the move buttons after the bound position changed.

        :param position: The bound position.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        self.move_x.SetValue(position.x)
        self.move_y.SetValue(position.y)
        self.move_z.SetValue(position.z)

    @_check_types.do
    def on_tools(self, id_: int) -> None:
        """
        Placeholder for a transform mode change; does nothing.

        :param id_: Transform tool ID.
        :type id_: int
        """

        pass  # future: notify handlers of transform mode change

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        """
        Repaint the toolbar.

        :param _: Ignored.

        :param __: Ignored.
        """

        self.repaint()

    @_check_types.do
    def Destroy(self) -> None:
        """
        Schedule the toolbar for deletion.
        """

        self.deleteLater()


# ---------------------------------------------------------------------------
# Setting3DToolbar
# ---------------------------------------------------------------------------

class Setting3DToolbar(QtWidgets.QToolBar):
    """
    Toggle buttons for the 3D viewport's display settings.

    Each button flips one configuration flag, marks itself with a checkbox and
    refreshes the 3D editor.

    Public attributes:

    * mainframe: The main application window.
    * show_aabb, show_obb, show_wireframe, show_faces, show_normals,
      show_vertices, show_reflections, show_spotlight: The ``QAction`` buttons.
    """

    ID_SHOW_SPOTLIGHT = _new_id()
    ID_SHOW_NORMALS = _new_id()
    ID_SHOW_WIREFRAME = _new_id()
    ID_SHOW_VERTICES = _new_id()
    ID_SHOW_REFLECTIONS = _new_id()

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Build the buttons from the current configuration.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        super().__init__('3D Settings', mainframe)
        self.mainframe = mainframe

        self.setObjectName('settings3d_toolbar')
        self.setMovable(True)
        self.setFloatable(True)
        self.setIconSize(QtCore.QSize(32, 32))

        icons = _image.icons

        icn = self._get_icon(
            mainframe.config.debug.rendering3d.draw_aabb, icons.aabb)

        self.show_aabb = QtGui.QAction(icn, 'Show AABB', self)
        self.show_aabb.setCheckable(False)
        self.show_aabb.triggered.connect(self.on_aabb)
        self.addAction(self.show_aabb)

        icn = self._get_icon(
            mainframe.config.debug.rendering3d.draw_obb, icons.obb)

        self.show_obb = QtGui.QAction(icn, 'Show OBB', self)
        self.show_obb.setCheckable(False)
        self.show_obb.triggered.connect(self.on_obb)
        self.addAction(self.show_obb)

        icn = self._get_icon(
            mainframe.config.debug.rendering3d.draw_edges, icons.wireframe)

        self.show_wireframe = QtGui.QAction(icn, 'Show Wireframe', self)
        self.show_wireframe.setCheckable(False)
        self.show_wireframe.triggered.connect(self.on_wireframe)
        self.addAction(self.show_wireframe)

        icn = self._get_icon(
            mainframe.config.debug.rendering3d.draw_faces, icons.faces)

        self.show_faces = QtGui.QAction(icn, 'Show Faces', self)
        self.show_faces.setCheckable(False)
        self.show_faces.triggered.connect(self.on_faces)
        self.addAction(self.show_faces)

        icn = self._get_icon(
            mainframe.config.debug.rendering3d.draw_normals, icons.normals)

        self.show_normals = QtGui.QAction(icn, 'Show Normals', self)
        self.show_normals.setCheckable(False)
        self.show_normals.triggered.connect(self.on_normals)
        self.addAction(self.show_normals)

        icn = self._get_icon(
            mainframe.config.debug.rendering3d.draw_vertices, icons.vertices)

        self.show_vertices = QtGui.QAction(icn, 'Show Vertices', self)
        self.show_vertices.setCheckable(False)
        self.show_vertices.triggered.connect(self.on_vertices)
        self.addAction(self.show_vertices)

        icn = self._get_icon(
            mainframe.config.editor_3d.floor.reflections.enable, icons.reflections)

        self.show_reflections = QtGui.QAction(icn, 'Show Reflections', self)
        self.show_reflections.setCheckable(False)
        self.show_reflections.triggered.connect(self.on_reflections)
        self.addAction(self.show_reflections)

        icn = self._get_icon(
            mainframe.config.editor_3d.headlight.enable, icons.spot_light)

        self.show_spotlight = QtGui.QAction(icn, 'Show Spotlight', self)
        self.show_spotlight.setCheckable(False)
        self.show_spotlight.triggered.connect(self.on_spotlight)
        self.addAction(self.show_spotlight)

        # Locked top-down (bird's-eye) view: composes the camera icon with
        # the lock/unlock overlay rather than the checkbox one, since this
        # isn't a simple display toggle — it also snaps/restricts the camera.
        # icn = self._get_lock_icon(mainframe.config.editor_3d.edit2d.enable)
        #
        # self.lock_top_view = QtGui.QAction(icn, 'Lock Top View', self)
        # self.lock_top_view.setCheckable(False)
        # self.lock_top_view.triggered.connect(self.on_lock_top_view)
        # self.addAction(self.lock_top_view)
        #
        # # Apply the persisted lock state to the camera at startup.
        # mainframe.editor3d.camera.SetTopDownLock(mainframe.config.editor3d.edit2d.enable)

        mainframe.addToolBar(QtCore.Qt.ToolBarArea.TopToolBarArea, self)

    @staticmethod
    @_check_types.do
    def _get_icon(state: bool, icon: "_image.Image") -> QtGui.QIcon:
        """
        Build a button icon with a checked or unchecked box on it.

        :param state: ``True`` for the checked box.
        :type state: bool

        :param icon: Base image.
        :type icon: :class:`~harness_designer.image.Image`

        :returns: The icon.
        :rtype: :class:`~PySide6.QtGui.QIcon`
        """

        if state:
            icon = icon + _image.icons.checkbox
        else:
            icon = icon + _image.icons.uncheckbox

        return _make_icon(icon)

    @staticmethod
    @_check_types.do
    def _get_lock_icon(enable: bool) -> QtGui.QIcon:
        """
        Build the camera icon with a lock or unlock overlay.

        :param enable: ``True`` for the locked icon.
        :type enable: bool

        :returns: The icon.
        :rtype: :class:`~PySide6.QtGui.QIcon`
        """

        icons = _image.icons
        return _make_icon(icons.camera + (icons.lock if enable else icons.unlock))

    @_check_types.do
    def on_wireframe(self, *_: bool) -> None:
        """
        Toggle edge (wireframe) drawing in the 3D view.

        :param _: Signal arguments; not used.
        :type _: bool
        """

        self.mainframe.config.debug.rendering3d.draw_edges = (
            not self.mainframe.config.debug.rendering3d.draw_edges)

        icn = self._get_icon(
            self.mainframe.config.debug.rendering3d.draw_edges, _image.icons.wireframe)

        self.show_wireframe.setIcon(icn)

        self.mainframe.editor3d.Refresh()

    @_check_types.do
    def on_reflections(self, *_: bool) -> None:
        """
        Toggle floor reflections in the 3D view.

        :param _: Signal arguments; not used.
        :type _: bool
        """

        self.mainframe.config.editor_3d.floor.reflections.enable = (
            not self.mainframe.config.editor_3d.floor.reflections.enable)

        icn = self._get_icon(
            self.mainframe.config.editor_3d.floor.reflections.enable, _image.icons.reflections)

        self.show_reflections.setIcon(icn)

        self.mainframe.editor3d.Refresh()

    @_check_types.do
    def on_spotlight(self, *_: bool) -> None:
        """
        Toggle the headlight in the 3D view.

        :param _: Signal arguments; not used.
        :type _: bool
        """

        self.mainframe.config.editor_3d.headlight.enable = (
            not self.mainframe.config.editor_3d.headlight.enable)

        icn = self._get_icon(
            self.mainframe.config.editor_3d.headlight.enable, _image.icons.spot_light)

        self.show_spotlight.setIcon(icn)

        self.mainframe.editor3d.Refresh()

    @_check_types.do
    def on_lock_top_view(self, *_: bool) -> None:
        """
        Refresh the 3D view for the locked top-down toggle.

        The lock itself is commented out and no button calls this.

        :param _: Signal arguments; not used.
        :type _: bool
        """

        # enable = not self.mainframe.config.editor_3d.edit2d.enable
        #
        # self.mainframe.editor_3d.camera.SetTopDownLock(enable)
        #
        # self.lock_top_view.setIcon(self._get_lock_icon(enable))

        self.mainframe.editor3d.Refresh()

    @_check_types.do
    def on_normals(self, *_: bool) -> None:
        """
        Toggle normal drawing in the 3D view.

        :param _: Signal arguments; not used.
        :type _: bool
        """

        self.mainframe.config.debug.rendering3d.draw_normals = (
            not self.mainframe.config.debug.rendering3d.draw_normals)

        icn = self._get_icon(
            self.mainframe.config.debug.rendering3d.draw_normals, _image.icons.normals)

        self.show_normals.setIcon(icn)

        self.mainframe.editor3d.Refresh()

    @_check_types.do
    def on_vertices(self, *_: bool) -> None:
        """
        Toggle vertex drawing in the 3D view.

        :param _: Signal arguments; not used.
        :type _: bool
        """

        self.mainframe.config.debug.rendering3d.draw_vertices = (
            not self.mainframe.config.debug.rendering3d.draw_vertices)

        icn = self._get_icon(
            self.mainframe.config.debug.rendering3d.draw_vertices, _image.icons.vertices)

        self.show_vertices.setIcon(icn)

        self.mainframe.editor3d.Refresh()

    @_check_types.do
    def on_aabb(self, *_: bool) -> None:
        """
        Toggle axis aligned bounding box drawing in the 3D view.

        :param _: Signal arguments; not used.
        :type _: bool
        """

        self.mainframe.config.debug.rendering3d.draw_aabb = (
            not self.mainframe.config.debug.rendering3d.draw_aabb)

        icn = self._get_icon(
            self.mainframe.config.debug.rendering3d.draw_aabb, _image.icons.aabb)

        self.show_aabb.setIcon(icn)

        self.mainframe.editor3d.Refresh()

    @_check_types.do
    def on_faces(self, *_: bool) -> None:
        """
        Toggle face drawing in the 3D view.

        :param _: Signal arguments; not used.
        :type _: bool
        """

        self.mainframe.config.debug.rendering3d.draw_faces = (
            not self.mainframe.config.debug.rendering3d.draw_faces)

        icn = self._get_icon(
            self.mainframe.config.debug.rendering3d.draw_faces, _image.icons.faces)

        self.show_faces.setIcon(icn)

        self.mainframe.editor3d.Refresh()

    @_check_types.do
    def on_obb(self, *_: bool) -> None:
        """
        Toggle oriented bounding box drawing in the 3D view.

        :param _: Signal arguments; not used.
        :type _: bool
        """

        self.mainframe.config.debug.rendering3d.draw_obb = (
            not self.mainframe.config.debug.rendering3d.draw_obb)

        icn = self._get_icon(
            self.mainframe.config.debug.rendering3d.draw_obb, _image.icons.obb)

        self.show_obb.setIcon(icn)

        self.mainframe.editor3d.Refresh()

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        """
        Repaint the toolbar.

        :param _: Ignored.

        :param __: Ignored.
        """

        self.repaint()

    @_check_types.do
    def Destroy(self) -> None:
        """
        Schedule the toolbar for deletion.
        """

        self.deleteLater()


# ---------------------------------------------------------------------------
# PegBoardToolbar
# ---------------------------------------------------------------------------

class PegBoardToolbar(QtWidgets.QToolBar):
    """
    Interaction settings toolbar of the peg board editor.

    It holds the grid snap button
    (:class:`~harness_designer.ui.toolbar.pegboard_snap_button.PegboardSnapButton`),
    the drag mode button
    (:class:`~harness_designer.ui.toolbar.pegboard_drag_mode_button.PegboardDragModeButton`)
    and the "Rope Pull" check box.

    It is a toolbar of its own because none of the others share this theme:
    ``EditorObjectToolbar`` is about object transforms, ``Setting3DToolbar``
    about the 3D viewport's display toggles and ``GeneralToolbar`` about
    application level dialogs, not per-viewport interaction state. It follows
    the "toolbars are global, not per-editor-focus" convention and is built by
    the main frame alongside the others.

    Public attributes:

    * mainframe: The main application window.
    * pegboard_snap, pegboard_drag_mode, rope_pull: The three controls.
    """

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Build the controls from the saved peg board settings.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self.mainframe = mainframe

        super().__init__('Peg Board', mainframe)
        self.setObjectName('pegboard_toolbar')
        self.setMovable(True)
        self.setFloatable(True)
        self.setIconSize(QtCore.QSize(32, 32))

        # Grid snap: left click toggles (checkbox overlay shows the state),
        # right click opens the manual-spacing popup. Always enabled -- it
        # is a mode setting, not an object property.
        grid_config = _config.Config.editor_pegboard.floor

        icons = _image.icons
        self.pegboard_snap = _psb.PegboardSnapButton(
            self, 'Grid Snap',
            _make_icon(icons.mip_mapping + icons.checkbox),
            _make_icon(icons.mip_mapping + icons.uncheckbox))

        self.pegboard_snap.SetManualSpacing(grid_config.manual_snap_spacing)
        self.pegboard_snap.SetSnapEnabled(grid_config.snap)

        self.pegboard_snap.snapEnabledChanged.connect(self._on_snap_enabled)
        self.pegboard_snap.manualSpacingChanged.connect(self._on_manual_spacing)
        self.addWidget(self.pegboard_snap)

        # Drag mode: "clamp" (dragging stops at each segment's length
        # limit) or "pull" (dragging past a taut segment pulls the
        # neighboring point along instead). A mode setting, not an object
        # property -- always enabled, same convention as the grid-snap
        # button above.
        self.pegboard_drag_mode = _pdmb.PegboardDragModeButton(self)
        self.pegboard_drag_mode.SetDragMode(
            _config.Config.editor_pegboard.drag_handler.mode)
        self.pegboard_drag_mode.dragModeChanged.connect(self._on_drag_mode)
        self.addWidget(self.pegboard_drag_mode)

        # Rope pull: checked = the peg-board rope-pull solver runs; unchecked =
        # drags are limited only by each chain's own 3D length (the older
        # per-edge clamp). Read by the drag handlers on every drag, so no
        # restart is needed.
        self.rope_pull = QtWidgets.QCheckBox('Rope Pull', self)
        self.rope_pull.setChecked(bool(_config.Config.editor_pegboard.rope_pull.enabled))
        self.rope_pull.toggled.connect(self._on_rope_pull)
        self.addWidget(self.rope_pull)

        mainframe.addToolBar(QtCore.Qt.ToolBarArea.TopToolBarArea, self)

    @staticmethod
    @_check_types.do
    def _on_snap_enabled(enabled: bool) -> None:
        """
        Save the grid snap on/off state to the configuration.

        :param enabled: New state.
        :type enabled: bool
        """

        _config.Config.editor_pegboard.floor.snap = bool(enabled)

    @staticmethod
    @_check_types.do
    def _on_manual_spacing(value: float | None) -> None:
        """
        Save the manual grid spacing to the configuration.

        :param value: Spacing in millimetres, or ``None`` for "Auto".
        :type value: float | None
        """

        _config.Config.editor_pegboard.floor.manual_snap_spacing = (
            None if value is None else float(value))

    @staticmethod
    @_check_types.do
    def _on_drag_mode(mode: str) -> None:
        """
        Save the drag mode to the configuration.

        :param mode: ``'clamp'`` or ``'pull'``.
        :type mode: str
        """

        _config.Config.editor_pegboard.drag_handler.mode = mode

    @staticmethod
    @_check_types.do
    def _on_rope_pull(enabled: bool) -> None:
        """
        Save whether the rope pull solver runs during drags.

        When off, drags are limited only by each chain's own 3D length. The drag
        handlers read the setting on every drag, so no restart is needed.

        :param enabled: New state.
        :type enabled: bool
        """

        _config.Config.editor_pegboard.rope_pull.enabled = bool(enabled)

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        """
        Repaint the toolbar.

        :param _: Ignored.

        :param __: Ignored.
        """

        self.repaint()

    @_check_types.do
    def Destroy(self) -> None:
        """
        Schedule the toolbar for deletion.
        """

        self.deleteLater()


# ---------------------------------------------------------------------------
# GeneralToolbar
# ---------------------------------------------------------------------------

class GeneralToolbar(QtWidgets.QToolBar):
    """
    Application level toolbar.

    Buttons for the web browser, script editor, ray tracing, settings, tools,
    database connection and bill of materials.

    Public attributes:

    * mainframe: The main application window.
    """

    ID_BROWSER = _new_id()
    ID_SCRIPT_EDITOR = _new_id()
    ID_RAY_TRACING = _new_id()
    ID_SETTINGS = _new_id()
    ID_TOOLS = _new_id()
    ID_CONNECT = _new_id()
    ID_BOM = _new_id()

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Build the toolbar buttons.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self.mainframe = mainframe

        super().__init__('General', mainframe)
        self.setObjectName('general_toolbar')
        self.setMovable(True)
        self.setFloatable(True)
        self.setIconSize(QtCore.QSize(32, 32))

        @_check_types.do
        def _push(id_: int, label: str, icon: QtGui.QIcon, slot: Callable[[], None]) -> QtGui.QAction:
            """
            Add one button to the toolbar.

            :param id_: ID stored as the action's data.
            :type id_: int

            :param label: Text and tooltip.
            :type label: str

            :param icon: Button icon.
            :type icon: :class:`~PySide6.QtGui.QIcon`

            :param slot: Called when the button is triggered.
            :type slot: Callable[[], None]

            :returns: The added action.
            :rtype: :class:`~PySide6.QtGui.QAction`
            """

            act = QtGui.QAction(icon, label, self)
            act.setToolTip(label)
            act.setData(id_)
            act.triggered.connect(slot)
            self.addAction(act)
            return act

        icons = _image.icons
        _push(self.ID_BROWSER, 'Internet', _make_icon(icons.internet), self.on_browser)
        _push(self.ID_SCRIPT_EDITOR, 'Script Editor', _make_icon(icons.note_pen), self.on_script_editor)
        _push(self.ID_RAY_TRACING, 'Ray Tracing', _make_icon(icons.camera), self.on_ray_tracing)
        _push(self.ID_SETTINGS, 'Settings', _make_icon(icons.settings), self.on_settings)
        _push(self.ID_TOOLS, 'Tools', _make_icon(icons.tool), self.on_tools)
        _push(self.ID_CONNECT, 'Connect Database', _make_icon(icons.connect), self.on_database)
        _push(self.ID_BOM, 'BOM', _make_icon(icons.bom), self.on_bom)

        mainframe.addToolBar(QtCore.Qt.ToolBarArea.TopToolBarArea, self)

    @_check_types.do
    def on_browser(self, checked: bool = False) -> None:
        """
        Open the scraper's Web Browser dock (created the first time).

        :param checked: Unused; present to match the ``QAction.triggered`` signal.
        :type checked: bool
        """

        self.mainframe.show_scraper_browser()

    @_check_types.do
    def on_script_editor(self, checked: bool = False) -> None:
        """
        Open the scraper's Script Editor dock (created the first time).

        :param checked: Unused; present to match the ``QAction.triggered`` signal.
        :type checked: bool
        """

        self.mainframe.show_script_editor()

    @_check_types.do
    def on_ray_tracing(self, checked: bool = False) -> None:
        """
        Open the ray tracing dialog (created the first time).

        :param checked: Unused; present to match the ``QAction.triggered`` signal.
        :type checked: bool
        """

        self.mainframe.show_ray_tracing()

    @_check_types.do
    def on_settings(self, checked: bool = False) -> None:
        """
        Placeholder for the "Settings" button; does nothing.

        :param checked: Unused; present to match the ``QAction.triggered`` signal.
        :type checked: bool
        """

        pass

    @_check_types.do
    def on_tools(self, checked: bool = False) -> None:
        """
        Placeholder for the "Tools" button; does nothing.

        :param checked: Unused; present to match the ``QAction.triggered`` signal.
        :type checked: bool
        """

        pass

    @_check_types.do
    def on_database(self, checked: bool = False) -> None:
        """
        Placeholder for the "Connect Database" button; does nothing.

        :param checked: Unused; present to match the ``QAction.triggered`` signal.
        :type checked: bool
        """

        pass

    @_check_types.do
    def on_bom(self, checked: bool = False) -> None:
        """
        Open the BOM Builder dialog for the current project.

        :param checked: Unused; present to match the ``QAction.triggered`` signal.
        :type checked: bool
        """

        from ..dialogs.bom_dialog import BomDialog

        dlg = BomDialog(self.mainframe)
        try:
            dlg.exec()
        finally:
            dlg.deleteLater()

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        """
        Repaint the toolbar.

        :param _: Ignored.

        :param __: Ignored.
        """

        self.repaint()

    @_check_types.do
    def Destroy(self) -> None:
        """
        Schedule the toolbar for deletion.
        """

        self.deleteLater()
