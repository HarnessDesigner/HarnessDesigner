# © 2025-2026 Kevin G. Schlosser

"""
The schematic editor's toolbar: placing a symbol and drawing a trace, a box or a line.
"""

from typing import TYPE_CHECKING
from collections.abc import Callable

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from ... import image as _image
from ...add_handlers import base as _base
from ...add_handlers.editor_schematic import housing_pick as _housing_pick
from ...objects.objects_schematic import electrical_symbol as _symbol_view
from ...add_handlers.editor_schematic import electrical_trace as _add_trace
from ...add_handlers.editor_schematic import electrical_shape as _add_shape
from ...database.project_db import pjt_electrical_shape as _pjt_shape
from ...objects.objects_schematic import electrical_shape as _shape_view
from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from ...shapes import symbols as _symbols
from ..widgets import symbol_search as _symbol_search
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import mainframe as _mainframe
    from ... import objects as _objects


# the smallest a symbol's image is shown at
_MIN_IMAGE = 32


def _drawn_icon(draw: Callable[[QtGui.QPainter], None]) -> QtGui.QIcon:
    """
    Make a button image of black lines.

    :param draw: Draws on a 32 by 32 image.
    :type draw: Callable[[:class:`~PySide6.QtGui.QPainter`], None]

    :returns: The icon.
    :rtype: :class:`~PySide6.QtGui.QIcon`
    """

    pixmap = QtGui.QPixmap(_MIN_IMAGE, _MIN_IMAGE)
    pixmap.fill(QtCore.Qt.GlobalColor.transparent)

    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0), 3))
    draw(painter)
    painter.end()

    return QtGui.QIcon(pixmap)


def _draw_styles(painter: QtGui.QPainter) -> None:
    """
    Draw the line style button's image: a solid, a dashed and a dotted line.

    :param painter: Paints a 32 by 32 image.
    :type painter: :class:`~PySide6.QtGui.QPainter`
    """

    for y, style in ((8, QtCore.Qt.PenStyle.SolidLine), (16, QtCore.Qt.PenStyle.DashLine),
                     (24, QtCore.Qt.PenStyle.DotLine)):
        painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0), 2, style))
        painter.drawLine(3, y, 29, y)


def _draw_relief(painter: QtGui.QPainter) -> None:
    """
    Draw the box edge button's image: a square with light and dark edges.

    :param painter: Paints a 32 by 32 image.
    :type painter: :class:`~PySide6.QtGui.QPainter`
    """

    painter.fillRect(6, 6, 20, 20, QtGui.QColor(140, 140, 140))
    painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255), 3))
    painter.drawLine(5, 27, 5, 5)
    painter.drawLine(5, 5, 27, 5)
    painter.setPen(QtGui.QPen(QtGui.QColor(30, 30, 30), 3))
    painter.drawLine(27, 5, 27, 27)
    painter.drawLine(27, 27, 5, 27)


