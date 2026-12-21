# © 2025-2026 Kevin G. Schlosser

"""
The CSV file log writer and application logger behind :mod:`harness_designer.logger`.

:class:`LogHandler` writes entries to rotating CSV files on its own thread,
:class:`NullLogHandler` stands in for it inside PyCharm's skeleton generator,
and :class:`Log` is the logger the rest of the application calls.
"""

from collections.abc import Callable

import atexit
import platform
import queue
import datetime
import io
import multiprocessing
import re
import sys
import threading
import typing
import zipfile
import os
import traceback
import pandas as pd

from .. import config as _config
from .. import __version__
from .. import utils as _utils
from . import redirect


Config = _config.Config.logging


# The one lock for every use of pandas in the log: the log writer thread builds a frame for each entry while the log viewer joins
# frames and reads files on the main thread and on loader threads. pandas is not safe to use from two threads at once when the GIL
# is off (the app runs with ``-X gil=0``): a concat on the main thread crashed the process (access violation in
# ``find_common_type``) while the writer thread built the next entry's frame. Hold it for each pandas call, and only for that
# call, never while waiting for another thread.
PANDAS_LOCK = threading.RLock()


class RotationEvent(typing.NamedTuple):
    """
    Sent to the callback bound to :class:`LogHandler` when the active file rotates.

    Public attributes:

    * closed_path: Where the just closed file now lives.
    * archive_path: Set when the same rotation also bundled that file (and other
                    closed files) into a new archive, otherwise ``None``. When it
                    is set, ``closed_path`` no longer exists on its own, only as a
                    member of the archive.
    """

    closed_path: str
    archive_path: str | None


INFO = 0
NOTICE = 1
WARNING = 2
DEBUG = 3
TRACEBACK = 4
ERROR = 5
WX_ERROR = 6
DATABASE = 7
FILE_TRANSFER = 8

_message_mapping = {
    INFO: 'INFO',
    NOTICE: 'NOTICE',
    WARNING: 'WARNING',
    DEBUG: 'DEBUG',
    TRACEBACK: 'TRACEBACK',
    ERROR: 'ERROR',
    WX_ERROR: 'WX_ERROR',
    DATABASE: 'DATABASE',
    FILE_TRANSFER: 'FILE'
}


# The column order of every log file, of the DataFrames built from them and of the log viewer's table.
LOG_COLUMNS = ['timestamp', 'level', 'thread', 'message']

# Queued to tell the writer thread to finish (see LogHandler.run).
_STOP = object()

#: Environment variable that turns logging off when it is set to anything.
NO_LOGGING_VARIABLE = 'HARNESS_DESIGNER_NO_LOGGING'


def build_message(msg_type: int, msg: str) -> dict[str, typing.Any]:
    """
    Build the dict of one log entry.

    ``timestamp`` is kept as a real :class:`~datetime.datetime`, not a string, so a
    DataFrame built from the dict has a proper datetime64 column from the start and
    nothing downstream has to re-parse or reassign it (the pattern that pandas'
    chained assignment machinery warns about). Formatting for display happens where
    it is displayed.

    This runs on the thread that is logging (the writer thread only sees the
    finished dict), which is what makes the ``thread`` value the name of the thread
    that posted the entry.

    :param msg_type: One of the level constants of this module, such as
                     :data:`INFO`. A value that is not one of them is still
                     accepted and gets a placeholder level name.
    :type msg_type: int

    :param msg: The message text.
    :type msg: str

    :returns: A dict with the keys of :data:`LOG_COLUMNS`.
    :rtype: dict[str, ~typing.Any]
    """

    return {
        'timestamp': datetime.datetime.now(),
        'level': _message_mapping.get(msg_type, 'UNKNOWN'),
        'thread': threading.current_thread().name,
        'message': msg,
    }


