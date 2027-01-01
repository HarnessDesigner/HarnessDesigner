# © 2025-2026 Kevin G. Schlosser

"""SQLite connector implementation and cursor helpers."""
from typing import TYPE_CHECKING, Union as _Union

import io
import re
import threading
import traceback
import sqlite3
from datetime import (date as _date,
                      datetime as _datetime,
                      time as _time,
                      timedelta as _timedelta)
from decimal import Decimal as _Decimal
from time import struct_time as _struct_time
import os
import requests
import zipfile

from .. import base as _base
from . import write_queue as _write_queue
from .... import config as _config
from .... import logger as _logger
from .... import check_types as _check_types
from .... import __version__ as _version


if TYPE_CHECKING:
    from .... import ui as _ui
    from .... import splash_screen as _splash_screen


_NORMALIZE_LITERAL_RE = re.compile(r"'[^']*'|\b\d+\b")

# a statement that changes rows: it goes to the write buffer, everything else runs where it was asked for
_WRITE_RE = re.compile(r'\s*(INSERT|UPDATE|DELETE|REPLACE)\b', re.IGNORECASE)


_StrOrBytes = _Union[str, bytes]
_ToMysqlInputTypes = _Union[int, float, _Decimal, _StrOrBytes, bool, _datetime, _date, _time, _struct_time, _timedelta] | None
_ToPythonOutputTypes = _Union[float, int, _Decimal, _StrOrBytes, _date, _timedelta, _datetime, set[str]] | None
_ParamsSequenceType = list[_ToMysqlInputTypes] | tuple[_ToMysqlInputTypes]
_ParamsDictType = dict[str, _ToMysqlInputTypes]
_ParamsSequenceOrDictType = _Union[_ParamsDictType, _ParamsSequenceType]
_RowType = tuple[_ToPythonOutputTypes, ...]


@_check_types.do
def _copied(params) -> object:
    """
    Copy the parameters of a queued statement.

    A statement that goes to the write buffer is run later, so the copy keeps it
    safe from whatever the caller does with its own object afterwards.

    :param params: The statement's parameters. A dict is copied as a dict, any
                   other sequence is turned into a tuple.
    :type params: 

    :returns: The copy, or ``None`` when *params* is ``None``.
    :rtype: 
    """

    if params is None:
        return None

    if isinstance(params, dict):
        return dict(params)

    return tuple(params)


@_check_types.do
def _enable_wal(connection: sqlite3.Connection) -> bool:
    """
    Put a connection in write-ahead-log mode with ``synchronous=NORMAL``.

    In SQLite's default rollback-journal mode every commit waits for the disk
    twice (journal, then database), which measured about 3 ms per commit here,
    and the cost is per COMMIT, not per row. The app commits after nearly every
    write (``update`` / ``batch_update`` / ``insert`` ...), so a live drag that
    writes positions on every mouse move spent most of its time waiting on the
    disk. In WAL mode with ``synchronous=NORMAL`` a commit is an append to the
    log and takes about 0.03 ms.

    What it costs: the database gets ``-wal`` and ``-shm`` files beside it while
    open (folded back into the main file when the connection closes cleanly, or
    recovered automatically after a crash), so copying the ``.db`` file WHILE the
    app runs can miss the newest commits; and after a power failure (not an
    application crash) the last few commits can be lost, though the database
    itself is never corrupted.

    ``journal_mode=WAL`` is stored in the database file, so it stays on for later
    connections. ``synchronous`` is per connection, so it is set here every time
    -- and only when WAL actually took, because NORMAL is only appropriate in WAL
    mode.

    :param connection: The newly opened connection to configure.
    :type connection: :class:`sqlite3.Connection`

    :returns: ``True`` if WAL is on. ``False`` -- and the defaults are left
              alone -- where it isn't possible (a network share, a read-only file,
              an in-memory database).
    :rtype: bool
    """

    try:
        mode = connection.execute('PRAGMA journal_mode=WAL;').fetchone()[0]
    except sqlite3.Error as err:
        _logger.warning('could not enable WAL journaling:', err)
        return False

    if str(mode).lower() != 'wal':
        _logger.warning(f'WAL journaling is not available here '
                        f'(journal mode is {mode!r}); keeping the default')
        return False

    connection.execute('PRAGMA synchronous=NORMAL;')
    return True


