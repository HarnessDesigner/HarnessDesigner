# © 2025-2026 Kevin G. Schlosser

"""
Deleting what has been drawn in the schematic: symbols, traces, boxes, lines and text.

The Delete key and the right click menus both come here.
"""

from typing import TYPE_CHECKING

from . import electrical_trace_handler as _traces
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..objects.objects_schematic import base_schematic as _base_schematic


@_check_types.do
def remove(view: "_base_schematic.BaseSchematic") -> None:
    """
    Delete the object a schematic view shows.

    It is deselected first, and the traces of its housing are tidied after.

    :param view: The schematic view.
    :type view: :class:`~harness_designer.objects.objects_schematic.base_schematic.BaseSchematic`
    """

    parent = view.parent
    mainframe = view.mainframe
    # text belongs to no housing
    housing_id = getattr(view.db_obj, 'housing_id', None)

    mainframe.project.begin_gesture()
    try:
        if mainframe.get_selected() is parent:
            parent.set_selected(False)

        parent.delete()

        if housing_id is not None:
            _traces.tidy(mainframe, housing_id)
    finally:
        mainframe.project.end_gesture()


@_check_types.do
def delete_selected(mainframe: object) -> bool:
    """
    Delete the selected object, when it is something drawn in the schematic.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :returns: ``True`` when something was deleted.
    :rtype: bool
    """

    selected = mainframe.get_selected()

    if selected is None:
        return False

    view = selected.objschematic

    # not housings, terminals and the like; and nothing that is in the middle of a drag
    if view is None or not getattr(view, 'deletable', False) or view._active_handler is not None:  # NOQA
        return False

    remove(view)
    return True
