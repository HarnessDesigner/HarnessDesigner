# © 2025-2026 Kevin G. Schlosser

"""SQLite-flavored SQL table and field definition helpers."""

from typing import TYPE_CHECKING, Union as _Union

from ....import logger as _logger
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import base as _connector_base
    from ...global_db import bases as _glb_bases
    from ...project_db import pjt_bases as _pjt_bases

FIELD_TYPE_REAL = 'REAL'
FIELD_TYPE_TEXT = 'TEXT'
FIELD_TYPE_INT = 'INTEGER'
FIELD_TYPE_BLOB = 'BLOB'
FIELD_TYPE_UUID = 'BLOB'

REFERENCE_CASCADE = 'CASCADE'
REFERENCE_DEFAULT = 'SET DEFAULT'
# Every pjt_* row is backed by a live Python object (weakref-tracked,
# singleton per db_id) with its own callback bindings and view objects --
# the database engine must never remove or reassign a row's own foreign
# keys on its own initiative behind Python's back, or a still-referenced
# Python object is left pointing at a row that's silently gone/changed.
# All cascade/cleanup logic is deliberately done in Python (see each
# entry class's own delete()), never left to the DB engine -- this is
# the "do nothing at all" action every FK in the schema uses.
REFERENCE_NO_ACTION = 'NO ACTION'


class SQLTable:

    """
    The definition of one SQLite table.

    Holds the table name and its fields, and can create the table in a database or
    add the fields that an existing table is missing.

    * name: Name of the table.
    * fields: Tuple of the table's field definitions.
    """

    @_check_types.do
    def __init__(self, name: str, *fields: "SQLField"):
        """
        Store the table name and its fields.

        :param name: Table name.
        :type name: str

        :param fields: The :class:`SQLField` objects of the table, in column order.
        :type fields: :class:`SQLField`
        """

        self.name = name
        self.fields = fields

    @_check_types.do
    def is_in_db(self, db_cursor: "_connector_base.ConnectorBase") -> bool:
        """
        Return whether the table already exists in the database.

        :param db_cursor: Object that has a ``database_name`` and runs the query
                          through its ``_con`` connector.
        :type db_cursor: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

        :returns: ``True`` when the table exists.
        :rtype: bool
        """

        db_cursor._con.execute(f'SELECT name FROM {db_cursor.database_name}.sqlite_master WHERE type="table";')
        rows = db_cursor._con.fetchall()

        table_names = [row[0] for row in rows]

        return self.name in table_names

    @_check_types.do
    def is_ok(self, db_cursor: _Union["_connector_base.ConnectorBase", "_glb_bases.TableBase", "_pjt_bases.PJTTableBase"]) -> bool:
        """
        Return whether the existing table is missing any of its fields.

        Despite the name, ``True`` means the table is NOT up to date. The table
        classes return this from their ``_table_needs_update`` method.

        :param db_cursor: Table object whose ``_con`` connector runs the query.
        :type db_cursor: :class:`~harness_designer.database.global_db.bases.TableBase` | :class:`~harness_designer.database.project_db.pjt_bases.PJTTableBase`

        :returns: ``True`` when at least one field is missing.
        :rtype: bool
        """

        db_cursor._con.execute(f'SELECT "(\'" || group_concat(name, "\', \'") || "\')" from '
                               f'pragma_table_xinfo("{self.name}");')

        column_names = eval(db_cursor._con.fetchall()[0][0])

        for field in self.fields:
            if field.name not in column_names:
                return True

        return False

    @_check_types.do
    def update_fields(self, db_cursor: _Union["_connector_base.ConnectorBase", "_glb_bases.TableBase", "_pjt_bases.PJTTableBase"]) -> None:

        """
        Add any missing fields to the existing table.

        :param db_cursor: Table object whose ``_con`` connector runs the queries.
        :type db_cursor: :class:`~harness_designer.database.global_db.bases.TableBase` | :class:`~harness_designer.database.project_db.pjt_bases.PJTTableBase`
        """

        db_cursor._con.execute(f'SELECT "(\'" || group_concat(name, "\', \'") || "\')" from '
                               f'pragma_table_xinfo("{self.name}");')

        column_names = eval(db_cursor._con.fetchall()[0][0])

        for field in self.fields:
            if field.name not in column_names:
                field.add_to_table(db_cursor, self.name)

    @_check_types.do
    def add_to_db(self, db_cursor: _Union["_connector_base.ConnectorBase", "_glb_bases.TableBase", "_pjt_bases.PJTTableBase"]) -> None:
        """
        Create the table in the database and commit.

        Each field is rendered as SQL. A field defined as a ``FOREIGN KEY`` clause has
        the part after its last comma moved to the end of the column list.

        :param db_cursor: Table object whose ``_con`` connector runs the statement.
        :type db_cursor: :class:`~harness_designer.database.global_db.bases.TableBase` | :class:`~harness_designer.database.project_db.pjt_bases.PJTTableBase`
        """

        fields = [str(field) for field in self.fields]

        for i, field in enumerate(fields[:]):
            if 'FOREIGN KEY' in field:
                field, foreign_key = field.rsplit(',', 1)
                fields[i] = field
                fields.append(foreign_key)

        fields = ', '.join(fields)

        _logger.database(f'CREATE TABLE {self.name} ({fields});')

        db_cursor._con.execute(f'CREATE TABLE {self.name} ({fields});')
        db_cursor._con.commit()