# Log/archive files are named after the date range they cover, so the range
# is visible without opening the file. The active file is suffixed
# " - pending" until it rotates out, at which point it's renamed with its
# end timestamp. Colons aren't legal in Windows file names, so the time
# portion uses periods instead. Month-day-year text doesn't sort correctly
# across month/year boundaries, so ordering is done by parsing each name's
# timestamp(s) rather than by raw string comparison. The trailing
# "(?:-\d+)?" on each pattern tolerates the "-N" suffix _unique_path() adds
# when a burst of rotations lands two files at the same second.
_TS_FMT = '%m-%d-%Y.%H.%M.%S'
_TS_PATTERN = r'\d{2}-\d{2}-\d{4}\.\d{2}\.\d{2}\.\d{2}'
_ACTIVE_LOG_RE = re.compile(rf'^({_TS_PATTERN}) - pending(?:-\d+)?\.log$')
_CLOSED_LOG_RE = re.compile(
    rf'^({_TS_PATTERN}) - ({_TS_PATTERN})(?:-\d+)?\.log$')
_ARCHIVE_RE = re.compile(
    rf'^({_TS_PATTERN}) - ({_TS_PATTERN})(?:-\d+)?\.archive$')


def _parse_ts(text: str) -> datetime.datetime:
    """
    Parse the timestamp field of a log or archive file name.

    :param text: The timestamp field of the file name.
    :type text: str

    :returns: The parsed time.
    :rtype: :class:`~datetime.datetime`
    """

    return datetime.datetime.strptime(text, _TS_FMT)


def _unique_path(name: str) -> str:
    """
    Get a path in the log folder that no existing file uses.

    The folder is ``Config.save_path``. When *name* is taken, ``-1``, ``-2`` and so
    on is added before the extension, which happens when a burst of rotations lands
    two files in the same second.

    :param name: Wanted file name.
    :type name: str

    :returns: A free full path.
    :rtype: str
    """

    path = os.path.join(Config.save_path, name)
    if not os.path.exists(path):
        return path

    stem, ext = os.path.splitext(name)
    n = 1
    while True:
        path = os.path.join(Config.save_path, f'{stem}-{n}{ext}')
        if not os.path.exists(path):
            return path
        n += 1


