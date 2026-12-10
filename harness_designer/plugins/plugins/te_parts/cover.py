# © 2025-2026 Kevin G. Schlosser

"""A TE record as a ``covers`` part."""

from typing import Any

from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper
from . import common as _common
from . import record as _record


@_check_types.do
def _read(record: _record.Record) -> dict[str, Any]:
    return dict(
        **_common.identity(record),
        **_common.size(record),
        model3d=record.model3d,
        direction=_common.direction(record.first('Cable Exit Angle', 'Body Orientation')),
        pins=_common.whole(record.number('Number of Positions')))


class CoverReader(_scraper.PartReader):
    table = 'covers'

    @_check_types.do
    def read(self, record: dict) -> dict[str, Any]:
        return _read(_record.Record(record))
