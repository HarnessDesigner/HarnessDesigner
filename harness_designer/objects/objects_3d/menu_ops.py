# © 2025-2026 Kevin G. Schlosser

"""Shared callback implementations for the 3d editor object context menus.

The imports of the ui and handler packages are done lazily inside the
functions because this module is imported while the :mod:`objects` package
is still initialising.
"""

from typing import TYPE_CHECKING, Any, Union as _Union

import re
from collections.abc import Callable

from PySide6 import QtCore, QtWidgets

from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import base_3d as _base_3d
    from .. import ObjectBase as _ObjectBase
    from ..objectsvar import base_var as _base_var
    from ... import ui as _ui
    from ...ui.dialogs import part_search as _part_search
    from ...database.global_db import bases as _glb_bases
    from ...database.project_db import pjt_bases as _pjt_bases
    from ...handlers import handler_base as _handler_base


@_check_types.do
def select_object(obj3d: "_base_3d.Base3D") -> None:
    """
    Make the object the active selection in all of the editors.

    :param obj3d: The 3D view whose wrapper object is to be selected.
    :type obj3d: :class:`~harness_designer.objects.objects_3d.base_3d.Base3D`
    """

    select_object_for_object(obj3d.mainframe, obj3d.parent)


@_check_types.do
def select_object_for_object(mainframe: "_ui.MainFrame", parent: "_ObjectBase") -> None:
    """
    Make ``parent`` the active selection in all of the editors.

    Split out from :func:`select_object` so callers that only hold the
    :class:`~harness_designer.objects.ObjectBase` wrapper (e.g. the object browser
    tree, which never touches ``obj3d``) can drive the same
    deselect-old / select-new sequence.

    :param mainframe: Main application frame, which knows the current selection.
    :type mainframe: :class:`~harness_designer.ui.MainFrame`

    :param parent: Wrapper object to select.
    :type parent: :class:`~harness_designer.objects.ObjectBase`
    """

    current = mainframe.get_selected()

    if current is not None and current is not parent:
        current.set_selected(False)

    parent.set_selected(True)


@_check_types.do
def clone_object(obj3d: "_base_3d.Base3D") -> None:
    """
    Arm clone mode using the object as the template.

    Also switches the 3D canvas to the cross cursor.

    :param obj3d: The 3D view whose wrapper object is to be cloned.
    :type obj3d: :class:`~harness_designer.objects.objects_3d.base_3d.Base3D`
    """

    mainframe = obj3d.mainframe

    mainframe.editor3d.editor.setCursor(QtCore.Qt.CursorShape.CrossCursor)
    mainframe.set_clone_obj(obj3d.parent)


@_check_types.do
def delete_object(obj3d: "_base_3d.Base3D") -> None:
    """
    Remove the object from the editors, the project and the database.

    The object is deselected first when it is the current selection.

    :param obj3d: 3D view whose wrapper object is being deleted.
    :type obj3d: :class:`~harness_designer.objects.objects_3d.base_3d.Base3D`
    """

    parent = obj3d.parent
    mainframe = obj3d.mainframe

    if mainframe.get_selected() is parent:
        parent.set_selected(False)

    parent.delete()


@_check_types.do
def show_properties(obj3d: "_base_3d.Base3D") -> None:
    """
    Open the modeless properties dialog for the object.

    The dialog gets its own instance of the object's property tab widget so it
    never competes with the object editor dock, which keeps showing the selected
    object through the table's singleton control. Because the dialog is modeless
    the user can keep working in the editors (camera, selection, object editor
    tabs) while it is open, and any value changes apply to the 3D object in real
    time.

    :param obj3d: 3D view whose wrapper object is to be shown.
    :type obj3d: :class:`~harness_designer.objects.objects_3d.base_3d.Base3D`
    """

    show_properties_for_object(obj3d.mainframe, obj3d.parent)


@_check_types.do
def show_properties_for_object(mainframe: "_ui.MainFrame", parent: "_ObjectBase") -> None:
    """
    Open the modeless properties dialog for the ``parent`` wrapper object.

    Split out from :func:`show_properties` so callers that only hold the
    :class:`~harness_designer.objects.ObjectBase` wrapper (e.g. the object browser
    tree, which never touches ``obj3d``) can open the same dialog.

    Nothing happens when the object has no database row or its table has no
    registered object editor control.

    :param mainframe: Main application frame, used as the dialog's owner.
    :type mainframe: :class:`~harness_designer.ui.MainFrame`

    :param parent: Wrapper object whose properties are shown.
    :type parent: :class:`~harness_designer.objects.ObjectBase`
    """

    from ...ui.dialogs import properties_dialog as _properties_dialog

    db_obj = parent.db_obj

    if db_obj is None:
        return

    try:
        # objects that support the properties dialog have a matching
        # object editor control registered on their table
        control = db_obj.table.control
    except (AttributeError, RuntimeError):
        return

    if control is None:
        return

    control_cls = type(control)

    tab_widget = control_cls(None)

    # "WireServiceLoop" -> "Wire Service Loop", "CPALock" -> "CPA Lock"
    name = re.sub(r'(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])', ' ',
                  type(parent).__name__)

    dlg = _properties_dialog.PropertiesDialog(
        mainframe, name + ' Properties', tab_widget, db_obj)

    @_check_types.do
    def _cleanup(*_: tuple[Any]) -> None:
        """
        Unbind the property controls and dispose of the closed dialog.

        Releases the database object so the live position and angle callbacks bound
        by the property controls do not outlive the dialog.

        :param _: Arguments of the dialog's ``finished`` signal, which are ignored.
        :type _: tuple[Any]
        """

        # release the db object so the live position/angle callbacks bound
        # by the property controls do not outlive the dialog
        tab_widget.set_obj(None)
        dlg.deleteLater()

    dlg.finished.connect(_cleanup)
    dlg.show()


