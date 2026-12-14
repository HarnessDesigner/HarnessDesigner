# © 2025-2026 Kevin G. Schlosser

"""
Edge and normal rendering shader program.
"""

from . import edges as _edges

compile_program = _edges.compile_program

del _edges
