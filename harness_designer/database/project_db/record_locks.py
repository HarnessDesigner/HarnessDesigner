# © 2025-2026 Kevin G. Schlosser

"""
Per record reader/writer locks, kept in a pool.

**The problem.** A cached row is a dict that a change edits in place (``TableData._revalue`` calls
``row.update(values)``). A thread that reads two columns of the row while another thread changes them can get one old
value and one new one (a position whose ``x`` has moved and whose ``z`` has not). The table's own lock protects the
row table and the indexes, not what is inside one row.

**The rule (user, 2026-12-19).**

* Any number of threads can read the same record at the same time.
* A thread that changes a record has it to itself: it waits for the readers that are in, and every other reader and
  writer waits for it.
* Different records never wait for each other.

**The pool.** A lock object for every record would be a very large number of objects, and almost none of them is ever
in use. So the locks are in a pool, keyed by the record id:

* The pool starts with ``size`` locks (10 unless asked otherwise).
* A record that is being read or changed is given a lock from the pool, and every thread that wants the same record
  while that lock is out gets the same one. A reference count says how many threads are using it: the holders and the
  threads that are waiting for it.
* When the count reaches zero the record lets go of the lock. One of the original locks goes back into the pool. A lock
  that was made because the pool was empty is dropped, and Python frees it.

**How a thread uses it**::

    with locks.read(row_id):
        values = (row['x'], row['y'], row['z'])

    with locks.write(row_id):
        row.update(new_values)

**Rules that keep it free of deadlocks** (the cache code that uses this has to follow them):

1. Hold a record's lock only inside one method of the cache, never across a call that goes out of it.
2. Hold the lock of ONE record at a time. A method that reads many rows takes a record, copies what it needs, lets go,
   and takes the next. Two records held at once would need an order, and there is none.
3. Never wait for anything while holding a record's lock: SQL, a file, a network call, the main thread, a callback,
   another lock. The lock order for the cache is the table lock and ``BUFFER_LOCK`` first, a record's lock after them,
   never the other way round.
4. A thread that holds a record's lock can ask for the same record again (read inside read, read inside write, write
   inside write). A thread that holds a read lock can NOT ask for the write lock of the same record: it would wait for
   itself. That raises ``RuntimeError`` instead of hanging.
5. A writer that is waiting stops new readers from coming in (otherwise a busy record could starve its writer), except
   a thread that is already reading that record.

The access methods are on the hot path of every read of the cache, so they are not wrapped by ``check_types``.
"""

import threading

from ... import check_types as _check_types


# how many locks the pool starts with, and the most that are kept
DEFAULT_SIZE = 10


class _RWLock:
    """
    One reader/writer lock: many readers, or one writer.

    Not reentrant across threads, reentrant within one: the thread that holds the write lock can read and write again,
    a thread that holds a read lock can read again. Never meant to be used without :class:`RecordLocks`, which counts
    who uses it.

    * base: ``True`` for a lock that belongs to the pool, ``False`` for one made because the pool was empty.
    """

    __slots__ = ('_cond', '_readers', '_writer', '_depth', '_waiting', 'base', '__weakref__')

    def __init__(self, base: bool):
        """
        Make an unlocked lock.

        :param base: Whether the lock belongs to the pool for good.
        :type base: bool
        """

        self._cond = threading.Condition(threading.Lock())

        # thread ident -> how many read holds that thread has
        self._readers: dict[int, int] = {}

        # ident of the thread holding the write lock, and how many write (and nested read) holds it has
        self._writer: int | None = None
        self._depth = 0

        # writers waiting; while there are any, a new reader waits
        self._waiting = 0

        self.base = base

    def acquire_read(self) -> None:
        """
        Take a shared hold. Waits while a thread has the lock for writing, or a writer is waiting.
        """

        ident = threading.get_ident()

        with self._cond:
            if self._writer == ident:
                # reading what this thread is also changing
                self._depth += 1
                return

            held = self._readers.get(ident, 0)

            # a thread that is already reading goes straight in: it cannot be made to wait for a writer that waits for it
            if not held:
                while self._writer is not None or self._waiting:
                    self._cond.wait()

            self._readers[ident] = held + 1

    def release_read(self) -> None:
        """
        Give up one shared hold.
        """

        ident = threading.get_ident()

        with self._cond:
            if self._writer == ident:
                self._depth -= 1
                return

            held = self._readers[ident] - 1

            if held:
                self._readers[ident] = held
                return

            del self._readers[ident]

            if not self._readers:
                self._cond.notify_all()

    def acquire_write(self) -> None:
        """
        Take the lock for writing. Waits for the readers and any other writer.

        :raises RuntimeError: The calling thread holds a read lock of this record. It would wait for itself.
        """

        ident = threading.get_ident()

        with self._cond:
            if self._writer == ident:
                self._depth += 1
                return

            if ident in self._readers:
                raise RuntimeError('a record cannot be locked for writing by a thread that is reading it')

            self._waiting += 1

            try:
                while self._writer is not None or self._readers:
                    self._cond.wait()
            finally:
                self._waiting -= 1

            self._writer = ident
            self._depth = 1

    def release_write(self) -> None:
        """
        Give up one write hold.
        """

        with self._cond:
            self._depth -= 1

            if self._depth == 0:
                self._writer = None
                self._cond.notify_all()

    def idle(self) -> bool:
        """
        Whether nobody holds the lock or waits for it.

        :returns: ``True`` when the lock is free.
        :rtype: bool
        """

        with self._cond:
            return self._writer is None and not self._readers and not self._waiting and not self._depth


