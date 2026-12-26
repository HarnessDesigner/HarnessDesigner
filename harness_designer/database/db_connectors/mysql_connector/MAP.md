## FILES

#### __init__.py

Package init; no real logic of its own.

#### connector.py

`SQLConnector(ConnectorBase)` — the real connector implementation, on PyMySQL (MIT; `mysql-connector-python` is GPL), plus `LoginDialog` (Qt login UI for connecting to the server). How the server is talked to (connection arguments, TLS, placeholders) is in `pymysql_setup.py`. A PyMySQL connection can't be used by two threads at once, so exchanges with the server are made under one lock and each thread has its own (buffered) cursor. `multi=True` is refused.

#### pymysql_setup.py

The PyMySQL setup shared by `connector.py` and the worker threads' connection (`resource_downloader/db_broker.py`), so it must stay free of Qt. `open_connection` builds the connection from the `database.mysql` settings. `to_format_style` rewrites the app's `?` placeholders to `%s` and doubles literal `%`; use it only with list or tuple parameters (dict parameters use `%(name)s` as they are). `_conversions` adds the numpy scalar types, which PyMySQL can't escape by itself. `_tls_arguments`: TLS is used when the server offers it; selecting only one TLS version makes TLS required.

#### row_id_functions.py

DDL for the MySQL-side row-id generation mechanism — the server-side counterpart of `database/id_generator.py`'s client-side SQLite generation (`next_project_row_id`). Row ids are generated differently per backend: SQLite ids come from the client, MySQL ids come from the server here. If a second id-generating process is ever introduced, both sides of this split need re-checking together, not just one (see `harness_designer/database/MAP.md` DESIGN NOTES's "Project row-id collision safety" note).

#### settings_dialog.py

`SQLOptionsDialog` — Qt dialog for editing MySQL connector settings (host/port, timeouts, TLS, database name, SQL modes, optional client flags; the login is asked by `LoginDialog`), plus a `_file_browse_button` helper. The SQL-mode and client-flag descriptions are written here (`MODE_TOOLTIPS`, `CLIENT_FLAG_TOOLTIPS`); don't copy them from `mysql-connector-python` (GPL text).

#### sql_table.py

MySQL-flavored `SQLTable`/`SQLField`/`SQLFieldReference` and field-type subclasses (`PrimaryKeyField`, `UUIDField`, `TextField`, `FloatField`, `BytesField`, ...) — the schema-definition building blocks `create_database/*.py` modules use when the table targets this backend. A `TextField` with `is_unique` is `VARCHAR(768)`, not `LONGTEXT`: MySQL refuses a unique key on a `LONGTEXT` column.
