# © 2025-2026 Kevin G. Schlosser

"""
The "Add to Bundle" and "Remove from Bundle" entries of a cable's right-click menu.

A cable runs through several bundles, so both list the bundles by name, the
nearest to the cable first. Used by the 3D and peg board cable menus.

A cable added here is treated as a wire added from its own menu is: it is in the
bundle and no longer drawn. (Dropping a section of it on a bundle end or a
transition branch routes it into the bundle instead, as for a wire, and only the
part inside is hidden; see ``handlers.wire_routing_drag``.)
"""

from typing import TYPE_CHECKING
import functools

import numpy as np
from PySide6 import QtGui
from PySide6 import QtWidgets

from . import qt_guard as _guard
from .dialogs import concentric_layout_dialog as _layout_dialog
from ..handlers import bundle_diameter as _bundle_diameter
from ..handlers import concentric_handler as _concentric_handler
from ..handlers import concentric_edit_handler as _edit_handler
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..database.project_db import pjt_bases as _project_db
    from ..database.project_db import pjt_bundle as _pjt_bundle
    from ..database.project_db import pjt_cable as _pjt_cable
    from ..objects import bundle as _bundle_obj
    from ..objects import cable as _cable_obj


__all__ = ['add_entries', 'put_in_bundle', 'take_out_of_bundle']


@_check_types.do
def _refresh_bundle(ptables: "_project_db.PJTTables", bundle_id: bytes) -> None:
    """
    Bring a bundle's size and open section views up to date.

    :param ptables: The project's tables.
    :type ptables:  :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param bundle_id: The bundle.
    :type bundle_id:  bytes
    """

    bundle = ptables.pjt_bundles_table[bundle_id]
    bundle_obj = bundle.get_object()

    if bundle_obj is not None:
        _bundle_diameter.refresh_diameter(bundle_obj)

    concentric = _concentric_handler.find_concentric_for_bundle(bundle)

    if concentric is not None:
        _layout_dialog.refresh_section(concentric)


@_check_types.do
def put_in_bundle(ptables: "_project_db.PJTTables", bundle: "_pjt_bundle.PJTBundle",
                  cable: "_pjt_cable.PJTCable") -> None:
    """
    Put a cable in a bundle and stop drawing it, as for a wire added from its menu.

    :param ptables: The project's tables.
    :type ptables:  :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param bundle: The bundle.
    :type bundle:  :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :param cable: The cable.
    :type cable:  :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`
    """

    _edit_handler.add_cable(ptables, bundle, cable)

    cable_obj = cable.get_object()

    if cable_obj is not None:
        cable_obj.obj3d.is_visible = False

    _refresh_bundle(ptables, bundle.db_id)


@_check_types.do
def take_out_of_bundle(ptables: "_project_db.PJTTables", bundle: "_pjt_bundle.PJTBundle",
                       cable: "_pjt_cable.PJTCable") -> None:
    """
    Take a cable out of a bundle and draw it again.

    A cable routed through the bundle leaves the whole run the bundle is part of.

    :param ptables: The project's tables.
    :type ptables:  :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param bundle: The bundle.
    :type bundle:  :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :param cable: The cable.
    :type cable:  :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`
    """

    left = _edit_handler.remove_cable(ptables, bundle, cable.db_id)

    cable_obj = cable.get_object()

    if cable_obj is not None:
        cable_obj.obj3d.refresh_waypoints()
        cable_obj.objpegboard.refresh_waypoints()

        if not ptables.pjt_bundle_cables_table.bundle_ids_for_cable(cable.db_id):
            cable_obj.obj3d.is_visible = True

    for bundle_id in left:
        _refresh_bundle(ptables, bundle_id)


@_check_types.do
def _distance(cable: "_cable_obj.Cable", bundle: "_bundle_obj.Bundle") -> float:
    """
    How far a bundle's middle is from a cable's.

    :param cable: The cable.
    :type cable:  :class:`~harness_designer.objects.cable.Cable`

    :param bundle: The bundle.
    :type bundle:  :class:`~harness_designer.objects.bundle.Bundle`

    :returns: Twice the distance between the middles, in millimetres.
    :rtype: float
    """

    cable_ends = cable.db_obj.start_position3d.as_numpy + cable.db_obj.stop_position3d.as_numpy
    bundle_ends = bundle.obj3d.start_position.as_numpy + bundle.obj3d.stop_position.as_numpy

    return float(np.linalg.norm(cable_ends - bundle_ends))


class _BundleChoiceMenu(QtWidgets.QMenu):
    """
    A submenu of bundles to put a cable in, or to take it out of.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QMenu, title: str, cable: "_cable_obj.Cable", bundles: list, adding: bool):
        """
        List the bundles; the submenu is greyed out when there is none.

        :param parent: The cable's menu.
        :type parent:  :class:`PySide6.QtWidgets.QMenu`

        :param title: The submenu's title.
        :type title:  str

        :param cable: The cable.
        :type cable:  :class:`~harness_designer.objects.cable.Cable`

        :param bundles: The bundles to list, in order.
        :type bundles:  list

        :param adding: True to put the cable in the picked bundle, False to take it out.
        :type adding:  bool
        """

        super().__init__(title, parent)

        self._cable = cable
        self._adding = adding
        self._bundle_ids = {}

        for bundle in bundles:
            self._bundle_ids[self.addAction(bundle.db_obj.name)] = bundle.db_obj.db_id

        self.setEnabled(bool(bundles))
        self.triggered.connect(self._on_triggered)

    @_guard.guarded
    @_check_types.do
    def _on_triggered(self, action: QtGui.QAction) -> None:
        """
        Put the cable in the picked bundle, or take it out, and redraw.

        :param action: The picked entry.
        :type action:  :class:`PySide6.QtGui.QAction`
        """

        mainframe = self._cable.mainframe
        ptables = mainframe.project.ptables
        bundle = ptables.pjt_bundles_table[self._bundle_ids[action]]

        if self._adding:
            put_in_bundle(ptables, bundle, self._cable.db_obj)
        else:
            take_out_of_bundle(ptables, bundle, self._cable.db_obj)

        mainframe.editor3d.Refresh()
        mainframe.editor_concentric.editor.reload_shown()


@_check_types.do
def add_entries(menu: QtWidgets.QMenu, cable: "_cable_obj.Cable") -> None:
    """
    Add "Add to Bundle" and "Remove from Bundle" to a cable's menu.

    :param menu: The cable's right-click menu.
    :type menu:  :class:`PySide6.QtWidgets.QMenu`

    :param cable: The cable.
    :type cable:  :class:`~harness_designer.objects.cable.Cable`
    """

    mainframe = cable.mainframe
    inside = set(mainframe.project.ptables.pjt_bundle_cables_table.bundle_ids_for_cable(cable.db_obj.db_id))
    bundles = sorted(mainframe.project.bundles, key=functools.partial(_distance, cable))

    out = [bundle for bundle in bundles if bundle.db_obj.db_id not in inside]
    held = [bundle for bundle in bundles if bundle.db_obj.db_id in inside]

    menu.addMenu(_BundleChoiceMenu(menu, 'Add to Bundle', cable, out, True))
    menu.addMenu(_BundleChoiceMenu(menu, 'Remove from Bundle', cable, held, False))
