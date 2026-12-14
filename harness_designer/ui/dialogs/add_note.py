# © 2025-2026 Kevin G. Schlosser

"""
Dialog for entering the text and appearance of a project note.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets

from ..widgets import text_ctrl as _text_ctrl
from ..widgets import choice_ctrl as _choice_ctrl
from ..widgets import int_ctrl as _int_ctrl
from ..widgets import color_ctrl as _color_ctrl
from . import dialog_base as _dialog_base
from ... import check_types as _check_types
from ... import ocp_ops as _ocp_ops


if TYPE_CHECKING:
    from ... import ui as _ui


TEXT_ALIGN = ['Left', 'Center', 'Right']
TEXT_ALIGN_MAPPING = [_ocp_ops.TextAlign.LEFT.value,
                      _ocp_ops.TextAlign.CENTER.value,
                      _ocp_ops.TextAlign.RIGHT.value]


FONT_STYLE = ['Regular', 'Bold', 'Italic', 'Bold Italic']
FONT_STYLE_MAPPING = [_ocp_ops.FontStyle.REGULAR.value,
                      _ocp_ops.FontStyle.BOLD.value,
                      _ocp_ops.FontStyle.ITALIC.value,
                      _ocp_ops.FontStyle.BOLDITALIC.value]


class AddNoteDialog(_dialog_base.BaseDialog):
    """
    Dialog that asks for a note's text, alignment, font style, size and color.

    It only has an OK button. Read the entries with :meth:`GetValue`.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame"):
        """
        Build the controls and set their defaults.

        The defaults are left alignment, regular style, size 5 and green.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`
        """

        _dialog_base.BaseDialog.__init__(
            self, parent, 'Add Note', size=(400, 300),
            button_ids=QtWidgets.QDialogButtonBox.StandardButton.Ok)

        self.note_ctrl = _text_ctrl.TextCtrl(
            self.panel, 'Note:',
            multiline=True, apply_button=False)

        self.align_ctrl = _choice_ctrl.ChoiceCtrl(
            self.panel, 'Text Align:', TEXT_ALIGN)

        self.align_ctrl.SetStringSelection('Left')

        self.style_ctrl = _choice_ctrl.ChoiceCtrl(
            self.panel, 'Font Style:', FONT_STYLE)

        self.style_ctrl.SetStringSelection('Regular')

        self.size_ctrl = _int_ctrl.IntCtrl(
            self.panel, 'Font Size:', 1, 99, False)

        self.color_ctrl = _color_ctrl.ColorCtrl(self.panel, 'Color:', parent.global_db.colors_table)
        self.color_ctrl.SetValue('Green')

        self.size_ctrl.SetValue(5)

        hsizer = QtWidgets.QHBoxLayout()
        hsizer.addWidget(self.align_ctrl)
        hsizer.addSpacing(10)
        hsizer.addWidget(self.style_ctrl)
        hsizer.addSpacing(10)
        hsizer.addWidget(self.size_ctrl)

        vsizer = QtWidgets.QVBoxLayout(self.panel)
        vsizer.addWidget(self.note_ctrl)
        vsizer.addLayout(hsizer)
        vsizer.addWidget(self.color_ctrl)

    @_check_types.do
    def GetValue(self) -> tuple[str, int, int, bytes, int]:
        """
        Get the values that have been entered.

        :returns: A tuple of:

                  * note: The note text.
                  * align: Text alignment, a
                           :class:`~harness_designer.ocp_ops.TextAlign` value.
                  * style: Font style, a
                           :class:`~harness_designer.ocp_ops.FontStyle` value.
                  * color_id: Database id of the color.
                  * size: Font size.

        :rtype: tuple[str, int, int, bytes, int]
        """

        align = TEXT_ALIGN_MAPPING[self.align_ctrl.GetSelection()]
        style = FONT_STYLE_MAPPING[self.style_ctrl.GetSelection()]

        color = self.color_ctrl.GetColor()
        color_id = color.db_id

        return (self.note_ctrl.GetValue(), align,
                style, color_id, self.size_ctrl.GetValue())
