# © 2025-2026 Kevin G. Schlosser

"""A TE record as an ``accessories`` part."""

from typing import Any

from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper
from . import common as _common
from . import record as _record


@_check_types.do
def _read(record: _record.Record) -> dict[str, Any]:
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
    table = 'accessories'

    @_check_types.do
    def read(self, record: dict) -> dict[str, Any]:
        return _read(_record.Record(record))