class SQLFieldReference:

    """
    A foreign-key reference from one field to a field of another table.

    * table: The referenced table.
    * field: The referenced field of that table.
    * on_delete: SQL action for when the referenced row is deleted.
    * on_update: SQL action for when the referenced row is updated.
    """

    @_check_types.do
    def __init__(self, table: SQLTable, field: "SQLField", on_delete: str = REFERENCE_DEFAULT, on_update: str = REFERENCE_DEFAULT):
        """
        Store what is referenced and the actions that go with it.

        :param table: Referenced parent table.
        :type table: :class:`SQLTable`

        :param field: Referenced field in the parent table.
        :type field: :class:`SQLField`

        :param on_delete: Action applied when the referenced row is deleted, one of
                          the ``REFERENCE_*`` constants.
        :type on_delete: str

        :param on_update: Action applied when the referenced row is updated, one of
                          the ``REFERENCE_*`` constants.
        :type on_update: str
        """

        self.table = table
        self.field = field
        self.on_delete = on_delete
        self.on_update = on_update

    @_check_types.do
    def __str__(self) -> str:
        """
        Render the ``REFERENCES`` clause that follows a field definition.

        :returns: The clause, with a leading space.
        :rtype: str
        """

        return (f' REFERENCES {self.table.name}({self.field.name}) '
                f'ON DELETE {self.on_delete} '
                f'ON UPDATE {self.on_update}')

    @_check_types.do
    def format(self, field_name: str) -> str:
        """
        Render the ``REFERENCES`` clause without the leading space.

        :param field_name: Not used.
        :type field_name: str

        :returns: The foreign-key clause.
        :rtype: str
        """

        return (f'REFERENCES {self.table.name}({self.field.name}) '
                f'ON DELETE {self.on_delete} '
                f'ON UPDATE {self.on_update}')


