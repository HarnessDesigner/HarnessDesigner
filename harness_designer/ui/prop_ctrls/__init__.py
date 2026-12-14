# © 2025-2026 Kevin G. Schlosser

"""
Property editor controls used by the object editor and database panels.

Importing the package imports every control module and re-exports the control
classes, :class:`~harness_designer.ui.prop_ctrls.category.Category` and
:class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent` under their own
names. The submodule aliases are deleted afterwards.
"""

from . import string_prop as _string_prop
from . import long_string_prop as _long_string_prop
from . import int_prop as _int_prop
from . import float_prop as _float_prop
from . import combobox_prop as _combobox_prop
from . import bool_prop as _bool_prop
from . import array_float_prop as _array_float_prop
from . import array_int_prop as _array_int_prop
from . import image_prop as _image_prop
from . import datasheet_cad_prop as _datasheet_cad_prop
from . import array_string_prop as _array_string_prop
from . import bitmap_combobox_prop as _bitmap_combobox_prop
from . import color_prop as _color_prop
from . import prop_base as _prop_base
from . import autocomplete_string_prop as _autocomplete_string_prop
from . import angle_prop as _angle_prop
from . import position_prop as _position_prop
from . import path_prop as _path_prop
from . import enum_prop as _enum_prop
from . import events as _events
from . import category as _category
from . import tri_state_checkbox_prop as _tri_state_checkbox_prop
from . import scale_prop as _scale_prop


EVT_PROPERTY_CHANGED = _events.EVT_PROPERTY_CHANGED
PropertyEvent = _events.PropertyEvent
Category = _category.Category
BoolProperty = _bool_prop.BoolProperty
ComboBoxProperty = _combobox_prop.ComboBoxProperty
FloatProperty = _float_prop.FloatProperty
IntProperty = _int_prop.IntProperty
LongStringProperty = _long_string_prop.LongStringProperty
StringProperty = _string_prop.StringProperty
ArrayFloatProperty = _array_float_prop.ArrayFloatProperty
ArrayIntProperty = _array_int_prop.ArrayIntProperty
ImageProperty = _image_prop.ImageProperty
DatasheetCADProperty = _datasheet_cad_prop.DatasheetCADProperty
ArrayStringProperty = _array_string_prop.ArrayStringProperty
BitmapComboBoxProperty = _bitmap_combobox_prop.BitmapComboBoxProperty
ColorProperty = _color_prop.ColorProperty
Property = _prop_base.Property
AutocompleteStringProperty = _autocomplete_string_prop.AutocompleteStringProperty
AngleProperty = _angle_prop.AngleProperty
PositionProperty = _position_prop.PositionProperty
PathProperty = _path_prop.PathProperty
EnumProperty = _enum_prop.EnumProperty
TriStateCheckboxProperty = _tri_state_checkbox_prop.TriStateCheckboxProperty
ScaleProperty = _scale_prop.ScaleProperty


del _string_prop
del _long_string_prop
del _int_prop
del _float_prop
del _combobox_prop
del _bool_prop
del _array_float_prop
del _array_int_prop
del _image_prop
del _datasheet_cad_prop
del _array_string_prop
del _bitmap_combobox_prop
del _color_prop
del _prop_base
del _autocomplete_string_prop
del _angle_prop
del _position_prop
del _path_prop
del _enum_prop
del _events
del _category
del _tri_state_checkbox_prop
del _scale_prop
