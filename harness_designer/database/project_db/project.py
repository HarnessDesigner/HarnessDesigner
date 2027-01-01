# © 2025-2026 Kevin G. Schlosser

"""
The projects table: one row of project wide metadata per project.

Defines :class:`ProjectsTable` and :class:`Project`, plus the helpers that
convert the stored view bounds between a list string and nested lists.
"""

from typing import Iterable as _Iterable, TYPE_CHECKING, Union as _Union

import ast
import sys
import numpy as np

from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import ColorMixin
from . import table_data as _table_data
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property

if TYPE_CHECKING:
    from ...objects import project as _project_obj
    from ..global_db import model3d as _model3d


@_check_types.do
def _parse_bounds(text: str | None) -> list[list[float]] | None:
    """
    Turn a stored bounds list string back into nested lists.

    :param text: The stored string, or ``None``.
    :type text: str | None

    :returns: ``[[min xyz], [max xyz]]`` as floats, or ``None``.
    :rtype: list[list[float]] | None
    """

    if text is None:
        return None

    return [[float(v) for v in corner] for corner in ast.literal_eval(text)]


@_check_types.do
def _format_bounds(value: list[list[float]] | np.ndarray | None) -> str | None:
    """
    Turn view bounds into the list string stored in the database.

    :param value: ``[[min xyz], [max xyz]]``, as a list or a ``(2, 3)`` array,
                  or ``None`` for "no bounds".
    :type value: list[list[float]] | :class:`numpy.ndarray` | None

    :returns: The list string, or ``None`` for "no bounds".
    :rtype: str | None

    :raises ValueError: *value* is not of shape ``(2, 3)``.
    """

    if value is None:
        return None

    corners = np.asarray(value, dtype=np.float64)
    if corners.shape != (2, 3):
        raise ValueError(f'bounds must be [[min x, y, z], [max x, y, z]], got shape {corners.shape}')

    return str(corners.tolist())