class SQLField:

    """
    The definition of one column of a table.
    """

    @_check_types.do
    def __init__(self, name: str, data_type: str, no_null: bool = False,
                 is_unique: bool = False, default: str | None = None,
                 references: SQLFieldReference | None = None, is_primary: bool = False,
                 autoincrement: bool = True):

        """
        Store the column's attributes.

        :param name: Column name.
        :type name: str

        :param data_type: SQL data type, one of the ``FIELD_TYPE_*`` constants.
        :type data_type: str

        :param no_null: Whether the column forbids ``NULL`` values.
        :type no_null: bool

        :param is_unique: Whether the column's values must be unique.
        :type is_unique: bool

        :param default: Default value as an SQL literal.
        :type default: str | None

        :param references: Foreign-key reference of the column.
        :type references: :class:`SQLFieldReference` | None

        :param is_primary: Whether the column is the primary key.
        :type is_primary: bool

        :param autoincrement: Whether a primary key is generated by the engine
                              (``AUTOINCREMENT``). Ignored unless *is_primary* is
                              ``True``. Client-generated primary keys (see
                              :class:`UUIDField`) set this ``False``.
        :type autoincrement: bool
        """

        self.name = name

        self.type = data_type
        self.default = default
        self.is_unique = is_unique
        self.no_null = no_null
        self.references = references
        self.is_primary = is_primary
        self.autoincrement = autoincrement

        self.parent: SQLTable = None

    @_check_types.do
    def __str__(self) -> str:
        """
        Render the column definition as SQL.

        :returns: The name and type followed by the constraints that apply.
        :rtype: str
        """

        if self.is_primary:
            primary = ' PRIMARY KEY AUTOINCREMENT' if self.autoincrement else ' PRIMARY KEY'

        else:
            primary = ''
        if self.is_unique:
            unique = ' UNIQUE'
        else:
            unique = ''

        if self.no_null:
            null = ' NOT NULL'
        else:
            null = ''

        if self.default is None:
            default = ''
        else:
            default = f' DEFAULT {self.default}'

        res = f'{self.name} {self.type}{primary}{unique}{default}{null}'

        if self.references is not None:
            res += str(self.references)

        return res

    @_check_types.do
    def is_field_in_table(self, db_cursor: "_connector_base.ConnectorBase", table_name: str) -> bool:
        """
        Return whether a table already has a column with this field's name.

        :param db_cursor: Object whose ``_con`` connector runs the query.
        :type db_cursor: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

        :param table_name: Name of the table to inspect.
        :type table_name: str

        :returns: ``True`` when the column exists.
        :rtype: bool
        """

        db_cursor._con.execute(f'SELECT "(\'" || group_concat(name, "\', \'") || "\')" from '
                               f'pragma_table_info("{table_name}");')

        column_names = eval(db_cursor._con.fetchall()[0][0])

        return self.name in column_names

    @_check_types.do
    def add_to_table(self, db_cursor: "_connector_base.ConnectorBase", table_name: str) -> None:

        """
        Add this column to an existing table and commit.

        SQLite refuses ``ALTER TABLE ... ADD COLUMN`` outright when the new column
        carries a ``UNIQUE`` constraint inline -- a genuine SQLite limitation (not
        specific to any one field; every ``is_unique=True`` field added to an
        already-existing table hits this the same way). Confirmed 2026-09-02: renaming
        ``pjt_pegboard_tables.point3d_id`` to ``point_pegboard_id`` (keeping the
        ``is_unique=True`` it already had) made the migration path add it as a
        brand-new column on existing project databases, which raised
        ``sqlite3.OperationalError: Cannot add a UNIQUE column``. Worked around the
        standard way: add the column WITHOUT ``UNIQUE``, then create a separate
        ``UNIQUE INDEX`` -- same net constraint, just expressed as two statements
        instead of the one SQLite won't allow inline here.

        :param db_cursor: Table object whose ``_con`` connector runs the statements.
        :type db_cursor: :class:`~harness_designer.database.global_db.bases.TableBase` | :class:`~harness_designer.database.project_db.pjt_bases.PJTTableBase`

        :param table_name: Name of the table to add the column to.
        :type table_name: str
        """

        field = str(self)

        if self.is_unique:
            field = field.replace(' UNIQUE', '', 1)

        db_cursor._con.execute(f'ALTER TABLE {table_name} ADD COLUMN {field}')

        if self.is_unique:
            index_name = f'idx_{table_name}_{self.name}_unique'
            db_cursor._con.execute(
                f'CREATE UNIQUE INDEX IF NOT EXISTS {index_name} ON {table_name}({self.name})')

        db_cursor._con.commit()


class PrimaryKeyField(SQLField):

    """
    An auto-incrementing integer primary-key column.
    """

    @_check_types.do
    def __init__(self, name: str):

        """
        Define the primary-key column.

        :param name: Column name.
        :type name: str
        """

        super().__init__(name, FIELD_TYPE_INT, is_primary=True)


class UUIDField(SQLField):

    """
    A 128-bit, client-generated UUID-style column (16 raw bytes).

    Never engine-generated (no AUTOINCREMENT/AUTO_INCREMENT) -- the value is
    always supplied explicitly on INSERT, whether this field is a primary key or
    a foreign key pointing at one.

    Primary-key usage should leave ``default`` unset (``None``) -- the
    choke-point ``insert()`` code always supplies an explicit generated id.
    Foreign-key usage may set ``default="X'00000000000000000000000000000000'"``
    (the nil UUID -- 16 zero bytes) as the not-yet-assigned sentinel, the UUID
    equivalent of the old int scheme's ``default='0'``. The real generation
    mechanism never produces the nil UUID, since a genuine timestamp component is
    always > 0.
    """

    @_check_types.do
    def __init__(self, name: str, no_null: bool = False, is_unique: bool = False,
                 default: str | None = None,
                 references: SQLFieldReference | None = None, is_primary: bool = False):

        """
        Define the UUID column.

        :param name: Column name.
        :type name: str

        :param no_null: Whether the column forbids ``NULL`` values.
        :type no_null: bool

        :param is_unique: Whether the column's values must be unique.
        :type is_unique: bool

        :param default: Default value as an SQL literal. Leave unset for a primary
                        key (see the class docstring).
        :type default: str | None

        :param references: Foreign-key reference of the column.
        :type references: :class:`SQLFieldReference` | None

        :param is_primary: Whether the column is the primary key.
        :type is_primary: bool
        """

        super().__init__(name, FIELD_TYPE_UUID, no_null, is_unique,
                         default, references, is_primary, autoincrement=False)


