# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of 3D models.

The ``models3d`` table: where each model came from, where its packed
geometry is, how it is oriented, placed, scaled and simplified. A model
is downloaded and converted once, in the background, the first time it
is asked for.
"""

from collections.abc import Callable
from typing import Iterable as _Iterable, TYPE_CHECKING, Union as _Union

import weakref
import os
import uuid
import numpy as np

from ..create_database import models3d as _models3d
from ...geometry import angle as _angle
from ...geometry import point as _point
from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from ... import resource_downloader as _resource_downloader
from ... import utils as _utils
from ... import logger as _logger
from ... import check_types as _check_types
from ... import task_threads as _task_threads
from .. import id_generator as _id_generator

if TYPE_CHECKING:
    from . import file_types as _file_types
    from ... import splash_screen as _splash_screen


class Models3DTable(TableBase):
    """
    Table of the ``models3d`` rows.
    """

    __table_name__ = 'models3d'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``models3d`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        return _models3d.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, _: "_splash_screen.Splash") -> None:
        """
        Create the ``models3d`` table from its schema definition.

        :param _: Start-up splash screen; not used.
        :type _: :class:`~harness_designer.splash_screen.Splash`
        """

        _models3d.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``models3d`` table is missing.
        """

        _models3d.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Model3D"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`Model3D` per row.
        :rtype: Iterable[:class:`Model3D`]
        """

        for db_id in TableBase.__iter__(self):
            yield Model3D(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Model3D":
        """
        Return the :class:`Model3D` with the given row id.

        An id whose row wrapper is already alive is answered without querying
        the database.

        :param item: Row id.
        :type item: int | bytes | str

        :returns: The row wrapper (one shared instance per row).
        :rtype: :class:`Model3D`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is not a row id (``int`` or ``bytes``).
        """

        if isinstance(item, (int, bytes)):
            if item in Model3D or item in self:
                return Model3D(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, path: str) -> "Model3D":  # NOQA
        """
        Return the model row for a path, adding it without touching the file.

        Unlike ``database.create_database.models3d.get_model3d_id`` (used only by
        the database BUILD process to bulk-import a directory of source models
        into managed storage, moving each file into ``model_path`` as it goes --
        that behavior must stay exactly as it is there), this runtime insert
        leaves *path* exactly as given: no move, no copy, no rename. The file
        itself is only ever read, never relocated, later and on demand by
        :func:`~harness_designer.resource_downloader.collect.collect_resource` when the model
        actually gets processed/converted -- see
        ``objects.objects_3d.terminal.Terminal``'s generic-model fallback, the
        caller this exists for, which needs to be able to point many different
        parts at the very same shared source file without that file disappearing
        out from under it on first use.

        :param path: File path or URL of the model.
        :type path: str

        :returns: The existing or newly created row, or ``None`` when *path* is
                  empty.
        :rtype: :class:`Model3D` | None
        """

        if not path:
            return None

        self._con.execute('SELECT id FROM models3d WHERE path=?;', (path,))
        rows = self._con.fetchall()

        if rows:
            db_id = rows[0][0]
        else:
            _logger.database(f'adding model3d ("{path}")')

            db_id = _id_generator.generate_global_row_id(self._con).bytes
            self._con.execute('INSERT INTO models3d (id, path) VALUES (?, ?);', (db_id, path))
            self._con.commit()

            _logger.database(f'model3d added "{path}" = {db_id}')

        return Model3D(self, db_id)

    @_check_types.do
    def insert_built(self, path: str, vertices: np.ndarray, faces: np.ndarray) -> "Model3D":
        """
        Add a model made in the application, saved the way a converted download is.

        The mesh is packed with its normals into an ``.hdm`` file under
        ``model_path``. It is stored as already oriented (+Z forward, +Y up), so no
        orientation dialog is shown for it.

        :param path: Stands in the ``path`` column, as there is no source file. It
                     starts with ``generated://``, which is what
                     :attr:`Model3D.is_built` goes by.
        :type path: str

        :param vertices: Vertex positions in millimeters, shaped ``(N, 3)``.
        :type vertices: :class:`numpy.ndarray`

        :param faces: Triangle vertex indices, shaped ``(F, 3)``.
        :type faces: :class:`numpy.ndarray`

        :returns: The new row.
        :rtype: :class:`Model3D`
        """

        packed, vertex_count = _utils.compute_normals(vertices, faces)
        corner1, corner2 = _utils.compute_aabb(packed[:vertex_count * 3].reshape(-1, 3))
        aabb = np.array([corner1.as_float, corner2.as_float], dtype=np.float32)
        obb = _utils.compute_obb(corner1, corner2)

        model_uuid = str(uuid.uuid4())
        directory = os.path.join(self.db.settings_table['model_path'], model_uuid[:2])
        os.makedirs(directory, exist_ok=True)
        _utils.save_hdm(os.path.join(directory, f'{model_uuid}{_utils.HDM_EXTENSION}'), packed)

        _logger.database(f'adding built model3d ("{path}")')

        db_id = _id_generator.generate_global_row_id(self._con).bytes
        self._con.execute(
            'INSERT INTO models3d (id, uuid, file_type_id, vertex_count, aabb, obb, '
            'angle3d, quat3d, point3d, path) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);',
            (db_id, model_uuid, self.db.file_types_table['STL'].db_id, vertex_count,
             str(aabb.tolist()), str(obb.tolist()), '[0.0, 0.0, 0.0]',
             '[1.0, 0.0, 0.0, 0.0]', '[0.0, 0.0, 0.0]', path))
        self._con.commit()

        return Model3D(self, db_id)


class Model3D(EntryBase):
    """
    One row of the ``models3d`` table.

    Besides the column properties it owns the download of the model file.
    Callbacks waiting for a download are kept on the class, keyed by row id.
    """

    _table: Models3DTable = None
    _angle3d_id: bytes | None = None
    _position3d_id: bytes | None = None

    _download_callbacks = {}

    @property
    @_check_types.do
    def is_built(self) -> bool:
        """
        Whether the application made this model, rather than converting a file.

        :returns: ``True`` when :attr:`path` starts with ``generated://``.
        :rtype: bool
        """

        return self.path.startswith('generated://')

    @property
    @_check_types.do
    def data_path(self) -> str | None:
        """
        Return the path of the packed geometry file.

        A model saved before the ``.hdm`` format is upgraded in place the first
        time it is asked for. When there is still no ``.hdm`` file but the file
        with the extension of :attr:`file_type` exists, that path is written to
        the ``path`` column.

        :returns: Path of ``<model_path>/<uuid[:2]>/<uuid>.hdm``, or ``None`` when
                  the row has no ``uuid`` or the file does not exist.
        :rtype: str | None
        """

        file_id = self.uuid

        if file_id is None:
            return None

        model_path = self._table.db.settings_table['model_path']

        hex_path = file_id[:2]

        path = os.path.join(model_path, hex_path, f'{file_id}{_utils.HDM_EXTENSION}')

        if not os.path.exists(path):
            # a model saved before the .hdm format is upgraded in place
            _utils.migrate_hdm(path)

        if not os.path.exists(path):
            file_type = self.file_type
            path = os.path.join(model_path, hex_path, f'{file_id}.{file_type.extension}')

            if os.path.exists(path):
                self._table.update(self._db_id, path=path)

            return None

        return path

    _stored_path: str | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def path(self) -> str:
        """
        Return the source path or URL of the model.

        Cached after the first read.

        :returns: The ``path`` column.
        :rtype: str
        """

        if self._stored_path is DefaultStoredValue:
            self._stored_path = self._table.select('path', id=self._db_id)[0][0]

        return self._stored_path

    _stored_uuid: str | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def uuid(self) -> str | None:
        """
        Return the uuid the model files are stored under.

        Cached after the first read.

        :returns: The ``uuid`` column, ``None`` until the model has been
                  collected.
        :rtype: str | None
        """

        if self._stored_uuid is DefaultStoredValue:
            self._stored_uuid = self._table.select('uuid', id=self._db_id)[0][0]

        return self._stored_uuid

    _stored_vertex_count: int | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def vertex_count(self) -> int | None:
        """
        Return the mesh vertex count (triangle soup vertices).

        Cached after the first read.

        :returns: The count, or ``None`` when the model has not been converted
                  yet.
        :rtype: int | None
        """

        if self._stored_vertex_count is DefaultStoredValue:
            self._stored_vertex_count = self._table.select('vertex_count', id=self._db_id)[0][0]

        return self._stored_vertex_count

    @vertex_count.setter
    @_check_types.do
    def vertex_count(self, value: int) -> None:
        """
        Set the mesh vertex count.

        Updates the cached value and writes the column.

        :param value: Number of vertices.
        :type value: int
        """

        self._stored_vertex_count = value
        self._table.update(self._db_id, vertex_count=value)

    @property
    @_check_types.do
    def aabb(self) -> np.ndarray | None:
        """
        Return the axis aligned bounding box of the mesh.

        Read from the table on every access: the background conversion writes
        this value on a separate database connection that this instance cannot
        observe, so it is not cached here.

        :returns: (2, 3) float32 array (minimum, maximum), or ``None`` when the
                  model has not been converted yet.
        :rtype: numpy.ndarray | None
        """

        value = self._table.select('aabb', id=self._db_id)[0][0]

        if value is None:
            return None

        return np.asarray(eval(value), dtype=np.float32)

    @aabb.setter
    @_check_types.do
    def aabb(self, value: np.ndarray | list[list[float]]) -> None:
        """
        Set the axis aligned bounding box of the mesh.

        :param value: (2, 3) array of floats.
        :type value: numpy.ndarray | list[list[float]]
        """

        value = [[float(str(item)) for item in row] for row in np.asarray(value).tolist()]

        self._table.update(self._db_id, aabb=str(value))

    @property
    @_check_types.do
    def obb(self) -> np.ndarray | None:
        """
        Return the corners of the oriented bounding box.

        Read from the table on every access: the background conversion writes
        this value on a separate database connection that this instance cannot
        observe, so it is not cached here.

        :returns: (8, 3) float32 array, or ``None`` when the model has not been
                  converted yet.
        :rtype: numpy.ndarray | None
        """

        value = self._table.select('obb', id=self._db_id)[0][0]

        if value is None:
            return None

        return np.asarray(eval(value), dtype=np.float32)

    @obb.setter
    @_check_types.do
    def obb(self, value: np.ndarray | list[list[float]]) -> None:
        """
        Set the corners of the oriented bounding box.

        Also drops the cached :attr:`size`.

        :param value: (8, 3) array of floats.
        :type value: numpy.ndarray | list[list[float]]
        """

        value = [[float(str(item)) for item in row] for row in np.asarray(value).tolist()]

        self._stored_size = DefaultStoredValue
        self._table.update(self._db_id, obb=str(value))

    _stored_file_type: _Union[DefaultStoredValueType, "_file_types.FileType", None] = DefaultStoredValue

    @property
    @_check_types.do
    def file_type(self) -> "_file_types.FileType":
        """
        Return the file type of the source model.

        Cached after the first read.

        :returns: The file type row, or ``None`` when no file type is set.
        :rtype: :class:`~harness_designer.database.global_db.file_types.FileType`
                | None
        """

        if self._stored_file_type is DefaultStoredValue:
            db_id = self.file_type_id

            if db_id is None:
                self._stored_file_type = None
            else:
                self._stored_file_type = self._table.db.file_types_table[db_id]

        return self._stored_file_type

    _stored_file_type_id: bytes | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def file_type_id(self) -> bytes | None:
        """
        Return the file type id of the source model.

        Cached after the first read.

        :returns: The ``file_type_id`` column.
        :rtype: bytes | None
        """

        if self._stored_file_type_id is DefaultStoredValue:
            self._stored_file_type_id = self._table.select('file_type_id', id=self._db_id)[0][0]

        return self._stored_file_type_id

    @file_type_id.setter
    @_check_types.do
    def file_type_id(self, value: bytes) -> None:
        """
        Set the file type id of the source model.

        Writes the column and drops the cached file type.

        :param value: Row id in the ``file_types`` table.
        :type value: bytes
        """

        self._stored_file_type_id = value
        self._stored_file_type = DefaultStoredValue

        self._table.update(self._db_id, file_type_id=value)

    @_check_types.do
    def __update_angle3d(self, angle: _angle.Angle) -> None:
        """
        Save a rotation after it was changed.

        Bound to the :class:`~harness_designer.geometry.angle.Angle` handed out
        by :attr:`angle3d`. Writes both the euler and quaternion columns, and
        nothing when either holds ``nan``.

        :param angle: The changed angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        quat = str(list(angle.as_quat_float))
        euler = str(list(angle.as_euler_float))

        if 'nan' in euler or 'nan' in quat:
            return

        # the size is measured from the rotated bounding box
        self._stored_size = DefaultStoredValue
        self._table.update(self._db_id, angle3d=euler, quat3d=quat)

    @property
    @_check_types.do
    def angle3d(self) -> _angle.Angle:
        """
        Return the rotation applied to the model.

        Read from the table on every access, because the background conversion
        writes this value on a separate database connection. NULL columns mean
        the identity rotation. Changes made to the returned angle are saved back
        to the row.

        :returns: A new :class:`~harness_designer.geometry.angle.Angle` on every
                  access.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        if self._angle3d_id is None:
            self._angle3d_id = uuid.uuid4().bytes

        quat = self._table.select('quat3d', id=self._db_id)[0][0]
        euler_angle = self._table.select('angle3d', id=self._db_id)[0][0]

        if quat is None or euler_angle is None:
            quat, euler_angle = [1.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
        else:
            quat, euler_angle = eval(quat), eval(euler_angle)

        angle = _angle.Angle.from_quat(quat, euler_angle, db_id=self._angle3d_id)
        angle.bind(self.__update_angle3d)

        return angle

    @angle3d.setter
    @_check_types.do
    def angle3d(self, value: list[float, float, float] | None) -> None:
        """
        Set the rotation applied to the model.

        Nothing is written when the angles or the quaternion hold ``nan``.

        :param value: Euler angles ``[x, y, z]``, or ``None`` to clear both
                      rotation columns (the model then counts as never
                      oriented).
        :type value: list[float, float, float] | None
        """

        if value is None:
            quat = None
            euler = None

        else:
            angle = _angle.Angle.from_euler(*value)
            quat = str(list(angle.as_quat_float))
            euler = str(value)

            if 'nan' in euler.lower() or 'nan' in quat.lower():
                return

        # the size is measured from the rotated bounding box
        self._stored_size = DefaultStoredValue
        self._table.update(self._db_id, angle3d=euler, quat3d=quat)

    @_check_types.do
    def __update_position3d(self, offset: _point.Point) -> None:
        """
        Save a position after it was changed.

        Bound to the points handed out by :attr:`position3d`. Only the row is
        written; the cached list of this instance is deliberately left as it is,
        so that changes stay isolated to the consumer of that point.

        :param offset: The changed point.
        :type offset: :class:`~harness_designer.geometry.point.Point`
        """

        self._table.update(self._db_id, point3d=str(list(offset.as_float)))

    _stored_position3d: list[float, float, float] | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def position3d(self) -> _point.Point:
        """
        Return the position offset of the model.

        The cache holds a plain list of floats and is never ``None``: a NULL
        column means the world origin. A
        :class:`~harness_designer.geometry.point.Point` is constructed on every
        access (the shared live instance for the id of this model is returned
        when one exists, and ``bind`` tolerates duplicate registrations).

        :returns: A point built from the cached coordinates.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_position3d is DefaultStoredValue:

            if self._position3d_id is None:
                self._position3d_id = uuid.uuid4().bytes + b'3d'

            value = self._table.select('point3d', id=self._db_id)[0][0]

            if value is None:
                self._stored_position3d = [0.0, 0.0, 0.0]
            else:
                self._stored_position3d = eval(value)

        x, y, z = self._stored_position3d
        position = _point.Point(x, y, z, db_id=self._position3d_id)
        position.bind(self.__update_position3d)

        return position

    @position3d.setter
    @_check_types.do
    def position3d(self, value: list[float, float, float] | None) -> None:
        """
        Set the position offset of the model.

        Writes the column and drops the cached coordinates.

        :param value: ``[x, y, z]``, or ``None`` to clear the column.
        :type value: list[float, float, float] | None
        """

        real_value: str | None = None

        if value is not None:
            real_value = str(value)

        self._stored_position3d = DefaultStoredValue

        self._table.update(self._db_id, point3d=real_value)

    @_check_types.do
    def __update_scale(self, scale: _point.Point) -> None:
        """
        Save the scale after it was changed.

        :param scale: The changed scale point.
        :type scale: :class:`~harness_designer.geometry.point.Point`
        """

        self._table.update(self._db_id, scale=str(list(scale.as_float)))

    _stored_scale3d: _point.Point | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def scale(self) -> _point.Point:
        """
        Return the scale of the model.

        Cached after the first read. Changes made to the returned point are
        saved back to the row.

        :returns: The scale factors per axis, or ``None`` when no scale is
                  stored.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._stored_scale3d is DefaultStoredValue:
            value = self._table.select('scale', id=self._db_id)[0][0]

            if value is None:
                self._stored_scale3d = None
            else:
                x, y, z = eval(value)
                scale = _point.Point(x, y, z)
                scale.bind(self.__update_scale)
                self._stored_scale3d = scale

        return self._stored_scale3d

    @scale.setter
    @_check_types.do
    def scale(self, value: list[float, float, float] | None) -> None:
        """
        Set the scale of the model.

        Writes the column and drops the cached point.

        :param value: ``[x, y, z]`` scale factors, or ``None`` to clear the
                      column.
        :type value: list[float, float, float] | None
        """

        real_value: str | None = None

        if value is not None:
            real_value = str(value)

        self._stored_scale3d = DefaultStoredValue

        self._table.update(self._db_id, scale=real_value)

    _stored_forward_up: list[int, int] | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def forward_up(self) -> list[int, int]:
        """
        Return the forward and up side indexes.

        Cached after the first read.

        :returns: A new ``[forward, up]`` list.
        :rtype: list[int, int]
        """

        if self._stored_forward_up is DefaultStoredValue:
            value = self._table.select('forward_up', id=self._db_id)[0][0]
            self._stored_forward_up = eval(f'[{value}]')

        return list(self._stored_forward_up)

    @forward_up.setter
    @_check_types.do
    def forward_up(self, value: list[int, int]) -> None:
        """
        Set the forward and up side indexes.

        Updates the cached value and writes the column as ``"forward, up"``.

        :param value: ``[forward, up]``.
        :type value: list[int, int]
        """

        self._stored_forward_up = value
        real_value = str(value)[1:-1]
        self._table.update(self._db_id, forward_up=real_value)

    _stored_target_count: int | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def target_count(self) -> int:
        """
        Return the triangle reduction target count.

        Cached after the first read.

        :returns: The ``target_count`` column.
        :rtype: int
        """

        if self._stored_target_count is DefaultStoredValue:
            self._stored_target_count = self._table.select('target_count', id=self._db_id)[0][0]

        return self._stored_target_count

    @target_count.setter
    @_check_types.do
    def target_count(self, value: int) -> None:
        """
        Set the triangle reduction target count.

        Updates the cached value and writes the column.

        :param value: New value for the column.
        :type value: int
        """

        self._stored_target_count = value
        self._table.update(self._db_id, target_count=value)

    _stored_aggressiveness: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def aggressiveness(self) -> float:
        """
        Return the triangle reduction aggressiveness.

        Cached after the first read.

        :returns: The ``aggressiveness`` column.
        :rtype: float
        """

        if self._stored_aggressiveness is DefaultStoredValue:
            self._stored_aggressiveness = float(self._table.select('aggressiveness', id=self._db_id)[0][0])

        return self._stored_aggressiveness

    @aggressiveness.setter
    @_check_types.do
    def aggressiveness(self, value: float) -> None:
        """
        Set the triangle reduction aggressiveness.

        Updates the cached value and writes the column.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_aggressiveness = value
        self._table.update(self._db_id, aggressiveness=value)

    _stored_update_rate: int | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def update_rate(self) -> int:
        """
        Return the triangle reduction update rate.

        Cached after the first read.

        :returns: The ``update_rate`` column.
        :rtype: int
        """

        if self._stored_update_rate is DefaultStoredValue:
            self._stored_update_rate = self._table.select('update_rate', id=self._db_id)[0][0]

        return self._stored_update_rate

    @update_rate.setter
    @_check_types.do
    def update_rate(self, value: int) -> None:
        """
        Set the triangle reduction update rate.

        Updates the cached value and writes the column.

        :param value: New value for the column.
        :type value: int
        """

        self._stored_update_rate = value
        self._table.update(self._db_id, update_rate=value)

    _stored_simplify: bool | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def simplify(self) -> bool:
        """
        Return the flag that turns triangle reduction on.

        Cached after the first read.

        :returns: The ``simplify`` column.
        :rtype: bool
        """

        if self._stored_simplify is DefaultStoredValue:
            self._stored_simplify = bool(self._table.select('simplify', id=self._db_id)[0][0])

        return self._stored_simplify

    @simplify.setter
    @_check_types.do
    def simplify(self, value: bool) -> None:
        """
        Set the flag that turns triangle reduction on.

        Updates the cached value and writes the column.

        :param value: New value for the column.
        :type value: bool
        """

        self._stored_simplify = value
        self._table.update(self._db_id, simplify=int(value))

    _stored_iterations: int | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def iterations(self) -> int:
        """
        Return the number of triangle reduction iterations.

        Cached after the first read.

        :returns: The ``iterations`` column.
        :rtype: int
        """

        if self._stored_iterations is DefaultStoredValue:
            self._stored_iterations = self._table.select('iterations', id=self._db_id)[0][0]

        return self._stored_iterations

    @iterations.setter
    @_check_types.do
    def iterations(self, value: int) -> None:
        """
        Set the number of triangle reduction iterations.

        Updates the cached value and writes the column.

        :param value: New value for the column.
        :type value: int
        """

        self._stored_iterations = value
        self._table.update(self._db_id, iterations=value)

    _stored_size: tuple[float, float, float] | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def size(self) -> tuple[float, float, float]:
        """
        Return the size of the model as it is oriented.

        Measured on :attr:`obb` after :attr:`angle3d` has been applied, then
        cached.

        It is the box's extent along each axis. The lengths of its edges would not
        do: turning a box does not change them.

        :returns: ``(width, height, length)``, the extents along X, Y and Z, or
                  ``(0, 0, 0)`` when there is no bounding box yet.
        :rtype: tuple[float, float, float]
        """

        if self._stored_size is DefaultStoredValue:

            obb = self.obb
            angle = self.angle3d

            if obb is None:
                return 0, 0, 0

            obb @= angle

            extents = np.ptp(obb, axis=0)

            width = float(str(extents[0]))  # X axis
            height = float(str(extents[1]))  # Y axis
            length = float(str(extents[2]))  # Z axis

            self._stored_size = (width, height, length)

        return self._stored_size

    @_check_types.do
    def download_complete(self) -> None:
        """
        Hand over a model that finished converting.

        Does nothing when nobody is waiting on this model. The conversion ran on
        a separate database connection, so the row cache and the cached columns
        are reloaded first; when the geometry file is there the waiting
        callbacks are removed and delivered.
        """

        if self.db_id not in self._download_callbacks:
            return

        # The conversion ran on a pool thread with a DB connection of its own,
        # so uuid/path/vertex_count/file_type_id may already be cached stale
        # (None) on this instance from a pre-conversion read (e.g. `load()`'s
        # `self.data_path` check), and in the table's row cache too, which
        # is what `select()` answers from. Force a fresh DB read at both
        # levels. (aabb/obb/angle3d are no longer cached at all on the
        # instance, so they don't need resetting here.)
        self._table.reload_row(self.db_id)
        self._stored_uuid = DefaultStoredValue
        self._stored_path = DefaultStoredValue
        self._stored_vertex_count = DefaultStoredValue
        self._stored_file_type_id = DefaultStoredValue
        self._stored_file_type = DefaultStoredValue

        if self.data_path is not None:
            self._deliver(self._download_callbacks.pop(self.db_id, []))

    @_check_types.do
    def _deliver(self, callbacks: list) -> None:
        """
        Pass this model to the callbacks waiting for it.

        A model that has never been oriented (the raw ``angle3d`` column is NULL,
        which the property cannot tell apart from identity) first gets a zero
        angle and position, and the orientation dialog is scheduled on the main
        thread. The packed geometry is not opened here.

        :param callbacks: Weak references to the bound methods to call with this
                          model; dead ones are skipped.
        :type callbacks: list[weakref.WeakMethod]
        """

        # The packed geometry is opened as a memory mapped array and handed to the callback as-is; the VBO streams it straight
        # from the mapping into the GPU vertex buffer.

        # angle3d the property never returns None anymore (NULL means identity), so "never oriented" has to be read from the
        # raw column - it is what gates the one-time orientation dialog.
        if self._table.select('angle3d', id=self._db_id)[0][0] is None:
            self.angle3d = [0.0, 0.0, 0.0]
            self.position3d = [0.0, 0.0, 0.0]

            _task_threads.run_on_main(self._ask_orientation)

        for ref in callbacks:
            cb = ref()

            if cb is None:
                continue

            cb(self)

    @_check_types.do
    def _ask_orientation(self) -> None:
        """
        Show the one time orientation dialog of this model.

        Must run on the main thread.
        """

        from ...ui.dialogs import part_orientation as _part_orientation
        from ... import app as _app

        dlg = _part_orientation.PartOrientationDialog(self._table.db.mainframe)
        _app.CallAfter(dlg.SetValue, self)
        dlg.exec()

    @_check_types.do
    def load(self, mfg: str, part_number: str, callback: Callable[..., None]) -> None:
        """
        Load the 3D model, converting it first if needed.

        A model can be large and comes in many formats, so it is loaded and
        converted in the background into a format that makes every later load
        fast. That happens once per model and keeps the UI free so the user can
        carry on working. The new format can be larger than the original; it
        packs both the smooth and the face normals, which are both uploaded to
        the GPU, so smooth shading can be switched per object in real time. Some
        models look better smoothed and others do not, which is a matter of
        preference and not specific to a type.

        When the file is already there *callback* is delivered immediately.
        Otherwise, if the ``resource_state`` row allows a retry, the callback is
        queued and a conversion is started unless one is already in flight for
        this row.

        :param mfg: Manufacturer of the part.
        :type mfg: str

        :param part_number: Part number of the part that uses this model.
        :type part_number: str

        :param callback: Bound method called with this :class:`Model3D` once the
                         geometry file is there.
        :type callback: Callable[..., None]
        """

        file = self.data_path

        if file is None:
            if (_resource_downloader.RESOURCE_TYPE_MODEL, self.db_id) in self._table.db.resource_state_table:
                resource_state = self._table.db.resource_state_table[(_resource_downloader.RESOURCE_TYPE_MODEL, self.db_id)]
            else:
                resource_state = self._table.db.resource_state_table.insert(_resource_downloader.RESOURCE_TYPE_MODEL, self.db_id)

            if resource_state.allow_retry:
                if resource_state.progress == -1:
                    resource_state.progress = 0

                # A download already in flight for this db_id has a
                # non-empty callback list -- piggyback on it instead of
                # dispatching a second, redundant conversion process.
                already_downloading = self.db_id in self._download_callbacks

                if not already_downloading:
                    self._download_callbacks[self.db_id] = []

                self._download_callbacks[self.db_id].append(weakref.WeakMethod(callback))

                if not already_downloading:
                    model_dir = self._table.db.settings_table['model_path']

                    self._table.db.mainframe.download_manager.get_model(
                        self, resource_state, mfg, part_number, model_dir)
        else:
            # Loader threads load models side by side: this one is handed over without going through the list of the callbacks
            # that wait for a download.
            self._table.reload_row(self.db_id)
            self._deliver([weakref.WeakMethod(callback)])