class SQLConnector(_base.ConnectorBase):
    """
    Database connector backed by a SQLite file through :mod:`sqlite3`.

    One instance serves the whole application: the parts catalog and the project
    data live in the same file and share the one connection. The connection is
    used by several threads, so each thread gets a cursor of its own (see
    :attr:`_cursor`) and :meth:`execute`, :meth:`executemany` and :meth:`commit`
    run one at a time.

    When WAL journaling is available, INSERT, UPDATE, DELETE and REPLACE
    statements are handed to a
    :class:`~harness_designer.database.db_connectors.sqlite_connector.write_queue.WriteQueue`
    and written by the database writer thread; reads wait for the writes made
    before them.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame"):
        """
        Set up the connector state without opening the database.

        The database path is read from the settings
        (``Config.database.sqlite.database_path``). :meth:`connect` opens it.

        :param mainframe: Main application frame that owns the connector.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        db_path = _config.Config.database.sqlite.database_path

        super().__init__(mainframe, db_path)

        self._connection: sqlite3.Connection = None
        self._local = threading.local()
        # one statement at a time: what Python adds around SQLite (the implicit BEGIN) is not safe between threads
        self._lock = threading.RLock()
        self._cursor = None
        # writes go through this to the database writer thread; None where they are made on the calling thread
        self._writes: _write_queue.WriteQueue | None = None
        self.database_name = 'harness_designer'

        # normalized SQL text -> [call_count, total_seconds]
        self._query_profile: dict[str, list] = {}

        # normalized SQL text of statements that have already popped an
        # error dialog this session -- see _report_sql_error. A broken
        # statement hit from a hot loop (mouse-move handlers, etc.) must
        # not queue up one modal dialog per call; every occurrence is
        # still logged, just not re-shown.
        self._shown_sql_errors: set[str] = set()

    @property
    def _cursor(self) -> sqlite3.Cursor | None:
        """
        The cursor of the calling thread, made on first use.

        One cursor shared by every thread broke a statement of one thread in the
        middle of another's (``Recursive use of cursors not allowed``, or the rows of
        one query read by the other's ``fetchall``): the circuit editor builds its
        rows on a worker thread while the main thread drags objects (their children's
        positions are looked up by a query), and that cost a housing its terminals.
        A cursor of its own for each thread, on the one connection
        (``check_same_thread=False``), keeps each thread's ``execute`` and the
        ``fetch`` that follows it together.

        :returns: The calling thread's cursor, or ``None`` while there is no
                  connection.
        :rtype: sqlite3.Cursor | None
        """

        if self._connection is None:
            return None

        local = self._local

        if getattr(local, 'connection', None) is not self._connection:
            local.cursor = self._connection.cursor()
            local.connection = self._connection

        return local.cursor

    @_cursor.setter
    def _cursor(self, value: sqlite3.Cursor | None) -> None:
        """
        Set the calling thread's cursor.

        :param value: The cursor to use on this thread. ``None`` forgets it (the
                      connector was closed).
        :type value: sqlite3.Cursor | None
        """

        local = self._local

        if value is None:
            local.connection = None
            local.cursor = None
        else:
            local.cursor = value
            local.connection = self._connection

    @_check_types.do
    def get_part_counts(self) -> dict[str, int]:
        """
        Count the rows of every part table.

        A part table here is any table, other than ``manufacturers``, that has an
        ``mfg_id`` column.

        :returns: Table name mapped to its row count.
        :rtype: dict[str, int]
        """

        # 1. Fetch all table names dynamically using your utility function
        all_tables = self.get_tables()

        # Filter out tables that do not contain 'manufacturer_id'
        part_tables = []
        for table in all_tables:
            if table == 'manufacturers':
                continue

            # Check columns using your pragma string evaluation helper
            columns = self.get_table_column_names(table)
            if 'mfg_id' in columns:
                part_tables.append(table)

        # 2. Build a dynamic master dictionary to hold in-memory counts
        global_counts = {}

        # 3. Scan each individual part type table sequentially
        for table in part_tables:
            self.execute(f"SELECT COUNT(*) FROM {table};")
            for count in self.fetchall():
                global_counts[table] = global_counts.get(table, 0) + count[0]

        return global_counts

    @_check_types.do
    def get_part_counts_by_manufacturer(self) -> dict[str, int]:
        """
        Count the parts of every manufacturer across all part tables.

        A part table here is any table, other than ``manufacturers``, that has an
        ``mfg_id`` column. Rows with a ``NULL`` ``mfg_id`` are not counted. A
        manufacturer id with no row in ``manufacturers`` is listed as
        ``Unknown ID: <id>``.

        :returns: Manufacturer name mapped to its part count, ordered from the most
                  parts to the fewest.
        :rtype: dict[str, int]
        """

        # 1. Fetch all table names dynamically using your utility function
        all_tables = self.get_tables()

        # Filter out tables that do not contain 'manufacturer_id'
        part_tables = []
        for table in all_tables:
            if table == 'manufacturers':
                continue

            # Check columns using your pragma string evaluation helper
            columns = self.get_table_column_names(table)
            if 'mfg_id' in columns:
                part_tables.append(table)

        # 2. Build a dynamic master dictionary to hold in-memory counts
        # Key: manufacturer_id, Value: running count
        global_counts = {}

        # 3. Scan each individual part type table sequentially
        for table in part_tables:
            self.execute(
                f"SELECT mfg_id, COUNT(*) FROM {table} GROUP BY mfg_id;")

            for m_id, count in self.fetchall():
                if m_id is not None:
                    global_counts[m_id] = global_counts.get(m_id, 0) + count

        # 4. Map the ID counts back to the actual
        #    Manufacturer Names for presentation
        self.execute("SELECT id, name FROM manufacturers;")
        manufacturer_names = dict(self.fetchall())

        # 5. Compile the final aggregated results
        final_report = {}
        for m_id, total_count in global_counts.items():
            name = manufacturer_names.get(m_id, f"Unknown ID: {m_id}")
            final_report[name] = total_count

        # Return sorted by highest part volume (item[1] extracts
        # the value from the dict tuple)
        return dict(
            sorted(final_report.items(), key=lambda item: item[1], reverse=True))

    @_check_types.do
    def reset_query_profile(self) -> None:
        """
        Clear the accumulated query-profile stats.

        See ``Config.debug.database.profile_queries``.
        """

        self._query_profile = {}

    @_check_types.do
    def dump_query_profile(self, top_n: int = 30, label: str = '') -> None:
        """
        Log a summary of the queries recorded since the last reset.

        Reports the *top_n* normalized statements by total time and by call count,
        plus grand totals. Does nothing if nothing was recorded (e.g. profiling was
        off).

        :param top_n: How many statements to list in each of the two rankings.
        :type top_n: int

        :param label: Text added to the header line to tell one dump from another.
        :type label: str
        """

        if not self._query_profile:
            return

        total_calls = sum(v[0] for v in self._query_profile.values())
        total_time = sum(v[1] for v in self._query_profile.values())

        header = (f'QUERY PROFILE{f" ({label})" if label else ""}: '
                  f'{total_calls} calls, {total_time * 1000:.1f}ms total, '
                  f'{len(self._query_profile)} distinct statements')

        _logger.database(header)

        by_time = sorted(self._query_profile.items(),
                         key=lambda kv: kv[1][1], reverse=True)

        _logger.database('-- top statements by total time --')

        for sql, (count, secs) in by_time[:top_n]:
            _logger.database(f'{secs * 1000:8.1f}ms  {count:6d}x  '
                             f'{secs / count * 1000:6.3f}ms/call  {sql}')

        by_count = sorted(self._query_profile.items(),
                          key=lambda kv: kv[1][0], reverse=True)

        _logger.database('-- top statements by call count --')

        for sql, (count, secs) in by_count[:top_n]:
            _logger.database(f'{count:6d}x  {secs * 1000:8.1f}ms  '
                             f'{secs / count * 1000:6.3f}ms/call  {sql}')

    @_check_types.do
    def get_tables(self) -> list[str]:
        """
        Return the names of the tables stored in the database.

        :returns: The table names.
        :rtype: list[str]
        """

        self.execute(f'SELECT name FROM sqlite_master WHERE type="table";')
        rows = self.fetchall()

        return [row[0] for row in rows]

    @_check_types.do
    def get_table_column_names(self, table_name: str) -> list[str]:
        """
        Return the column names defined for a table.

        :param table_name: Name of the table to inspect.
        :type table_name: str

        :returns: The table's column names.
        :rtype: list[str]
        """

        self.execute(f'SELECT "(\'" || group_concat(name, "\', \'") || "\')" '
                     f'from pragma_table_info("{table_name}");')

        column_names = list(eval(self.fetchall()[0][0]))

        return column_names

    @_check_types.do
    def connect(self, splash: "_splash_screen.Splash") -> bool:
        """
        Open the configured database, downloading it first if it does not exist.

        When the file is missing, any ``-wal``, ``-shm`` or ``-journal`` file left
        beside it is deleted, then the ``harness_designer_database.zip`` asset of the
        newest database release matching the application's major.minor version is
        downloaded and unpacked. If that cannot be done an empty database is opened
        instead. After a download the model, CAD, datasheet and image path settings
        are pointed at folders beside the database, and those folders (each with
        ``00`` to ``ff`` subfolders) are created.

        The connection is opened with no statement cache, WAL journaling is turned on
        where possible (with a write queue when it is), and the download manager that
        downloads resources is started.

        :param splash: Splash screen that shows the download progress.
        :type splash: :class:`~harness_designer.splash_screen.Splash`

        :returns: ``True``. Failures to open the database raise instead.
        :rtype: bool
        """

        def _download_data(url: str, label: str, dst: str) -> None:
            """
            Download a zip file into memory and unpack it into a folder.

            :param url: Address of the zip file.
            :type url: str

            :param label: Name of the download, shown on the splash screen.
            :type label: str

            :param dst: Folder to extract the zip file into.
            :type dst: str
            """

            response = requests.get(url, stream=True)

            block_size = 1048576
            cur_size = 0

            splash.SetText(f'Downloading {label} {cur_size}')
            splash.flush()

            buf = io.BytesIO()

            for data in response.iter_content(block_size):
                if not data:
                    break

                cur_size += len(data)
                buf.write(data)
                splash.SetText(f'Downloading {label} {cur_size}')

            buf.seek(0)

            splash.SetText(f'Decompressing {label}...')
            splash.flush()

            with zipfile.ZipFile(buf) as zdata:
                zdata.extractall(dst)

            splash.SetText('Finished Decompressing!')
            splash.flush()

            buf.close()

        @_check_types.do
        def _find_release_asset_url() -> str | None:
            """
            Find the download URL of the database that matches this application.

            Looks for the ``harness_designer_database.zip`` asset of the newest database
            release whose major.minor matches the application's own (MAJOR.MINOR).
            Micro-version differences are data-only fixes and don't need to match.

            :returns: The asset's download URL, or ``None`` on any lookup failure or if no
                      release matches, so the caller can fall back to an empty database
                      instead of crashing.
            :rtype: str | None
            """

            try:
                response = requests.get(
                    'https://api.github.com/repos/HarnessDesigner/database/releases',
                    timeout=10)
                response.raise_for_status()
                releases = response.json()

            except Exception as err:  # NOQA
                _logger.error('failed to look up database releases:', err)
                return None

            best_release = None
            best_micro = -1

            for release in releases:
                tag = release.get('tag_name', '')
                if not tag.startswith('v'):
                    continue

                parts = tag[1:].split('.')
                if len(parts) != 3:
                    continue

                try:
                    major, minor, micro = (int(part) for part in parts)
                except ValueError:
                    continue

                if major != _version.MAJOR or minor != _version.MINOR:
                    continue

                if micro > best_micro:
                    best_micro = micro
                    best_release = release

            if best_release is None:
                _logger.error(f'no database release found matching '
                              f'v{_version.MAJOR}.{_version.MINOR}.x')

                return None

            for asset in best_release.get('assets', []):
                if asset.get('name') == 'harness_designer_database.zip':
                    return asset.get('browser_download_url')

            _logger.error(f'database release {best_release.get("tag_name")} has '
                          f'no harness_designer_database.zip asset')
            return None

        downloaded = False

        if not os.path.exists(self.db_name):
            db_path, db_name = os.path.split(self.db_name)
            os.makedirs(db_path, exist_ok=True)

            # Log files left by a database that is gone would be applied to the new one and destroy what is in it.
            for suffix in ('-wal', '-shm', '-journal'):
                log_path = self.db_name + suffix
                if os.path.exists(log_path):
                    _logger.warning(f'removing a log file left by an earlier database: {log_path}')
                    os.remove(log_path)

            asset_url = _find_release_asset_url()

            if asset_url is None:
                splash.SetText('Could not find a matching database download -- '
                               'starting with an empty database')

                splash.flush()
            else:
                try:
                    _download_data(asset_url, 'Database', db_path)
                    if db_name != 'harness_designer.db':
                        src = os.path.join(db_path, 'harness_designer.db')
                        os.rename(src, self.db_name)

                    downloaded = True

                except Exception as err:  # NOQA
                    _logger.error('failed to download database:', err)

                    splash.SetText('Could not download the database -- '
                                   'starting with an empty database')
                    splash.flush()

        self.downloaded = downloaded

        # No statement cache: threads share this connection, and two of them running the same SQL text would be handed the same
        # prepared statement (one gets the other's rows, or none).
        self._connection = sqlite3.connect(self.db_name, check_same_thread=False, cached_statements=0)

        if self._writes is not None:
            self._writes.close()
            self._writes = None

        # without WAL anything reading holds the writer up, so writes stay on the calling thread there
        if _enable_wal(self._connection):
            self._writes = _write_queue.WriteQueue(self.db_name, self._report_sql_error)

        self._cursor = self._connection.cursor()

        if downloaded:
            db_path = os.path.split(self.db_name)[0]

            model_path = os.path.join(db_path, 'models')
            cad_path = os.path.join(db_path, 'cads')
            datasheet_path = os.path.join(db_path, 'datasheets')
            image_path = os.path.join(db_path, 'images')

            self.execute(f'UPDATE settings SET value="{model_path}" '
                         f'WHERE name="model_path";')

            self.execute(f'UPDATE settings SET value="{cad_path}" '
                         f'WHERE name="cad_path";')

            self.execute(f'UPDATE settings SET value="{datasheet_path}" '
                         f'WHERE name="datasheet_path";')

            self.execute(f'UPDATE settings SET value="{image_path}" '
                         f'WHERE name="image_path";')

            self.commit()

            if not os.path.exists(model_path):
                os.makedirs(model_path)

            if not os.path.exists(image_path):
                os.makedirs(image_path)

            if not os.path.exists(cad_path):
                os.makedirs(cad_path)

            if not os.path.exists(datasheet_path):
                os.makedirs(datasheet_path)

            for i in range(0x00, 0x100):
                i = f'{i:02x}'
                for pth in (model_path, image_path, cad_path, datasheet_path):
                    pth = os.path.join(pth, i)
                    if not os.path.exists(pth):
                        os.mkdir(pth)

        from .. import CONNECTOR_SQLITE

        # the download threads open connections of their own to this file
        self.mainframe.download_manager.start(
            dict(type=CONNECTOR_SQLITE, database_path=self.db_name))

        return True

    @_check_types.do
    def execute(self, operation: str,
                params: _ParamsSequenceOrDictType | None = None,
                _: None = None) -> sqlite3.Cursor | None:

        """
        Run one SQL statement.

        While a writer thread is running, an INSERT, UPDATE, DELETE or REPLACE is put
        in the write buffer instead of being run here. Anything else first waits for
        the buffered writes to reach the database, then runs on the calling thread's
        cursor.

        Errors are not raised. They are logged and reported by
        :meth:`_report_sql_error`.

        :param operation: SQL statement to execute.
        :type operation: str

        :param params: Values for the statement's placeholders.
        :type params: dict | list | tuple | None

        :param _: Unused compatibility argument.
        :type _: None

        :returns: The calling thread's cursor, or ``None`` when the statement was
                  queued, failed, or there is no connection.
        :rtype: sqlite3.Cursor | None
        """

        queue = self._writes

        if queue is not None:
            if _WRITE_RE.match(operation):
                if queue.running():
                    queue.add(operation, _copied(params), False)
                    return None

                queue.forget()

            # a read, or a write made here: what is in the buffer goes first
            queue.drain()

        try:
            with self._lock:
                if params is None:
                    return self._cursor.execute(operation)
                else:
                    return self._cursor.execute(operation, params)
        except AttributeError:
            pass
        except Exception as err:  # NOQA
            _logger.error('SQLITE execute ERROR:', 'CMD:',
                          operation, '\n', 'PARAMS:', params)

            # err.__traceback__ is exactly one frame deep here (this line) --
            # a traceback only accumulates frames an exception actually
            # unwinds *through*, and this except clause catches it in the
            # very frame it was raised in, so it never had the chance to
            # pick up whichever PJT*/global_db call built this statement.
            # traceback.extract_stack() instead walks the live call stack of
            # this thread right now, which still has that full chain intact.
            call_stack = traceback.extract_stack()[:-1]
            self._report_sql_error(err, operation, params, call_stack)

    @_check_types.do
    def _report_sql_error(self, err: Exception, operation: str,
                          params: _ParamsSequenceOrDictType | None,
                          call_stack: list | None = None) -> None:

        """
        Log a failed SQL statement's traceback and pop an error dialog.

        Never lets the exception itself propagate -- callers must keep running so the
        app can be closed gracefully instead of hanging or crashing. Logging always
        happens; the dialog is shown at most once per distinct (normalized) statement
        per session so a broken statement hit repeatedly from a hot loop (mouse-move
        handlers, etc.) can't queue up a stack of modal dialogs -- that would be just
        as effective a lockup as an uncaught exception.

        The dialog is marshaled through :func:`harness_designer.app.CallAfter` since
        ``execute``/``executemany`` can be reached from background threads (see
        ``resource_downloader/manager.py`` for the same dialog-from-worker-thread pattern) --
        constructing a ``QDialog`` off the main Qt thread is not safe.

        :param err: The exception that was caught.
        :type err: Exception

        :param operation: The SQL statement that failed.
        :type operation: str

        :param params: The statement's parameters (the whole sequence of parameter
                       sets for ``executemany``).
        :type params: dict | list | tuple | None

        :param call_stack: The live call stack captured at the ``execute`` /
                           ``executemany`` call site. *err* is caught in the same frame
                           it is raised in, so its ``__traceback__`` alone never shows
                           which PJT*/global_db call built the failing statement.
        :type call_stack: list | None
        """

        if call_stack:
            stack_text = ''.join(traceback.format_list(call_stack))
            _logger.traceback(err, msg='Called from:\n' + stack_text)
        else:
            stack_text = None

            _logger.traceback(err)

        key = _NORMALIZE_LITERAL_RE.sub('?', operation)
        if key in self._shown_sql_errors:
            return

        self._shown_sql_errors.add(key)

        from .... import app as _app

        @_check_types.do
        def _do(e: Exception = err, op: str = operation,
                p: _ParamsSequenceOrDictType | None = params,
                stack: str | None = stack_text) -> None:
            """
            Show the database error dialog. Runs on the main thread.

            Every argument defaults to the matching value of the enclosing call.

            :param e: The exception that was caught.
            :type e: Exception

            :param op: The SQL statement that failed.
            :type op: str

            :param p: The statement's parameters.
            :type p: dict | list | tuple | None

            :param stack: The formatted call stack, if one was captured.
            :type stack: str | None
            """

            from .... import critical_error_dialog as _ced

            context = f'SQL: {op}\nPARAMS: {p}'
            if stack:
                context += '\n\nCalled from:\n' + stack

            dlg = _ced.CriticalErrorDialog(
                self.mainframe, e, title='Database Error', context=context)
            dlg.exec()

        _app.CallAfter(_do)

    @_check_types.do
    def executemany(
        self,
        operation: str,
        seq_params: list[_ParamsSequenceOrDictType] | tuple[_ParamsSequenceOrDictType]
    ) -> sqlite3.Cursor | None:

        """
        Run one SQL statement once for each set of parameters.

        Writes are queued and reads run on the calling thread, the same as
        :meth:`execute`. Errors are logged and reported, not raised.

        :param operation: SQL statement to execute.
        :type operation: str

        :param seq_params: One set of placeholder values per run.
        :type seq_params: list | tuple

        :returns: The calling thread's cursor, or ``None`` when the statement was
                  queued, failed, or there is no connection.
        :rtype: sqlite3.Cursor | None
        """

        queue = self._writes

        if queue is not None:
            if _WRITE_RE.match(operation):
                if queue.running():
                    queue.add(operation, [_copied(params) for params in seq_params], True)
                    return None

                queue.forget()

            queue.drain()

        try:
            with self._lock:
                return self._cursor.executemany(operation, seq_params)

        except AttributeError:
            pass

        except Exception as err:  # NOQA
            _logger.error('SQLITE executemany ERROR:', 'CMD:',
                          operation, '\n', 'PARAMS:', seq_params)

            call_stack = traceback.extract_stack()[:-1]
            self._report_sql_error(err, operation, seq_params, call_stack)

    @property
    @_check_types.do
    def lastrowid(self) -> int | None:
        """
        The row id of the calling thread's last insert.

        For a queued insert this waits for the writer thread, which is the only one
        that knows the id it was given.

        :returns: The row id, if there is one.
        :rtype: int | None
        """

        if self._writes is not None:
            # waits for the writer: only it knows the id a queued insert was given
            transaction = self._writes.thread_transaction()

            if transaction is not None:
                return transaction.lastrowid

        return self._cursor.lastrowid

    @_check_types.do
    def fetchone(self) -> _RowType | None:
        """
        Fetch the next row of the calling thread's last query.

        :returns: The row, or ``None`` when there are no more.
        :rtype: tuple | None
        """

        return self._cursor.fetchone()

    @_check_types.do
    def fetchmany(self, size: int | None = None) -> list[_RowType]:
        """
        Fetch several rows of the calling thread's last query.

        :param size: Maximum number of rows to fetch.
        :type size: int | None

        :returns: The rows, empty when there are no more.
        :rtype: list[tuple]
        """

        if size is None:
            return self._cursor.fetchmany()

        return self._cursor.fetchmany(size)

    @_check_types.do
    def fetchall(self) -> list[_RowType]:
        """
        Fetch all remaining rows of the calling thread's last query.

        :returns: The remaining rows.
        :rtype: list[tuple]
        """

        return self._cursor.fetchall()

    @_check_types.do
    def commit(self) -> None:
        """
        Commit what has been written.

        The calling thread's queued writes are handed to the writer thread without
        waiting for them, and the connection's own transaction is committed.
        """

        if self._writes is not None:
            self._writes.commit()

        with self._lock:
            self._connection.commit()

    @_check_types.do
    def drain(self) -> None:
        """
        Wait until every write given to the database is in it.

        For code that reads on a connection of its own.
        """

        if self._writes is not None:
            self._writes.drain()

    @_check_types.do
    def close(self) -> None:
        """
        Write everything that is left, commit and close the connection.

        Does nothing when there is no connection, so it is safe after a failed
        :meth:`connect` and safe to call again.
        """

        if self._writes is not None:
            self._writes.close()
            self._writes = None

        if self._connection is None:
            return

        self.commit()

        self._cursor.close()
        self._connection.close()

        self._cursor = None
        self._connection = None
