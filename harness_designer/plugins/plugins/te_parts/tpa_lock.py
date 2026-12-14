# © 2025-2026 Kevin G. Schlosser

"""A TE record as a ``tpa_locks`` part."""

from typing import Any

from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper
from . import common as _common
from . import record as _record


@_check_types.do
def _read(record: _record.Record) -> dict[str, Any]:
    """
    Read the ``tpa_locks`` fields from a TE record.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: Field values by name; ``None`` where TE did not say.
    :rtype: dict[str, Any]
    """

    kind = record.first('Connector & Contact Retention Accessory Type')

    if kind == 'TPA (Terminal Position Assurance)':
        kind = 'TPA'

    return dict(
        **_common.identity(record),
        **_common.size(record),
        model3d=record.model3d,
        lock_type=kind,
        pins=_common.whole(record.number('Number of Positions')))


class TPALockReader(_scraper.PartReader):
    """
    Read TE records that belong in the ``tpa_locks`` table.
    """

    table = 'tpa_locks'

    @_check_types.do
    def read(self, record: dict) -> dict[str, Any]:
        """
        Read one record as a ``tpa_locks`` part.

        :param record: TE's raw product record.
        :type record: dict

        :returns: Field values by name.
        :rtype: dict[str, Any]
        """

        return _read(_record.Record(record))