class ProjectsTable(PJTTableBase):
    """
    The ``projects`` table: every project in the database.

    Rows are returned as :class:`Project` objects. Unlike every other project
    table, projects keep a plain auto increment ``int`` id instead of a client
    generated one (see ``PJTTableBase.__uses_uuid_id__``).
    """

    __table_name__ = 'projects'

    # Projects keep a plain AUTO_INCREMENT id, not a client-generated UUID
    # like every other pjt_* table -- see PJTTableBase.__uses_uuid_id__.
    __uses_uuid_id__ = False

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Check the stored ``projects`` table against its schema definition.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import projects

        return projects.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``projects`` table in the database.
        """

        from ..create_database import projects

        projects.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the columns of an existing ``projects`` table up to date.
        """

        from ..create_database import projects

        projects.pjt_table.update_fields(self)

    @_check_types.do
    def load_cache(self) -> None:
        """
        Load every project's row into the table cache.

        :returns: Nothing.
        :rtype: None
        """

        cache = _table_data.TableData(self.__table_name__, self.field_names)
        cache.load(self._con, 0, sys.maxsize)
        cache.set_wake(self.db.writer.wake)
        self._cache = cache

    @_check_types.do
    def refresh(self) -> None:
        """
        Load the table again, to see the projects other users and programs have added.

        Left as it is while changes are waiting that cannot be written yet: loading over them would undo them in the cache.

        :returns: Nothing.
        :rtype: None
        """

        if self.db.writer.flush():
            self.load_cache()

    @_check_types.do
    def __iter__(self) -> _Iterable["Project"]:
        """
        Iterate over the projects.

        :returns: A generator that yields one :class:`Project` per row.
        :rtype: Iterable[:class:`Project`]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield Project(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Project":
        """
        Get the project with a given id.

        :param item: Project id.
        :type item: int | bytes | str

        :returns: The project row object.
        :rtype: :class:`Project`

        :raises IndexError: *item* is an ``int`` that is not in the table.

        :raises KeyError: *item* is not an ``int``.
        """

        if isinstance(item, int):
            if item in self:
                return Project(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def get_object_count(self, project_id: int) -> int:
        """
        Read the stored object count of a project.

        :param project_id: Project id.
        :type project_id: int

        :returns: The ``object_count`` column.
        :rtype: int
        """

        return self.select('object_count', id=project_id)[0][0]

    @_check_types.do
    def set_object_count(self, project_id: int, value: int) -> None:
        """
        Store the object count of a project.

        :param project_id: Project id.
        :type project_id: int

        :param value: The new count.
        :type value: int
        """

        self.update(project_id, object_count=value)

    @_check_types.do
    def insert(self, name: str, description: str, creator: str, model_id: bytes | None, color_id: bytes) -> "Project":
        """
        Create a new project row.

        :param name: Name of the project.
        :type name: str

        :param description: Description of the project.
        :type description: str

        :param creator: Who created the project.
        :type creator: str

        :param model_id: Optional 3D model for the project, ``None`` for none.
        :type model_id: bytes | None

        :param color_id: Color id of the project.
        :type color_id: bytes

        :returns: The new project.
        :rtype: :class:`Project`
        """

        db_id = PJTTableBase.insert(self, name=name, description=description,
                                    creator=creator, model_id=model_id,
                                    color_id=color_id)

        return Project(self, db_id)


@capturable()
class Project(PJTEntryBase, ColorMixin):
    """
    One project (a row of ``projects``): the project wide metadata.

    It holds the name, description, creator, the optional project model and its
    color, and the bounds of each editor view. There are no position, scale or
    angle columns, the project model stays at the origin.
    """

    _table: ProjectsTable = None

    @_check_types.do
    def get_object(self) -> "_project_obj.Project":
        """
        Get the live project object of this row.

        :returns: The project object, or ``None`` when none is attached.
        :rtype: :class:`~harness_designer.objects.project.Project`
        """

        return self._obj

    @_check_types.do
    def set_object(self, obj: "_project_obj.Project") -> None:
        """
        Attach the live project object to this row.

        Unlike the other rows, a strong reference is kept.

        :param obj: The project object, or ``None`` to detach.
        :type obj: :class:`~harness_designer.objects.project.Project`
        """

        self._obj = obj

    @property
    @_check_types.do
    def table(self) -> ProjectsTable:
        """
        The table this project row belongs to.

        :returns: The projects table.
        :rtype: :class:`ProjectsTable`
        """

        return self._table

    @_check_types.do
    def _read_column(self, column: str) -> int | float | str | bytes | None:
        """
        Read one column of this project's row with a direct query.

        :param column: The column to read.
        :type column: str

        :returns: The stored value, or ``None`` for a NULL column.
        :rtype: int | float | str | bytes | None
        """

        return self._table.select(column, id=self._db_id)[0][0]

    _stored_name: str | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def name(self) -> str:
        """
        Name of the project, cached after the first read.

        :returns: The ``name`` column.
        :rtype: str
        """

        if self._stored_name is DefaultStoredValue:
            self._stored_name = self._read_column('name')

        return self._stored_name

    @name.setter
    @_check_types.do
    def name(self, value: str) -> None:
        """
        Set the name of the project.

        :param value: The new name.
        :type value: str
        """

        self._stored_name = value
        self._table.update(self._db_id, name=value)

    _stored_description: str | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def description(self) -> str:
        """
        Description of the project, cached after the first read.

        :returns: The ``description`` column.
        :rtype: str
        """

        if self._stored_description is DefaultStoredValue:
            self._stored_description = self._read_column('description')

        return self._stored_description

    @description.setter
    @_check_types.do
    def description(self, value: str) -> None:
        """
        Set the description of the project.

        :param value: The new description.
        :type value: str
        """

        self._stored_description = value
        self._table.update(self._db_id, description=value)

    _stored_creator: str | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def creator(self) -> str:
        """
        Who created the project, cached after the first read.

        :returns: The ``creator`` column.
        :rtype: str
        """

        if self._stored_creator is DefaultStoredValue:
            self._stored_creator = self._read_column('creator')

        return self._stored_creator

    @creator.setter
    @_check_types.do
    def creator(self, value: str) -> None:
        """
        Set who created the project.

        :param value: The new creator.
        :type value: str
        """

        self._stored_creator = value
        self._table.update(self._db_id, creator=value)

    _stored_model_id: bytes | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def model_id(self) -> bytes | None:
        """
        Row id of the project's 3D model, cached after the first read.

        :returns: The ``model_id`` column, ``None`` when there is no project model.
        :rtype: bytes | None
        """

        if self._stored_model_id is DefaultStoredValue:
            self._stored_model_id = self._read_column('model_id')

        return self._stored_model_id

    @model_id.setter
    @_check_types.do
    def model_id(self, value: bytes | None) -> None:
        """
        Set the project's 3D model and drop the cached model row.

        :param value: Model row id, or ``None`` for no model.
        :type value: bytes | None
        """

        self._stored_model_id = value
        self._stored_model = DefaultStoredValue

        self._table.update(self._db_id, model_id=value)

    _stored_model: _Union["_model3d.Model3D", None, DefaultStoredValueType] = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def model(self) -> _Union["_model3d.Model3D", None]:
        """
        The project's 3D model, cached after the first read.

        :returns: The model row, or ``None`` when there is no project model.
        :rtype: :class:`~harness_designer.database.global_db.model3d.Model3D` | None
        """

        if self._stored_model is DefaultStoredValue:
            model_id = self.model_id
            if model_id is None:
                self._stored_model = None
            else:
                self._stored_model = self.table.db.global_db.models3d_table[model_id]

        return self._stored_model

    # bounds_3d / bounds_schematic / bounds_pegboard: ``[[min xyz], [max xyz]]``
    # of everything the project occupies in that editor view, or None if it
    # has never been saved (a project that hasn't been unloaded yet, or one
    # that was empty when it was). Stored as a list string -- see
    # create_database.projects.

    _stored_bounds_3d: list[list[float]] | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=1)
    @_check_types.do
    def bounds_3d(self) -> list[list[float]] | None:
        """
        Bounds of everything the project occupies in the 3D view.

        :returns: ``[[min xyz], [max xyz]]``, or ``None`` if they have never been
                  saved (a project that has not been unloaded yet, or one that was
                  empty when it was).
        :rtype: list[list[float]] | None
        """

        if self._stored_bounds_3d is DefaultStoredValue:
            self._stored_bounds_3d = _parse_bounds(
                self._read_column('bounds_3d'))

        return self._stored_bounds_3d

    @bounds_3d.setter
    @_check_types.do
    def bounds_3d(self, value: list[list[float]] | np.ndarray | None) -> None:
        """
        Store the bounds of the 3D view.

        :param value: ``[[min xyz], [max xyz]]``, or ``None`` for no bounds.
        :type value: list[list[float]] | :class:`numpy.ndarray` | None
        """

        text = _format_bounds(value)
        self._stored_bounds_3d = _parse_bounds(text)
        self._table.update(self._db_id, bounds_3d=text)

    _stored_bounds_schematic: list[list[float]] | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=1)
    @_check_types.do
    def bounds_schematic(self) -> list[list[float]] | None:
        """
        Bounds of everything the project occupies in the schematic view.

        :returns: ``[[min xyz], [max xyz]]``, or ``None`` if they have never been
                  saved.
        :rtype: list[list[float]] | None
        """

        if self._stored_bounds_schematic is DefaultStoredValue:
            self._stored_bounds_schematic = _parse_bounds(
                self._read_column('bounds_schematic'))

        return self._stored_bounds_schematic

    @bounds_schematic.setter
    @_check_types.do
    def bounds_schematic(self, value: list[list[float]] | np.ndarray | None) -> None:
        """
        Store the bounds of the schematic view.

        :param value: ``[[min xyz], [max xyz]]``, or ``None`` for no bounds.
        :type value: list[list[float]] | :class:`numpy.ndarray` | None
        """

        text = _format_bounds(value)
        self._stored_bounds_schematic = _parse_bounds(text)
        self._table.update(self._db_id, bounds_schematic=text)

    _stored_bounds_pegboard: list[list[float]] | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=1)
    @_check_types.do
    def bounds_pegboard(self) -> list[list[float]] | None:
        """
        Bounds of everything the project occupies in the peg board view.

        :returns: ``[[min xyz], [max xyz]]``, or ``None`` if they have never been
                  saved.
        :rtype: list[list[float]] | None
        """

        if self._stored_bounds_pegboard is DefaultStoredValue:
            self._stored_bounds_pegboard = _parse_bounds(
                self._read_column('bounds_pegboard'))

        return self._stored_bounds_pegboard

    @bounds_pegboard.setter
    @_check_types.do
    def bounds_pegboard(self, value: list[list[float]] | np.ndarray | None) -> None:
        """
        Store the bounds of the peg board view.

        :param value: ``[[min xyz], [max xyz]]``, or ``None`` for no bounds.
        :type value: list[list[float]] | :class:`numpy.ndarray` | None
        """

        text = _format_bounds(value)
        self._stored_bounds_pegboard = _parse_bounds(text)
        self._table.update(self._db_id, bounds_pegboard=text)
