# © 2025-2026 Kevin G. Schlosser

"""
Row mixin for a part's image resource.
"""

from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from .. import image as _image
from .... import check_types as _check_types


class ImageMixin(BaseMixin):
    """
    Add the ``image_id`` column and the image it refers to.
    """

    _stored_image: DefaultStoredValueType | _image.Image = DefaultStoredValue

    @property
    @_check_types.do
    def image(self) -> _image.Image:
        """
        The image of the part, read once and cached.

        :returns: The ``images`` row wrapper for :attr:`image_id`.
        :rtype: :class:`~harness_designer.database.global_db.image.Image`
        """

        if self._stored_image is DefaultStoredValue:
            image_id = self._table.select('image_id', id=self._db_id)
            self._stored_image = _image.Image(self._table.db.images_table, image_id[0][0])

        return self._stored_image

    _stored_image_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def image_id(self) -> bytes:
        """
        Row id of the part's image.

        :returns: The stored id.
        :rtype: bytes
        """

        if self._stored_image_id is DefaultStoredValue:
            self._stored_image_id = self._table.select('image_id', id=self._db_id)[0][0]

        return self._stored_image_id

    @image_id.setter
    @_check_types.do
    def image_id(self, value: bytes) -> None:
        """
        Set the image id, write it to the database and notify the callbacks.

        :param value: Row id in ``images``.
        :type value: bytes
        """

        self._stored_image_id = value
        self._stored_image = DefaultStoredValue

        self._table.update(self._db_id, image_id=value)
        self._populate('image_id')


from .. import image as _image  # NOQA