class LogHandler(threading.Thread):
    """
    Thread that writes log entries to rotating CSV log files.

    All the writing happens on this thread. :meth:`write` only puts the entry on a
    queue, without touching pandas or the file and without taking a lock, so
    logging never stalls the caller. :meth:`run` sleeps on the queue and is its
    only consumer. The same queue carries the barriers of :meth:`flush` and the
    stop marker of :meth:`stop`.

    File names give the date range a file covers, the active one ending in
    ``pending``. A file that reaches ``Config.max_logfile_size`` is closed and a new
    one is opened. When ``Config.num_logfiles`` files have been collected they are
    bundled into a ZIP ``.archive``, and the oldest archive is deleted once
    ``Config.num_archives`` exist.
    """

    def _fake_callback(self, _: pd.DataFrame | RotationEvent | None = None) -> None:
        """
        Do nothing; the callback used while none is bound.

        :param _: The entry's DataFrame or a :class:`RotationEvent`.
        :type _: :class:`~pandas.DataFrame` | :class:`RotationEvent` | None
        """

        pass

    def __init__(self):
        """
        Set up the log folder and open the file to write to.

        The newest ``pending`` file is reopened and appended to. Older ``pending``
        files are leftovers of a crash and are renamed as closed files, so they can be
        archived like any other. :meth:`stop` is registered with :mod:`atexit` because
        the writer is a daemon thread and queued entries would otherwise be lost.

        The thread is not started here.
        """

        super().__init__(name='Log Writer', daemon=True)

        self._callback = self._fake_callback

        # Everything the writer thread does arrives through this queue: log entries, flush barriers (threading.Event)
        # and the stop marker. put() never blocks and needs no lock of the caller's, so logging cannot stall the logging
        # thread; the writer sleeps in get() while the queue is empty, and is the only consumer.
        self._queue = queue.SimpleQueue()
        self._exit_event = threading.Event()

        if not os.path.exists(Config.save_path):
            os.makedirs(Config.save_path)

        # Enumerated once here; every rotation/archive/eviction afterwards
        # just appends to or pops from these two ordered (oldest-first)
        # lists instead of re-scanning the directory.
        self._logfiles = self._scan(_ACTIVE_LOG_RE, _CLOSED_LOG_RE)
        self._archives = self._scan(_ARCHIVE_RE)

        # Only the newest "pending" file is resumable; any older ones are
        # leftovers from a crash and need to be finalized so they're
        # eligible for archiving like any other closed log file.
        for path in self._logfiles[:-1]:
            match = _ACTIVE_LOG_RE.match(os.path.basename(path))
            if match:
                end = datetime.datetime.fromtimestamp(
                    os.path.getmtime(path)).strftime(_TS_FMT)
                closed_path = _unique_path(f'{match.group(1)} - {end}.log')
                os.rename(path, closed_path)
                self._logfiles[self._logfiles.index(path)] = closed_path

        if self._logfiles and _ACTIVE_LOG_RE.match(
                os.path.basename(self._logfiles[-1])):
            active = self._logfiles[-1]
        else:
            active = self._create_logfile()
            self._logfiles.append(active)

        self._logfile_path = active
        self._logfile = open(active, 'a', encoding='utf-8', newline='')

        # Track current file size
        self._current_size = os.path.getsize(active)

        # The writer is a daemon thread: whatever is still queued when the interpreter exits would be lost with it.
        # stop() writes it out first, and does nothing more if the log has already been closed.
        atexit.register(self.stop)

    @staticmethod
    def _scan(*patterns: re.Pattern) -> list[str]:
        """
        List the files of the log folder whose names match any of the patterns.

        :param patterns: Compiled patterns, each with the starting timestamp as its
                         first group.
        :type patterns: :class:`~re.Pattern`

        :returns: Full paths, oldest starting timestamp first.
        :rtype: list[str]
        """

        entries = []
        for name in os.listdir(Config.save_path):
            for pattern in patterns:
                match = pattern.match(name)
                if match:
                    entries.append((_parse_ts(match.group(1)), name))
                    break

        entries.sort(key=lambda entry: entry[0])
        return [os.path.join(Config.save_path, name) for _, name in entries]

    @staticmethod
    def _create_logfile() -> str:
        """
        Create a new log file holding only the CSV header.

        The file is named for the current time with the ``pending`` suffix.

        :returns: Path of the new file.
        :rtype: str
        """

        start = datetime.datetime.now().strftime(_TS_FMT)
        path = _unique_path(f'{start} - pending.log')

        with PANDAS_LOCK:
            df = pd.DataFrame(columns=LOG_COLUMNS)
            df.to_csv(path, index=False, encoding='utf-8', lineterminator='\n')

        return path

    def bind(self, callback: Callable[..., None]) -> None:
        """
        Set the callback that is told about new entries and rotations.

        It is called on the writer thread. A callback that touches the GUI passes itself
        to the main thread (the log viewer's ``new_data`` is decorated with
        ``app.call_on_main_now``) and handles its own errors there without logging
        them.

        :param callback: Called with the DataFrame of each written entry and with a
                         :class:`RotationEvent` at each rotation.
        :type callback: :class:`~collections.abc.Callable`
        """

        self._callback = callback

    def get_current_log_path(self) -> str:
        """
        Get the path of the file being written.

        :returns: The active log file.
        :rtype: str
        """

        return self._logfile_path

    def list_logfiles(self) -> list[str]:
        """
        List the log files that are not archived.

        :returns: A copy of the list of paths, oldest first.
        :rtype: list[str]
        """

        return list(self._logfiles)

    def list_archives(self) -> list[str]:
        """
        List the archive files.

        :returns: A copy of the list of paths, oldest first.
        :rtype: list[str]
        """

        return list(self._archives)

    @staticmethod
    def list_archive_contents(archive_path: str) -> list[str]:
        """
        List the log files bundled in an archive.

        :param archive_path: An archive returned by :meth:`list_archives`.
        :type archive_path: str

        :returns: Member file names, in archive order.
        :rtype: list[str]
        """

        with zipfile.ZipFile(archive_path, 'r') as zf:
            return zf.namelist()

    @staticmethod
    def read_log(path: str) -> pd.DataFrame:
        """
        Read a log file into a DataFrame with ``timestamp`` parsed.

        The timestamp must be parsed by :func:`~pandas.read_csv` itself, never by
        assigning the column afterwards: in the frozen app this module is Cython
        compiled, so the DataFrame has no Python frame to be a local of, and pandas 3.x
        then raises a spurious ``ChainedAssignmentError``, blamed on an unrelated pure
        Python frame below.

        :param path: A log file returned by :meth:`list_logfiles`.
        :type path: str

        :returns: The entries.
        :rtype: :class:`~pandas.DataFrame`
        """

        # 'timestamp' must be parsed by read_csv itself, never by a
        # `df['timestamp'] = ...` after the fact: in the frozen app this
        # module is Cython-compiled, so `df` has no Python frame to be a
        # local of and its refcount stays at the temporary-object level -
        # both heuristics pandas 3.x uses to tell real locals from chained
        # assignment - and the assignment raises a spurious
        # ChainedAssignmentError attributed to whatever pure-Python frame
        # is below (harness_designer/__init__.py's MainLoop() call).
        with PANDAS_LOCK:
            return pd.read_csv(path, encoding='utf-8',
                               parse_dates=['timestamp'], date_format='ISO8601')

    @staticmethod
    def read_archived_log(archive_path: str, member_name: str) -> pd.DataFrame:
        """
        Read one log file out of an archive into a DataFrame.

        The timestamp is parsed the same way as in :meth:`read_log`, for the same
        reason.

        :param archive_path: An archive returned by :meth:`list_archives`.
        :type archive_path: str

        :param member_name: A name returned by :meth:`list_archive_contents`.
        :type member_name: str

        :returns: The entries.
        :rtype: :class:`~pandas.DataFrame`
        """

        with zipfile.ZipFile(archive_path, 'r') as zf:
            data = zf.read(member_name)

        # Same Cython constraint as read_log(): parse in read_csv, no
        # column reassignment afterwards.
        with PANDAS_LOCK:
            return pd.read_csv(io.BytesIO(data), encoding='utf-8',
                               parse_dates=['timestamp'], date_format='ISO8601')

    def _open_next_file(self) -> None:
        """
        Create a new log file, open it and make it the active one.
        """

        path = self._create_logfile()
        self._logfiles.append(path)

        self._logfile_path = path
        self._current_size = os.path.getsize(path)
        self._logfile = open(path, 'a', encoding='utf-8', newline='')

    def _close_current_file(self) -> str:
        """
        Close the active file and rename it to include its end time.

        :returns: The new path of the file.
        :rtype: str
        """

        self._logfile.close()

        start = _ACTIVE_LOG_RE.match(
            os.path.basename(self._logfile_path)).group(1)
        end = datetime.datetime.now().strftime(_TS_FMT)

        closed_path = _unique_path(f'{start} - {end}.log')
        os.rename(self._logfile_path, closed_path)
        self._logfiles[-1] = closed_path
        return closed_path

    def _compact_logfiles(self) -> str:
        """
        Bundle all the closed log files into one archive and delete them.

        The oldest archive is removed first if there are already
        ``Config.num_archives``. The archive is named for the time range it covers.

        :returns: Path of the new archive.
        :rtype: str
        """

        start = _CLOSED_LOG_RE.match(
            os.path.basename(self._logfiles[0])).group(1)
        end = _CLOSED_LOG_RE.match(
            os.path.basename(self._logfiles[-1])).group(2)

        if len(self._archives) >= Config.num_archives:
            os.remove(self._archives.pop(0))

        archive_path = _unique_path(f'{start} - {end}.archive')

        zf = zipfile.ZipFile(archive_path, mode='x')
        for path in self._logfiles:
            zf.write(path, arcname=os.path.basename(path))
        zf.close()

        for path in self._logfiles:
            os.remove(path)

        self._logfiles = []
        self._archives.append(archive_path)
        return archive_path

    def write(self, log_entry: dict) -> None:
        """
        Queue an entry for the writer thread; never blocks.

        Entries with no message, or only white space, are dropped, as is everything
        written after :meth:`stop`.

        :param log_entry: An entry from :func:`build_message`.
        :type log_entry: dict
        """

        if not log_entry or not log_entry.get('message', '').strip():
            return

        if self._exit_event.is_set():
            # stopped: the file is closed and nothing will ever write this
            return

        self._queue.put(log_entry)

    def run(self) -> None:
        """
        Body of the writer thread, the only code that writes and rotates files.

        Waits for items on the queue: entries are written, flush barriers are released
        once what came before them is on disk, and the stop marker ends the thread. The
        file is flushed once per batch of queued entries, not once per entry.
        """

        while True:
            # Sleeps here while there is nothing to do.
            item = self._queue.get()

            while True:
                if item is _STOP:
                    # Anything queued behind the marker will never be written, but a flush() waiting on a barrier
                    # there must not wait for ever.
                    self._flush_file()
                    self._release_barriers()
                    return

                if isinstance(item, threading.Event):
                    # A flush() barrier: flush what's been written so far *before* releasing the caller waiting on
                    # it - that ordering is the guarantee flush() makes.
                    self._flush_file()
                    item.set()
                else:
                    self._process_entry(item)

                try:
                    item = self._queue.get_nowait()
                except queue.Empty:
                    break

            # Queue's empty: one flush for however many entries were just
            # batched through in this pass, instead of one per entry.
            self._flush_file()

    def _release_barriers(self) -> None:
        """
        Release every flush barrier still queued, as the thread is ending.
        """

        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                return

            if isinstance(item, threading.Event):
                item.set()

    def _flush_file(self) -> None:
        """
        Flush the active file to disk, if there is one.
        """

        if self._logfile is not None:
            self._logfile.flush()

    def _process_entry(self, log_entry: dict) -> None:
        """
        Write one entry to the file, tell the callback and rotate if it is full.

        Any error is reported straight to the real ``stderr``. The redirected streams
        lead back into :meth:`write`, so printing there would turn a lasting error into
        an endless loop.

        :param log_entry: An entry from :func:`build_message`.
        :type log_entry: dict
        """

        try:
            with PANDAS_LOCK:
                df = pd.DataFrame([log_entry])

                # date_format matches datetime.isoformat() so the on-disk
                # format is unchanged now that 'timestamp' is a real
                # datetime64 column instead of a pre-stringified one.
                data = df.to_csv(header=False, index=False, encoding='utf-8',
                                 lineterminator='\n',
                                 date_format='%Y-%m-%dT%H:%M:%S.%f')

            self._logfile.write(data)
            self._current_size += len(data.encode('utf-8'))

            self._callback(df)

            if self._current_size >= Config.max_logfile_size:
                closed_path = self._close_current_file()

                archive_path = None
                if len(self._logfiles) >= Config.num_logfiles:
                    archive_path = self._compact_logfiles()

                self._open_next_file()

                # A RotationEvent (as opposed to write()'s DataFrame) tells
                # the viewer this is a rotation, and where the file it
                # might currently be showing now lives.
                self._callback(RotationEvent(closed_path, archive_path))

        except Exception as e:
            # Write straight to the real stderr, bypassing sys.stdout/stderr.
            # Those are redirected through StdOut/StdErr, which route back
            # into write() once a line completes - going through print()
            # here would just queue another entry for this same thread to
            # pick up, and a persistent error becomes an infinite loop.
            if sys.__stderr__ is not None:
                try:
                    sys.__stderr__.write(f"Error writing to log: {e}\n")
                except Exception:  # NOQA
                    pass

    def stop(self) -> None:
        """
        Write out the queue, stop the thread and close the file.

        Blocks until every entry queued before this call is written. Calling it again
        does nothing more.
        """

        self.flush()
        self._exit_event.set()

        if self.is_alive():
            self._queue.put(_STOP)
            self.join()

        if self._logfile is not None:
            self._logfile.close()

    def close(self) -> None:
        """
        Same as :meth:`stop`.
        """

        self.stop()

    def flush(self) -> None:
        """
        Block until everything queued so far is written and flushed to disk.

        :meth:`write` is asynchronous, so this is what :meth:`Log.error`,
        :meth:`Log.traceback` and :meth:`Log.database` rely on to have their line on
        disk before they return.

        It returns at once when the worker is not running (stopped, or never started):
        nothing would ever release a barrier then, and the file may already be closed.
        """

        if self._exit_event.is_set() or not self.is_alive():
            return

        barrier = threading.Event()
        self._queue.put(barrier)

        # The writer releases the barrier, or releases every barrier as it ends. The timed wait covers the one gap
        # between the check above and the thread ending just before the barrier was queued.
        while not barrier.wait(0.5):
            if not self.is_alive():
                break

        if self._logfile is not None:
            self._logfile.flush()


