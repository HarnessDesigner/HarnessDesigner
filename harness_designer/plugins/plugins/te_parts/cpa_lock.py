# © 2025-2026 Kevin G. Schlosser

"""A TE record as a ``cpa_locks`` part."""

from typing import Any

from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper
from . import common as _common
from . import record as _record


@_check_types.do
def _read(record: _record.Record) -> dict[str, Any]:
    kind = record.first('Connector & Contact Retention Accessory Type')

    if kind == 'CPA (Connector Position Assurance)':
        kind = 'CPA'

    return dict(
        **_common.identity(record),
        **_common.size(record),
        model3d=record.model3d,
        type=kind,
        pins=_common.whole(record.number('Number of Positions')))


class CPALockReader(_scraper.PartReader):
    table = 'cpa_locks'

    @_check_types.do
    def read(self, record: dict) -> dict[str, Any]:
        return _read(_record.Record(record))
