# © 2025-2026 Kevin G. Schlosser

"""
Scene object of a placed electrical symbol. It is drawn in the schematic only.
"""

from typing import TYPE_CHECKING

from . import ObjectBase as _ObjectBase
from .objects_3d import electrical as _electrical_3d
from .objects_pegboard import electrical as _electrical_pegboard
from .objects_schematic import electrical_symbol as _electrical_symbol_schematic
from .. import logger as _logger
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_electrical_symbol as _pjt_electrical_symbol


class ElectricalSymbol(_ObjectBase):
    """
    A placed electrical symbol and its schematic view.
    """

    objschematic: _electrical_symbol_schematic.ElectricalSymbol = None
    db_obj: "_pjt_electrical_symbol.PJTElectricalSymbol" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_electrical_symbol.PJTElectricalSymbol", project_load: bool = False):
        """
        Build the view and put it on the schematic.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_electrical_symbol.PJTElectricalSymbol`

        :param project_load: Whether the object is being built while its project loads.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        if project_load:
            made = db_obj.create_pins()

            if made:
                _logger.info(f'schematic symbol: made {made} missing pins')

        self.objschematic = _electrical_symbol_schematic.ElectricalSymbol(self, db_obj)
        self.obj3d = _electrical_3d.Electrical(self, db_obj)
        self.objpegboard = _electrical_pegboard.Electrical(self, db_obj)

        self.mainframe.add_object(self)

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the view, the registry entry and the database row.
        """

        super().delete()
        self.mainframe.project.delete_electrical_symbol(self.db_obj.db_id)
        self.db_obj.delete()
