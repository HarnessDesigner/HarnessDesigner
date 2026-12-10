# © 2025-2026 Kevin G. Schlosser

"""
3D editor add-placement handlers, one module per object type.

Each type's entry point is its own ``start_add`` classmethod, see
``objects.objects_3d.<type>.<Type>.start_add``. Every object type can be
placed in this view, unlike the schematic and peg board views, which support
only a subset (see those packages' docstrings).
"""