class _Entry:
    """
    A lock that is out of the pool for one record, and how many threads are using it.
    """

    __slots__ = ('lock', 'refs')

    def __init__(self, lock: _RWLock):
        """
        Start with nobody using the lock.

        :param lock: The lock.
        :type lock: :class:`_RWLock`
        """

        self.lock = lock
        self.refs = 0


class _ReadHold:
    """
    The ``with`` block of :meth:`RecordLocks.read`.
    """

    __slots__ = ('_pool', '_key', '_entry')

    def __init__(self, pool: "RecordLocks", key):
        """
        Remember what to lock. Nothing is locked until the block is entered.

        :param pool: The pool the lock comes from.
        :type pool: :class:`RecordLocks`

        :param key: The record id.
        :type key: Any
        """

        self._pool = pool
        self._key = key
        self._entry = None

    def __enter__(self) -> None:
        """
        Take a lock for the record and a shared hold on it.
        """

        entry = self._entry = self._pool._take(self._key)

        try:
            entry.lock.acquire_read()
        except BaseException:
            self._entry = None
            self._pool._give(self._key, entry)
            raise

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """
        Let go of the hold, and of the lock if nobody else uses it.
        """

        entry, self._entry = self._entry, None

        try:
            entry.lock.release_read()
        finally:
            self._pool._give(self._key, entry)


class _WriteHold:
    """
    The ``with`` block of :meth:`RecordLocks.write`.
    """

    __slots__ = ('_pool', '_key', '_entry')

    def __init__(self, pool: "RecordLocks", key):
        """
        Remember what to lock. Nothing is locked until the block is entered.

        :param pool: The pool the lock comes from.
        :type pool: :class:`RecordLocks`

        :param key: The record id.
        :type key: Any
        """

        self._pool = pool
        self._key = key
        self._entry = None

    def __enter__(self) -> None:
        """
        Take a lock for the record and the exclusive hold on it.

        :raises RuntimeError: The calling thread is reading the record.
        """

        entry = self._entry = self._pool._take(self._key)

        try:
            entry.lock.acquire_write()
        except BaseException:
            self._entry = None
            self._pool._give(self._key, entry)
            raise

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """
        Let go of the hold, and of the lock if nobody else uses it.
        """

        entry, self._entry = self._entry, None

        try:
            entry.lock.release_write()
        finally:
            self._pool._give(self._key, entry)


class RecordLocks:
    """
    A pool of reader/writer locks, one handed out per record that is in use.

    Public attributes:

    * size: How many locks belong to the pool.
    """

    @_check_types.do
    def __init__(self, size: int = DEFAULT_SIZE):
        """
        Make the pool with its locks.

        :param size: How many locks to start with and to keep.
        :type size: int

        :raises ValueError: *size* is less than 1.
        """

        if size < 1:
            raise ValueError('a lock pool needs at least one lock')

        self.size = size

        # guards everything below; held for a dictionary lookup, never while waiting for a record
        self._mutex = threading.Lock()
        self._free: list[_RWLock] = [_RWLock(True) for _ in range(size)]
        self._active: dict = {}
        self._extras_made = 0

    def read(self, key) -> _ReadHold:
        """
        Return the ``with`` block that holds a record for reading.

        Other readers of the record are not held up. A writer of it waits until the block ends.

        :param key: The record id.
        :type key: Any

        :returns: The context manager.
        :rtype: :class:`_ReadHold`
        """

        return _ReadHold(self, key)

    def write(self, key) -> _WriteHold:
        """
        Return the ``with`` block that holds a record for writing.

        The block waits for the readers that are in, and every other reader and writer of the record waits for it.

        :param key: The record id.
        :type key: Any

        :returns: The context manager.
        :rtype: :class:`_WriteHold`
        """

        return _WriteHold(self, key)

    def _take(self, key) -> _Entry:
        """
        Count one more user of the record's lock, taking a lock from the pool if the record has none.

        :param key: The record id.
        :type key: Any

        :returns: The record's entry.
        :rtype: :class:`_Entry`
        """

        with self._mutex:
            entry = self._active.get(key)

            if entry is None:
                if self._free:
                    lock = self._free.pop()
                else:
                    lock = _RWLock(False)
                    self._extras_made += 1

                entry = self._active[key] = _Entry(lock)

            entry.refs += 1

            return entry

    def _give(self, key, entry: _Entry) -> None:
        """
        Count one user less. When it was the last, the record lets go of its lock.

        A lock of the pool goes back to it. A lock that was made because the pool was empty is dropped.

        :param key: The record id.
        :type key: Any

        :param entry: The record's entry, as :meth:`_take` returned it.
        :type entry: :class:`_Entry`
        """

        with self._mutex:
            entry.refs -= 1

            if entry.refs:
                return

            del self._active[key]

            if entry.lock.base:
                self._free.append(entry.lock)

    @_check_types.do
    def stats(self) -> dict[str, int]:
        """
        Say how the pool is being used.

        :returns: ``free`` (locks of the pool waiting), ``records`` (records that have a lock out), ``extras`` (of those, locks
                  made because the pool was empty) and ``extras_made`` (how many such locks were ever made).
        :rtype: dict[str, int]
        """

        with self._mutex:
            extras = len([entry for entry in self._active.values() if not entry.lock.base])

            return {'free': len(self._free), 'records': len(self._active),
                    'extras': extras, 'extras_made': self._extras_made}

    @_check_types.do
    def at_rest(self) -> bool:
        """
        Whether the pool is whole again: nothing in use, every original lock back and idle.

        :returns: ``True`` when it is.
        :rtype: bool
        """

        with self._mutex:
            return (not self._active and len(self._free) == self.size
                    and all(lock.idle() for lock in self._free))
