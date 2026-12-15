# © 2025-2026 Kevin G. Schlosser

"""MySQL-flavored SQL table and field definition helpers."""

from typing import TYPE_CHECKING, Union as _Union

from ....import logger as _logger
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import base as _connector_base
    from ...global_db import bases as _glb_bases
    from ...project_db import pjt_bases as _pjt_bases

FIELD_TYPE_REAL = 'DOUBLE'
FIELD_TYPE_TEXT = 'LONGTEXT'
# MySQL can't put a unique key on a LONGTEXT column; 768 utf8mb4 characters
# is the largest InnoDB index key
FIELD_TYPE_UNIQUE_TEXT = 'VARCHAR(768)'
FIELD_TYPE_INT = 'INT'
FIELD_TYPE_BLOB = 'LONGBLOB'
FIELD_TYPE_UUID = 'BINARY(16)'

REFERENCE_CASCADE = 'CASCADE'
REFERENCE_DEFAULT = 'RESTRICT'
# Every pjt_* row is backed by a live Python object (weakref-tracked,
# singleton per db_id) with its own callback bindings and view objects --
# the database engine must never remove or reassign a row's own foreign
# keys on its own initiative behind Python's back, or a still-referenced
# Python object is left pointing at a row that's silently gone/changed.
# All cascade/cleanup logic is deliberately done in Python (see each
# entry class's own delete()), never left to the DB engine -- this is
# the "do nothing at all" action every FK in the schema uses.
#
# NOTE: InnoDB treats NO ACTION identically to RESTRICT (it has no
# deferred-constraint-checking, unlike some other engines) -- it does
# NOT silently do nothing the way SQLite does when this action is never
# checked at all (FK enforcement is never turned on for the SQLite
# connector, deliberately -- see that module's own comment). Under MySQL
# this still means "the DB engine never cascades/nulls/resets anything
# on its own" (satisfying the actual requirement), but a DELETE can
# still be rejected with a real FK-violation error if Python's own
# delete() ever fails to remove/detach every child row first -- a safety
# net catching an incomplete cascade, not a contradiction of the rule.
REFERENCE_NO_ACTION = 'NO ACTION'

_EXPRESSION_DEFAULT_TYPES = ('LONGTEXT', 'TEXT', 'LONGBLOB', 'BLOB')


@_check_types.do
def _get_column_names(db_cursor: "_connector_base.ConnectorBase", table_name: str) -> list:
    """
    Return the column names of a table, read from ``information_schema``.

    :param db_cursor: Object whose ``_con`` connector runs the statements.
    :type db_cursor: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param table_name: Table to look at, in the connector's database.
    :type table_name: str

    :returns: The column names.
    :rtype: list
    """

    db_cursor._con.execute(
        f"SELECT COLUMN_NAME FROM information_schema.COLUMNS "
        f"WHERE TABLE_SCHEMA = '{db_cursor._con.db_name}' AND TABLE_NAME = '{table_name}';"
    )
    return [row[0] for row in db_cursor._con.fetchall()]


