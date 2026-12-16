# © 2025-2026 Kevin G. Schlosser

"""Redirects ``sys.stdout``/``sys.stderr`` into the logger, one line at a time.

``_StreamRedirector`` holds the io.TextIOWrapper plumbing that ``StdOut``
and ``StdErr`` would otherwise duplicate verbatim - buffering a partial
line until it sees '\\n', mirroring writes to the real console when one
exists, and the passthrough methods needed so code elsewhere still sees a
normal file-like object. Which real stream gets wrapped and which logger
method a completed line goes to is written directly in each subclass as a
plain, fixed call (``self._logger.info_block(text)`` /
``self._logger.stderr_block(text)``) - the ``Log`` instance is handed to
the constructor instead of looked up by import on every write, and the
method name is never resolved through getattr. Easy to trace by reading,
and something Cython can see and type at compile time.
"""

from typing import TYPE_CHECKING, BinaryIO, Iterable, Iterator, TextIO

import io
import sys
import types


if TYPE_CHECKING:
    from . import log_handler as _log_handler


class _StreamRedirector(io.TextIOWrapper):
    """
    Text stream that mirrors writes into the logger, one completed line at a time.

    It takes the place of a standard stream. Text is passed on to the real stream
    when there is one, and collected until it ends with a newline, then handed to
    :meth:`_log_line`, which the subclasses override. The other methods delegate to
    the real stream, or give a harmless default when there is none, so that code
    expecting a normal file object keeps working.
    """

    def __init__(self, original: TextIO | None):
        """
        Wrap the buffer of the real stream, or an in-memory one without it.

        :param original: The stream being replaced, ``None`` when no console is
                         attached (for example a windowed build).
        :type original: :class:`~typing.TextIO` | None
        """

        self._original = original
        self._line = ''

        if original is not None:
            io.TextIOWrapper.__init__(self, original.buffer,
                                      encoding=original.encoding,
                                      errors=original.errors, newline=None,
                                      line_buffering=original.line_buffering,
                                      write_through=False)
        else:
            # No console attached (e.g. a --windowed build) - write() still
            # needs somewhere to hand data to io.TextIOWrapper.__init__.
            self._buffer = io.BytesIO()
            io.TextIOWrapper.__init__(self, self._buffer,
                                      encoding='utf-8',
                                      errors='backslashreplace', newline=None,
                                      line_buffering=False, write_through=False)

    def _log_line(self, text: str) -> None:
        """
        Send completed text to the logger; subclasses must override this.

        :param text: The text.
        :type text: str

        :raises NotImplementedError: Always, in this base class.
        """

        raise NotImplementedError

    # -- the actual redirection --------------------------------------------

    def write(self, s: str) -> int:
        """
        Write to the real stream and log the text once its line is complete.

        Text is held back until what has been collected ends with a newline. Errors of
        the real stream are ignored.

        :param s: Text to write.
        :type s: str

        :returns: The number of characters in *s*.
        :rtype: int
        """

        if self._original is not None:
            try:
                self._original.write(s)
            except Exception:  # NOQA
                pass

        self._line += s
        if self._line.endswith('\n'):
            line, self._line = self._line, ''
            self._log_line(line)

        return len(s)

    def writelines(self, lines: Iterable[str]) -> None:
        r"""
        Write several strings to the real stream and log them as one call.

        The strings are logged straight away, after any unfinished line. They are
        joined as they are when any of them ends with a newline, otherwise with
        newlines between them.

        :param lines: The strings to write.
        :type lines: :class:`~collections.abc.Iterable`\[str]
        """

        lines = list(lines)
        if self._original is not None:
            try:
                self._original.writelines(lines)
            except Exception:  # NOQA
                pass

        for line in lines:
            if line.endswith('\n'):
                text = ''.join(lines)
                break
        else:
            text = '\n'.join(lines)

        # an unfinished line from write() comes first, as it did on the console
        text, self._line = self._line + text, ''
        self._log_line(text)

    def flush(self) -> None:
        """
        Flush the real stream and log any unfinished line.
        """

        if self._original is not None:
            try:
                self._original.flush()
            except Exception:  # NOQA
                pass

        if self._line:
            line, self._line = self._line, ''
            self._log_line(line)

    # -- TextIOWrapper plumbing ---------------------------------------------
    # None of this touches the logger. It exists so code elsewhere that
    # expects a real file object (isatty(), context-manager use, iteration,
    # etc.) keeps working, by delegating to the real stream when there is
    # one and otherwise falling back to the in-memory buffer / a harmless
    # default.

    def close(self) -> None:
        """
        Close the real stream, or the in-memory wrapper when there is none.
        """

        if self._original is None:
            io.TextIOWrapper.close(self)
        else:
            self._original.close()

    def fileno(self) -> int:
        """
        Get the file descriptor of the real stream.

        :returns: The descriptor, ``-1`` without a real stream.
        :rtype: int
        """

        return -1 if self._original is None else self._original.fileno()

    def isatty(self) -> bool:
        """
        Tell whether the real stream is a terminal.

        :returns: ``False`` without a real stream.
        :rtype: bool
        """

        return False if self._original is None else self._original.isatty()

    def readable(self) -> bool:
        """
        The stream is write only.

        :returns: ``False``.
        :rtype: bool
        """

        return False

    def seekable(self) -> bool:
        """
        The stream reports itself as not seekable.

        :returns: ``False``.
        :rtype: bool
        """

        return False

    def tell(self) -> int:
        """
        Get the position of the real stream.

        :returns: The position, ``-1`` without a real stream.
        :rtype: int
        """

        return -1 if self._original is None else self._original.tell()

    def truncate(self, __size: int | None = None) -> int:
        """
        Truncate the real stream.

        :param __size: New size, ``None`` for the current position.
        :type __size: int | None

        :returns: The result of the real stream, ``0`` without one.
        :rtype: int
        """

        return 0 if self._original is None else self._original.truncate(__size)

    def writable(self) -> bool:
        """
        The stream can always be written to.

        :returns: ``True``.
        :rtype: bool
        """

        return True

    def __del__(self) -> None:
        """
        Close the stream when it is collected, ignoring any error.
        """

        try:
            self.close()
        except Exception:  # NOQA
            pass

    def _checkClosed(self, msg: str | None = None) -> None:
        """
        Do nothing, so that writing keeps working after the stream is flagged closed.

        :param msg: Message the base class would raise with.
        :type msg: str | None
        """

    def detach(self) -> BinaryIO:
        """
        Get the underlying binary buffer. Nothing is actually detached.

        :returns: The real stream's buffer, or the in-memory one.
        :rtype: :class:`~typing.BinaryIO`
        """

        return self._buffer if self._original is None else self._original.buffer

    def read(self, __size: int | None = 1) -> str:
        """
        Read from the real stream.

        :param __size: Number of characters to read.
        :type __size: int | None

        :returns: The text, empty without a real stream.
        :rtype: str
        """

        return '' if self._original is None else self._original.read(__size)

    @property
    def buffer(self) -> BinaryIO:
        """
        The underlying binary buffer.

        :returns: The real stream's buffer, or the in-memory one.
        :rtype: :class:`~typing.BinaryIO`
        """

        return self._buffer if self._original is None else self._original.buffer

    @property
    def closed(self) -> bool:
        """
        Whether the stream is closed.

        :returns: The state of the real stream, or of this wrapper without one.
        :rtype: bool
        """

        if self._original is None:
            return io.TextIOWrapper.closed.fget(self)
        return self._original.closed

    @property
    def write_through(self) -> bool:
        """
        Write through is always off.

        :returns: ``False``.
        :rtype: bool
        """

        return False

    def reconfigure(self, **_kwargs) -> None:
        """
        Do nothing; reconfiguration requests are not honoured.

        :param _kwargs: Settings that would have been changed; ignored.
        """

    def __enter__(self) -> "_StreamRedirector":
        """
        Enter the context of the real stream.

        :returns: This object.
        :rtype: :class:`_StreamRedirector`
        """

        if self._original is not None:
            self._original.__enter__()
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: types.TracebackType | None) -> None:
        """
        Leave the context of the real stream.

        :param exc_type: Type of the exception that ended the block.
        :type exc_type: type[BaseException] | None

        :param exc_val: The exception.
        :type exc_val: BaseException | None

        :param exc_tb: Its traceback.
        :type exc_tb: :class:`~types.TracebackType` | None
        """

        if self._original is not None:
            self._original.__exit__(exc_type, exc_val, exc_tb)

    def __iter__(self) -> Iterator[str]:
        r"""
        Iterate over the lines of the real stream.

        :returns: The real stream's iterator, an empty one without a real stream.
        :rtype: :class:`~collections.abc.Iterator`\[str]
        """

        return iter('') if self._original is None else self._original.__iter__()

    def __next__(self) -> str:
        """
        Get the next line of the real stream, or of this wrapper without one.

        :returns: The line.
        :rtype: str
        """

        if self._original is None:
            return io.TextIOWrapper.__next__(self)
        return self._original.__next__()

    def readline(self, __size: int = -1) -> str:
        """
        Read a line from the real stream.

        :param __size: Maximum number of characters, ``-1`` for no limit.
        :type __size: int

        :returns: The line, empty without a real stream.
        :rtype: str
        """

        return '' if self._original is None else self._original.readline(__size)

    def readlines(self, __hint: int = -1) -> list[str]:
        """
        Read the lines of the real stream.

        :param __hint: Approximate number of characters to read, ``-1`` for all.
        :type __hint: int

        :returns: The lines, an empty list without a real stream.
        :rtype: list[str]
        """

        return [] if self._original is None else self._original.readlines(__hint)

    def seek(self, __cookie: int, __whence: int = 0) -> int:
        """
        Move the position of the real stream.

        :param __cookie: Position to move to.
        :type __cookie: int

        :param __whence: What the position is relative to, as for
                         :meth:`~io.IOBase.seek`.
        :type __whence: int

        :returns: The new position, ``-1`` without a real stream.
        :rtype: int
        """

        if self._original is None:
            return -1
        return self._original.seek(__cookie, __whence)


