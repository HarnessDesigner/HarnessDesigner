# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a placed connector housing.
"""

from typing import TYPE_CHECKING, Union as _Union

from . import ObjectBase as _ObjectBase
from .objects_schematic import housing as _housing_schematic
from .objects_3d import housing as _housing_3d
from .objects_pegboard import housing as _housing_pegboard

from . import cavity as _cavity
from .. import debug as _debug
from .. import check_types as _check_types
from ..crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from ..database.project_db import pjt_bases as _pjt_bases
    from .. import ui as _ui
    from ..database.project_db import pjt_housing as _pjt_housing


@capturable()
class Housing(_ObjectBase):
    """
    A placed connector housing and its editor views.

    A housing owns the cavities, and through them the terminals and seals,
    plus the CPA lock, the TPA locks, the cover and the boot attached to it.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The housing's project database row.
    """

    objschematic: _housing_schematic.Housing = None
    obj3d: _housing_3d.Housing = None
    objpegboard: _housing_pegboard.Housing = None
    db_obj: "_pjt_housing.PJTHousing" = None

    @_debug.logfunc
    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_housing.PJTHousing", project_load: bool = False):
        """
        Build the cavities and views of a housing and put it on the canvases.

        The order matters. Cavities are built first, and synchronously (see
        :meth:`_construct_cavities`), when the housing is added interactively.
        The 3D view's constructor starts the part's model download, whose callback
        runs synchronously, calling ``match_cavity_surfaces()``, whenever the
        model file is already cached on disk. That needs this housing's cavities
        to exist as real objects, or every cavity is left unclickable and without a
        selection overlay until the project is reloaded.

        ``db_obj.cache_names()`` runs in both cases. It is a pure database layer
        operation that pre-seeds the name and cross reference caches of the cavity
        and terminal rows.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The housing's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_housing.PJTHousing`

        :param project_load: Whether the housing is being built while its project
                             loads, when the cavities have already been built.
        :type project_load: bool
        """

        # Synchronous, not deferred -- see _construct_cavities' own
        # docstring. Must run after self.objschematic (Cavity2D needs
        # db_obj.housing.get_object().objschematic already set) and before
        # self.obj3d (Housing3D.__init__ triggers this part's Model3D
        # download, whose callback runs *synchronously* -- and so calls
        # match_cavity_surfaces() synchronously -- whenever the model file
        # is already cached on disk; match_cavity_surfaces() needs this
        # housing's cavities to already exist as real Cavity objects or it
        # permanently leaves every cavity unclickable/without a selection
        # overlay until the project is reloaded).
        if not project_load:
            self._construct_cavities(mainframe, db_obj)

        # Pure DB-layer op -- doesn't touch/construct any Cavity/Terminal
        # object instances itself, just pre-seeds the PJTCavity/PJTTerminal
        # rows' own name/cross-reference caches -- so this runs unconditionally
        # here (project_load or not) rather than only from _construct_cavities,
        # regardless of whether this housing's cavities happen to already
        # exist as PJTCavity singletons by this point (project load) or not
        # (interactive add).
        db_obj.cache_names()

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _housing_3d.Housing(self, db_obj)
        self.objpegboard = _housing_pegboard.Housing(self, db_obj)
        self.objschematic = _housing_schematic.Housing(self, db_obj)

        self.seals = []
        self.tpa_locks = []
        self.cpa_locks = []

        self.mainframe.add_object(self)

    @_check_types.do
    def _construct_cavities(self, mainframe: "_ui.MainFrame", db_obj: "_pjt_housing.PJTHousing") -> None:
        """
        Build a cavity object for each of this housing's cavity rows.

        Called synchronously from :meth:`__init__` for an interactive add only. A
        project load builds every cavity itself, before any housing, see
        :class:`~harness_designer.objects.project.Project`.

        Doing it inline is safe and cheap: the ``PJTCavity`` rows already exist
        (``PJTHousingsTable.insert()`` batch inserts them with the housing row,
        before this object is constructed), and having the wrappers early lets
        them follow the housing's position and angle during an add-and-drag
        preview, the same as for a committed housing (the rigid child positioning
        convention). ``__init__`` has already called ``db_obj.cache_names()``, so
        reading ``db_obj.cavities`` here does not query per cavity.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The housing's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_housing.PJTHousing`
        """

        for cavity in db_obj.cavities:
            if cavity is None:
                continue

            cavity_obj = _cavity.Cavity(mainframe, cavity)
            mainframe.project.add_cavity(cavity_obj)

    @property
    @dump_property(severity=2)
    @_check_types.do
    def cavities(self) -> list[_cavity.Cavity]:
        """
        The cavity objects of this housing, in the row order of the database.

        :returns: One object per cavity row; empty slots are skipped.
        :rtype: list[:class:`~harness_designer.objects.cavity.Cavity`]
        """

        res = []
        for cavity in self.db_obj.cavities:
            if cavity is None:
                continue

            res.append(cavity.get_object())

        return res

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the housing and every part attached to it.

        Nothing else walks this ownership graph. The cavities (and any terminal and
        seal in them), the housing's seal, the CPA lock, both TPA locks, the cover
        and the boot are rows that only exist by virtue of this housing's id, and
        none of that is held as attributes in Python (the ``seals``,
        ``tpa_locks`` and ``cpa_locks`` lists on this object are never filled), so
        it is only queryable through the lookups on ``db_obj``.
        """

        # TODO: we should figure out how to hold references to the accessory
        #       objects that are attached in this class itself. This would be a
        #       cleaner approach to performing a proper taredown.

        @_check_types.do
        def _delete_child(db_row: _Union["_pjt_bases.PJTEntryBase", None]) -> None:
            """
            Delete the live object of an attached part, if there is one.

            :param db_row: The attached part's row, or ``None`` when the slot is empty.
            :type db_row: :class:`~harness_designer.database.project_db.pjt_bases.PJTEntryBase` | None
            """

            if db_row is None:
                return

            obj = db_row.get_object()
            if obj is not None:
                obj.delete()

        for cavity in self.db_obj.cavities:
            if cavity is None:
                continue

            _delete_child(cavity.terminal)
            _delete_child(cavity.seal)
            _delete_child(cavity)

        _delete_child(self.db_obj.seal)
        _delete_child(self.db_obj.cpa_lock)

        for tpa_lock in self.db_obj.tpa_locks:
            _delete_child(tpa_lock)

        _delete_child(self.db_obj.cover)
        _delete_child(self.db_obj.boot)

        project = self.mainframe.project

        for obj in project.electrical_symbols + project.electrical_shapes + project.electrical_traces:
            if obj.db_obj.housing_id == self.db_obj.db_id:
                obj.delete()

        super().delete()

        self.mainframe.project.delete_housing(self.db_obj.db_id)
        self.db_obj.delete()