class SQLTable:

    """
    Table definition for the MySQL connector.

    Can create the table and add the columns an existing table is missing.

    Public attributes:

    * name: Table name.
    * fields: Tuple of :class:`SQLField` column definitions.
    """

    @_check_types.do
    def __init__(self, name: str, *fields: "SQLField"):
        """
        Store the table name and its columns.

        :param name: Table name.
        :type name: str

        :param fields: Column definitions of the table, in column order.
        :type fields: :class:`SQLField`
        """

        self.name = name
        self.fields = fields

    @_check_types.do
    def is_in_db(self, db_cursor: "_connector_base.ConnectorBase") -> bool:
        """
        Return whether the table exists in the database.

        :param db_cursor: Object whose ``_con`` connector runs the statements.
        :type db_cursor: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

        :returns: ``True`` when the table exists.
        :rtype: bool
        """

        db_cursor._con.execute(
            f"SELECT TABLE_NAME FROM information_schema.TABLES "
            f"WHERE TABLE_SCHEMA = '{db_cursor._con.db_name}';"
        )
        rows = db_cursor._con.fetchall()
        table_names = [row[0] for row in rows]
        return self.name in table_names

    @_check_types.do
    def is_ok(self, db_cursor: _Union["_connector_base.ConnectorBase", "_glb_bases.TableBase", "_pjt_bases.PJTTableBase"]) -> bool:
        """
        Return whether the existing table is missing columns.

        Note the sense of the result: it is true when the table needs updating.

        :param db_cursor: Object whose ``_con`` connector runs the statements.
        :type db_cursor: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`
                         |
                         :class:`~harness_designer.database.global_db.bases.TableBase`
                         |
                         :class:`~harness_designer.database.project_db.pjt_bases.PJTTableBase`

        :returns: ``True`` when at least one defined column is not in the table,
                  otherwise ``False``.
        :rtype: bool
        """

        column_names = _get_column_names(db_cursor, self.name)

        for field in self.fields:
            if field.name not in column_names:
                return True

        return False

    @_check_types.do
    def update_fields(self, db_cursor: _Union["_connector_base.ConnectorBase", "_glb_bases.TableBase", "_pjt_bases.PJTTableBase"]) -> None:
        """
        Add the defined columns that an existing table is missing.

        Columns are only added, never changed or removed.

        :param db_cursor: Object whose ``_con`` connector runs the statements.
        :type db_cursor: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`
                         |
                         :class:`~harness_designer.database.global_db.bases.TableBase`
                         |
                         :class:`~harness_designer.database.project_db.pjt_bases.PJTTableBase`
        """

        column_names = _get_column_names(db_cursor, self.name)

        for field in self.fields:
            if field.name not in column_names:
                field.add_to_table(db_cursor, self.name)

    @_check_types.do
    def add_to_db(self, db_cursor: _Union["_connector_base.ConnectorBase", "_glb_bases.TableBase", "_pjt_bases.PJTTableBase"]) -> None:
        """
        Create the table in the database and commit.

        Foreign key clauses are moved behind the column definitions.

        :param db_cursor: Object whose ``_con`` connector runs the statements.
        :type db_cursor: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`
                         |
                         :class:`~harness_designer.database.global_db.bases.TableBase`
                         |
                         :class:`~harness_designer.database.project_db.pjt_bases.PJTTableBase`
        """

        fields = [str(field) for field in self.fields]

        for i, field in enumerate(fields[:]):
            if 'FOREIGN KEY' in field:
                field, foreign_key = field.rsplit(',', 1)
                fields[i] = field.rstrip()
                fields.append(foreign_key.lstrip())

        fields = ', '.join(fields)

        _logger.database(f'CREATE TABLE {self.name} ({fields});')

        db_cursor._con.execute(f'CREATE TABLE {self.name} ({fields});')
        db_cursor._con.commit()


class SQLFieldReference:

    """
    Foreign key reference of a column to a column of another table.

    Public attributes:

    * table: Referenced :class:`SQLTable`.
    * field: Referenced :class:`SQLField` in it.
    * on_delete: ``ON DELETE`` action.
    * on_update: ``ON UPDATE`` action.
    """

    @_check_types.do
    def __init__(self, table: SQLTable, field: "SQLField", on_delete: str = REFERENCE_DEFAULT, on_update: str = REFERENCE_DEFAULT):
        """
        Store what is referenced and the referential actions.

        :param table: Referenced table.
        :type table: :class:`SQLTable`

        :param field: Referenced column of that table.
        :type field: :class:`SQLField`

        :param on_delete: Action when the referenced row is deleted, one of the
                          ``REFERENCE_*`` constants.
        :type on_delete: str

        :param on_update: Action when the referenced row is updated, one of the
                          ``REFERENCE_*`` constants.
        :type on_update: str
        """

        self.table = table
        self.field = field
        self.on_delete = on_delete
        self.on_update = on_update

    @_check_types.do
    def format(self, field_name: str) -> str:
        """
        Return the ``FOREIGN KEY`` clause for a column.

        :param field_name: Name of the column that holds the reference.
        :type field_name: str

        :returns: The clause.
        :rtype: str
        """

        return (f'FOREIGN KEY ({field_name}) '
                f'REFERENCES {self.table.name}({self.field.name}) '
                f'ON DELETE {self.on_delete} '
                f'ON UPDATE {self.on_update}')


