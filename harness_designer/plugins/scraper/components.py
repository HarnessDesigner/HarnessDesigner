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
    """
    Base of the objects a provider is made of.

    * provider: The plugin the component belongs to, set when it is registered.
    """

    provider: _Union["_base.ScraperBase", None] = None

    @property
    def session(self) -> "_session.ProviderSession":
        """
        The provider's web session.

        :returns: The session.
        :rtype: :class:`~harness_designer.plugins.scraper.session.ProviderSession`
        """

        return self.provider.session


class PartSearch(Component):
    """
    Finds parts; a provider has one.
    """

    @_check_types.do
    def find(self, part_number: str) -> _data.PartData | None:
        """
        Return the part with exactly this number; subclasses implement this.

        :param part_number: The part number.
        :type part_number: str

        :returns: The part, or ``None`` when the site does not have it.
        :rtype: :class:`~harness_designer.plugins.scraper.data.PartData` | None

        :raises NotImplementedError: Unless overridden.
        """

        raise NotImplementedError

    @_check_types.do
    def related(self, data: _data.PartData) -> list[_data.AssociatedPart]:
        """
        Return the parts the site lists as related to a part.

        :param data: The part.
        :type data: :class:`~harness_designer.plugins.scraper.data.PartData`

        :returns: No parts, unless overridden.
        :rtype: list[:class:`~harness_designer.plugins.scraper.data.AssociatedPart`]
        """

        return []


class PartReader(Component):
    """
    Turns the site's record of a part into field values.

    There is one per part type the provider supports.

    * table: The catalog table, one of
             :data:`~harness_designer.plugins.scraper.data.PART_TABLES`.
    """

    #: the catalog table, one of :data:`~.data.PART_TABLES`
    table = ''

    @_check_types.do
    def read(self, record: dict) -> dict[str, Any]:
        """
        Return field values from a record; subclasses implement this.

        The keys are the parameter names of the table's ``add_<part>`` function.
        Leave out, or set to ``None``, what the record does not say.

        :param record: The provider's record, as in
                       :attr:`~harness_designer.plugins.scraper.data.PartData.record`.
        :type record: dict

        :returns: The field values.
        :rtype: dict[str, Any]

        :raises NotImplementedError: Unless overridden.
        """

        raise NotImplementedError


class DocumentSource(Component):
    """
    Finds the documents (drawings, data sheets, models) of a part.

    A provider may have several.
    """

    @_check_types.do
    def documents(self, part_number: str) -> list[_data.Document]:
        """
        Return the documents of a part; subclasses implement this.

        :param part_number: The part number.
        :type part_number: str

        :returns: The documents.
        :rtype: list[:class:`~harness_designer.plugins.scraper.data.Document`]

        :raises NotImplementedError: Unless overridden.
        """

        raise NotImplementedError