class NullLogHandler(object):
    """
    Stand-in for :class:`LogHandler` inside PyCharm's skeleton generator.

    ``LogHandler.__init__`` creates the log folder, finalizes leftover ``pending``
    files and opens a new one, and its ``flush()`` waits on a barrier that only the
    started worker thread releases, so merely not starting the thread would hang the
    first ``error()`` call. This class has none of that: every method does nothing
    and nothing touches disk.
    """

    def write(self, log_entry: dict) -> None:
        """
        Discard the entry.

        :param log_entry: The entry.
        :type log_entry: dict
        """

        pass

    def flush(self) -> None:
        """
        Do nothing.
        """

        pass

    def stop(self) -> None:
        """
        Do nothing.
        """

        pass

    def close(self) -> None:
        """
        Do nothing.
        """

        pass

    def bind(self, callback: Callable[..., None]) -> None:
        """
        Ignore the callback.

        :param callback: The callback.
        :type callback: :class:`~collections.abc.Callable`
        """

        pass

    def get_current_log_path(self) -> str:
        """
        There is no log file.

        :returns: An empty path.
        :rtype: str
        """

        return ''

    def list_logfiles(self) -> list[str]:
        """
        There are no log files to show.

        :returns: An empty list.
        :rtype: list[str]
        """

        return []

    def list_archives(self) -> list[str]:
        """
        There are no archives to show.

        :returns: An empty list.
        :rtype: list[str]
        """

        return []


