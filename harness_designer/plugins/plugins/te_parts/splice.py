# © 2025-2026 Kevin G. Schlosser

"""A TE record as a ``splices`` part."""

from typing import Any

from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper
from . import common as _common
from . import record as _record


_TYPES = {
    'Butt Splice': 'Butt', 'Pigtail Splice': 'Pigtail', 'Parallel Splice': 'Parallel', 'Thru Splice': 'Thru',
    'Closed End Splice': 'Closed End', 'Tap Splice': 'Tap', 'Cable Splice': 'Cable', 'SolderSleeve': 'Solder Sleeve',
    'Splice': 'Butt', 'Sleeve': 'Butt', 'Branch Connector': 'Tap'
}


@_check_types.do
def _read(record: _record.Record) -> dict[str, Any]:
    """
    Read the ``splices`` fields from a TE record.

    A solder sleeve slides over the cable at its expanded inside diameter and
    shrinks to the recovered one, so those two give its diameter range.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: Field values by name, lengths in mm and weight in g; ``None``
              where TE did not say.
    :rtype: dict[str, Any]
    """

    kind = record.first('Splice Type', 'Interconnect Device Splice Type', 'Joints & Splice Product Type',
                        'Compression Connector Product Type')
    name = _TYPES.get(kind or '')

    if name is None:
        if record.category == 'Wedge Connectors' or 'branch' in (kind or '').lower():
            name = 'Tap'
        elif record.category == 'Joints & Splices':
            name = 'Cable'

    span = record.span('Compatible Insulation Diameter Range')

    if name == 'Solder Sleeve':
        # a solder sleeve slides over the cable at its expanded inside diameter and shrinks to the recovered one
        recovered = record.number('Recovered Inside Diameter (Max)', to='mm')
        expanded = record.number('Expanded Inside Diameter (Min)', to='mm')

        if recovered and expanded:
            span = (min(recovered, expanded), max(recovered, expanded))

        if (record.first('Pre-Installed Lead') or '').lower() == 'yes':
            name = 'Solder Sleeve w/Pigtail'

    if span is not None:
        min_dia, max_dia = span
    else:
        min_dia = None
        max_dia = None

    return dict(
        **_common.identity(record),
        **_common.wire_size_range(record),
        length=record.number('Product Length', to='mm'),
        weight=record.number('Terminal & Contact Weight', 'Product Weight', to='g'),
        model3d=record.model3d,
        material=record.first('Contact Base Material'),
        plating=_common.plating(record.first('Terminal Plating Material')),
        type=name,
        min_dia=min_dia,
        max_dia=max_dia)


class SpliceReader(_scraper.PartReader):
    """
    Read TE records that belong in the ``splices`` table.
    """

    table = 'splices'

    @_check_types.do
    def read(self, record: dict) -> dict[str, Any]:
        """
        Read one record as a ``splices`` part.

        :param record: TE's raw product record.
        :type record: dict

        :returns: Field values by name.
        :rtype: dict[str, Any]
        """

        return _read(_record.Record(record))
