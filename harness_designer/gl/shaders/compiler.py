# © 2025-2026 Kevin G. Schlosser

"""
Compilation of single GLSL shader stages.
"""

from OpenGL import GL

from ... import check_types as _check_types


@_check_types.do
def compile(source: str, shader_type: int) -> int:  # NOQA
    """
    Compile one GLSL shader stage.

    A GL context must be current. Linking is left to the caller.

    :param source: GLSL source code.
    :type source: str

    :param shader_type: GL stage constant, such as ``GL.GL_VERTEX_SHADER``.
    :type shader_type: int

    :returns: GL name of the compiled shader.
    :rtype: int

    :raises RuntimeError: The source does not compile; the message holds the
                          driver's info log.
    """

    shader = GL.glCreateShader(shader_type)
    GL.glShaderSource(shader, source)
    GL.glCompileShader(shader)

    if not GL.glGetShaderiv(shader, GL.GL_COMPILE_STATUS):
        error = GL.glGetShaderInfoLog(shader).decode()
        raise RuntimeError(f"Shader compilation failed: {error}")

    return shader