class StdOut(_StreamRedirector):
    """
    Stand-in for :data:`sys.stdout` that logs completed lines at INFO.
    """

    def __init__(self, logger: "_log_handler.Log"):
        """
        Wrap the current ``sys.stdout`` and put this object in its place.

        :param logger: The application logger.
        :type logger: :class:`~harness_designer.logger.log_handler.Log`
        """

        super().__init__(sys.stdout)
        self._logger = logger
        sys.stdout = self

    def _log_line(self, text: str) -> None:
        """
        Log text at INFO as one entry, skipping blank text.

        :param text: The text.
        :type text: str
        """

        text = text.rstrip()
        if not text:
            return

        self._logger.info_block(text)


class StdErr(_StreamRedirector):
    """
    Stand-in for :data:`sys.stderr` that logs completed lines at ERROR.
    """

    def __init__(self, logger: "_log_handler.Log"):
        """
        Wrap the current ``sys.stderr`` and put this object in its place.

        :param logger: The application logger.
        :type logger: :class:`~harness_designer.logger.log_handler.Log`
        """

        super().__init__(sys.stderr)
        self._logger = logger
        sys.stderr = self

    def _log_line(self, text: str) -> None:
        """
        Log text at ERROR as one entry, skipping blank text.

        :param text: The text.
        :type text: str
        """

        text = text.rstrip()
        if not text:
            return

        # not error_block: it waits for the writer thread, which deadlocks when the
        # text is a warning (see Log.stderr_block)
        self._logger.stderr_block(text)