class Log(object):
    """
    The application logger.

    Its methods are what ``logger.info()`` and the like call. Each turns its
    arguments into entries of one level and hands them to the log handler. The
    ``..._block`` forms make one entry, possibly of several lines, the others one
    entry per line. It also redirects ``sys.stdout`` and ``sys.stderr`` into the
    log.

    Public attributes:

    * log_handler: The :class:`LogHandler`, or a :class:`NullLogHandler`.
    """

    def __init__(self):
        """
        Start the log writer and redirect the standard streams.

        In PyCharm's skeleton generator worker (see ``utils.SKELETON_WORKER_NAME``), or
        when the ``HARNESS_DESIGNER_NO_LOGGING`` environment variable is set, a
        :class:`NullLogHandler` is used and ``sys.stdout`` and ``sys.stderr`` are left
        alone.
        """

        # PyCharm builds stubs for compiled modules by importing each one in a
        # worker process (see ``utils.SKELETON_WORKER_NAME``). Don't write to
        # the application's log files there, and leave sys.stdout/sys.stderr
        # alone (the generator reports through them).
        # NO_LOGGING_VARIABLE does the same on request; the build sets it.
        if (multiprocessing.current_process().name == _utils.SKELETON_WORKER_NAME
                or os.environ.get(NO_LOGGING_VARIABLE)):

            self.log_handler = NullLogHandler()
            self._stdout = None
            self._stderr = None
            return

        self.log_handler = LogHandler()
        self.log_handler.start()

        # `self` is a fully usable Log instance already (methods resolve
        # via the class, independent of __init__ completing), so it's
        # handed straight to the wrappers instead of having them import
        # harness_designer.logger on every write.
        self._stdout = redirect.StdOut(self)
        self._stderr = redirect.StdErr(self)

    def startup(self) -> None:
        """
        Write the startup entries to the log.

        These are three INFO entries: the "started" banner with the version, the GL
        information and the machine and Python information.
        """

        from ..gl import info as _gl_info
        from .. import system_info as _system_info

        self.info_block(
            '\n'.join(
                [
                    '',
                    '----------------------------------------',
                    '        Harness Designer started',
                    f'            Version: {__version__.string}',
                    '----------------------------------------'
                ]
            )
        )

        # Each of the GL, Machine and GPU sections is its own log entry
        # and starts with a newline, so its header begins on a fresh line
        # under the entry's timestamp.
        startup_block = [
            '',
            '--------------    GL     ---------------'
        ]

        data = _gl_info.get()
        for header, items in data.items():
            if isinstance(items, dict):
                pre_suf_count = int((40 - (len(header) + 4)) / 2)
                pre_suf = '=' * pre_suf_count
                header_line = f'{pre_suf}  {header}  '

                if pre_suf_count % 2:
                    pre_suf = f' {"=" * (pre_suf_count - 1)}'

                startup_block.append('')
                startup_block.append(header_line + pre_suf)

                for label, value in items.items():
                    startup_block.append(f'{label}: {value}')

                startup_block.append('=' * 40)
            else:
                startup_block.append(f'{header}: {items}')

        startup_block.extend(
            [
                '',
                '----------------------------------------'
            ]
        )

        self.info_block('\n'.join(startup_block))

        startup_block = [
            '',
            '--------------  Machine  ---------------',
            f'Machine type: {platform.machine()}',
            f'Processor: {platform.processor()}',
            f'Architecture: {platform.architecture()}',
            (
                'Python: '
                f'{platform.python_branch()} '
                f'{platform.python_version()} '
                f'{platform.python_implementation()} '
                f'{platform.python_build()} '
                f'[{platform.python_compiler()}]'
            )
        ]

        # Core/thread counts and physical memory (a snapshot taken now).
        startup_block.extend(_system_info.describe())
        startup_block.append('----------------------------------------')

        self.info_block('\n'.join(startup_block))

    @staticmethod
    def _join(args: tuple[typing.Any, ...]) -> str:
        """
        Join values into one message the way ``print`` does.

        :param args: Values to convert with :class:`str` and join with spaces.
        :type args: tuple[~typing.Any, ...]

        :returns: The text with trailing white space removed.
        :rtype: str
        """

        return ' '.join(str(arg) for arg in args).rstrip()

    def _write_lines(self, msg_type: int, *args: typing.Any) -> None:
        """
        Write each line of the joined values as its own entry.

        :param msg_type: Level constant of the entries.
        :type msg_type: int

        :param args: Values to log.
        :type args: ~typing.Any
        """

        for line in self._join(args).split('\n'):
            self.log_handler.write(build_message(msg_type, line))

    def _write_block(self, msg_type: int, *args: typing.Any) -> None:
        """
        Write the joined values as one entry, which may span lines.

        :param msg_type: Level constant of the entry.
        :type msg_type: int

        :param args: Values to log.
        :type args: ~typing.Any
        """

        self.log_handler.write(build_message(msg_type, self._join(args)))

    def flush(self) -> None:
        """
        Block until everything logged so far is on disk.
        """

        self.log_handler.flush()

    def print(self, *args: typing.Any, msg_type: int = INFO) -> None:
        """
        Log one entry per line, at a chosen level.

        :param args: Values to log.
        :type args: ~typing.Any

        :param msg_type: Level constant of the entries.
        :type msg_type: int
        """

        self._write_lines(msg_type, *args)

    def print_block(self, *args: typing.Any, msg_type: int = INFO) -> None:
        """
        Log a single entry, at a chosen level.

        :param args: Values to log.
        :type args: ~typing.Any

        :param msg_type: Level constant of the entry.
        :type msg_type: int
        """

        self._write_block(msg_type, *args)

    def info(self, *args: typing.Any) -> None:
        """
        Log one INFO entry per line.

        :param args: Values to log.
        :type args: ~typing.Any
        """

        self._write_lines(INFO, *args)

    def info_block(self, *args: typing.Any) -> None:
        """
        Log a single INFO entry.

        :param args: Values to log.
        :type args: ~typing.Any
        """

        self._write_block(INFO, *args)

    def debug(self, *args: typing.Any) -> None:
        """
        Log one DEBUG entry per line, when debug logging is enabled.

        :param args: Values to log.
        :type args: ~typing.Any
        """

        if Config.log_debug:
            self._write_lines(DEBUG, *args)

    def debug_block(self, *args: typing.Any) -> None:
        """
        Log a single DEBUG entry, when debug logging is enabled.

        :param args: Values to log.
        :type args: ~typing.Any
        """

        if Config.log_debug:
            self._write_block(DEBUG, *args)

    def notice(self, *args: typing.Any) -> None:
        """
        Log one NOTICE entry per line, when notice logging is enabled.

        :param args: Values to log.
        :type args: ~typing.Any
        """

        if Config.log_notice:
            self._write_lines(NOTICE, *args)

    def notice_block(self, *args: typing.Any) -> None:
        """
        Log a single NOTICE entry, when notice logging is enabled.

        :param args: Values to log.
        :type args: ~typing.Any
        """

        if Config.log_notice:
            self._write_block(NOTICE, *args)

    def warning(self, *args: typing.Any) -> None:
        """
        Log one WARNING entry per line, when warning logging is enabled.

        :param args: Values to log.
        :type args: ~typing.Any
        """

        if Config.log_warning:
            self._write_lines(WARNING, *args)

    def warning_block(self, *args: typing.Any) -> None:
        """
        Log a single WARNING entry, when warning logging is enabled.

        :param args: Values to log.
        :type args: ~typing.Any
        """

        if Config.log_warning:
            self._write_block(WARNING, *args)

    def error(self, *args: typing.Any) -> None:
        """
        Log one ERROR entry per line and flush, when error logging is enabled.

        :param args: Values to log.
        :type args: ~typing.Any
        """

        if Config.log_error:
            self._write_lines(ERROR, *args)
            self.log_handler.flush()

    def error_block(self, *args: typing.Any) -> None:
        """
        Log a single ERROR entry and flush, when error logging is enabled.

        :param args: Values to log.
        :type args: ~typing.Any
        """

        if Config.log_error:
            self._write_block(ERROR, *args)
            self.log_handler.flush()

    def stderr_block(self, *args: typing.Any) -> None:
        """
        Log text written to ``sys.stderr`` as a single ERROR entry, without waiting.

        Unlike :meth:`error_block` this does not flush, and must not: Python holds its
        warnings lock while it prints a warning, and the writer thread takes that lock
        (pandas does, to write the file), so waiting for the writer here deadlocks.

        :param args: Values to log.
        :type args: ~typing.Any
        """

        if Config.log_error:
            self._write_block(ERROR, *args)

    def traceback(self, exception: BaseException, msg: str | None = None) -> None:
        """
        Log an exception's traceback, after an optional message.

        The message is logged with :meth:`error` and the traceback as one TRACEBACK
        entry. Each depends on its own logging setting.

        :param exception: The exception to format.
        :type exception: BaseException

        :param msg: Message logged before the traceback.
        :type msg: str | None
        """

        if msg:
            self.error(msg)

        if Config.log_traceback:
            block = ''.join(traceback.format_exception(exception)).rstrip()
            if block:
                self._write_block(TRACEBACK, block)
                self.log_handler.flush()

    def database(self, *args: typing.Any) -> None:
        """
        Log one DATABASE entry per line and flush, when database logging is enabled.

        :param args: Values to log.
        :type args: ~typing.Any
        """

        if Config.log_database:
            self._write_lines(DATABASE, *args)
            self.log_handler.flush()

    def database_block(self, *args: typing.Any) -> None:
        """
        Log a single DATABASE entry and flush, when database logging is enabled.

        :param args: Values to log.
        :type args: ~typing.Any
        """

        if Config.log_database:
            self._write_block(DATABASE, *args)
            self.log_handler.flush()