class SQLField:

    """
    Definition of one column.

    Converting it to a string gives the column definition for SQL, followed by
    its foreign key clause when it has one.

    Public attributes:

    * name, type: Column name and SQL data type.
    * default: Default SQL literal, or ``None``.
    * no_null, is_unique, is_primary, autoincrement: Column flags.
    * references: :class:`SQLFieldReference`, or ``None``.
    * parent: ``None`` when created.
    """

    @_check_types.do
    def __init__(self, name: str, data_type: str, no_null: bool = False,
                 is_unique: bool = False, default: str | None = None,
                 references: SQLFieldReference | None = None, is_primary: bool = False,
                 autoincrement: bool = True):

        """
        Store the column definition.

        :param name: Column name.
        :type name: str

        :param data_type: SQL data type.
        :type data_type: str

        :param no_null: Whether ``NULL`` is refused.
        :type no_null: bool

        :param is_unique: Whether the values must be unique.
        :type is_unique: bool

        :param default: SQL literal used as the default, if any.
        :type default: str | None

        :param references: Foreign key reference of the column, if any.
        :type references: :class:`SQLFieldReference` | None

        :param is_primary: Whether the column is the primary key.
        :type is_primary: bool

        :param autoincrement: Whether a primary key is generated by the engine
                              (``AUTO_INCREMENT``). Ignored unless
                              ``is_primary`` is set; client generated primary
                              keys such as :class:`UUIDField` set it to
                              ``False``.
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
        Return the SQL definition of the column.

        A default written with double quotes is changed to single quotes, which
        MySQL needs, and for the text and blob types it is put in parentheses,
        the expression form MySQL 8.0.13+ requires.

        :returns: The column definition, with the foreign key clause after a
                  comma when there is a reference.
        :rtype: str
        """

        if self.is_primary:
            primary = ' AUTO_INCREMENT PRIMARY KEY' if self.autoincrement else ' PRIMARY KEY'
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
            default_val = self.default
            # SQLite uses double-quoted string literals; MySQL requires single quotes
            if len(default_val) >= 2 and default_val[0] == '"' and default_val[-1] == '"':
                default_val = "'" + default_val[1:-1] + "'"
            # MySQL 8.0.13+ requires expression syntax for TEXT/BLOB defaults
            if self.type in _EXPRESSION_DEFAULT_TYPES:
                default = f' DEFAULT ({default_val})'
            else:
                default = f' DEFAULT {default_val}'

        res = [f'{self.name} {self.type}{primary}{unique}{default}{null}']

        if self.references is not None:
            res.append(self.references.format(self.name))

        return ', '.join(res)

    @_check_types.do
    def is_field_in_table(self, db_cursor: "_connector_base.ConnectorBase", table_name: str) -> bool:
        """
        Return whether a table has a column with this name.

        :param db_cursor: Object whose ``_con`` connector runs the statements.
        :type db_cursor: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

        :param table_name: Table to look at.
        :type table_name: str

        :returns: ``True`` when the column exists.
        :rtype: bool
        """

        return self.name in _get_column_names(db_cursor, table_name)

    @_check_types.do
    def add_to_table(self, db_cursor: "_connector_base.ConnectorBase", table_name: str) -> None:
        """
        Add this column to an existing table and commit.

        A foreign key is added with a second ``ALTER TABLE`` statement.

        :param db_cursor: Object whose ``_con`` connector runs the statements.
        :type db_cursor: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

        :param table_name: Table to alter.
        :type table_name: str
        """

        field = str(self)

        if 'FOREIGN KEY' in field:
            col_def, fk_def = field.rsplit(',', 1)
            col_def = col_def.rstrip()
            fk_def = fk_def.lstrip()
        else:
            col_def = field
            fk_def = None

        db_cursor._con.execute(f'ALTER TABLE {table_name} ADD COLUMN {col_def}')

        if fk_def is not None:
            db_cursor._con.execute(f'ALTER TABLE {table_name} ADD {fk_def}')

        db_cursor._con.commit()


class PrimaryKeyField(SQLField):

    """
    Integer primary key column numbered by the database.
    """

    @_check_types.do
    def __init__(self, name: str):

        """
        Define an auto incrementing integer primary key.

        :param name: Column name.
        :type name: str
        """

        super().__init__(name, FIELD_TYPE_INT, is_primary=True)


class UUIDField(SQLField):

    """
    128 bit, client generated UUID style column (16 raw bytes).

    It is never generated by the engine (no ``AUTO_INCREMENT``): the value is
    always supplied on ``INSERT``, whether the column is a primary key or a
    foreign key pointing at one.

    Primary key use should leave ``default`` unset, since the choke point
    ``insert()`` code always supplies a generated id. Foreign key use may set
    ``default="X'00000000000000000000000000000000'"`` (the nil UUID, 16 zero
    bytes) as the not yet assigned sentinel, the UUID equivalent of the old
    integer scheme's ``default='0'``. The real generation mechanism never
    produces the nil UUID, since a genuine timestamp component is always greater
    than zero.
    """

    @_check_types.do
    def __init__(self, name: str, no_null: bool = False, is_unique: bool = False,
                 default: str | None = None,
                 references: SQLFieldReference | None = None, is_primary: bool = False):

        """
        Define a UUID column.

        :param name: Column name.
        :type name: str

        :param no_null: Whether ``NULL`` is refused.
        :type no_null: bool

        :param is_unique: Whether the values must be unique.
        :type is_unique: bool

        :param default: SQL literal used as the default, if any. See the class
                        docstring; leave unset for a primary key.
        :type default: str | None

        :param references: Foreign key reference of the column, if any.
        :type references: :class:`SQLFieldReference` | None

        :param is_primary: Whether the column is the primary key.
        :type is_primary: bool
        """

        super().__init__(name, FIELD_TYPE_UUID, no_null, is_unique,
                         default, references, is_primary, autoincrement=False)


