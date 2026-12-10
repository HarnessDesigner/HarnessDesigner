# © 2025-2026 Kevin G. Schlosser

"""One TE product record, with safe access to its features.

TE repeats a feature in ``primaryFeatures`` and again inside a
``featureGroups`` entry, one label can be several features (``Wire Size`` in
mm², AWG and CMA), any feature can be missing, and the unit is on the feature,
not the value. So nothing here assumes a field exists, and numbers are
converted to mm and g.

The same reading lives in the ``harness_designer_database`` repository
(``scrapers/te/te_product.py``), which builds the catalog.
"""

import re

from harness_designer import check_types as _check_types


_SITE = 'https://www.te.com'

NUMBER = re.compile(r'[-+]?\d*\.?\d+')
# "-65 – 150", "6 — 12"
_RANGE = re.compile(r'^\s*([-+]?\d*\.?\d+)\s*[–—]\s*([-+]?\d*\.?\d+)\s*$')

_TO_MM = {'mm': 1.0, 'cm': 10.0, 'm': 1000.0, 'in': 25.4, 'ft': 304.8, 'mil': 0.0254, 'um': 0.001, 'µm': 0.001}
_TO_G = {'g': 1.0, 'kg': 1000.0, 'mg': 0.001, 'oz': 28.3495, 'lb': 453.592}


class Record:

    @_check_types.do
    def __init__(self, raw: dict):
        self.raw = raw
        self._features: dict[str, list[tuple[str | None, list[str]]]] = {}
        seen: dict[tuple, int] = {}

        features = list(raw.get('primaryFeatures') or [])

        for group in raw.get('featureGroups') or []:
            features.extend(group.get('features') or [])

        for feature in features:
            label = feature.get('label')

            if not label:
                continue

            values = [str(v.get('value')).strip() for v in feature.get('primaryValues') or []
                      if v.get('value') is not None]
            values = [v for v in values if v]
            unit = (feature.get('primaryUnit') or {}).get('code')
            key = (feature.get('code'), label)

            if key in seen:
                # the same feature again: keep the first copy that has values
                position = seen[key]
                known_unit, known_values = self._features[label][position]

                if not known_values and values:
                    self._features[label][position] = (known_unit or unit, values)
                elif known_unit is None and unit:
                    self._features[label][position] = (unit, known_values)

                continue

            seen[key] = len(self._features.setdefault(label, []))
            self._features[label].append((unit, values))

    @property
    def has_features(self) -> bool:
        return bool(self._features)

    @property
    def tcpn(self) -> str:
        return str(self.raw.get('tcpn') or self.raw.get('id') or self.raw.get('marketingPartNumNormalized') or '')

    @property
    def part_number(self) -> str:
        return str(self.raw.get('marketingPartNumNormalized') or self.raw.get('tcpn') or '').strip()

    @property
    def description(self) -> str:
        return str(self.raw.get('friendlyDescription') or self.raw.get('description') or '').strip()

    @property
    def brand(self) -> str | None:
        return self.raw.get('brand')

    @property
    def part_type(self) -> str:
        """``regular``, ``derived`` or ``model`` (a family page, not a part)."""
        return str(self.raw.get('partType') or '')

    @property
    def category(self) -> str:
        return str(self.raw.get('parentCategory') or '')

    @property
    def family(self) -> str | None:
        trail = (self.raw.get('productFamily') or {}).get('crumbTrailItems') or []

        if not trail:
            return None

        return trail[0].get('name')

    @property
    def series(self) -> str | None:
        trail = (self.raw.get('seriesTrail') or {}).get('crumbTrailItems') or []

        if not trail:
            return None

        return trail[0].get('name')

    @property
    def image(self) -> str | None:
        for key in ('images', 'primaryImages'):
            for image in self.raw.get(key) or []:
                url = image.get('imageUrl')

                if not url and image.get('path') and image.get('imageName'):
                    url = image['path'] + image['imageName']

                if url:
                    return self._absolute(url)

        return None

    @staticmethod
    @_check_types.do
    def _absolute(url: str) -> str:
        if url.startswith('/'):
            return _SITE + url

        return url

    @_check_types.do
    def _document(self, kinds: list[tuple[str, tuple[str, ...] | None]]) -> str | None:
        """The first document of the first kind that exists; a kind is (type, formats or ``None`` for any)."""
        documents = self.raw.get('documents') or []

        for doc_type, formats in kinds:
            for doc in documents:
                if doc.get('type') != doc_type or not doc.get('url'):
                    continue

                if formats is None or str(doc.get('format') or '') in formats:
                    return self._absolute(doc['url'])

        return None

    @property
    def model3d(self) -> str | None:
        return self._document([('Customer View Model', ('3d_stp.zip',)), ('Customer View Model', ('3d_igs.zip',))])

    @property
    def cad(self) -> str | None:
        return self._document([('Customer Drawing', ('pdf',))])

    @property
    def datasheet(self) -> str | None:
        return self._document([('Data Sheet', ('pdf',)), ('Specification Or Standard', ('pdf',))])

    @_check_types.do
    def values(self, label: str, unit: str | None = None) -> list[str]:
        """Every value of the first feature with this label that has any.

        ``unit`` picks one of several features that share a label.
        """
        for known_unit, values in self._features.get(label, []):
            if values and (unit is None or known_unit == unit):
                return values

        return []

    @_check_types.do
    def first(self, *labels: str) -> str | None:
        """The first value of the first of ``labels`` that the part has."""
        for label in labels:
            values = self.values(label)

            if values:
                return values[0]

        return None

    @_check_types.do
    def unit(self, label: str) -> str | None:
        for unit, values in self._features.get(label, []):
            if values:
                return unit

        return None

    @_check_types.do
    def number(self, *labels: str, to: str | None = None) -> float | None:
        """The first number of the first of ``labels`` the part has; ``to`` (``'mm'`` / ``'g'``) converts the unit."""
        for label in labels:
            value = self.first(label)

            if value is None:
                continue

            match = NUMBER.search(value)

            if match is None:
                continue

            number = float(match.group())

            if to == 'mm':
                number *= _TO_MM.get((self.unit(label) or '').lower(), 1.0)
            elif to == 'g':
                number *= _TO_G.get((self.unit(label) or '').lower(), 1.0)

            return round(number, 4)

        return None

    @_check_types.do
    def numbers(self, label: str, unit: str | None = None) -> list[float]:
        """The first number of every value of the feature."""
        found = []

        for value in self.values(label, unit):
            match = NUMBER.search(value)

            if match:
                found.append(float(match.group()))

        return found

    @_check_types.do
    def span(self, *labels: str) -> tuple[float, float] | None:
        """``(min, max)`` of a value written ``"6 – 12"``; a single number is both ends."""
        for label in labels:
            value = self.first(label)

            if value is None:
                continue

            match = _RANGE.match(value)

            if match:
                low, high = float(match.group(1)), float(match.group(2))
                return min(low, high), max(low, high)

            match = NUMBER.search(value)

            if match:
                return float(match.group()), float(match.group())

        return None

    @_check_types.do
    def yes(self, label: str) -> bool | None:
        """``True`` for Yes / With, ``False`` for No / Without, ``None`` when the part has no such feature."""
        value = self.first(label)

        if value is None:
            return None

        return value.strip().lower() in ('yes', 'with', 'true')
