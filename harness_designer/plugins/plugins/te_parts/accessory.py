# © 2025-2026 Kevin G. Schlosser

"""A TE record as an ``accessories`` part."""

from typing import Any

from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper
from . import common as _common
from . import record as _record


@_check_types.do
def _read(record: _record.Record) -> dict[str, Any]:
    """
    Read the ``accessories`` fields from a TE record.

    An accessory has no temperature columns, so those two fields are removed.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: Field values by name; ``None`` where TE did not say.
    :rtype: dict[str, Any]
    """

    values = dict(
        **_common.identity(record),
        **_common.size(record),
        material=record.first('Primary Product Material'),
        model3d=record.model3d)

    # an accessory has no temperature columns
    del values['min_temp']
    del values['max_temp']
    return values


class AccessoryReader(_scraper.PartReader):
    """
    Read TE records that belong in the ``accessories`` table.
    """

    table = 'accessories'

    @_check_types.do
    def read(self, record: dict) -> dict[str, Any]:
        """
        Read one record as an ``accessories`` part.

        :param record: TE's raw product record.
        :type record: dict

        :returns: Field values by name.
        :rtype: dict[str, Any]
        """

        return _read(_record.Record(record))