class SchematicToolbar(QtWidgets.QToolBar):
    """
    Toolbar with the symbol, trace, box and line tools, the line width and the line style.

    It is enabled only while the schematic editor is the active view. A tool stays
    armed until the main toolbar's select button, or another tool, is picked.

    Public attributes:

    * mainframe: The main application window.
    * symbol_button: Places the chosen symbol; its arrow opens the list.
    * symbol_search: The list of symbols in the drop down.
    * trace_action: Draws a trace.
    * box_button: Draws a box; its arrow picks how opaque its fill is.
    * line_button: Draws lines; its arrow picks their arrow heads.
    * width_spin: Line width for the armed box or line tool.
    * style_button: Outline style of the armed box or line tool.
    * relief_button: Flat, raised or recessed edge of the boxes drawn next.
    """

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Build the toolbar buttons.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self.mainframe = mainframe
        self._part_id: bytes | None = None
        self._pick: "_housing_pick.HousingPick | None" = None
        # outline style of each of the two shape tools
        self._outlines = {_pjt_shape.KIND_BOX: _pjt_shape.OUTLINE_SOLID,
                          _pjt_shape.KIND_LINE: _pjt_shape.OUTLINE_SOLID}
        self._fill: int = 25
        self._width: int = 2
        self._arrows: int = _pjt_shape.ARROW_NONE
        self._relief: int = _pjt_shape.RELIEF_FLAT
        # which of the two shape tools is armed
        self._shape_kind: int | None = None

        super().__init__('Schematic', mainframe)
        self.setObjectName('schematic_toolbar')
        self.setMovable(True)
        self.setFloatable(True)
        self.setIconSize(QtCore.QSize(_MIN_IMAGE, _MIN_IMAGE))

        self.symbol_button = QtWidgets.QToolButton(self)
        self.symbol_button.setText('Symbol')
        self.symbol_button.setToolTip('Add Symbol')
        self.symbol_button.setCheckable(True)
        self.symbol_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.symbol_button.clicked.connect(self._on_symbol)

        menu = QtWidgets.QMenu(self.symbol_button)
        self.symbol_search = _symbol_search.SymbolSearch(menu)
        self.symbol_search.chosen.connect(self._on_chosen)
        widget_action = QtWidgets.QWidgetAction(menu)
        widget_action.setDefaultWidget(self.symbol_search)
        menu.addAction(widget_action)
        menu.aboutToShow.connect(self._on_menu)
        self.symbol_button.setMenu(menu)
        self.addWidget(self.symbol_button)

        self.trace_action = QtGui.QAction(
            QtGui.QIcon(_image.icons.hor_vert.resize(_MIN_IMAGE, _MIN_IMAGE).pixmap), 'Add Trace', self)
        self.trace_action.setToolTip('Add Trace')
        self.trace_action.setCheckable(True)
        self.trace_action.triggered.connect(self._on_trace)
        self.addAction(self.trace_action)

        self.box_button = QtWidgets.QToolButton(self)
        self.box_button.setText('Box')
        self.box_button.setToolTip('Add Box')
        self.box_button.setIcon(_drawn_icon(lambda painter: painter.drawRect(4, 7, 24, 18)))
        self.box_button.setCheckable(True)
        self.box_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.box_button.clicked.connect(self._on_box)

        fills = QtWidgets.QMenu(self.box_button)
        group = QtGui.QActionGroup(fills)

        for percent in (0, 25, 50, 75, 100):
            action = fills.addAction(f'Fill: {percent}%')
            action.setCheckable(True)
            action.setChecked(percent == self._fill)
            action.triggered.connect(lambda _=False, value=percent: self._on_fill(value))
            group.addAction(action)

        self.box_button.setMenu(fills)
        self.addWidget(self.box_button)

        self.line_button = QtWidgets.QToolButton(self)
        self.line_button.setText('Line')
        self.line_button.setToolTip('Add Line')
        self.line_button.setIcon(_drawn_icon(lambda painter: painter.drawLine(4, 28, 28, 4)))
        self.line_button.setCheckable(True)
        self.line_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.line_button.clicked.connect(self._on_line)

        heads = QtWidgets.QMenu(self.line_button)
        head_group = QtGui.QActionGroup(heads)

        for name, arrows in (('No Arrows', _pjt_shape.ARROW_NONE), ('Arrow at Start', _pjt_shape.ARROW_START),
                             ('Arrow at End', _pjt_shape.ARROW_END), ('Arrows at Both Ends', _pjt_shape.ARROW_BOTH)):
            action = heads.addAction(name)
            action.setCheckable(True)
            action.setChecked(arrows == self._arrows)
            action.triggered.connect(lambda _=False, value=arrows: self._on_arrows(value))
            head_group.addAction(action)

        self.line_button.setMenu(heads)
        self.addWidget(self.line_button)

        self.width_spin = QtWidgets.QSpinBox(self)
        self.width_spin.setToolTip('Line Width')
        self.width_spin.setRange(1, 20)
        self.width_spin.setValue(self._width)
        self.width_spin.setPrefix('Width: ')
        self.width_spin.valueChanged.connect(self._on_width)
        self.width_spin.setEnabled(False)
        self.addWidget(self.width_spin)

        self.style_button = QtWidgets.QToolButton(self)
        self.style_button.setText('Line Style')
        self.style_button.setToolTip('Line Style')
        self.style_button.setIcon(_drawn_icon(_draw_styles))
        self.style_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)

        styles = QtWidgets.QMenu(self.style_button)
        style_group = QtGui.QActionGroup(styles)
        self._style_actions: dict[int, QtGui.QAction] = {}

        for name, outline in reversed(_shape_view.OUTLINE_NAMES):
            action = styles.addAction(name)
            action.setCheckable(True)
            action.triggered.connect(lambda _=False, o=outline: self._on_outline(o))
            style_group.addAction(action)
            self._style_actions[outline] = action

        styles.aboutToShow.connect(self._on_style_menu)
        self.style_button.setMenu(styles)
        self.style_button.setEnabled(False)
        self.addWidget(self.style_button)

        self.relief_button = QtWidgets.QToolButton(self)
        self.relief_button.setText('Box Edge')
        self.relief_button.setToolTip('Box Edge')
        self.relief_button.setIcon(_drawn_icon(_draw_relief))
        self.relief_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)

        reliefs = QtWidgets.QMenu(self.relief_button)
        relief_group = QtGui.QActionGroup(reliefs)

        for name, relief in (('Flat', _pjt_shape.RELIEF_FLAT), ('Raised', _pjt_shape.RELIEF_RAISED),
                             ('Recessed', _pjt_shape.RELIEF_RECESSED)):
            action = reliefs.addAction(name)
            action.setCheckable(True)
            action.setChecked(relief == self._relief)
            action.triggered.connect(lambda _=False, value=relief: self._on_relief(value))
            relief_group.addAction(action)

        self.relief_button.setMenu(reliefs)
        self.relief_button.setEnabled(False)
        self.addWidget(self.relief_button)

        self.iconSizeChanged.connect(self._on_icon_size)

        for button in (self.symbol_button, self.box_button, self.line_button, self.style_button,
                       self.relief_button):
            self.toolButtonStyleChanged.connect(button.setToolButtonStyle)

        self._on_icon_size(self.iconSize())

        mainframe.editor_toolbar.modeChanged.connect(self._on_mode_changed)
        mainframe.addToolBar(QtCore.Qt.ToolBarArea.TopToolBarArea, self)

    @_check_types.do
    def set_active_view(self, view_key: str) -> None:
        """
        Enable the toolbar for the schematic editor only.

        :param view_key: ``'editor3d'``, ``'editor2d'`` or ``'editor_pegboard'``.
        :type view_key: str
        """

        active = view_key == 'editor2d'

        if not active and self._pick is not None:
            self._cancel()

        # the widgets rather than the bar, which the main frame disables while a project loads
        self.symbol_button.setEnabled(active)
        self.trace_action.setEnabled(active)
        self.box_button.setEnabled(active)
        self.line_button.setEnabled(active)

    @property
    @_check_types.do
    def image_height(self) -> int:
        """
        Height the symbols' images are shown at.

        :returns: The toolbar's icon size, never below 32.
        :rtype: int
        """

        return max(_MIN_IMAGE, self.iconSize().height())

    @_check_types.do
    def _on_icon_size(self, _: QtCore.QSize) -> None:
        """
        Size the symbol button's image with the toolbars' icon size.
        """

        self.symbol_button.setIconSize(_symbol_search.image_size(self.image_height))
        self.box_button.setIconSize(self.iconSize())
        self.line_button.setIconSize(self.iconSize())
        self.style_button.setIconSize(self.iconSize())
        self.relief_button.setIconSize(self.iconSize())

    @_check_types.do
    def _on_menu(self) -> None:
        """
        List the symbols as the drop down opens, so added ones are in it.
        """

        parts = list(self.mainframe.global_db.electrical_symbols_table)
        self.symbol_search.fill(parts, self.image_height)
        # the menu takes the focus as it opens
        QtCore.QTimer.singleShot(0, self.symbol_search.search.setFocus)

    @_check_types.do
    def _on_chosen(self, part_id: bytes) -> None:
        """
        Put the picked symbol on the button and wait for a click to place it.

        :param part_id: Row id of the symbol.
        :type part_id: bytes
        """

        self.symbol_button.menu().close()

        part = self.mainframe.global_db.electrical_symbols_table[part_id]
        name = _symbols.display_name(part.name)

        self._part_id = part_id
        self.symbol_button.setIcon(_symbol_search.symbol_icon(part.icon_path, self.symbol_button))
        self.symbol_button.setText(name)
        self.symbol_button.setToolTip(f'Add Symbol: {name}')
        self._arm_symbol()

    @_check_types.do
    def _on_symbol(self, checked: bool = False) -> None:
        """
        The symbol button was pressed.

        :param checked: Whether it is now down.
        :type checked: bool
        """

        if self._part_id is None:
            self.symbol_button.setChecked(False)
            self.symbol_button.showMenu()
        elif checked:
            self._arm_symbol()
        else:
            self._cancel()

    @_check_types.do
    def _on_trace(self, checked: bool = False) -> None:
        """
        The trace button was pressed.

        :param checked: Whether it is now down.
        :type checked: bool
        """

        if checked:
            self._arm(self._start_trace, self.trace_action.setChecked)
        else:
            self._cancel()

    @_check_types.do
    def _on_box(self, checked: bool = False) -> None:
        """
        The box button was pressed.

        :param checked: Whether it is now down.
        :type checked: bool
        """

        if checked:
            self._arm_box()
        else:
            self._cancel()

    @_check_types.do
    def _on_outline(self, outline: int) -> None:
        """
        An outline style was picked for the armed shape tool.

        :param outline: One of the ``OUTLINE_*`` styles.
        :type outline: int
        """

        if self._shape_kind is not None:
            self._outlines[self._shape_kind] = outline

    @_check_types.do
    def _on_style_menu(self) -> None:
        """
        Show the armed tool's style; only a box can do without its outline.
        """

        box = self._shape_kind == _pjt_shape.KIND_BOX
        self._style_actions[_pjt_shape.OUTLINE_NONE].setVisible(box)

        if self._shape_kind is not None:
            self._style_actions[self._outlines[self._shape_kind]].setChecked(True)

    @_check_types.do
    def _on_fill(self, percent: int) -> None:
        """
        A fill was picked: use it from now on and draw boxes with it.

        :param percent: How opaque the fill is.
        :type percent: int
        """

        self._fill = percent
        self._arm_box()

    @_check_types.do
    def _on_relief(self, relief: int) -> None:
        """
        An edge look was picked: use it from now on and draw boxes with it.

        :param relief: One of the ``RELIEF_*`` values.
        :type relief: int
        """

        self._relief = relief
        self._arm_box()

    @_check_types.do
    def _on_arrows(self, arrows: int) -> None:
        """
        Arrow heads were picked: use them from now on and draw lines with them.

        :param arrows: One of the ``ARROW_*`` values.
        :type arrows: int
        """

        self._arrows = arrows
        self._arm(self._start_line, self.line_button.setChecked, _pjt_shape.KIND_LINE)

    @_check_types.do
    def _on_width(self, width: int) -> None:
        """
        The lines and box outlines drawn from now on are this wide.

        :param width: Width steps (see ``electrical_shape.WIDTH_UNIT``).
        :type width: int
        """

        self._width = width

    @_check_types.do
    def _on_line(self, checked: bool = False) -> None:
        """
        The line button was pressed.

        :param checked: Whether it is now down.
        :type checked: bool
        """

        if checked:
            self._arm(self._start_line, self.line_button.setChecked, _pjt_shape.KIND_LINE)
        else:
            self._cancel()

    @_check_types.do
    def _arm_box(self) -> None:
        """
        Arm the box tool.
        """

        self._arm(self._start_box, self.box_button.setChecked, _pjt_shape.KIND_BOX)

    @_check_types.do
    def _arm_symbol(self) -> None:
        """
        Wait for a click in a housing to put the chosen symbol at.
        """

        self._arm(self._place_symbol, self.symbol_button.setChecked, on_hover=self._hover_symbol)

    @_check_types.do
    def _cancel(self) -> None:
        """
        Put the armed tool away and go back to selecting.
        """

        self.mainframe.editor_toolbar.select_mode_select()

    @_check_types.do
    def _on_mode_changed(self, _: int) -> None:
        """
        A main toolbar button was pressed: put the armed tool away.
        """

        if self._pick is not None:
            self._pick.end()

    @_check_types.do
    def _arm(self, on_pick: object, set_checked: object, shape_kind: int | None = None,
             on_hover: object = None) -> None:
        """
        Arm a tool.

        :param on_pick: What to do with a click in a housing.
        :type on_pick: Callable

        :param set_checked: Shows the button down or up.
        :type set_checked: Callable

        :param shape_kind: Line or box for those two tools, which have a line style.
        :type shape_kind: int | None

        :param on_hover: What to do as the pointer moves, for a tool that previews.
        :type on_hover: Callable | None
        """

        # puts away whatever else is armed or being placed
        self._cancel()
        self.mainframe.editor_toolbar.deselect_mode()

        canvas = self.mainframe.editor2d.editor

        def _end() -> None:
            """
            Put the button back up.
            """

            self._pick = None
            self._shape_kind = None
            _symbol_view.clear_preview(self.mainframe)
            self.style_button.setEnabled(False)
            self.width_spin.setEnabled(False)
            self.relief_button.setEnabled(False)
            set_checked(False)

        self._pick = _housing_pick.HousingPick(canvas, on_pick, _end, on_hover)
        canvas.active_handler_obj = self._pick
        self._shape_kind = shape_kind
        self.style_button.setEnabled(shape_kind is not None)
        self.width_spin.setEnabled(shape_kind is not None)
        self.relief_button.setEnabled(shape_kind == _pjt_shape.KIND_BOX)
        set_checked(True)

    @_check_types.do
    def _place_symbol(self, housing: "_objects.ObjectBase", x: float, z: float, _: _point.Point) -> None:
        """
        Put the chosen symbol where the housing was clicked.

        :param housing: The housing object.
        :type housing: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param x: X coordinate.
        :type x: float

        :param z: Z coordinate.
        :type z: float
        """

        _symbol_view.clear_preview(self.mainframe)
        _symbol_view.ElectricalSymbol.add_at(self.mainframe, housing, self._part_id, x, z)

    @_check_types.do
    def _hover_symbol(self, hit: "tuple[_objects.ObjectBase, float, float] | None") -> None:
        """
        Show the chosen symbol where a click would put it.

        :param hit: The housing under the pointer and the x and z, or ``None`` outside every housing.
        :type hit: tuple[:class:`~harness_designer.objects.object_base.ObjectBase`, float, float] | None
        """

        if hit is None or self._part_id is None:
            _symbol_view.clear_preview(self.mainframe)
            return

        _symbol_view.show_preview(self.mainframe, hit[0].db_obj.db_id, self._part_id, hit[1], hit[2])

    @_check_types.do
    def _start_trace(self, housing: "_objects.ObjectBase", _: float, __: float,
                     mouse_pos: _point.Point) -> "_base.AddHandlerBase":
        """
        Start a trace in the housing clicked, its first point where the click was.

        :param housing: The housing object.
        :type housing: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param mouse_pos: Mouse position of the click.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The session.
        :rtype: :class:`~harness_designer.add_handlers.base.AddHandlerBase`
        """

        return self._start(_add_trace.ElectricalTrace(self.mainframe.editor2d.editor, housing), mouse_pos)

    @_check_types.do
    def _start_box(self, housing: "_objects.ObjectBase", _: float, __: float,
                   mouse_pos: _point.Point) -> "_base.AddHandlerBase":
        """
        Start a box in the housing clicked, its first corner where the click was.

        :param housing: The housing object.
        :type housing: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param mouse_pos: Mouse position of the click.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The session.
        :rtype: :class:`~harness_designer.add_handlers.base.AddHandlerBase`
        """

        session = _add_shape.ElectricalShape(
            self.mainframe.editor2d.editor, housing, _pjt_shape.KIND_BOX,
            self._outlines[_pjt_shape.KIND_BOX], self._width, self._fill,
            relief=self._relief)

        return self._start(session, mouse_pos)

    @_check_types.do
    def _start_line(self, housing: "_objects.ObjectBase", _: float, __: float,
                    mouse_pos: _point.Point) -> "_base.AddHandlerBase":
        """
        Start a line in the housing clicked, its first end where the click was.

        :param housing: The housing object.
        :type housing: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param mouse_pos: Mouse position of the click.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The session.
        :rtype: :class:`~harness_designer.add_handlers.base.AddHandlerBase`
        """

        session = _add_shape.ElectricalShape(
            self.mainframe.editor2d.editor, housing, _pjt_shape.KIND_LINE,
            self._outlines[_pjt_shape.KIND_LINE], self._width, self._fill, self._arrows)

        return self._start(session, mouse_pos)

    @_check_types.do
    def _start(self, session: "_base.AddHandlerBase", mouse_pos: _point.Point) -> "_base.AddHandlerBase":
        """
        Give a new drawing session the click that started it.

        :param session: The session.
        :type session: :class:`~harness_designer.add_handlers.base.AddHandlerBase`

        :param mouse_pos: Mouse position of the click.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The session.
        :rtype: :class:`~harness_designer.add_handlers.base.AddHandlerBase`
        """

        session(mouse_pos, mouse_pos, False, _interaction.MouseInteraction.LEFT_UP, None)
        return session
