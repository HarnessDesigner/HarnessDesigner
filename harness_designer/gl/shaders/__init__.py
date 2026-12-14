# © 2025-2026 Kevin G. Schlosser

"""
GL shader programs.

Exposes :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`,
the full set of compiled programs of one canvas.
"""

from . import shader_program as _shader_program


ShaderProgram = _shader_program.ShaderProgram


del _shader_program
