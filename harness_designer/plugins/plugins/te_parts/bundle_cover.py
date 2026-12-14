# © 2025-2026 Kevin G. Schlosser

"""A TE record as a ``bundle_covers`` part (heat shrink and other wire covering)."""

from typing import Any

from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper
from . import common as _common
from . import record as _record


@_check_types.do
def _read(record: _record.Record) -> dict[str, Any]:
    """
    Read the ``bundle_covers`` fields from a TE record.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: Field values by name, diameters in mm and weight in g; ``None``
              where TE did not say.
    :rtype: dict[str, Any]
    """

    return dict(
        **_common.identity(record),
        material=record.first('Primary Product Material'),
        shrink_temp=_common.whole(record.number('Recovery Temperature')),
        rigidity=record.first('Flexibility'),
        shrink_ratio=record.first('Shrink Ratio'),
        wall=record.first('Wall Type'),
        min_dia=record.number('Recovered Inside Diameter (Max)', to='mm'),
        max_dia=record.number('Expanded Inside Diameter (Min)', to='mm'),
        weight=record.number('Product Weight', to='g'))


class BundleCoverReader(_scraper.PartReader):
    """
    Read TE records that belong in the ``bundle_covers`` table.
    """

    table = 'bundle_covers'

    @_check_types.do
    def read(self, record: dict) -> dict[str, Any]:
        """
        Read one record as a ``bundle_covers`` part.

        :param record: TE's raw product record.
        :type record: dict

        :returns: Field values by name.
        :rtype: dict[str, Any]
        """

        return _read(_record.Record(record))
