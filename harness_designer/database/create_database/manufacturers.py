# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``manufacturers`` table.

Also holds the name clean up that is applied to a manufacturer, family and
series before a part is stored, so that the same maker is not entered under
several spellings.
"""

from typing import TYPE_CHECKING

import json
import os

from .. import db_connectors as _con
from ... import logger as _logger
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
    from ..db_connectors import base as _connector_base


# other spellings of a manufacturer's name, lowercase -> the name it is stored under (mirrors the database builder)
_MFG_ALIASES = {'te': 'TE Connectivity', 'raychem': 'Raychem'}


@_check_types.do
def normalize_mfg_name(mfg_name: str | None) -> str | None:
    """
    Return the name a manufacturer is stored under.

    :param mfg_name: A manufacturer name as it was given.
    :type mfg_name: str | None

    :returns: The stored name for a known other spelling, otherwise ``mfg_name``
              unchanged.
    :rtype: str | None
    """

    if not mfg_name:
        return mfg_name

    return _MFG_ALIASES.get(mfg_name.strip().lower(), mfg_name)


@_check_types.do
def inspect_mfg_fam_series(
    mfg_name: str,
    family_name: str | None,
    series_name: str | None
) -> tuple[str, str | None, str | None]:

    """
    Clean up a manufacturer, family and series name before storing.

    A manufacturer name repeated at the start of the family, and a family name
    repeated at the start of the series, are cut off. Anything made by Raychem
    is filed under the manufacturer "Raychem" with a family that starts with
    "Raychem"; when the old family is not already a Raychem one and the series
    is empty, the old family becomes the series. Finally the manufacturer is run
    through :func:`normalize_mfg_name` and all three are stripped.

    :param mfg_name: Manufacturer name.
    :type mfg_name: str

    :param family_name: Product family, or ``None``.
    :type family_name: str | None

    :param series_name: Product series, or ``None``.
    :type series_name: str | None

    :returns: The manufacturer, family and series names; an empty family or
              series is returned as ``None``.
    :rtype: tuple[str, str | None, str | None]
    """

    if family_name is None:
        family_name = ''
    if series_name is None:
        series_name = ''

    if family_name.lower().startswith(mfg_name.lower()):
        family_name = family_name[len(mfg_name):]

    if series_name.lower().startswith(family_name.lower()):
        series_name = series_name[len(family_name):]

    if mfg_name.strip().lower() == 'raychem' or family_name.strip().lower().startswith('raychem'):
        if not family_name.strip():
            family_name = 'Raychem'
        elif family_name.strip().lower().startswith('raychem'):
            pass
        elif not series_name.strip():
            series_name = family_name.strip()
            family_name = 'Raychem'
        else:
            family_name = 'Raychem ' + family_name.strip()

        mfg_name = 'Raychem'

    mfg_name = normalize_mfg_name(mfg_name.strip())
    family_name = family_name.strip()
    series_name = series_name.strip()

    if not family_name:
        family_name = None

    if not series_name:
        series_name = None

    return mfg_name, family_name, series_name


@_check_types.do
def add_records(con: "_connector_base.ConnectorBase",  # NOQA
                splash: "_splash_screen.Splash", data_path: str) -> None:  # NOQA

    """
    Refuse to seed the ``manufacturers`` table.

    The application does not seed the ``manufacturers`` table any more, so this
    always raises. None of the arguments are used.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param splash: Splash screen. Not used.
    :type splash: :class:`~harness_designer.splash_screen.Splash`

    :param data_path: Folder of the seed data. Not used.
    :type data_path: str

    :raises NotImplementedError: Always.
    """

    raise NotImplementedError


@_check_types.do
def add_manufacturer(con: "_connector_base.ConnectorBase", name: str,
                     description: str = '', address: str = '',
                     contact_person: str = '', phone: str = '', ext: str = '',
                     email: str = '', website: str = '', id: int | None = None,  # NOQA
                     commit: bool = True) -> bytes:

    """
    Insert one manufacturer into the ``manufacturers`` table.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Manufacturer name, unique within the table.
    :type name: str

    :param description: Description of the manufacturer.
    :type description: str

    :param address: Postal address.
    :type address: str

    :param contact_person: Name of the contact.
    :type contact_person: str

    :param phone: Phone number.
    :type phone: str

    :param ext: Phone extension.
    :type ext: str

    :param email: E-mail address.
    :type email: str

    :param website: Web site address.
    :type website: str

    :param id: ``None`` generates a new row id. Any other value (the catalog
               JSON uses ``0``) stores the nil UUID, the "none" row that
               unassigned foreign keys default to.
    :type id: int | None

    :param commit: Whether to commit the insert.
    :type commit: bool

    :returns: A value only when ``commit`` is true; ``None`` otherwise.
    :rtype: bytes
    """

    if id is None:
        id_bytes = _id_generator.generate_global_row_id(con).bytes
    else:
        id_bytes = _id_generator.NIL_UUID.bytes

    con.execute(
        'INSERT INTO manufacturers (id, name, description, address, '
        'contact_person, phone, ext, email, website) '
        'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);',
        (id_bytes, name, description, address,
         contact_person, phone, ext, email, website)
        )

    _logger.database(f'manufacturer added "{name}"')

    if commit:
        con.commit()
        return id


@_check_types.do
def get_mfg_id(con: "_connector_base.ConnectorBase", name: str) -> bytes:
    """
    Return the row id of a manufacturer, adding the row when it is missing.

    The name is first mapped with :func:`normalize_mfg_name`. A new row is
    committed.

    An empty name returns the nil id without touching the database.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Manufacturer name.
    :type name: str | None

    :returns: The 16 byte id of the manufacturer row.
    :rtype: bytes
    """

    if not name:
        return _id_generator.NIL_UUID.bytes

    stored_name = normalize_mfg_name(name)

    con.execute('SELECT id FROM manufacturers WHERE name=?;',
                (stored_name,))

    res = con.fetchall()

    if not res:
        _logger.database(f'adding manufacturer ("{stored_name}", "", "", "", "")')
        db_id = _id_generator.generate_global_row_id(con).bytes
        con.execute('INSERT INTO manufacturers (id, name, phone, '
                    'address, email, website) '
                    'VALUES (?, ?, ?, ?, ?, ?);',
                    (db_id, stored_name, '', '', '', ''))

        con.commit()
        _logger.database(f'manufacturer added "{stored_name}" = {db_id}')

        return db_id

    else:
        return res[0][0]


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'manufacturers',
    id_field,
    _con.TextField('name', is_unique=True, no_null=True),
    _con.TextField('description', default='""', no_null=True),
    _con.TextField('address', default='""', no_null=True),
    _con.TextField('contact_person', default='""', no_null=True),
    _con.TextField('phone', default='""', no_null=True),
    _con.TextField('ext', default='""', no_null=True),
    _con.TextField('email', default='""', no_null=True),
    _con.TextField('website', default='""', no_null=True)
)
