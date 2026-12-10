# © 2025-2026 Kevin G. Schlosser

"""
Application-level mixins; exports ``CallbackMixin``.
"""

from . import callback_mixin as _callback_mixin


CallbackMixin = _callback_mixin.CallbackMixin


del _callback_mixin
