# © 2025-2026 Kevin G. Schlosser

# TODO: this is the intended home for database administration/maintenance
#  tools. Needed:
#  - Purge orphaned resource files (images, datasheets, cads, models, etc.)
#    left behind on disk when a part that referenced them is deleted from
#    the database.
#  - Purge orphaned rows from the 3 points tables (points2d, points3d,
#    points_pegboard) once nothing references them any more.

"""Utility helpers for database identifier parsing and file maintenance."""

from typing import TYPE_CHECKING

import os

from .. import utils as _utils
from .. import logger as _logger
from .. import check_types as _check_types


if TYPE_CHECKING:
    from . import global_db as _global_db


get_appdata = _utils.get_appdata


@_check_types.do
def _sep_cavity_id(id_: str) -> str:
    """
    Split a cavity identifier into its two parts.

    An identifier starting with a digit is split into ``(number, letters)``,
    otherwise into ``(letters, number)``. It must contain both.

    :param id_: Cavity identifier such as ``'12A'`` or ``'A12'``.
    :type id_:  str

    :returns: The two parts, in the order they appear.
    :rtype: tuple[str, str]
    """

    res = ''

    if id_[0].isdigit():
        while not id_[-1].isdigit():
            res = id_[-1] + res
            id_ = id_[:-1]
        result = (id_, res)
    else:
        while not id_[0].isdigit():
            res += id_[0]
            id_ = id_[1:]
        result = (res, id_)

    return result


@_check_types.do
def enumerate_alpha(start: str, stop: str) -> list[str]:
    """
    List the characters from one to another, inclusive.

    :param start: First character.
    :type start:  str

    :param stop: Last character.
    :type stop:  str

    :returns: The characters in between, both ends included.
    :rtype: list[str]
    """

    res = []

    for i in range(ord(start), ord(stop) + 1):
        res.append(chr(i))

    return res


@_check_types.do
def _enumerate_int(start: int | str, stop: int | str) -> list[str]:

    """
    List the numbers from one to another, inclusive, as strings.

    :param start: First number.
    :type start:  int | str

    :param stop: Last number.
    :type stop:  int | str

    :returns: The numbers as strings.
    :rtype: list[str]
    """

    res = []

    for i in range(int(start), int(stop) + 1):
        res.append(str(i))

    return res


@_check_types.do
def _enumerate_ids(start: str, stop: str) -> list[str]:

    """
    Expand a cavity identifier range.

    Plain numbers and single letters count up. A mixed identifier such as ``A1``
    or ``1A`` gives every combination of the two parts' ranges, the first part
    changing slowest.

    :param start: First identifier; it decides which kind of range this is.
    :type start:  str

    :param stop: Last identifier.
    :type stop:  str

    :returns: The identifiers.
    :rtype: list[str]
    """

    for char in '1234567890':
        if char in start:
            has_numbers = True
            break
    else:
        has_numbers = False

    res = []

    if start.isdigit():
        res.extend(_enumerate_int(start, stop))

    elif has_numbers:
        start_prefix, start_suffix = _sep_cavity_id(start)
        stop_prefix, stop_suffix = _sep_cavity_id(stop)

        if start_prefix.isdigit():
            for prefix in _enumerate_int(start_prefix, stop_prefix):
                for suffix in enumerate_alpha(start_suffix, stop_suffix):
                    res.append(f'{prefix}{suffix}')
        else:
            res = []
            for prefix in enumerate_alpha(start_prefix, stop_prefix):
                for suffix in _enumerate_int(start_suffix, stop_suffix):
                    res.append(f'{prefix}{suffix}')
    else:
        res.extend(enumerate_alpha(start, stop))

    return res


@_check_types.do
def get_cavity_ids(str_cav: str) -> list[str]:
    """
    Expand a cavity identifier specification such as ``'1-4, A1-B2, X'``.

    :param str_cav: Comma separated identifiers and ``start-stop`` ranges.
    :type str_cav:  str

    :returns: Every identifier, in the order given.
    :rtype: list[str]
    """

    in_ids = [item.strip() for item in str_cav.split(',')]
    out_ids = []

    for id_ in in_ids:
        if '-' in id_:
            start_id, stop_id = [item.strip() for item in id_.split('-')]
            out_ids.extend(_enumerate_ids(start_id, stop_id))
        else:
            out_ids.append(id_)

    return out_ids


@_check_types.do
def purge_stale_files(db: "_global_db.GLBTables") -> None:
    """
    Delete resource files that no database row refers to.

    This covers the images, datasheets, cads and 3D models; the folders come from
    the settings table. Files that cannot be deleted are logged.

    :param db: The global tables, used for the connector and the settings.
    :type db:  :class:`~harness_designer.database.global_db.GLBTables`
    """

    con = db.connector

    @_check_types.do
    def _get_files_to_prune(table: str, path: str) -> list[str]:
        """
        Return file names on disk that no row of a table refers to.

        :param table: Resource table name.
        :type table:  str

        :param path: Folder of the table's files.
        :type path:  str

        :returns: The unreferenced names.
        :rtype: list[str]
        """

        alias = table[:-1]
        con.execute(f'SELECT {alias}.uuid, ft.extension FROM {table} {alias} JOIN file_types ft ON {alias}.file_type_id=ft.id;')
        rows = con.fetchall()
        files_db = set([row[0] + '.' + row[1] for row in rows])
        files = set(list(os.listdir(image_path)))
        return list(files.difference(files_db))

    @_check_types.do
    def _remove_files(files: list[str], path: str) -> None:
        """
        Delete files, logging any failure.

        :param files: File names inside *path*.
        :type files:  list[str]

        :param path: Folder holding the files.
        :type path:  str
        """

        for file in files:
            file = os.path.join(path, file)
            try:
                os.remove(file)
            except Exception as err:  # NOQA
                _logger.traceback(err, 'PRUNING ERROR')

    image_path = db.settings_table['image_path']
    datasheet_path = db.settings_table['datasheet_path']
    cad_path = db.settings_table['cad_path']
    model_path = db.settings_table['model_path']

    image_diff = _get_files_to_prune('images', image_path)
    _logger.info(f'purging {len(image_diff)} image files from {image_path}...')
    _remove_files(image_diff, image_path)

    datasheet_diff = _get_files_to_prune('datasheets', datasheet_path)
    _logger.info(f'purging {len(datasheet_diff)} datasheet files from {datasheet_path}...')
    _remove_files(datasheet_diff, datasheet_path)

    cad_diff = _get_files_to_prune('cads', cad_path)
    _logger.info(f'purging {len(cad_diff)} cad files from {cad_path}...')
    _remove_files(cad_diff, cad_path)

    model_diff = _get_files_to_prune('models3d', model_path)
    _logger.info(f'purging {len(model_diff)} model files from {model_path}...')
    _remove_files(model_diff, model_path)