@_check_types.do
def start_handler(
    mainframe: "_ui.MainFrame",
    handler_factory: Callable[[], _Union["_handler_base.HandlerBase", None]],
) -> None:
    """
    Install an interactive placement handler once the menu has closed.

    The factory may open a modal part search dialog, so creation is deferred
    until the context menu has finished closing.

    :param mainframe: Main application frame the handler is installed on.
    :type mainframe: :class:`~harness_designer.ui.MainFrame`

    :param handler_factory: Callable that creates the handler. A result of
                            ``None``, or a handler that is already finalized, is
                            not installed.
    :type handler_factory: Callable[[], :class:`~harness_designer.handlers.handler_base.HandlerBase` | None]
    """

    @_check_types.do
    def _do() -> None:
        """
        Create the handler and hand it to the main frame if it still needs input.
        """

        handler = handler_factory()
        if handler is None or handler.is_finalized:
            return

        mainframe.set_obj_handler(handler)

    QtCore.QTimer.singleShot(0, _do)


@_check_types.do
def run_attached_handler(
    handler_factory: Callable[[], _Union["_handler_base.HandlerBase", None]],
) -> None:
    """
    Run a placement handler whose target object is already known.

    Used for the housing and terminal "Add Seal/CPA/TPA/Cover" style actions,
    where the handler attaches the new part as soon as it is constructed and no
    further mouse interaction is required. The handler is created after the
    context menu has closed.

    :param handler_factory: Callable that creates the handler.
    :type handler_factory: Callable[[], :class:`~harness_designer.handlers.handler_base.HandlerBase` | None]
    """

    @_check_types.do
    def _do() -> None:
        """
        Create the handler, then place and release its object at once.
        """

        handler = handler_factory()
        if handler.is_finalized or handler.obj is None:
            return

        handler.obj.identify(None)
        handler.capture_position(handler.obj.db_obj.position3d)
        handler.release_capture()

    QtCore.QTimer.singleShot(0, _do)


@_check_types.do
def get_part_id(mainframe: "_ui.MainFrame", page: Any, table: "_glb_bases.TableBase", title: str,
                initial_params: _Union["_part_search.SearchParameters", None] = None) -> bytes | None:
    """
    Take a part id from the database editor or from a part search dialog.

    The current selection of the database editor page is used when there is one;
    otherwise a modal search dialog is shown.

    :param mainframe: Main application frame, used as the dialog's owner.
    :type mainframe: :class:`~harness_designer.ui.MainFrame`

    :param page: The database editor page for the kind of part wanted. Its
                 selection is read and its class tells the search dialog what is
                 being searched.
    :type page: Any

    :param table: Global database table searched by the dialog.
    :type table: :class:`~harness_designer.database.global_db.bases.TableBase`

    :param title: Title for the search dialog.
    :type title: str

    :param initial_params: Optional search parameters (e.g. from
                           ``SearchParameters.from_part_numbers``) used to pre-seed
                           the search dialog.
    :type initial_params: :class:`~harness_designer.ui.dialogs.part_search.SearchParameters` | None

    :returns: The selected part id, or ``None`` when the dialog is cancelled.
    :rtype: bytes | None
    """

    from ...ui.dialogs import part_search as _part_search

    part_id = page.GetSelection()

    if part_id is None:
        dlg = _part_search.SearchDialog(
            mainframe, type(page), table, title, initial_params=initial_params)

        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            part_id = dlg.GetValue()

        dlg.deleteLater()

    return part_id


@_check_types.do
def trace_circuit(view: "_base_var.BaseVar", db_obj: _Union["_pjt_bases.PJTEntryBase", None] = None) -> None:
    """
    Highlight every project object on the circuit the object belongs to.

    Works from any editor's view object: the highlight and the refresh of all
    three editors are the job of ``Circuit.highlight``. Nothing happens when the
    row has no circuit.

    :param view: The 3D, schematic or peg board view object whose menu asked.
    :type view: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

    :param db_obj: The row whose circuit to trace, when that is not
                   ``view.db_obj`` (a wire layout traces its first attached
                   wire's).
    :type db_obj: :class:`~harness_designer.database.project_db.pjt_bases.PJTEntryBase` | None
    """

    if db_obj is None:
        db_obj = view.db_obj

    try:
        circuit = db_obj.circuit
    except (AttributeError, KeyError, TypeError):
        circuit = None

    if circuit is None:
        return

    circuit.get_object().highlight(True)
