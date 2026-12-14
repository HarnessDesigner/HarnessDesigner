# © 2025-2026 Kevin G. Schlosser

"""A TE record as a ``seals`` part."""

from typing import Any

from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper
from . import common as _common
from . import record as _record


@_check_types.do
def _read(record: _record.Record) -> dict[str, Any]:
    """
    Read the ``seals`` fields from a TE record.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: Field values by name, diameters in mm; ``None`` where TE did not
              say.
    :rtype: dict[str, Any]
    """

    insulation = record.span('Compatible Insulation Diameter Range')

    if insulation is not None:
        inside = insulation[0]
    else:
        inside = None

    if record.yes('Contains Lubricant'):
        lubricant = 'Yes'
    else:
        lubricant = None

    return dict(
        **_common.identity(record),
        **_common.size(record),
        **_common.wire_size_range(record),
        model3d=record.model3d,
        type=_common.seal_type(record.first('Connector Seal & Plug Type')),
        hardness=_common.whole(record.number('Shore A Hardness', 'Shore A Hardness Range')),
        lubricant=lubricant,
        o_dia=record.number('Cavity Diameter', to='mm'),
        i_dia=inside)


class SealReader(_scraper.PartReader):
    """
    Read TE records that belong in the ``seals`` table.
    """

    table = 'seals'

    @_check_types.do
    def read(self, record: dict) -> dict[str, Any]:
        """
        Read one record as a ``seals`` part.

        :param record: TE's raw product record.
        :type record: dict

        :returns: Field values by name.
        :rtype: dict[str, Any]
        """

        return _read(_record.Record(record))
