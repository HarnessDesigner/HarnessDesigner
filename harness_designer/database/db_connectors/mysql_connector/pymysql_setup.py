# © 2025-2026 Kevin G. Schlosser

"""
How this application talks to a MySQL server through :mod:`pymysql`.

Shared by the application's connector (``connector.py``) and by the worker
threads' connection (``resource_downloader/db_broker.py``), so nothing here uses Qt.
"""

from collections.abc import Callable as _Callable

import functools
import re
import ssl

import numpy as np
import pymysql
from pymysql import converters as _converters

from .... import config as _config
from .... import check_types as _check_types


Config = _config.Config.database.mysql


_TLS_VERSIONS = {
    'TLSv1.2': ssl.TLSVersion.TLSv1_2,
    'TLSv1.3': ssl.TLSVersion.TLSv1_3
}

# quoted text and comments are matched first so a "?" inside them is left alone
_SQL_TOKEN_RE = re.compile(
    r"""'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|`[^`]*`|--[ \t][^\n]*|#[^\n]*|/\*.*?\*/|\?|%""",
    re.DOTALL)


@_check_types.do
def _translate_token(match: re.Match) -> str:
    """
    Rewrite one token found by ``_SQL_TOKEN_RE`` into PyMySQL's format style.

    A ``?`` placeholder becomes ``%s``. In any other token every ``%`` is
    doubled, because PyMySQL runs the whole statement through "%" formatting,
    quoted text included.

    :param match: Match of one quoted string, comment, ``?`` or ``%``.
    :type match: :class:`re.Match`

    :returns: The replacement text.
    :rtype: str
    """

    token = match.group(0)

    if token == '?':
        return '%s'

    # PyMySQL runs the whole statement through "%" formatting, quoted text included
    return token.replace('%', '%%')


@functools.lru_cache(maxsize=1024)
@_check_types.do
def to_format_style(operation: str) -> str:
    """
    Turn a statement with ``?`` placeholders into one PyMySQL understands.

    The SQL in the app is written with ``?`` placeholders, shared with the
    SQLite connector. PyMySQL takes ``%s``, and needs every literal ``%``
    doubled. Results are cached.

    :param operation: SQL statement with ``?`` placeholders.
    :type operation: str

    :returns: The statement with ``%s`` placeholders.
    :rtype: str
    """

    return _SQL_TOKEN_RE.sub(_translate_token, operation)


@_check_types.do
def _conversions() -> dict:
    """
    Return PyMySQL's type conversions plus the numpy scalar types.

    PyMySQL looks a parameter up by its exact type and has no entry for numpy
    scalars (a ``numpy.float64`` is a ``float`` subclass, which is not enough).

    :returns: The mapping to pass as ``conv`` to :func:`pymysql.connect`.
    :rtype: dict
    """

    conversions = dict(_converters.conversions)

    for numpy_type, builtin_type, escape in (
        (np.float64, float, _converters.escape_float),
        (np.float32, float, _converters.escape_float),
        (np.int64, int, _converters.escape_int),
        (np.int32, int, _converters.escape_int),
        (np.bool_, bool, _converters.escape_bool)
    ):
        conversions[numpy_type] = functools.partial(
            _escape_numpy, builtin_type=builtin_type, escape=escape)

    return conversions


@_check_types.do
def _escape_numpy(value: np.generic, mapping: dict | None = None, *,
                  builtin_type: type, escape: _Callable) -> str:
    """
    Escape a numpy scalar as the builtin type it stands for.

    :param value: The numpy scalar.
    :type value: :class:`numpy.generic`

    :param mapping: Converter mapping handed on to ``escape``.
    :type mapping: dict | None

    :param builtin_type: Builtin type the value is converted to first.
    :type builtin_type: type

    :param escape: PyMySQL escape function for that builtin type.
    :type escape: :class:`~collections.abc.Callable`

    :returns: The SQL literal for the value.
    :rtype: str
    """

    return escape(builtin_type(value), mapping)


@_check_types.do
def _tls_arguments() -> dict:
    """
    Return the TLS keyword arguments for :func:`pymysql.connect`.

    They come from the settings. With nothing but the defaults, TLS is used when
    the server offers it and certificates are not checked. Limiting the
    connection to a single TLS version needs a context built here, and such a
    connection requires TLS.

    :returns: Keyword arguments for :func:`pymysql.connect`.
    :rtype: dict
    """

    if Config.ssl_disabled:
        return {'ssl_disabled': True}

    versions = [_TLS_VERSIONS[name] for name in Config.tls_versions if name in _TLS_VERSIONS]

    if len(versions) != 1:
        return {
            'ssl_ca': Config.ssl_ca or None,
            'ssl_cert': Config.ssl_cert or None,
            'ssl_key': Config.ssl_key or None,
            'ssl_verify_cert': Config.ssl_verify_cert,
            'ssl_verify_identity': Config.ssl_verify_identity
        }

    context = ssl.create_default_context(cafile=Config.ssl_ca or None)
    # the certificates MySQL generates for itself fail the strict checks
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    context.check_hostname = Config.ssl_verify_identity

    if Config.ssl_verify_identity or Config.ssl_verify_cert:
        context.verify_mode = ssl.CERT_REQUIRED
    else:
        context.verify_mode = ssl.CERT_NONE

    if Config.ssl_cert:
        context.load_cert_chain(Config.ssl_cert, Config.ssl_key or None)

    context.minimum_version = versions[0]
    context.maximum_version = versions[0]

    return {'ssl': context}


@_check_types.do
def open_connection(host: str, port: int, user: str, password: str, database: str,
                    autocommit: bool = False) -> pymysql.connections.Connection:
    """
    Open a connection to a MySQL server.

    The settings are used for everything that is not an argument.

    :param host: Server name or address.
    :type host: str

    :param port: Server port.
    :type port: int

    :param user: User name.
    :type user: str

    :param password: Password.
    :type password: str

    :param database: Schema to use.
    :type database: str

    :param autocommit: Whether every statement is committed by itself.
    :type autocommit: bool

    :returns: The open connection.
    :rtype: :class:`pymysql.connections.Connection`

    :raises pymysql.MySQLError: If the server cannot be reached or refuses the
        login.
    """

    return pymysql.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
        autocommit=autocommit,
        charset='utf8mb4',
        connect_timeout=Config.connection_timeout or 10,
        read_timeout=Config.read_timeout,
        write_timeout=Config.write_timeout,
        client_flag=Config.extra_client_flags,
        sql_mode=','.join(Config.sql_mode) or None,
        conv=_conversions(),
        **_tls_arguments()
    )