class TextField(SQLField):

    """
    A ``TEXT`` column.
    """

    @_check_types.do
    def __init__(self, name: str, no_null: bool = False, is_unique: bool = False,
                 default: str | None = None, references: SQLFieldReference | None = None):

        """
        Define the text column.

        :param name: Column name.
        :type name: str

        :param no_null: Whether the column forbids ``NULL`` values.
        :type no_null: bool

        :param is_unique: Whether the column's values must be unique.
        :type is_unique: bool

        :param default: Default value as an SQL literal.
        :type default: str | None

        :param references: Foreign-key reference of the column.
        :type references: :class:`SQLFieldReference` | None
        """

        super().__init__(name, FIELD_TYPE_TEXT, no_null, is_unique,
                         default, references, False)


class FloatField(SQLField):

    """
    A ``REAL`` (floating-point) column.
    """

    @_check_types.do
    def __init__(self, name: str, no_null: bool = False, is_unique: bool = False,
                 default: str | None = None, references: SQLFieldReference | None = None):

        """
        Define the floating-point column.

        :param name: Column name.
        :type name: str

        :param no_null: Whether the column forbids ``NULL`` values.
        :type no_null: bool

        :param is_unique: Whether the column's values must be unique.
        :type is_unique: bool

        :param default: Default value as an SQL literal.
        :type default: str | None

        :param references: Foreign-key reference of the column.
        :type references: :class:`SQLFieldReference` | None
        """

        super().__init__(name, FIELD_TYPE_REAL, no_null, is_unique,
                         default, references, False)


class BytesField(SQLField):

    """
    A ``BLOB`` column holding raw bytes.
    """

    @_check_types.do
    def __init__(self, name: str, no_null: bool = False, is_unique: bool = False,
                 default: str | None = None, references: SQLFieldReference | None = None):

        """
        Define the bytes column.

        :param name: Column name.
        :type name: str

        :param no_null: Whether the column forbids ``NULL`` values.
        :type no_null: bool

        :param is_unique: Whether the column's values must be unique.
        :type is_unique: bool

        :param default: Default value as an SQL literal.
        :type default: str | None

        :param references: Foreign-key reference of the column.
        :type references: :class:`SQLFieldReference` | None
        """

        super().__init__(name, FIELD_TYPE_BLOB, no_null, is_unique,
                         default, references, False)


class IntField(SQLField):

    """
    An ``INTEGER`` column.
    """

    @_check_types.do
    def __init__(self, name: str, no_null: bool = False, is_unique: bool = False,
                 default: str | None = None, references: SQLFieldReference | None = None):

        """
        Define the integer column.

        :param name: Column name.
        :type name: str

        :param no_null: Whether the column forbids ``NULL`` values.
        :type no_null: bool

        :param is_unique: Whether the column's values must be unique.
        :type is_unique: bool

        :param default: Default value as an SQL literal.
        :type default: str | None

        :param references: Foreign-key reference of the column.
        :type references: :class:`SQLFieldReference` | None
        """

        super().__init__(name, FIELD_TYPE_INT, no_null, is_unique,
                         default, references, False)


class BlobField(SQLField):

    """
    A ``BLOB`` column. Defines the same column as :class:`BytesField`.
    """

    @_check_types.do
    def __init__(self, name: str, no_null: bool = False, is_unique: bool = False,
                 default: str | None = None, references: SQLFieldReference | None = None):

        """
        Define the blob column.

        :param name: Column name.
        :type name: str

        :param no_null: Whether the column forbids ``NULL`` values.
        :type no_null: bool

        :param is_unique: Whether the column's values must be unique.
        :type is_unique: bool

        :param default: Default value as an SQL literal.
        :type default: str | None

        :param references: Foreign-key reference of the column.
        :type references: :class:`SQLFieldReference` | None
        """

        super().__init__(name, FIELD_TYPE_BLOB, no_null, is_unique,
                         default, references, False)
