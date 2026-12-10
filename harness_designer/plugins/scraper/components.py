# © 2025-2026 Kevin G. Schlosser

"""The parts of a provider. A plugin subclasses the ones its site supports and registers an instance of each with
:meth:`~.base.ScraperBase.register`.

``self.provider`` is the plugin the component belongs to and ``self.session``
its :class:`~.session.ProviderSession`; both are usable from registration on.
The methods are called on a worker thread: they must not touch the UI.
"""

from typing import TYPE_CHECKING, Any, Union as _Union

from ... import check_types as _check_types
from . import data as _data


if TYPE_CHECKING:
    from . import base as _base
    from . import session as _session


class Component:
    provider: _Union["_base.ScraperBase", None] = None

    @property
    def session(self) -> "_session.ProviderSession":
        return self.provider.session


class PartSearch(Component):
    """Finds parts. A provider has one."""

    @_check_types.do
    def find(self, part_number: str) -> _data.PartData | None:
        """The part with exactly this number, ``None`` when the site does not have it."""
        raise NotImplementedError

    @_check_types.do
    def related(self, data: _data.PartData) -> list[_data.AssociatedPart]:
        """The parts the site lists as related to this one."""
        return []


class PartReader(Component):
    """Turns the site's record of a part into field values. One per part type the provider supports."""

    #: the catalog table, one of :data:`~.data.PART_TABLES`
    table = ''

    @_check_types.do
    def read(self, record: dict) -> dict[str, Any]:
        """
        Field values from ``record`` (:attr:`~.data.PartData.record`), keyed by
        the parameter names of the table's ``add_<part>`` function. Leave out,
        or set to ``None``, what the record does not say.
        """
        raise NotImplementedError


class DocumentSource(Component):
    """Finds the documents (drawings, datasheets, models) of a part. A provider may have several."""

    @_check_types.do
    def documents(self, part_number: str) -> list[_data.Document]:
        raise NotImplementedError
