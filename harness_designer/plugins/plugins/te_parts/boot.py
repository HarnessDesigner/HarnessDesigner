# © 2025-2026 Kevin G. Schlosser

"""A TE record as a ``boots`` part."""

from typing import Any

from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper
from . import common as _common
from . import record as _record


@_check_types.do
def _read(record: _record.Record) -> dict[str, Any]:
    span = record.span('Compatible Cable Diameter Range', 'Compatible Cable Diameter (Max)')

    if span is not None:
        min_dia, max_dia = span
    else:
        min_dia = None
        max_dia = None

    return dict(
        **_common.identity(record),
        **_common.size(record),
        model3d=record.model3d,
        material=record.first('Primary Product Material'),
        direction=_common.direction(record.first('Body Orientation')),
        min_dia=min_dia,
        max_dia=max_dia,
        protection=record.first('Resistance Protection'))


class BootReader(_scraper.PartReader):
    table = 'boots'

    @_check_types.do
    def read(self, record: dict) -> dict[str, Any]:
        return _read(_record.Record(record))
