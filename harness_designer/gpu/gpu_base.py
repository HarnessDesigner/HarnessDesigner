# © 2025-2026 Kevin G. Schlosser

"""Shared attribute-value holder for :mod:`harness_designer.gpu`."""
from .. import check_types as _check_types


class GPUAttribute:
    """
    A labeled GPU attribute value for display.

    Public attributes:

    * label: Prefix used when rendering the attribute as text.
    * value: The value, ``'Unknown'`` until detection fills it in.
    """

    @_check_types.do
    def __init__(self, label: str):
        """
        Create the attribute with a display label and an unknown value.

        :param label: Prefix used when the value is converted to text.
        :type label: str
        """

        self.label = label
        self.value = 'Unknown'

    @_check_types.do
    def __str__(self) -> str:
        """
        Get the label followed by the current value.

        :returns: Human readable label and value text.
        :rtype: str
        """

        return self.label + str(self.value)
