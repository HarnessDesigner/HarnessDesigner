# © 2025-2026 Kevin G. Schlosser

"""
The base class of every scene object wrapper.
"""

from typing import TYPE_CHECKING, Union as _Union

import weakref

from ..gl import materials as _materials
from .. import check_types as _check_types
from ..crash_dump import Attr, capturable


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..ui.dialogs import part_orientation as _part_orientation
    from ..ui.dialogs.housing_editor import housing_editor as _housing_editor
    from ..ui.dialogs.transition_editor import dialog as _transition_editor
    from .objects_3d import base_3d as _base_3d
    from .objects_schematic import base_schematic as _base_schematic
    from .objects_pegboard import base_pegboard as _base_pegboard
    from ..database import project_db as _project_db
    from ..database.global_db import bases as _glb_bases
    from ..ui.object_browser import objectbrowser as _objectbrowser


@capturable(severity=2)
class ObjectBase:
    """
    The base class of a placed object and its per view renderables.

    A wrapper ties a database row to its views in the three editors and fans
    selection, identification and deletion out to them. A view that an object
    does not have is left as ``None``.

    Public attributes:

    * mainframe: The main window (or the dialog hosting the object).
    * db_obj: The database row, or ``None``.
    * obj3d: The 3D editor view.
    * objschematic: The schematic view.
    * objpegboard: The peg board view.
    """

    __dump_schema__ = (
        Attr('db_obj', severity=2),
        Attr('_is_selected', severity=2),
        Attr('_deleted', severity=2),
        Attr('objschematic', severity=1),
        Attr('obj3d', severity=1),
        Attr('objpegboard', severity=1),
    )

    objschematic: "_base_schematic.BaseSchematic" = None
    obj3d: "_base_3d.Base3D" = None
    objpegboard: "_base_pegboard.BasePegboard" = None
    db_obj: "_project_db.PJTEntryBase" = None

    @property
    @_check_types.do
    def is_angle_locked(self) -> bool:
        """
        Whether this object's angle is locked. Plain objects never lock.

        :returns: Always ``False`` here.
        :rtype: bool
        """

        return False

    @_check_types.do
    def lock_angle(self) -> None:
        """
        Lock this object's angle. A no-op for objects without a lockable angle.
        """

    @_check_types.do
    def unlock_angle(self) -> None:
        """
        Unlock this object's angle. A no-op for objects without a lockable angle.
        """

    @_check_types.do
    def __init__(self, mainframe: _Union["_ui.MainFrame", "_part_orientation.PartOrientationDialog", "_housing_editor.HousingEditorDialog", "_transition_editor.TransitionEditorDialog"], db_obj: _Union["_glb_bases.EntryBase", "_project_db.PJTEntryBase", None]):
        """
        Store the window and database row and start out unselected.

        :param mainframe: The main window, or the dialog that hosts the object.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
                         | :class:`~harness_designer.ui.dialogs.part_orientation.PartOrientationDialog`
                         | :class:`~harness_designer.ui.dialogs.housing_editor.housing_editor.HousingEditorDialog`
                         | :class:`~harness_designer.ui.dialogs.transition_editor.dialog.TransitionEditorDialog`

        :param db_obj: The object's catalog or project database row, or ``None``.
        :type db_obj: :class:`~harness_designer.database.global_db.bases.EntryBase`
                      | :class:`~harness_designer.database.project_db.pjt_bases.PJTEntryBase`
                      | None
        """

        self.mainframe: "_ui.MainFrame" = mainframe

        self._deleted = False
        self._is_selected = False
        self._treeitem = None
        self.db_obj = db_obj
        self.__tree_item_callbacks = []

    @_check_types.do
    def identify(self, material: _materials.GLMaterial | None) -> None:
        """
        Override the material of every view to point the object out.

        The object is not selected.

        :param material: Material to draw with, or ``None`` to go back to the normal
                         one.
        :type material: :class:`~harness_designer.gl.materials.GLMaterial` | None
        """

        if self.objschematic is not None:
            self.objschematic.identify(material)

        if self.obj3d is not None:
            self.obj3d.identify(material)

        if self.objpegboard is not None:
            self.objpegboard.identify(material)

    @_check_types.do
    def bind_for_treeitem(self, callback) -> None:
        """
        Call a function with this object's browser tree item.

        It is called at once when the tree item is already set. Otherwise it is
        queued for :meth:`set_treeitem`, and only a weak reference to it is held.

        :param callback: Function taking the tree item.
        :type callback: collections.abc.Callable
        """

        if self._treeitem is None:
            self.__tree_item_callbacks.append(weakref.ref(callback))
        else:
            callback(self._treeitem)

    @_check_types.do
    def set_treeitem(self, treeitem: "_objectbrowser.TreeItem") -> None:
        """
        Store the object browser tree item and run the queued callbacks.

        Callbacks that no longer exist are skipped, and the queue is emptied.

        :param treeitem: The object's tree item.
        :type treeitem: :class:`~harness_designer.ui.object_browser.objectbrowser.TreeItem`
        """

        self._treeitem = treeitem

        for ref in self.__tree_item_callbacks:
            cb = ref()
            if cb is not None:
                cb(treeitem)

        del self.__tree_item_callbacks[:]

    @_check_types.do
    def get_treeitem(self) -> _Union["_objectbrowser.TreeItem", None]:
        """
        The object's item in the object browser.

        :returns: The tree item, or ``None`` when none has been set.
        :rtype: :class:`~harness_designer.ui.object_browser.objectbrowser.TreeItem` | None
        """

        return self._treeitem

    @_check_types.do
    def delete(self) -> None:
        """
        Remove the object from the scene.

        Its tree item and views are deleted and it is taken off the canvases. The
        database row is not touched; subclasses do that. Later calls do nothing.
        """

        if self._deleted:
            return

        self._deleted = True

        treeitem = self.get_treeitem()
        if treeitem is not None:
            treeitem.delete()

        if self.objschematic is not None:
            self.objschematic._delete()  # NOQA

        if self.obj3d is not None:
            self.obj3d._delete()  # NOQA

        if self.objpegboard is not None:
            self.objpegboard._delete()  # NOQA

        self.mainframe.remove_object(self)

    @_check_types.do
    def close(self) -> None:
        """
        Take the object out of the editors without deleting it. Not implemented.

        :raises NotImplementedError: Always.
        """

        # TODO: This function will be used to remove the object from editors
        #       but it will not delete itself from the database. I need to do
        #       some more work on an object type basis to make sure I am not
        #       accidentally deleting something I shuldn't be.
        raise NotImplementedError

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Select or deselect the object in every view.

        The main window is told the new selection (``None`` on deselect), and on
        select the object's tree item is selected too.

        :param flag: ``True`` to select, ``False`` to deselect.
        :type flag: bool
        """

        self._is_selected = flag

        if self.objschematic is not None:
            self.objschematic.set_selected(flag)

        if self.obj3d is not None:
            self.obj3d.set_selected(flag)

        if self.objpegboard is not None:
            self.objpegboard.set_selected(flag)

        if flag:
            self.mainframe._set_selected(self)  # NOQA

            treeitem = self.get_treeitem()
            if treeitem is not None:
                treeitem.set_selected()
        else:
            self.mainframe._set_selected(None)  # NOQA

    @property
    @_check_types.do
    def is_selected(self) -> bool:
        """
        Whether the object is selected.

        :returns: The selection state.
        :rtype: bool
        """

        return self._is_selected

    @is_selected.setter
    @_check_types.do
    def is_selected(self, value: bool) -> None:
        """
        Set the selection state and pass it on to the views that differ.

        Unlike :meth:`set_selected`, the main window and the object browser are not
        told.

        :param value: The new selection state.
        :type value: bool
        """

        self._is_selected = value

        if self.objschematic is not None and self.objschematic.is_selected != value:
            self.objschematic.set_selected(value)

        if self.obj3d is not None and self.obj3d.is_selected != value:
            self.obj3d.set_selected(value)

        if self.objpegboard is not None and self.objpegboard.is_selected != value:
            self.objpegboard.set_selected(value)

    @property
    @_check_types.do
    def is_in_3dview(self) -> bool:
        """
        Whether the object has a 3D view that is in the 3D editor.

        :returns: ``True`` when it is shown there.
        :rtype: bool
        """

        return self.obj3d is not None and self.obj3d.is_in_view

    @property
    @_check_types.do
    def is_in_2dview(self) -> bool:
        """
        Whether the object has a schematic view that is in the schematic editor.

        :returns: ``True`` when it is shown there.
        :rtype: bool
        """

        return self.objschematic is not None and self.objschematic.is_in_view

    @property
    @_check_types.do
    def is_in_pegboardview(self) -> bool:
        """
        Whether the object has a peg board view that is on the peg board.

        :returns: ``True`` when it is shown there.
        :rtype: bool
        """

        return self.objpegboard is not None and self.objpegboard.is_in_view

    @property
    @_check_types.do
    def is_boot(self) -> bool:
        """
        Whether this object is a :class:`~harness_designer.objects.boot.Boot`.

        :returns: ``True`` for a boot.
        :rtype: bool
        """

        from . import boot as _boot

        return isinstance(self, _boot.Boot)

    @property
    @_check_types.do
    def is_bundle(self) -> bool:
        """
        Whether this object is a :class:`~harness_designer.objects.bundle.Bundle`.

        :returns: ``True`` for a bundle.
        :rtype: bool
        """

        from . import bundle as _bundle

        return isinstance(self, _bundle.Bundle)

    @property
    @_check_types.do
    def is_bundle_layout(self) -> bool:
        """
        Whether this object is a bundle layout.

        :returns: ``True`` for a
                  :class:`~harness_designer.objects.bundle_layout.BundleLayout`.
        :rtype: bool
        """

        from . import bundle_layout as _bundle_layout

        return isinstance(self, _bundle_layout.BundleLayout)

    @property
    @_check_types.do
    def is_cable(self) -> bool:
        """
        Whether this object is a :class:`~harness_designer.objects.cable.Cable`.

        :returns: ``True`` for a cable.
        :rtype: bool
        """

        from . import cable as _cable

        return isinstance(self, _cable.Cable)

    @property
    @_check_types.do
    def is_cable_conductor(self) -> bool:
        """
        Whether this object is a cable conductor junction.

        :returns: ``True`` for a
                  :class:`~harness_designer.objects.cable_conductor.CableConductor`.
        :rtype: bool
        """

        from . import cable_conductor as _cable_conductor

        return isinstance(self, _cable_conductor.CableConductor)

    @property
    @_check_types.do
    def is_cavity(self) -> bool:
        """
        Whether this object is a :class:`~harness_designer.objects.cavity.Cavity`.

        :returns: ``True`` for a cavity.
        :rtype: bool
        """

        from . import cavity as _cavity

        return isinstance(self, _cavity.Cavity)

    @property
    @_check_types.do
    def is_circuit(self) -> bool:
        """
        Whether this object is a :class:`~harness_designer.objects.circuit.Circuit`.

        :returns: ``True`` for a circuit.
        :rtype: bool
        """

        from . import circuit as _circuit

        return isinstance(self, _circuit.Circuit)

    @property
    @_check_types.do
    def is_cover(self) -> bool:
        """
        Whether this object is a :class:`~harness_designer.objects.cover.Cover`.

        :returns: ``True`` for a cover.
        :rtype: bool
        """

        from . import cover as _cover

        return isinstance(self, _cover.Cover)

    @property
    @_check_types.do
    def is_cpa_lock(self) -> bool:
        """
        Whether this object is a CPA lock.

        :returns: ``True`` for a
                  :class:`~harness_designer.objects.cpa_lock.CPALock`.
        :rtype: bool
        """

        from . import cpa_lock as _cpa_lock

        return isinstance(self, _cpa_lock.CPALock)

    @property
    @_check_types.do
    def is_housing(self) -> bool:
        """
        Whether this object is a :class:`~harness_designer.objects.housing.Housing`.

        :returns: ``True`` for a housing.
        :rtype: bool
        """

        from . import housing as _housing

        return isinstance(self, _housing.Housing)

    @property
    @_check_types.do
    def is_note(self) -> bool:
        """
        Whether this object is a :class:`~harness_designer.objects.note.Note`.

        :returns: ``True`` for a note.
        :rtype: bool
        """

        from . import note as _note

        return isinstance(self, _note.Note)

    @property
    @_check_types.do
    def is_pegboard_table(self) -> bool:
        """
        Whether this object is a peg board wire table.

        :returns: ``True`` for a
                  :class:`~harness_designer.objects.pegboard_table.PegboardTable`.
        :rtype: bool
        """

        from . import pegboard_table as _pegboard_table

        return isinstance(self, _pegboard_table.PegboardTable)

    @property
    @_check_types.do
    def is_pegboard_section(self) -> bool:
        """
        Whether this object is a concentric section widget.

        :returns: ``True`` for a
                  :class:`~harness_designer.objects.pegboard_section.PegboardSection`.
        :rtype: bool
        """

        from . import pegboard_section as _pegboard_section

        return isinstance(self, _pegboard_section.PegboardSection)

    @property
    @_check_types.do
    def is_project(self) -> bool:
        """
        Whether this object is a :class:`~harness_designer.objects.project.Project`.

        :returns: ``True`` for a project.
        :rtype: bool
        """

        from . import project as _project

        return isinstance(self, _project.Project)

    @property
    @_check_types.do
    def is_seal(self) -> bool:
        """
        Whether this object is a :class:`~harness_designer.objects.seal.Seal`.

        :returns: ``True`` for a seal.
        :rtype: bool
        """

        from . import seal as _seal

        return isinstance(self, _seal.Seal)

    @property
    @_check_types.do
    def is_splice(self) -> bool:
        """
        Whether this object is a :class:`~harness_designer.objects.splice.Splice`.

        :returns: ``True`` for a splice.
        :rtype: bool
        """

        from . import splice as _splice

        return isinstance(self, _splice.Splice)

    @property
    @_check_types.do
    def is_terminal(self) -> bool:
        """
        Whether this object is a terminal.

        :returns: ``True`` for a
                  :class:`~harness_designer.objects.terminal.Terminal`.
        :rtype: bool
        """

        from . import terminal as _terminal

        return isinstance(self, _terminal.Terminal)

    @property
    @_check_types.do
    def is_tpa_lock(self) -> bool:
        """
        Whether this object is a TPA lock.

        :returns: ``True`` for a
                  :class:`~harness_designer.objects.tpa_lock.TPALock`.
        :rtype: bool
        """

        from . import tpa_lock as _tpa_lock

        return isinstance(self, _tpa_lock.TPALock)

    @property
    @_check_types.do
    def is_transition(self) -> bool:
        """
        Whether this object is a transition.

        :returns: ``True`` for a
                  :class:`~harness_designer.objects.transition.Transition`.
        :rtype: bool
        """

        from . import transition as _transition

        return isinstance(self, _transition.Transition)

    @property
    @_check_types.do
    def is_wire(self) -> bool:
        """
        Whether this object is a :class:`~harness_designer.objects.wire.Wire`.

        :returns: ``True`` for a wire.
        :rtype: bool
        """

        from . import wire as _wire

        return isinstance(self, _wire.Wire)

    @property
    @_check_types.do
    def is_wire_layout(self) -> bool:
        """
        Whether this object is a wire layout (a wire waypoint).

        :returns: ``True`` for a
                  :class:`~harness_designer.objects.wire_layout.WireLayout`.
        :rtype: bool
        """

        from . import wire_layout as _wire_layout

        return isinstance(self, _wire_layout.WireLayout)

    @property
    @_check_types.do
    def is_wire_marker(self) -> bool:
        """
        Whether this object is a wire marker.

        :returns: ``True`` for a
                  :class:`~harness_designer.objects.wire_marker.WireMarker`.
        :rtype: bool
        """

        from . import wire_marker as _wire_marker

        return isinstance(self, _wire_marker.WireMarker)

    @property
    @_check_types.do
    def is_wire_service_loop(self) -> bool:
        """
        Whether this object is a wire service loop.

        :returns: ``True`` for a
                  :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`.
        :rtype: bool
        """

        from . import wire_service_loop as _wire_service_loop

        return isinstance(self, _wire_service_loop.WireServiceLoop)