class TextField(SQLField):

    """
    ``LONGTEXT`` column, ``VARCHAR(768)`` when the values must be unique.
    """

    @_check_types.do
    def __init__(self, name: str, no_null: bool = False, is_unique: bool = False,
                 default: str | None = None, references: SQLFieldReference | None = None):

        """
        Define a text column.

        :param name: Column name.
        :type name: str

        :param no_null: Whether ``NULL`` is refused.
        :type no_null: bool

        :param is_unique: Whether the values must be unique.
        :type is_unique: bool

        :param default: SQL literal used as the default, if any.
        :type default: str | None

        :param references: Foreign key reference of the column, if any.
        :type references: :class:`SQLFieldReference` | None
        """

        if is_unique:
            data_type = FIELD_TYPE_UNIQUE_TEXT
        else:
            data_type = FIELD_TYPE_TEXT

        super().__init__(name, data_type, no_null, is_unique,
                         default, references, False)


class FloatField(SQLField):

    """
    ``DOUBLE`` floating point column.
    """

    @_check_types.do
    def __init__(self, name: str, no_null: bool = False, is_unique: bool = False,
                 default: str | None = None, references: SQLFieldReference | None = None):

        """
        Define a floating point column.

        :param name: Column name.
        :type name: str

        :param no_null: Whether ``NULL`` is refused.
        :type no_null: bool

        :param is_unique: Whether the values must be unique.
        :type is_unique: bool

        :param default: SQL literal used as the default, if any.
        :type default: str | None

        :param references: Foreign key reference of the column, if any.
        :type references: :class:`SQLFieldReference` | None
        """

        super().__init__(name, FIELD_TYPE_REAL, no_null, is_unique,
                         default, references, False)


class BytesField(SQLField):

    """
    ``LONGBLOB`` column for raw bytes.
    """

    @_check_types.do
    def __init__(self, name: str, no_null: bool = False, is_unique: bool = False,
                 default: str | None = None, references: SQLFieldReference | None = None):

        """
        Define a bytes column.

        :param name: Column name.
        :type name: str

        :param no_null: Whether ``NULL`` is refused.
        :type no_null: bool

        :param is_unique: Whether the values must be unique.
        :type is_unique: bool

        :param default: SQL literal used as the default, if any.
        :type default: str | None

        :param references: Foreign key reference of the column, if any.
        :type references: :class:`SQLFieldReference` | None
        """

        super().__init__(name, FIELD_TYPE_BLOB, no_null, is_unique,
                         default, references, False)


class IntField(SQLField):

    """
    ``INT`` column.
    """

    @_check_types.do
    def __init__(self, name: str, no_null: bool = False, is_unique: bool = False,
                 default: str | None = None, references: SQLFieldReference | None = None):

        """
        Define a integer column.

        :param name: Column name.
        :type name: str

        :param no_null: Whether ``NULL`` is refused.
        :type no_null: bool

        :param is_unique: Whether the values must be unique.
        :type is_unique: bool

        :param default: SQL literal used as the default, if any.
        :type default: str | None

        :param references: Foreign key reference of the column, if any.
        :type references: :class:`SQLFieldReference` | None
        """

        super().__init__(name, FIELD_TYPE_INT, no_null, is_unique,
                         default, references, False)


class BlobField(SQLField):

    """
    ``LONGBLOB`` column.
    """

    @_check_types.do
    def __init__(self, name: str, no_null: bool = False, is_unique: bool = False,
                 default: str | None = None, references: SQLFieldReference | None = None):

        """
        Define a blob column.

        :param name: Column name.
        :type name: str

        :param no_null: Whether ``NULL`` is refused.
        :type no_null: bool

        :param is_unique: Whether the values must be unique.
        :type is_unique: bool

        :param default: SQL literal used as the default, if any.
        :type default: str | None

        :param references: Foreign key reference of the column, if any.
        :type references: :class:`SQLFieldReference` | None
        """

        super().__init__(name, FIELD_TYPE_BLOB, no_null, is_unique,
                         default, references, False)
