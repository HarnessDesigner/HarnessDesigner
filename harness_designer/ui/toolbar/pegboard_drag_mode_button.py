# © 2025-2026 Kevin G. Schlosser

"""
PegboardDragModeButton — QToolButton that switches the Peg Board Editor's
drag-repositioning behavior between "clamp" and "pull"
(see ``Config.editor_pegboard.drag.mode`` /
``gl.canvas_pegboard.canvas.Canvas._propagate_pull``).

Unlike :class:`~harness_designer.ui.toolbar.pegboard_snap_button.PegboardSnapButton`,
there is no secondary setting to adjust with a right-click popup -- this is
a plain binary switch, so only the left-click-toggles half of that
button's interaction shape is mirrored here. Left-clicking flips between
the two modes; the button's own text shows which one is currently active
("Clamp"/"Pull") rather than a checkbox-overlay icon, since there is no
existing icon asset for either concept.
"""

from PySide6 import QtCore
from PySide6 import QtWidgets
from ... import check_types as _check_types


class PegboardDragModeButton(QtWidgets.QToolButton):
    """
    Toolbar button switching the peg board's drag mode.

    Left click toggles between "clamp" (dragging stops at each segment's length
    limit) and "pull" (dragging past a taut segment pulls the neighboring point
    along instead of stopping). The button text shows the active mode.

    Public signals:

    * dragModeChanged: Emitted with ``'clamp'`` or ``'pull'`` when the user
                       changes the mode.
    """

    dragModeChanged: QtCore.SignalInstance = QtCore.Signal(str)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the button in "clamp" mode.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        super().__init__(parent)

        self._mode = 'clamp'

        self.setCheckable(False)
        self.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.setFixedHeight(55)
        self.setFixedWidth(72)

        self.clicked.connect(self._on_clicked)

        self._refresh()

    # ── public API ─────────────────────────────────────────────────────────

    @_check_types.do
    def GetDragMode(self) -> str:
        """
        Return the current drag mode.

        :returns: ``'clamp'`` or ``'pull'``.
        :rtype: str
        """

        return self._mode

    @_check_types.do
    def SetDragMode(self, mode: str) -> None:
        """
        Set the drag mode without emitting a signal.

        :param mode: ``'pull'``; any other value selects "clamp".
        :type mode: str
        """

        self._mode = 'pull' if mode == 'pull' else 'clamp'
        self._refresh()

    # ── internals ──────────────────────────────────────────────────────────

    @_check_types.do
    def _on_clicked(self, _: bool = False) -> None:
        """
        Toggle the mode and emit ``dragModeChanged``.

        :param _: Checked state from the ``clicked`` signal; not used.
        :type _: bool
        """

        self._mode = 'pull' if self._mode == 'clamp' else 'clamp'
        self._refresh()
        self.dragModeChanged.emit(self._mode)

    @_check_types.do
    def _refresh(self) -> None:
        """
        Update the button text and tooltip for the mode.
        """

        label = 'Pull' if self._mode == 'pull' else 'Clamp'
        self.setText(label)
        self.setToolTip(
            f'Drag mode: {label}\n'
            'Click to switch between "Clamp" (dragging stops at each '
            'segment\'s length limit) and "Pull" (dragging past a taut '
            'segment pulls the neighboring point along).')
