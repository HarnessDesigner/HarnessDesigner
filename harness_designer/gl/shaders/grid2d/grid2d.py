# © 2025-2026 Kevin G. Schlosser

"""
Compiling of the 2D dot grid shader program from its GLSL files.
"""

import os
from OpenGL import GL

from .. import compiler as _compiler
from .... import check_types as _check_types


BASE_PATH = os.path.abspath(os.path.dirname(__file__))


@_check_types.do
def compile_program() -> int:
    """
    Compile and link the procedural 2D dot grid shader program.

    A GL context must be current.

    :returns: GL name of the linked program.
    :rtype: int

    :raises RuntimeError: A stage does not compile or the program does not link.
    """

    vertex = open(os.path.join(BASE_PATH, 'vertex.vert'), 'r', encoding='ascii').read()
    fragment = open(os.path.join(BASE_PATH, 'fragment.frag'), 'r', encoding='ascii').read()

    vertex_shader = _compiler.compile(vertex, GL.GL_VERTEX_SHADER)
    fragment_shader = _compiler.compile(fragment, GL.GL_FRAGMENT_SHADER)

    program = GL.glCreateProgram()
    GL.glAttachShader(program, vertex_shader)
    GL.glAttachShader(program, fragment_shader)
    GL.glLinkProgram(program)

    if not GL.glGetProgramiv(program, GL.GL_LINK_STATUS):
        error = GL.glGetProgramInfoLog(program).decode()
        raise RuntimeError(f"2D grid shader linking failed: {error}")

    GL.glDeleteShader(vertex_shader)
    GL.glDeleteShader(fragment_shader)

    return program
