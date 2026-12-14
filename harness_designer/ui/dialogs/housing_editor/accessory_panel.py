# © 2025-2026 Kevin G. Schlosser

"""
The tabs that edit a housing's accessory positions.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets

from . import housing_obj as _housing_obj
from .... import color as _color
from . import accessory_obj as _accessory_obj
from ...widgets import triple_float_ctrl as _triple_float_ctrl
from .... import check_types as _check_types


if TYPE_CHECKING:
    from . import housing_editor as _housing_editor


class AccessoryPanel(QtWidgets.QTabWidget):
    """
    A tab per accessory position of the housing: boot, cover, CPA lock, TPA lock 1,
    TPA lock 2 and seal.

    Each tab has X, Y and Z controls for the position, and each position has a
    sphere of the same color in the 3D preview.

    Public attributes:

    * housing: The housing being edited.
    * dialog: The housing editor dialog.
    * boot_ctrl, cover_ctrl, cpa_ctrl, tpa1_ctrl, tpa2_ctrl, seal_ctrl: The
      position controls.
    * boot_obj, cover_obj, cpa_obj, tpa1_obj, tpa2_obj, seal_obj: The markers.
    """

    @_check_types.do
    def __init__(self, dialog: "_housing_editor.HousingEditorDialog",
                 panel: QtWidgets.QTabWidget,
                 housing: _housing_obj.Housing3D):
        """
        Build the position controls and their markers.

        :param dialog: The housing editor dialog.
        :type dialog: :class:`~harness_designer.ui.dialogs.housing_editor.housing_editor.HousingEditorDialog`

        :param panel: Parent widget.
        :type panel: QtWidgets.QTabWidget

        :param housing: The housing being edited.
        :type housing: :class:`~harness_designer.ui.dialogs.housing_editor.housing_obj.Housing3D`
        """

        super().__init__(panel)

        self.housing = housing
        self.dialog = dialog

        boot_color = _color.Color(1.0, 0.2, 0.2, 1.0)
        boot_pos = housing.db_obj.boot_position3d

        cpa_color = _color.Color(0.2, 1.0, 0.2, 1.0)
        cpa_pos = housing.db_obj.cpa_lock_position3d

        cover_color = _color.Color(0.2, 0.2, 1.0, 1.0)
        cover_pos = housing.db_obj.cover_position3d

        tpa1_color = _color.Color(0.2, 1.0, 1.0, 1.0)
        tpa1_pos = housing.db_obj.tpa_lock_1_position3d

        tpa2_color = _color.Color(1.0, 1.0, 0.2, 1.0)
        tpa2_pos = housing.db_obj.tpa_lock_2_position3d

        seal_color = _color.Color(1.0, 0.2, 1.0, 1.0)
        seal_pos = housing.db_obj.seal_position3d

        self.boot_ctrl = _triple_float_ctrl.TripleFloatCtrl(
            self, boot_pos, boot_color)

        self.cover_ctrl = _triple_float_ctrl.TripleFloatCtrl(
            self, cover_pos, cover_color)

        self.cpa_ctrl = _triple_float_ctrl.TripleFloatCtrl(
            self, cpa_pos, cpa_color)

        self.tpa1_ctrl = _triple_float_ctrl.TripleFloatCtrl(
            self, tpa1_pos, tpa1_color)

        self.tpa2_ctrl = _triple_float_ctrl.TripleFloatCtrl(
            self, tpa2_pos, tpa2_color)

        self.seal_ctrl = _triple_float_ctrl.TripleFloatCtrl(
            self, seal_pos, seal_color)

        self.boot_obj = _accessory_obj.HousingAccessory(
            dialog, boot_pos, boot_color)

        self.cover_obj = _accessory_obj.HousingAccessory(
            dialog, cover_pos, cover_color)

        self.cpa_obj = _accessory_obj.HousingAccessory(
            dialog, cpa_pos, cpa_color)

        self.tpa1_obj = _accessory_obj.HousingAccessory(
            dialog, tpa1_pos, tpa1_color)

        self.tpa2_obj = _accessory_obj.HousingAccessory(
            dialog, tpa2_pos, tpa2_color)

        self.seal_obj = _accessory_obj.HousingAccessory(
            dialog, seal_pos, seal_color)

        self.addTab(self.boot_ctrl, 'Boot Position')
        self.addTab(self.cover_ctrl, 'Cover Position')
        self.addTab(self.cpa_ctrl, 'CPA Lock Position')
        self.addTab(self.tpa1_ctrl, 'TPA Lock 1 Position')
        self.addTab(self.tpa2_ctrl, 'TPA Lock 2 Position')
        self.addTab(self.seal_ctrl, 'Seal Position')
