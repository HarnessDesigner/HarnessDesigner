## FILES

#### __init__.py

Package init; no real logic of its own.

#### base.py

`ConnectorBase` — abstract base wrapping a `con`+`cursor` pair, the common surface both concrete connectors (`mysql_connector/`, `sqlite_connector/`) implement.

(2026-12-09) `drain()` returns once every write is in the database; a no-op here, so the MySQL connector writes as before.

`ConnectorBase.downloaded` (2026-12-31) is `True` when `connect()` has just downloaded the parts database (only the SQLite connector does); `MainFrame.open_database` adds the example project then.

## FOLDERS

#### mysql_connector/

MySQL backend for the shared parts-catalog server — see `mysql_connector/MAP.md`.

#### sqlite_connector/

SQLite backend for the local project database — see `sqlite_connector/MAP.md`. There is exactly ONE connector/connection for the whole running app: the parts catalog (`GLBTables`) and the open project (`PJTTables`) live in the same SQLite file on the same connection, not separate connections per schema. This is why the WAL-mode decision (see `sqlite_connector/MAP.md`) is app-wide, not project-only.
