# © 2025-2026 Kevin G. Schlosser

"""
Housing level property tab of the housing editor dialog.
"""

from typing import TYPE_CHECKING


from PySide6 import QtWidgets

from . import housing_obj as _housing_obj
from ...widgets import triple_float_ctrl as _triple_float_ctrl
from .... import check_types as _check_types


if TYPE_CHECKING:
    from . import housing_editor as _housing_editor


class HousingPanel(QtWidgets.QTabWidget):
    """
    Tab widget with the angle and position controls of the edited housing.

    * housing: The dialog's :class:`~.housing_obj.Housing3D`.
    * housing_angle_ctrl: Three-float editor of the housing angle.
    * housing_position_ctrl: Three-float editor of the housing position.
    """

    @_check_types.do
    def __init__(self, dialog: "_housing_editor.HousingEditorDialog",
                 panel: QtWidgets.QTabWidget,
                 housing: _housing_obj.Housing3D):
        """
        Build the "Angle" and "Position" pages, both enabled.

        :param dialog: Owning housing editor dialog.
        :type dialog: :class:`~harness_designer.ui.dialogs.housing_editor.housing_editor.HousingEditorDialog`

        :param panel: Parent tab widget.
        :type panel: :class:`~PySide6.QtWidgets.QTabWidget`

        :param housing: Housing being edited.
        :type housing: :class:`~harness_designer.ui.dialogs.housing_editor.housing_obj.Housing3D`
        """

        QtWidgets.QTabWidget.__init__(self, panel)

        self.housing = housing
        self.dialog = dialog

        self.housing_angle = housing.angle
        self.housing_position = housing.position

        self.housing_angle_ctrl = _triple_float_ctrl.TripleFloatCtrl(
            self, self.housing_angle)

        self.housing_position_ctrl = _triple_float_ctrl.TripleFloatCtrl(
            self, self.housing_position)

        tip = 'You need to remove all added cavities in order to rotate the housing'
        self.housing_angle_ctrl.setEnabled(False)
        self.housing_angle_ctrl.setToolTip(tip)

        tip = 'You need to remove all added cavities in order to position the housing'
        self.housing_position_ctrl.setEnabled(False)
        self.housing_position_ctrl.setToolTip(tip)

        self.addTab(self.housing_angle_ctrl, 'Angle')
        self.addTab(self.housing_position_ctrl, 'Position')

        self.enable_housing_ctrls(True)

    @_check_types.do
    def enable_housing_ctrls(self, flag: bool) -> None:
        """
        Enable or disable rotating and positioning the housing.

        While disabled, the tooltips explain that all added cavities have to be
        removed first.

        :param flag: ``True`` to enable the controls.
        :type flag: bool
        """

        if flag:
            angle_tip = ''
            position_tip = ''
        else:
            angle_tip = 'You need to remove all added cavities in order to rotate the housing'
            position_tip = 'You need to remove all added cavities in order to position the housing'

        self.housing_angle_ctrl.setEnabled(flag)
        self.housing_angle_ctrl.setToolTip(angle_tip)

        self.housing_position_ctrl.setEnabled(flag)
        self.housing_position_ctrl.setToolTip(position_tip)
