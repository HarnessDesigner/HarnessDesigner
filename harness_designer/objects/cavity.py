# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a cavity of a placed housing.
"""

from typing import TYPE_CHECKING, Union as _Union

from . import ObjectBase as _ObjectBase
from .objects_schematic import cavity as _cavity_schematic
from .objects_3d import cavity as _cavity_3d
from .objects_pegboard import cavity as _cavity_pegboard
from .. import check_types as _check_types
from ..crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_cavity as _pjt_cavity
    from . import housing as _housing
    from . import terminal as _terminal
    from . import seal as _seal


@capturable()
class Cavity(_ObjectBase):
    """
    A cavity of a placed housing and its editor views.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The cavity's project database row.
    """

    objschematic: _cavity_schematic.Cavity = None
    obj3d: _cavity_3d.Cavity = None
    objpegboard: _cavity_pegboard.Cavity = None
    db_obj: "_pjt_cavity.PJTCavity" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_cavity.PJTCavity", project_load: bool = False):
        """
        Build the views of a cavity and put it on the canvases.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The cavity's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _cavity_3d.Cavity(self, db_obj)
        self.objpegboard = _cavity_pegboard.Cavity(self, db_obj)
        self.objschematic = _cavity_schematic.Cavity(self, db_obj)

        self.mainframe.add_object(self)

    @property
    @dump_property(severity=2)
    @_check_types.do
    def terminal(self) -> _Union["_terminal.Terminal", None]:
        """
        The terminal seated in this cavity.

        :returns: The terminal object, or ``None`` when the cavity is empty.
        :rtype: :class:`~harness_designer.objects.terminal.Terminal` | None
        """

        terminal = self.db_obj.terminal
        if terminal is None:
            return None

        return terminal.get_object()

    @property
    @dump_property(severity=2)
    @_check_types.do
    def housing(self) -> _Union["_housing.Housing", None]:
        """
        The housing that owns this cavity.

        A terminal reaches its housing through
        ``db_obj.cavity.get_object().housing`` (see
        ``objects_schematic/terminal.py``), and a cavity's view reaches it through
        ``self.parent.housing`` (see ``objects_schematic/cavity.py``).

        It is resolved on demand from ``PJTCavity.housing`` (a real
        ``housing_id`` column), not cached. By the time anything calls this (a
        name or terminal id callback firing, never at construction time) the
        housing is guaranteed to exist and be registered, see
        ``objects/housing.py``'s ``Housing.__init__`` and
        ``_construct_cavities``.

        :returns: The housing object, or ``None`` when the row has no housing.
        :rtype: :class:`~harness_designer.objects.housing.Housing` | None
        """

        housing_db = self.db_obj.housing
        if housing_db is None:
            return None

        return housing_db.get_object()

    @property
    @dump_property(severity=2)
    @_check_types.do
    def seal(self) -> _Union["_seal.Seal", None]:
        """
        The seal plugging or fitted to this cavity.

        :returns: The seal object, or ``None`` when there is none.
        :rtype: :class:`~harness_designer.objects.seal.Seal` | None
        """

        seal = self.db_obj.seal
        if seal is None:
            return None

        return seal.get_object()

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the cavity, with the terminal and the seal in it.

        The cavity's views, registry entry and database row are removed after its
        own bookkeeping is torn down.
        """

        super().delete()

        terminal = self.terminal
        seal = self.seal

        if terminal is not None:
            terminal.delete()

        if seal is not None:
            seal.delete()

        self.mainframe.project.delete_cavity(self.db_obj.db_id)
        self.db_obj.delete()
