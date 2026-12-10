# © 2025-2026 Kevin G. Schlosser

"""
Schema of the global ``ip_fluids`` table.

One of the tables an IP (ingress protection) rating is made of: it holds the
fluid ingress ratings, which ``ip_ratings`` rows refer to.
"""

from typing import TYPE_CHECKING

import os

from .. import db_connectors as _con
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
    from ..db_connectors import base as _connector_base


BASE_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))


@_check_types.do
def add_records(con: "_connector_base.ConnectorBase",  # NOQA
                splash: "_splash_screen.Splash", _: str | None = None) -> None:  # NOQA

    """
    Refuse to seed the ``ip_fluids`` table.

    The application does not seed the ``ip_fluids`` table any more, so this
    always raises. None of the arguments are used.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param splash: Splash screen. Not used.
    :type splash: :class:`~harness_designer.splash_screen.Splash`

    :param _: Not used.
    :type _: str | None

    :raises NotImplementedError: Always.
    """

    raise NotImplementedError


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'ip_fluids',
    id_field,
    _con.TextField('name', is_unique=True, no_null=True),
    _con.TextField('short_desc', no_null=True),
    _con.TextField('description', no_null=True)
)
