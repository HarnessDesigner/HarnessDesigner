# © 2025-2026 Kevin G. Schlosser

"""
Typed wrappers around the application's GL shader programs.

:class:`Program` handles making a program current; each subclass compiles one
program, looks up its uniform locations once and exposes the uniforms as
write-only properties.
"""

import types
import numpy as np
from OpenGL import GL

from . import box as _box
from . import edges as _edges
from . import faces as _faces
from . import floor as _floor
from . import grid2d as _grid2d
from . import ink as _ink
from . import texture as _texture
from . import vertices as _vertices
from ... import check_types as _check_types


class Program:
    """
    Reference counted ``with`` block wrapper around ``glUseProgram``.

    Nested ``with`` blocks on the same instance bind the program once and unbind
    it when the outermost block ends.

    Public attributes:

    * has_normal_mode: The program has a ``normal_mode`` uniform.
    * has_emissive_rim_power: The program has the emissive rim uniforms.
    """

    has_normal_mode: bool = False
    has_emissive_rim_power: bool = False

    @_check_types.do
    def __init__(self, program: int):
        """
        Wrap an already linked GL program.

        :param program: GL name of the linked program.
        :type program: int
        """

        self._program = program
        self._ref_count = 0
        # what was last sent for the uniforms that skip a repeat, by uniform name
        self._sent = {}

    @_check_types.do
    def forget_sent(self) -> None:
        """
        Forget what was last sent, so the next value of each uniform goes to the card again.

        A uniform keeps its value in the program object, so a setter skips a value the
        program already holds. A canvas calls this at the start of each frame.
        """

        self._sent.clear()

    @_check_types.do
    def __enter__(self) -> None:
        """
        Make the program current, unless an outer block already did.
        """

        # glUseProgram is called BEFORE the ref count is bumped (2026-10-27
        # fix): if it raises (e.g. the GL context invalidated this program
        # object out from under us), __enter__ itself raises, which means
        # Python never calls the matching __exit__ -- incrementing first
        # left _ref_count permanently stuck off-by-one in that case, which
        # then suppressed every future glUseProgram call for this program
        # for the rest of the run (an unbroken cascade of GL_INVALID_
        # OPERATION on every uniform set afterward, confirmed from a real
        # crash log). Leaving the count untouched on failure lets the very
        # next frame's __enter__ retry instead of wedging forever.
        if self._ref_count == 0:
            GL.glUseProgram(self._program)
        self._ref_count += 1

    @_check_types.do
    def __exit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: types.TracebackType | None) -> None:
        """
        Unbind the program when the outermost ``with`` block ends.

        :param exc_type: Class of the exception leaving the block, if any.
        :type exc_type: type[BaseException] | None

        :param exc_val: The exception leaving the block, if any.
        :type exc_val: BaseException | None

        :param exc_tb: Traceback of that exception, if any.
        :type exc_tb: :class:`types.TracebackType` | None
        """

        self._ref_count -= 1
        if self._ref_count == 0:
            GL.glUseProgram(0)


class FacesProgram(Program):
    """
    Program that draws object faces with lighting.

    Besides the object transform and material it carries the scene light, the
    camera-mounted headlight, the floor reflection and the batched twisted
    conductor uniforms.
    """

    has_normal_mode: bool = True
    has_emissive_rim_power: bool = True

    @_check_types.do
    def __init__(self):
        """
        Compile the program and look up its uniform locations.

        A GL context must be current.

        :raises RuntimeError: A shader does not compile or the program does not link.
        """

        program = _faces.compile_program()
        super().__init__(program)

        with self:
            self._view_position = GL.glGetUniformLocation(program, 'viewPosition')
            self._projection = GL.glGetUniformLocation(program, 'projection')
            self._view = GL.glGetUniformLocation(program, 'view')
            self._floor_y = GL.glGetUniformLocation(program, 'floorY')
            self._object_has_reflection = GL.glGetUniformLocation(program, 'objectHasReflection')
            self._position = GL.glGetUniformLocation(program, "objectPosition")
            self._rotation = GL.glGetUniformLocation(program, "objectRotation")
            self ._scale = GL.glGetUniformLocation(program, "objectScale")
            self._normal_mode = GL.glGetUniformLocation(program, "normalMode")
            self._stripe_clip_start = GL.glGetUniformLocation(program, "stripeClipStart")
            self._stripe_clip_stop = GL.glGetUniformLocation(program, "stripeClipStop")
            self._material_ambient = GL.glGetUniformLocation(program, "materialAmbient")
            self._material_diffuse = GL.glGetUniformLocation(program, "materialDiffuse")
            self._material_specular = GL.glGetUniformLocation(program, "materialSpecular")
            self._material_shininess = GL.glGetUniformLocation(program, "materialShininess")
            self._material_emissive = GL.glGetUniformLocation(program, "materialEmissive")
            self._emissive_rim_power = GL.glGetUniformLocation(program, "emissiveRimPower")
            self._emissive_rim_intensity = GL.glGetUniformLocation(program, "emissiveRimIntensity")
            self._light_position = GL.glGetUniformLocation(program, "lightPosition")
            self._light_ambient = GL.glGetUniformLocation(program, "lightAmbient")
            self._light_diffuse = GL.glGetUniformLocation(program, "lightDiffuse")
            self._light_specular = GL.glGetUniformLocation(program, "lightSpecular")
            self._headlight_position = GL.glGetUniformLocation(program, "headlightPosition")
            self._headlight_direction = GL.glGetUniformLocation(program, "headlightDirection")
            self._headlight_diffuse = GL.glGetUniformLocation(program, "headlightDiffuse")
            self._headlight_diameter = GL.glGetUniformLocation(program, "headlightDiameter")
            self._headlight_enabled = GL.glGetUniformLocation(program, "headlightEnabled")
            self._show_depth = GL.glGetUniformLocation(program, "showDepth")
            self._twist_pieces = GL.glGetUniformLocation(program, "twistPieces")
            self._twist_batch = GL.glGetUniformLocation(program, "twistBatch")
            self._twist_entries = GL.glGetUniformLocation(program, "twistEntries")
            self._twist_entry_count = GL.glGetUniformLocation(program, "twistEntryCount")

    @property
    @_check_types.do
    def position(self) -> tuple[float, float, float]:
        """
        Write-only ``objectPosition`` uniform:
        the world position of the object being drawn.

        :returns: Nothing, reading is not supported.
        :rtype: tuple[float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @position.setter
    @_check_types.do
    def position(self, value: tuple[float, float, float]) -> None:
        """
        Set the ``objectPosition`` uniform.

        :param value: World position ``(x, y, z)``.
        :type value: tuple[float, float, float]
        """

        sent = tuple(value)
        if self._sent.get('position') != sent:
            GL.glUniform3f(self._position, *sent)
            self._sent['position'] = sent

    @property
    @_check_types.do
    def rotation(self) -> list[float, float, float, float]:
        """
        Write-only ``objectRotation`` uniform:
        the rotation quaternion of the object being drawn.

        :returns: Nothing, reading is not supported.
        :rtype: list[float, float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @rotation.setter
    @_check_types.do
    def rotation(self, value: list[float, float, float, float]) -> None:
        """
        Set the ``objectRotation`` uniform.

        :param value: Rotation quaternion ``(w, x, y, z)``.
        :type value: list[float, float, float, float]
        """

        sent = tuple(value)
        if self._sent.get('rotation') != sent:
            GL.glUniform4f(self._rotation, *sent)
            self._sent['rotation'] = sent

    @property
    @_check_types.do
    def scale(self) -> tuple[float, float, float]:
        """
        Write-only ``objectScale`` uniform:
        the scale of the object being drawn.

        :returns: Nothing, reading is not supported.
        :rtype: tuple[float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @scale.setter
    @_check_types.do
    def scale(self, value: tuple[float, float, float]) -> None:
        """
        Set the ``objectScale`` uniform.

        :param value: Scale factors ``(x, y, z)``.
        :type value: tuple[float, float, float]
        """

        sent = tuple(value)
        if self._sent.get('scale') != sent:
            GL.glUniform3f(self._scale, *sent)
            self._sent['scale'] = sent

    @property
    @_check_types.do
    def normal_mode(self) -> int:
        """
        Write-only ``normalMode`` uniform: which vertex normals are used.

        :returns: Nothing, reading is not supported.
        :rtype: int

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @normal_mode.setter
    @_check_types.do
    def normal_mode(self, value: int) -> None:
        """
        Set the ``normalMode`` uniform.

        :param value: 0 for the smooth normals, 1 for the face normals.
        :type value: int
        """

        if self._sent.get('normal_mode') != value:
            GL.glUniform1i(self._normal_mode, value)
            self._sent['normal_mode'] = value

    @property
    @_check_types.do
    def view_position(self) -> np.ndarray:
        """
        Write-only ``viewPosition`` uniform: the eye position used for shading.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @view_position.setter
    @_check_types.do
    def view_position(self, value:np.ndarray) -> None:
        """
        Set the ``viewPosition`` uniform.

        :param value: World position of the eye.
        :type value: numpy.ndarray
        """

        GL.glUniform3fv(self._view_position, 1, value)

    @property
    @_check_types.do
    def projection(self) -> np.ndarray:
        """
        Write-only ``projection`` uniform: the projection matrix.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @projection.setter
    @_check_types.do
    def projection(self, value: np.ndarray) -> None:
        """
        Set the ``projection`` uniform.

        :param value: 4x4 projection matrix in row-major order.
        :type value: numpy.ndarray
        """

        GL.glUniformMatrix4fv(self._projection, 1, GL.GL_TRUE, value)

    @property
    @_check_types.do
    def view(self) -> np.ndarray:
        """
        Write-only ``view`` uniform: the view matrix.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @view.setter
    @_check_types.do
    def view(self, value: np.ndarray) -> None:
        """
        Set the ``view`` uniform.

        :param value: 4x4 view matrix in row-major order.
        :type value: numpy.ndarray
        """

        GL.glUniformMatrix4fv(self._view, 1, GL.GL_TRUE, value)

    @property
    @_check_types.do
    def show_depth(self) -> bool:
        """
        Write-only ``showDepth`` uniform:
        whether fragments show their depth instead of shading.

        :returns: Nothing, reading is not supported.
        :rtype: bool

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @show_depth.setter
    @_check_types.do
    def show_depth(self, value: bool) -> None:
        """
        Set the ``showDepth`` uniform.

        :param value: ``True`` to draw the depth buffer value as gray.
        :type value: bool
        """

        GL.glUniform1i(self._show_depth, int(value))

    @property
    @_check_types.do
    def floor_y(self) -> float:
        """
        Write-only ``floorY`` uniform:
        the height of the floor, used for reflections.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @floor_y.setter
    @_check_types.do
    def floor_y(self, value: float) -> None:
        """
        Set the ``floorY`` uniform.

        :param value: World Y coordinate of the floor.
        :type value: float
        """

        GL.glUniform1f(self._floor_y, value)

    @property
    @_check_types.do
    def has_reflection(self) -> int:
        """
        Write-only ``objectHasReflection`` uniform:
        whether a mirrored copy is drawn below the floor.

        :returns: Nothing, reading is not supported.
        :rtype: int

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @has_reflection.setter
    @_check_types.do
    def has_reflection(self, value: int) -> None:
        """
        Set the ``objectHasReflection`` uniform.

        :param value: 1 to also emit the reflection, 0 not to.
        :type value: int
        """

        GL.glUniform1i(self._object_has_reflection, value)


    @property
    @_check_types.do
    def twist_pieces(self) -> int:
        """
        Write-only ``twistPieces`` uniform:
        the texture unit of the twisted conductor pieces.

        :returns: Nothing, reading is not supported.
        :rtype: int

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @twist_pieces.setter
    @_check_types.do
    def twist_pieces(self, value: int) -> None:
        """
        Set the ``twistPieces`` uniform.

        :param value: The texture unit the pool's texture buffer is
                      bound to.
        :type value: int
        """

        GL.glUniform1i(self._twist_pieces, value)

    @property
    @_check_types.do
    def twist_batch(self) -> int:
        """
        Write-only ``twistBatch`` uniform:
        whether the batched wire draw is active.

        :returns: Nothing, reading is not supported.
        :rtype: int

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @twist_batch.setter
    @_check_types.do
    def twist_batch(self, value: int) -> None:
        """
        Set the ``twistBatch`` uniform.

        :param value: 1 while all the wires of a frame are drawn in one
                      call (``gl.wire_batch``, which puts it back to
                      0), 0 otherwise.
        :type value: int
        """

        GL.glUniform1i(self._twist_batch, value)

    @property
    @_check_types.do
    def twist_entries(self) -> int:
        """
        Write-only ``twistEntries`` uniform:
        the texture unit of the batch entries.

        :returns: Nothing, reading is not supported.
        :rtype: int

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @twist_entries.setter
    @_check_types.do
    def twist_entries(self, value: int) -> None:
        """
        Set the ``twistEntries`` uniform.

        :param value: The texture unit the batch's entries (a texture
                      buffer) are bound to.
        :type value: int
        """

        GL.glUniform1i(self._twist_entries, value)

    @property
    @_check_types.do
    def twist_entry_count(self) -> int:
        """
        Write-only ``twistEntryCount`` uniform:
        the number of entries in the batch.

        :returns: Nothing, reading is not supported.
        :rtype: int

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @twist_entry_count.setter
    @_check_types.do
    def twist_entry_count(self, value: int) -> None:
        """
        Set the ``twistEntryCount`` uniform.

        :param value: Number of entries in the texture buffer
                      ``twistEntries``.
        :type value: int
        """

        GL.glUniform1i(self._twist_entry_count, value)

    @property
    @_check_types.do
    def stripe_clip_start(self) -> float:
        """
        Write-only ``stripeClipStart`` uniform:
        where the drawn window of the shared stripe mesh starts.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @stripe_clip_start.setter
    @_check_types.do
    def stripe_clip_start(self, value: float) -> None:
        """
        Set the ``stripeClipStart`` uniform.

        :param value: Start of the window along the stripe mesh; only
                      used while ``stripe_clip_stop`` is above 0.0.
        :type value: float
        """

        GL.glUniform1f(self._stripe_clip_start, value)

    @property
    @_check_types.do
    def stripe_clip_stop(self) -> float:
        """
        Write-only ``stripeClipStop`` uniform:
        where the drawn window of the shared stripe mesh ends.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @stripe_clip_stop.setter
    @_check_types.do
    def stripe_clip_stop(self, value: float) -> None:
        """
        Set the ``stripeClipStop`` uniform.

        :param value: End of the window along the stripe mesh; 0.0 or
                      less means the mesh is not a stripe and nothing
                      is clipped.
        :type value: float
        """

        GL.glUniform1f(self._stripe_clip_stop, value)

    @property
    @_check_types.do
    def material_ambient(self) -> np.ndarray:
        """
        Write-only ``materialAmbient`` uniform: the material's ambient color.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @material_ambient.setter
    @_check_types.do
    def material_ambient(self, value: np.ndarray) -> None:
        """
        Set the ``materialAmbient`` uniform.

        :param value: RGBA values.
        :type value: numpy.ndarray
        """

        value = np.asarray(value, dtype=np.float32)
        sent = value.tobytes()
        if self._sent.get('material_ambient') != sent:
            GL.glUniform4fv(self._material_ambient, 1, value)
            self._sent['material_ambient'] = sent

    @property
    @_check_types.do
    def material_diffuse(self) -> np.ndarray:
        """
        Write-only ``materialDiffuse`` uniform: the material's diffuse color.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @material_diffuse.setter
    @_check_types.do
    def material_diffuse(self, value: np.ndarray | list[float]) -> None:
        """
        Set the ``materialDiffuse`` uniform.

        :param value: RGBA values.
        :type value: numpy.ndarray | list[float]
        """

        value = np.asarray(value, dtype=np.float32)
        sent = value.tobytes()
        if self._sent.get('material_diffuse') != sent:
            GL.glUniform4fv(self._material_diffuse, 1, value)
            self._sent['material_diffuse'] = sent

    @property
    @_check_types.do
    def material_specular(self) -> np.ndarray:
        """
        Write-only ``materialSpecular`` uniform: the material's specular color.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @material_specular.setter
    @_check_types.do
    def material_specular(self, value: np.ndarray) -> None:
        """
        Set the ``materialSpecular`` uniform.

        :param value: RGBA values.
        :type value: numpy.ndarray
        """

        value = np.asarray(value, dtype=np.float32)
        sent = value.tobytes()
        if self._sent.get('material_specular') != sent:
            GL.glUniform4fv(self._material_specular, 1, value)
            self._sent['material_specular'] = sent

    @property
    @_check_types.do
    def material_shininess(self) -> float:
        """
        Write-only ``materialShininess`` uniform: the material's shininess.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @material_shininess.setter
    @_check_types.do
    def material_shininess(self, value: float) -> None:
        """
        Set the ``materialShininess`` uniform.

        :param value: Specular exponent.
        :type value: float
        """

        if self._sent.get('material_shininess') != value:
            GL.glUniform1f(self._material_shininess, value)
            self._sent['material_shininess'] = value

    @property
    @_check_types.do
    def material_emissive(self) -> np.ndarray:
        """
        Write-only ``materialEmissive`` uniform: the material's emissive color.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @material_emissive.setter
    @_check_types.do
    def material_emissive(self, value: np.ndarray | list[float]) -> None:
        """
        Set the ``materialEmissive`` uniform.

        :param value: RGBA values; all zero RGB means not glowing.
        :type value: numpy.ndarray | list[float]
        """

        value = np.asarray(value, dtype=np.float32)
        sent = value.tobytes()
        if self._sent.get('material_emissive') != sent:
            GL.glUniform4fv(self._material_emissive, 1, value)
            self._sent['material_emissive'] = sent

    @property
    @_check_types.do
    def emissive_rim_power(self) -> float:
        """
        Write-only ``emissiveRimPower`` uniform:
        the width of the emissive glow.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @emissive_rim_power.setter
    @_check_types.do
    def emissive_rim_power(self, value: float) -> None:
        """
        Set the ``emissiveRimPower`` uniform.

        :param value: Rim exponent of the glow.
        :type value: float
        """

        if self._sent.get('emissive_rim_power') != value:
            GL.glUniform1f(self._emissive_rim_power, value)
            self._sent['emissive_rim_power'] = value

    @property
    @_check_types.do
    def emissive_rim_intensity(self) -> float:
        """
        Write-only ``emissiveRimIntensity`` uniform:
        the brightness of the emissive glow.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @emissive_rim_intensity.setter
    @_check_types.do
    def emissive_rim_intensity(self, value: float) -> None:
        """
        Set the ``emissiveRimIntensity`` uniform.

        :param value: Brightness factor of the glow.
        :type value: float
        """

        if self._sent.get('emissive_rim_intensity') != value:
            GL.glUniform1f(self._emissive_rim_intensity, value)
            self._sent['emissive_rim_intensity'] = value

    @property
    @_check_types.do
    def light_position(self) -> np.ndarray:
        """
        Write-only ``lightPosition`` uniform: the scene light's position.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @light_position.setter
    @_check_types.do
    def light_position(self, value: np.ndarray) -> None:
        """
        Set the ``lightPosition`` uniform.

        :param value: World position of the light.
        :type value: numpy.ndarray
        """

        GL.glUniform3fv(self._light_position, 1, value)

    @property
    @_check_types.do
    def light_ambient(self) -> np.ndarray:
        """
        Write-only ``lightAmbient`` uniform: the scene light's ambient color.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @light_ambient.setter
    @_check_types.do
    def light_ambient(self, value: np.ndarray) -> None:
        """
        Set the ``lightAmbient`` uniform.

        :param value: RGBA values.
        :type value: numpy.ndarray
        """

        GL.glUniform4fv(self._light_ambient, 1, value)

    @property
    @_check_types.do
    def light_diffuse(self) -> np.ndarray:
        """
        Write-only ``lightDiffuse`` uniform: the scene light's diffuse color.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @light_diffuse.setter
    @_check_types.do
    def light_diffuse(self, value: np.ndarray) -> None:
        """
        Set the ``lightDiffuse`` uniform.

        :param value: RGBA values.
        :type value: numpy.ndarray
        """

        GL.glUniform4fv(self._light_diffuse, 1, value)

    @property
    @_check_types.do
    def light_specular(self) -> np.ndarray:
        """
        Write-only ``lightSpecular`` uniform: the scene light's specular color.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @light_specular.setter
    @_check_types.do
    def light_specular(self, value: np.ndarray) -> None:
        """
        Set the ``lightSpecular`` uniform.

        :param value: RGBA values.
        :type value: numpy.ndarray
        """

        GL.glUniform4fv(self._light_specular, 1, value)

    @property
    @_check_types.do
    def headlight_position(self) -> np.ndarray:
        """
        Write-only ``headlightPosition`` uniform: the headlight's position.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @headlight_position.setter
    @_check_types.do
    def headlight_position(self, value: np.ndarray) -> None:
        """
        Set the ``headlightPosition`` uniform.

        :param value: World position of the headlight.
        :type value: numpy.ndarray
        """

        GL.glUniform3fv(self._headlight_position, 1, value)

    @property
    @_check_types.do
    def headlight_direction(self) -> np.ndarray:
        """
        Write-only ``headlightDirection`` uniform:
        the direction the headlight points.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @headlight_direction.setter
    @_check_types.do
    def headlight_direction(self, value: np.ndarray | list[float]) -> None:
        """
        Set the ``headlightDirection`` uniform.

        :param value: Normalized vector from the light into the scene.
        :type value: numpy.ndarray | list[float]
        """

        GL.glUniform3fv(self._headlight_direction, 1, value)

    @property
    @_check_types.do
    def headlight_diffuse(self) -> np.ndarray:
        """
        Write-only ``headlightDiffuse`` uniform: the headlight's diffuse color.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @headlight_diffuse.setter
    @_check_types.do
    def headlight_diffuse(self, value: np.ndarray) -> None:
        """
        Set the ``headlightDiffuse`` uniform.

        :param value: RGBA values.
        :type value: numpy.ndarray
        """

        GL.glUniform4fv(self._headlight_diffuse, 1, value)

    @property
    @_check_types.do
    def headlight_diameter(self) -> float:
        """
        Write-only ``headlightDiameter`` uniform: the headlight's cone angle.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @headlight_diameter.setter
    @_check_types.do
    def headlight_diameter(self, value: float) -> None:
        """
        Set the ``headlightDiameter`` uniform.

        :param value: Full cone angle in radians.
        :type value: float
        """

        GL.glUniform1f(self._headlight_diameter, value)

    @property
    @_check_types.do
    def headlight_enabled(self) -> int:
        """
        Write-only ``headlightEnabled`` uniform: whether the headlight is on.

        :returns: Nothing, reading is not supported.
        :rtype: int

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @headlight_enabled.setter
    @_check_types.do
    def headlight_enabled(self, value: int) -> None:
        """
        Set the ``headlightEnabled`` uniform.

        :param value: 1 for on, 0 for off.
        :type value: int
        """

        GL.glUniform1i(self._headlight_enabled, value)


class EdgesProgram(Program):
    """
    Program that draws object edges or normals.
    """

    has_normal_mode: bool = True

    @_check_types.do
    def __init__(self):
        """
        Compile the program and look up its uniform locations.

        A GL context must be current.

        :raises RuntimeError: A shader does not compile or the program does not link.
        """

        program = _edges.compile_program()
        super().__init__(program)

        with self:
            self._projection = GL.glGetUniformLocation(program, 'projection')
            self._view = GL.glGetUniformLocation(program, 'view')
            self._position = GL.glGetUniformLocation(program, "objectPosition")
            self._rotation = GL.glGetUniformLocation(program, "objectRotation")
            self ._scale = GL.glGetUniformLocation(program, "objectScale")
            self._normal_mode = GL.glGetUniformLocation(program, "normalMode")
            self._render_mode = GL.glGetUniformLocation(program, "renderMode")
            self._normal_length = GL.glGetUniformLocation(program, "normalLength")
            self._stripe_clip_start = GL.glGetUniformLocation(program, "stripeClipStart")
            self._stripe_clip_stop = GL.glGetUniformLocation(program, "stripeClipStop")
            self._material_ambient = GL.glGetUniformLocation(program, "materialAmbient")
            self._material_diffuse = GL.glGetUniformLocation(program, "materialDiffuse")
            self._material_specular = GL.glGetUniformLocation(program, "materialSpecular")
            self._material_shininess = GL.glGetUniformLocation(program, "materialShininess")
            self._material_emissive = GL.glGetUniformLocation(program, "materialEmissive")

    @property
    @_check_types.do
    def position(self) -> tuple[float, float, float]:
        """
        Write-only ``objectPosition`` uniform:
        the world position of the object being drawn.

        :returns: Nothing, reading is not supported.
        :rtype: tuple[float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @position.setter
    @_check_types.do
    def position(self, value: tuple[float, float, float]) -> None:
        """
        Set the ``objectPosition`` uniform.

        :param value: World position ``(x, y, z)``.
        :type value: tuple[float, float, float]
        """

        sent = tuple(value)
        if self._sent.get('position') != sent:
            GL.glUniform3f(self._position, *sent)
            self._sent['position'] = sent

    @property
    @_check_types.do
    def rotation(self) -> list[float, float, float, float]:
        """
        Write-only ``objectRotation`` uniform:
        the rotation quaternion of the object being drawn.

        :returns: Nothing, reading is not supported.
        :rtype: list[float, float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @rotation.setter
    @_check_types.do
    def rotation(self, value: list[float, float, float, float]) -> None:
        """
        Set the ``objectRotation`` uniform.

        :param value: Rotation quaternion ``(w, x, y, z)``.
        :type value: list[float, float, float, float]
        """

        sent = tuple(value)
        if self._sent.get('rotation') != sent:
            GL.glUniform4f(self._rotation, *sent)
            self._sent['rotation'] = sent

    @property
    @_check_types.do
    def scale(self) -> tuple[float, float, float]:
        """
        Write-only ``objectScale`` uniform:
        the scale of the object being drawn.

        :returns: Nothing, reading is not supported.
        :rtype: tuple[float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @scale.setter
    @_check_types.do
    def scale(self, value: tuple[float, float, float]) -> None:
        """
        Set the ``objectScale`` uniform.

        :param value: Scale factors ``(x, y, z)``.
        :type value: tuple[float, float, float]
        """

        sent = tuple(value)
        if self._sent.get('scale') != sent:
            GL.glUniform3f(self._scale, *sent)
            self._sent['scale'] = sent

    @property
    @_check_types.do
    def normal_mode(self) -> int:
        """
        Write-only ``normalMode`` uniform: which vertex normals are used.

        :returns: Nothing, reading is not supported.
        :rtype: int

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @normal_mode.setter
    @_check_types.do
    def normal_mode(self, value: int) -> None:
        """
        Set the ``normalMode`` uniform.

        :param value: 0 for the smooth normals, 1 for the face normals.
        :type value: int
        """

        if self._sent.get('normal_mode') != value:
            GL.glUniform1i(self._normal_mode, value)
            self._sent['normal_mode'] = value

    @property
    @_check_types.do
    def normal_length(self) -> float:
        """
        Write-only ``normalLength`` uniform: the length of the drawn normals.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @normal_length.setter
    @_check_types.do
    def normal_length(self, value: float) -> None:
        """
        Set the ``normalLength`` uniform.

        :param value: Length in world units.
        :type value: float
        """

        GL.glUniform1f(self._normal_length, value)

    @property
    @_check_types.do
    def render_mode(self) -> int:
        """
        Write-only ``renderMode`` uniform: whether edges or normals are drawn.

        :returns: Nothing, reading is not supported.
        :rtype: int

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @render_mode.setter
    @_check_types.do
    def render_mode(self, value: int) -> None:
        """
        Set the ``renderMode`` uniform.

        :param value: 0 to draw edges, 1 to draw normals.
        :type value: int
        """

        GL.glUniform1i(self._render_mode, value)

    @property
    @_check_types.do
    def projection(self) -> np.ndarray:
        """
        Write-only ``projection`` uniform: the projection matrix.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @projection.setter
    @_check_types.do
    def projection(self, value: np.ndarray) -> None:
        """
        Set the ``projection`` uniform.

        :param value: 4x4 projection matrix in row-major order.
        :type value: numpy.ndarray
        """

        GL.glUniformMatrix4fv(self._projection, 1, GL.GL_TRUE, value)

    @property
    @_check_types.do
    def view(self) -> np.ndarray:
        """
        Write-only ``view`` uniform: the view matrix.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @view.setter
    @_check_types.do
    def view(self, value: np.ndarray) -> None:
        """
        Set the ``view`` uniform.

        :param value: 4x4 view matrix in row-major order.
        :type value: numpy.ndarray
        """

        GL.glUniformMatrix4fv(self._view, 1, GL.GL_TRUE, value)

    @property
    @_check_types.do
    def stripe_clip_start(self) -> float:
        """
        Write-only ``stripeClipStart`` uniform:
        where the drawn window of the shared stripe mesh starts.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @stripe_clip_start.setter
    @_check_types.do
    def stripe_clip_start(self, value: float) -> None:
        """
        Set the ``stripeClipStart`` uniform.

        :param value: Start of the window along the stripe mesh; only
                      used while ``stripe_clip_stop`` is above 0.0.
        :type value: float
        """

        GL.glUniform1f(self._stripe_clip_start, value)

    @property
    @_check_types.do
    def stripe_clip_stop(self) -> float:
        """
        Write-only ``stripeClipStop`` uniform:
        where the drawn window of the shared stripe mesh ends.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @stripe_clip_stop.setter
    @_check_types.do
    def stripe_clip_stop(self, value: float) -> None:
        """
        Set the ``stripeClipStop`` uniform.

        :param value: End of the window along the stripe mesh; 0.0 or
                      less means the mesh is not a stripe and nothing
                      is clipped.
        :type value: float
        """

        GL.glUniform1f(self._stripe_clip_stop, value)

    @property
    @_check_types.do
    def material_ambient(self) -> np.ndarray:
        """
        Write-only ``materialAmbient`` uniform: the material's ambient color.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @material_ambient.setter
    @_check_types.do
    def material_ambient(self, value: np.ndarray) -> None:
        """
        Set the ``materialAmbient`` uniform.

        :param value: RGBA values.
        :type value: numpy.ndarray
        """

        value = np.asarray(value, dtype=np.float32)
        sent = value.tobytes()
        if self._sent.get('material_ambient') != sent:
            GL.glUniform4fv(self._material_ambient, 1, value)
            self._sent['material_ambient'] = sent

    @property
    @_check_types.do
    def material_diffuse(self) -> np.ndarray:
        """
        Write-only ``materialDiffuse`` uniform: the material's diffuse color.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @material_diffuse.setter
    @_check_types.do
    def material_diffuse(self, value: np.ndarray) -> None:
        """
        Set the ``materialDiffuse`` uniform.

        :param value: RGBA values.
        :type value: numpy.ndarray
        """

        value = np.asarray(value, dtype=np.float32)
        sent = value.tobytes()
        if self._sent.get('material_diffuse') != sent:
            GL.glUniform4fv(self._material_diffuse, 1, value)
            self._sent['material_diffuse'] = sent

    @property
    @_check_types.do
    def material_specular(self) -> np.ndarray:
        """
        Write-only ``materialSpecular`` uniform: the material's specular color.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @material_specular.setter
    @_check_types.do
    def material_specular(self, value: np.ndarray) -> None:
        """
        Set the ``materialSpecular`` uniform.

        :param value: RGBA values.
        :type value: numpy.ndarray
        """

        value = np.asarray(value, dtype=np.float32)
        sent = value.tobytes()
        if self._sent.get('material_specular') != sent:
            GL.glUniform4fv(self._material_specular, 1, value)
            self._sent['material_specular'] = sent

    @property
    @_check_types.do
    def material_shininess(self) -> float:
        """
        Write-only ``materialShininess`` uniform: the material's shininess.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @material_shininess.setter
    @_check_types.do
    def material_shininess(self, value: float) -> None:
        """
        Set the ``materialShininess`` uniform.

        :param value: Specular exponent.
        :type value: float
        """

        if self._sent.get('material_shininess') != value:
            GL.glUniform1f(self._material_shininess, value)
            self._sent['material_shininess'] = value

    @property
    @_check_types.do
    def material_emissive(self) -> np.ndarray:
        """
        Write-only ``materialEmissive`` uniform: the material's emissive color.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @material_emissive.setter
    @_check_types.do
    def material_emissive(self, value: np.ndarray) -> None:
        """
        Set the ``materialEmissive`` uniform.

        :param value: RGBA values; all zero RGB means not glowing.
        :type value: numpy.ndarray
        """

        value = np.asarray(value, dtype=np.float32)
        sent = value.tobytes()
        if self._sent.get('material_emissive') != sent:
            GL.glUniform4fv(self._material_emissive, 1, value)
            self._sent['material_emissive'] = sent


class VerticesProgram(Program):
    """
    Program that draws object vertices as point markers.
    """

    @_check_types.do
    def __init__(self):
        """
        Compile the program and look up its uniform locations.

        A GL context must be current.

        :raises RuntimeError: A shader does not compile or the program does not link.
        """

        program = _vertices.compile_program()
        super().__init__(program)

        with self:
            self._projection = GL.glGetUniformLocation(program, 'projection')
            self._view = GL.glGetUniformLocation(program, 'view')
            self._position = GL.glGetUniformLocation(program, "objectPosition")
            self._rotation = GL.glGetUniformLocation(program, "objectRotation")
            self._scale = GL.glGetUniformLocation(program, "objectScale")
            self._color = GL.glGetUniformLocation(program, "vertexColor")
            self._stripe_clip_start = GL.glGetUniformLocation(program, "stripeClipStart")
            self._stripe_clip_stop = GL.glGetUniformLocation(program, "stripeClipStop")

    @property
    @_check_types.do
    def position(self) -> tuple[float, float, float]:
        """
        Write-only ``objectPosition`` uniform:
        the world position of the object being drawn.

        :returns: Nothing, reading is not supported.
        :rtype: tuple[float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @position.setter
    @_check_types.do
    def position(self, value: tuple[float, float, float]) -> None:
        """
        Set the ``objectPosition`` uniform.

        :param value: World position ``(x, y, z)``.
        :type value: tuple[float, float, float]
        """

        sent = tuple(value)
        if self._sent.get('position') != sent:
            GL.glUniform3f(self._position, *sent)
            self._sent['position'] = sent

    @property
    @_check_types.do
    def rotation(self) -> list[float, float, float, float]:
        """
        Write-only ``objectRotation`` uniform:
        the rotation quaternion of the object being drawn.

        :returns: Nothing, reading is not supported.
        :rtype: list[float, float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @rotation.setter
    @_check_types.do
    def rotation(self, value: list[float, float, float, float]) -> None:
        """
        Set the ``objectRotation`` uniform.

        :param value: Rotation quaternion ``(w, x, y, z)``.
        :type value: list[float, float, float, float]
        """

        sent = tuple(value)
        if self._sent.get('rotation') != sent:
            GL.glUniform4f(self._rotation, *sent)
            self._sent['rotation'] = sent

    @property
    @_check_types.do
    def scale(self) -> tuple[float, float, float]:
        """
        Write-only ``objectScale`` uniform:
        the scale of the object being drawn.

        :returns: Nothing, reading is not supported.
        :rtype: tuple[float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @scale.setter
    @_check_types.do
    def scale(self, value: tuple[float, float, float]) -> None:
        """
        Set the ``objectScale`` uniform.

        :param value: Scale factors ``(x, y, z)``.
        :type value: tuple[float, float, float]
        """

        sent = tuple(value)
        if self._sent.get('scale') != sent:
            GL.glUniform3f(self._scale, *sent)
            self._sent['scale'] = sent

    @property
    @_check_types.do
    def color(self) -> list[float, float, float]:
        """
        Write-only ``vertexColor`` uniform: the color of the vertex markers.

        :returns: Nothing, reading is not supported.
        :rtype: list[float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @color.setter
    @_check_types.do
    def color(self, value: list[float, float, float]) -> None:
        """
        Set the ``vertexColor`` uniform.

        :param value: RGB values.
        :type value: list[float, float, float]
        """

        GL.glUniform3f(self._color, *value)

    @property
    @_check_types.do
    def projection(self) -> np.ndarray:
        """
        Write-only ``projection`` uniform: the projection matrix.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @projection.setter
    @_check_types.do
    def projection(self, value: np.ndarray) -> None:
        """
        Set the ``projection`` uniform.

        :param value: 4x4 projection matrix in row-major order.
        :type value: numpy.ndarray
        """

        GL.glUniformMatrix4fv(self._projection, 1, GL.GL_TRUE, value)

    @property
    @_check_types.do
    def view(self) -> np.ndarray:
        """
        Write-only ``view`` uniform: the view matrix.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @view.setter
    @_check_types.do
    def view(self, value: np.ndarray) -> None:
        """
        Set the ``view`` uniform.

        :param value: 4x4 view matrix in row-major order.
        :type value: numpy.ndarray
        """

        GL.glUniformMatrix4fv(self._view, 1, GL.GL_TRUE, value)

    @property
    @_check_types.do
    def stripe_clip_start(self) -> float:
        """
        Write-only ``stripeClipStart`` uniform:
        where the drawn window of the shared stripe mesh starts.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @stripe_clip_start.setter
    @_check_types.do
    def stripe_clip_start(self, value: float) -> None:
        """
        Set the ``stripeClipStart`` uniform.

        :param value: Start of the window along the stripe mesh; only
                      used while ``stripe_clip_stop`` is above 0.0.
        :type value: float
        """

        GL.glUniform1f(self._stripe_clip_start, value)

    @property
    @_check_types.do
    def stripe_clip_stop(self) -> float:
        """
        Write-only ``stripeClipStop`` uniform:
        where the drawn window of the shared stripe mesh ends.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @stripe_clip_stop.setter
    @_check_types.do
    def stripe_clip_stop(self, value: float) -> None:
        """
        Set the ``stripeClipStop`` uniform.

        :param value: End of the window along the stripe mesh; 0.0 or
                      less means the mesh is not a stripe and nothing
                      is clipped.
        :type value: float
        """

        GL.glUniform1f(self._stripe_clip_stop, value)


class BoxProgram(Program):
    """
    Program that draws a box with rounded corners from a few uniforms.
    """

    @_check_types.do
    def __init__(self):
        """
        Compile the program and look up its uniform locations.

        A GL context must be current.

        :raises RuntimeError: A shader does not compile or the program does not link.
        """

        program = _box.compile_program()
        super().__init__(program)

        # the program takes no vertex data, but drawing still needs an array bound
        self._vertex_array = 0

        with self:
            self._locations = {name: GL.glGetUniformLocation(program, name) for name in (
                'projection', 'view', 'uCenter', 'uHalf', 'uRotation', 'uWidth', 'uCornerPart',
                'uBorderColor', 'uFillColor', 'uDash', 'uRelief', 'uBevel', 'uMultiply')}

    @_check_types.do
    def set_camera(self, projection: np.ndarray, view: np.ndarray) -> None:
        """
        Set the camera matrices.

        :param projection: Row major projection matrix.
        :type projection: numpy.ndarray

        :param view: Row major view matrix.
        :type view: numpy.ndarray
        """

        GL.glUniformMatrix4fv(self._locations['projection'], 1, GL.GL_TRUE, projection)
        GL.glUniformMatrix4fv(self._locations['view'], 1, GL.GL_TRUE, view)

    @_check_types.do
    def draw(self, center: tuple[float, float, float], size: tuple[float, float], rotation: float,
             width: float, corner_part: float, border_color: tuple[float, float, float, float],
             fill_color: tuple[float, float, float, float], dash: tuple[float, float],
             relief: float = 0.0, bevel: float = 0.0, multiply: bool = False) -> None:
        """
        Draw one box. The program must be in use.

        :param center: World position of the middle of the box.
        :type center: tuple[float, float, float]

        :param size: Width along x and height along z.
        :type size: tuple[float, float]

        :param rotation: Radians about +Y.
        :type rotation: float

        :param width: Width of the border.
        :type width: float

        :param corner_part: Corner radius as a part of the shorter side.
        :type corner_part: float

        :param border_color: Red, green, blue and alpha; alpha 0 draws no border.
        :type border_color: tuple[float, float, float, float]

        :param fill_color: Red, green, blue and alpha; alpha 0 draws no fill.
        :type fill_color: tuple[float, float, float, float]

        :param dash: Dash and gap lengths of the border; (0, 0) is a solid line.
        :type dash: tuple[float, float]

        :param relief: 1 the box looks raised, -1 recessed, 0 flat.
        :type relief: float

        :param bevel: Width of each shaded band, inside and outside the border.
        :type bevel: float

        :param multiply: Multiply the fill color, at its alpha, into what is under the box.
                         Only the fill is drawn then.
        :type multiply: bool
        """

        if not self._vertex_array:
            self._vertex_array = GL.glGenVertexArrays(1)

        locations = self._locations
        GL.glUniform3f(locations['uCenter'], *center)
        GL.glUniform2f(locations['uHalf'], size[0] / 2.0, size[1] / 2.0)
        GL.glUniform1f(locations['uRotation'], rotation)
        GL.glUniform1f(locations['uWidth'], width)
        GL.glUniform1f(locations['uCornerPart'], corner_part)
        GL.glUniform4f(locations['uBorderColor'], *border_color)
        GL.glUniform4f(locations['uFillColor'], *fill_color)
        GL.glUniform2f(locations['uDash'], *dash)
        GL.glUniform1f(locations['uRelief'], relief)
        GL.glUniform1f(locations['uBevel'], bevel)
        GL.glUniform1i(locations['uMultiply'], int(multiply))

        GL.glEnable(GL.GL_BLEND)
        # the color blends, the window's own alpha is left alone: lowered, what is
        # behind the widget shows through every soft edge and see through fill
        if multiply:
            GL.glBlendFuncSeparate(GL.GL_DST_COLOR, GL.GL_ZERO, GL.GL_ZERO, GL.GL_ONE)
        else:
            GL.glBlendFuncSeparate(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA, GL.GL_ZERO, GL.GL_ONE)

        GL.glBindVertexArray(self._vertex_array)
        GL.glDrawArrays(GL.GL_TRIANGLE_STRIP, 0, 4)
        GL.glBindVertexArray(0)
        # back to what the canvas draws with
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)


class InkProgram(Program):
    """
    Program that draws what lies on the schematic's boxes, lightened where they are dark.

    It takes the meshes and the transform uniforms of :class:`FacesProgram`.
    """

    # box fills the shader takes into account
    MAX_BOXES: int = 64

    @_check_types.do
    def __init__(self):
        """
        Compile the program and look up its uniform locations.

        A GL context must be current.

        :raises RuntimeError: A shader does not compile or the program does not link.
        """

        program = _ink.compile_program()
        super().__init__(program)

        with self:
            self._locations = {name: GL.glGetUniformLocation(program, name) for name in (
                'projection', 'view', 'objectPosition', 'objectRotation', 'objectScale', 'uColor',
                'uUnder', 'uTint', 'uBoxCount', 'uBoxes', 'uFills')}

    @_check_types.do
    def set_camera(self, projection: np.ndarray, view: np.ndarray) -> None:
        """
        Set the camera matrices.

        :param projection: Row major projection matrix.
        :type projection: numpy.ndarray

        :param view: Row major view matrix.
        :type view: numpy.ndarray
        """

        GL.glUniformMatrix4fv(self._locations['projection'], 1, GL.GL_TRUE, projection)
        GL.glUniformMatrix4fv(self._locations['view'], 1, GL.GL_TRUE, view)

    @_check_types.do
    def set_ink(self, color: tuple[float, float, float, float], under: tuple[float, float, float],
                tint: tuple[float, float, float], boxes: list, fills: list) -> None:
        """
        Set what is drawn next and what lies under it. The program must be in use.

        :param color: Red, green, blue and alpha.
        :type color: tuple[float, float, float, float]

        :param under: The background color where there is no box.
        :type under: tuple[float, float, float]

        :param tint: The color box fills multiply by.
        :type tint: tuple[float, float, float]

        :param boxes: Lowest x, lowest z, highest x and highest z of each filled box.
        :type boxes: list

        :param fills: How opaque each of those fills is, 0 to 1.
        :type fills: list
        """

        locations = self._locations
        count = min(len(boxes), self.MAX_BOXES)
        GL.glUniform4f(locations['uColor'], *color)
        GL.glUniform3f(locations['uUnder'], *under)
        GL.glUniform3f(locations['uTint'], *tint)
        GL.glUniform1i(locations['uBoxCount'], count)

        if count:
            GL.glUniform4fv(locations['uBoxes'], count, np.array(boxes[:count], dtype=np.float32))
            GL.glUniform1fv(locations['uFills'], count, np.array(fills[:count], dtype=np.float32))

    def _set_position(self, value: tuple[float, float, float]) -> None:
        GL.glUniform3f(self._locations['objectPosition'], *value)

    def _set_rotation(self, value: list[float, float, float, float]) -> None:
        GL.glUniform4f(self._locations['objectRotation'], *value)

    def _set_scale(self, value: tuple[float, float, float]) -> None:
        GL.glUniform3f(self._locations['objectScale'], *value)

    # write only, as a mesh sets them when it is drawn
    position = property(None, _set_position)
    rotation = property(None, _set_rotation)
    scale = property(None, _set_scale)


class GridProgram(Program):
    """
    Program that draws the dot grid floor of the 2D editors.
    """

    @_check_types.do
    def __init__(self):
        """
        Compile the program and look up its uniform locations.

        A GL context must be current.

        :raises RuntimeError: A shader does not compile or the program does not link.
        """

        program = _grid2d.compile_program()
        super().__init__(program)

        with self:
            self._projection = GL.glGetUniformLocation(program, "projection")
            self._spacing = GL.glGetUniformLocation(program, "uSpacing")
            self._world_per_pixel = GL.glGetUniformLocation(program, "uWorldPerPixel")
            self._dot_color = GL.glGetUniformLocation(program, "uDotColor")

    @property
    @_check_types.do
    def projection(self) -> np.ndarray:
        """
        Write-only ``projection`` uniform: the projection matrix.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @projection.setter
    @_check_types.do
    def projection(self, value: np.ndarray) -> None:
        """
        Set the ``projection`` uniform.

        :param value: 4x4 matrix already laid out column-major (the
                      caller passes the transpose).
        :type value: numpy.ndarray
        """

        GL.glUniformMatrix4fv(self._projection, 1, GL.GL_FALSE,
                              np.ascontiguousarray(value))

    @property
    @_check_types.do
    def spacing(self) -> float:
        """
        Write-only ``uSpacing`` uniform: the spacing of the grid dots.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @spacing.setter
    @_check_types.do
    def spacing(self, value: float) -> None:
        """
        Set the ``uSpacing`` uniform.

        :param value: Dot spacing in world units.
        :type value: float
        """

        GL.glUniform1f(self._spacing, value)

    @property
    @_check_types.do
    def world_per_pixel(self) -> float:
        """
        Write-only ``uWorldPerPixel`` uniform:
        the zoom factor used to size the dots.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @world_per_pixel.setter
    @_check_types.do
    def world_per_pixel(self, value: float) -> None:
        """
        Set the ``uWorldPerPixel`` uniform.

        :param value: World units covered by one screen pixel.
        :type value: float
        """

        GL.glUniform1f(self._world_per_pixel, value)

    @property
    @_check_types.do
    def dot_color(self) -> list[float, float, float, float]:
        """
        Write-only ``uDotColor`` uniform: the color of the grid dots.

        :returns: Nothing, reading is not supported.
        :rtype: list[float, float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @dot_color.setter
    @_check_types.do
    def dot_color(self, value: list[float, float, float, float]) -> None:
        """
        Set the ``uDotColor`` uniform.

        :param value: RGBA values.
        :type value: list[float, float, float, float]
        """

        GL.glUniform4f(self._dot_color, *value)


class FloorProgram(Program):
    """
    Program that draws the procedural floor of the 3D editor.
    """

    @_check_types.do
    def __init__(self):
        """
        Compile the program and look up its uniform locations.

        A GL context must be current.

        :raises RuntimeError: A shader does not compile or the program does not link.
        """

        program = _floor.compile_program()
        super().__init__(program)

        with self:
            self._mvp = GL.glGetUniformLocation(program, 'uMVP')
            self._tile_size = GL.glGetUniformLocation(program, 'uTileSize')
            self._minor_spacing = GL.glGetUniformLocation(program, 'uMinorSpacing')
            self._color_a = GL.glGetUniformLocation(program, 'uColorA')
            self._color_b = GL.glGetUniformLocation(program, 'uColorB')
            self._major_color = GL.glGetUniformLocation(program, 'uMajorColor')
            self._minor_color = GL.glGetUniformLocation(program, 'uMinorColor')
            self._major_width = GL.glGetUniformLocation(program, 'uMajorWidth')
            self._minor_width = GL.glGetUniformLocation(program, 'uMinorWidth')
            self._stipple_pattern = GL.glGetUniformLocation(program, 'uStipplePattern')
            self._has_minor_grid = GL.glGetUniformLocation(program, 'uHasMinorGrid')
            self._stipple_phase = GL.glGetUniformLocation(program, 'uStipplePhase')
            self._opaque_pass = GL.glGetUniformLocation(program, 'uOpaquePass')

    @property
    @_check_types.do
    def mvp(self) -> np.ndarray:
        """
        Write-only ``uMVP`` uniform:
        the combined model, view and projection matrix.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @mvp.setter
    @_check_types.do
    def mvp(self, value: np.ndarray) -> None:
        """
        Set the ``uMVP`` uniform.

        :param value: 4x4 matrix in row-major order.
        :type value: numpy.ndarray
        """

        GL.glUniformMatrix4fv(self._mvp, 1, GL.GL_TRUE, value)

    @property
    @_check_types.do
    def tile_size(self) -> float:
        """
        Write-only ``uTileSize`` uniform: the size of a major tile.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @tile_size.setter
    @_check_types.do
    def tile_size(self, value: float) -> None:
        """
        Set the ``uTileSize`` uniform.

        :param value: World units per major tile.
        :type value: float
        """

        GL.glUniform1f(self._tile_size, value)

    @property
    @_check_types.do
    def minor_spacing(self) -> float:
        """
        Write-only ``uMinorSpacing`` uniform: the size of a minor cell.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @minor_spacing.setter
    @_check_types.do
    def minor_spacing(self, value: float) -> None:
        """
        Set the ``uMinorSpacing`` uniform.

        :param value: World units per minor cell.
        :type value: float
        """

        GL.glUniform1f(self._minor_spacing, value)

    @property
    @_check_types.do
    def color_a(self) -> list[float, float, float, float]:
        """
        Write-only ``uColorA`` uniform: the primary tile color.

        :returns: Nothing, reading is not supported.
        :rtype: list[float, float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @color_a.setter
    @_check_types.do
    def color_a(self, value: list[float, float, float, float]) -> None:
        """
        Set the ``uColorA`` uniform.

        :param value: RGBA values.
        :type value: list[float, float, float, float]
        """

        GL.glUniform4f(self._color_a, *value)

    @property
    @_check_types.do
    def color_b(self) -> list[float, float, float, float]:
        """
        Write-only ``uColorB`` uniform: the secondary tile color.

        :returns: Nothing, reading is not supported.
        :rtype: list[float, float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @color_b.setter
    @_check_types.do
    def color_b(self, value: list[float, float, float, float]) -> None:
        """
        Set the ``uColorB`` uniform.

        :param value: RGBA values.
        :type value: list[float, float, float, float]
        """

        GL.glUniform4f(self._color_b, *value)

    @property
    @_check_types.do
    def major_color(self) -> list[float, float, float, float]:
        """
        Write-only ``uMajorColor`` uniform: the color of the major lines.

        :returns: Nothing, reading is not supported.
        :rtype: list[float, float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @major_color.setter
    @_check_types.do
    def major_color(self, value: list[float, float, float, float]) -> None:
        """
        Set the ``uMajorColor`` uniform.

        :param value: RGBA values.
        :type value: list[float, float, float, float]
        """

        GL.glUniform4f(self._major_color, *value)

    @property
    @_check_types.do
    def minor_color(self) -> list[float, float, float, float]:
        """
        Write-only ``uMinorColor`` uniform:
        the color of the dashed minor lines.

        :returns: Nothing, reading is not supported.
        :rtype: list[float, float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @minor_color.setter
    @_check_types.do
    def minor_color(self, value: list[float, float, float, float]) -> None:
        """
        Set the ``uMinorColor`` uniform.

        :param value: RGBA values.
        :type value: list[float, float, float, float]
        """

        GL.glUniform4f(self._minor_color, *value)

    @property
    @_check_types.do
    def major_width(self) -> float:
        """
        Write-only ``uMajorWidth`` uniform: the width of the major lines.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @major_width.setter
    @_check_types.do
    def major_width(self, value: float) -> None:
        """
        Set the ``uMajorWidth`` uniform.

        :param value: Line width in world units.
        :type value: float
        """

        GL.glUniform1f(self._major_width, value)

    @property
    @_check_types.do
    def minor_width(self) -> float:
        """
        Write-only ``uMinorWidth`` uniform: the width of the minor lines.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @minor_width.setter
    @_check_types.do
    def minor_width(self, value: float) -> None:
        """
        Set the ``uMinorWidth`` uniform.

        :param value: Line width in world units.
        :type value: float
        """

        GL.glUniform1f(self._minor_width, value)

    @property
    @_check_types.do
    def stipple_pattern(self) -> int:
        """
        Write-only ``uStipplePattern`` uniform:
        the dash pattern of the minor lines.

        :returns: Nothing, reading is not supported.
        :rtype: int

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @stipple_pattern.setter
    @_check_types.do
    def stipple_pattern(self, value: int) -> None:
        """
        Set the ``uStipplePattern`` uniform.

        :param value: 32 bit pattern, bit 0 being the first 1/32 of a
                      segment; only the low 32 bits are used.
        :type value: int
        """

        GL.glUniform1ui(self._stipple_pattern, value & 0xFFFFFFFF)

    @property
    @_check_types.do
    def has_minor_grid(self) -> int:
        """
        Write-only ``uHasMinorGrid`` uniform:
        whether the minor lines are drawn.

        :returns: Nothing, reading is not supported.
        :rtype: int

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @has_minor_grid.setter
    @_check_types.do
    def has_minor_grid(self, value: int) -> None:
        """
        Set the ``uHasMinorGrid`` uniform.

        :param value: 1 to draw them, 0 to skip them.
        :type value: int
        """

        GL.glUniform1ui(self._has_minor_grid, value)

    @property
    @_check_types.do
    def stipple_phase(self) -> int:
        """
        Write-only ``uStipplePhase`` uniform:
        whether the dash phase shift is on.

        :returns: Nothing, reading is not supported.
        :rtype: int

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @stipple_phase.setter
    @_check_types.do
    def stipple_phase(self, value: int) -> None:
        """
        Set the ``uStipplePhase`` uniform.

        :param value: 1 for on, 0 for off.
        :type value: int
        """

        GL.glUniform1ui(self._stipple_phase, value)

    @property
    @_check_types.do
    def opaque_pass(self) -> int:
        """
        Write-only ``uOpaquePass`` uniform: which floor pass is being drawn.

        :returns: Nothing, reading is not supported.
        :rtype: int

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @opaque_pass.setter
    @_check_types.do
    def opaque_pass(self, value: int) -> None:
        """
        Set the ``uOpaquePass`` uniform.

        :param value: 1 for the opaque pre-pass, 0 for the transparent
                      pass.
        :type value: int
        """

        GL.glUniform1i(self._opaque_pass, value)


class TextureProgram(Program):
    """
    Unlit textured-quad shader -- see ``gl.shaders.texture`` for the
    GLSL and why this exists (peg-board floating wire tables, captured
    off-screen from a real Qt widget and uploaded as a GL texture).
    """

    @_check_types.do
    def __init__(self):
        """
        Compile the program and look up its uniform locations.

        A GL context must be current.

        :raises RuntimeError: A shader does not compile or the program does not link.
        """

        program = _texture.compile_program()
        super().__init__(program)

        with self:
            self._projection = GL.glGetUniformLocation(program, 'projection')
            self._view = GL.glGetUniformLocation(program, 'view')
            self._position = GL.glGetUniformLocation(program, 'objectPosition')
            self._scale = GL.glGetUniformLocation(program, 'objectScale')
            self._image_texture = GL.glGetUniformLocation(program, 'imageTexture')
            self._quad_size_px = GL.glGetUniformLocation(program, 'quadSizePx')
            self._corner_radius_px = GL.glGetUniformLocation(program, 'cornerRadiusPx')
            self._ring_thickness_px = GL.glGetUniformLocation(program, 'ringThicknessPx')
            self._bottom_corner_trim_px = GL.glGetUniformLocation(program, 'bottomCornerTrimPx')
            GL.glUniform1i(self._image_texture, 0)  # always texture unit 0

    @property
    @_check_types.do
    def projection(self) -> np.ndarray:
        """
        Write-only ``projection`` uniform: the projection matrix.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @projection.setter
    @_check_types.do
    def projection(self, value: np.ndarray) -> None:
        """
        Set the ``projection`` uniform.

        :param value: 4x4 projection matrix in row-major order.
        :type value: numpy.ndarray
        """

        GL.glUniformMatrix4fv(self._projection, 1, GL.GL_TRUE, value)

    @property
    @_check_types.do
    def view(self) -> np.ndarray:
        """
        Write-only ``view`` uniform: the view matrix.

        :returns: Nothing, reading is not supported.
        :rtype: numpy.ndarray

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @view.setter
    @_check_types.do
    def view(self, value: np.ndarray) -> None:
        """
        Set the ``view`` uniform.

        :param value: 4x4 view matrix in row-major order.
        :type value: numpy.ndarray
        """

        GL.glUniformMatrix4fv(self._view, 1, GL.GL_TRUE, value)

    @property
    @_check_types.do
    def position(self) -> tuple[float, float, float]:
        """
        Write-only ``objectPosition`` uniform: the world position of the quad.

        :returns: Nothing, reading is not supported.
        :rtype: tuple[float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @position.setter
    @_check_types.do
    def position(self, value: tuple[float, float, float]) -> None:
        """
        Set the ``objectPosition`` uniform.

        :param value: World position ``(x, y, z)``.
        :type value: tuple[float, float, float]
        """

        GL.glUniform3f(self._position, *value)

    @property
    @_check_types.do
    def scale(self) -> tuple[float, float, float]:
        """
        Write-only ``objectScale`` uniform: the scale of the quad.

        :returns: Nothing, reading is not supported.
        :rtype: tuple[float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @scale.setter
    @_check_types.do
    def scale(self, value: tuple[float, float, float]) -> None:
        """
        Set the ``objectScale`` uniform.

        :param value: Scale factors ``(x, y, z)``.
        :type value: tuple[float, float, float]
        """

        GL.glUniform3f(self._scale, *value)

    @property
    @_check_types.do
    def rotation(self) -> list[float, float, float, float]:
        """
        Write-only ``objectRotation`` uniform:
        the rotation quaternion of the object being drawn.

        :returns: Nothing, reading is not supported.
        :rtype: list[float, float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @rotation.setter
    @_check_types.do
    def rotation(self, value: list[float, float, float, float]) -> None:
        """
        Accept a rotation and ignore it.

        A peg board table quad is never rotated, but ``VBOHandlerBase.render()``
        unconditionally sets ``program.rotation``, so this has to exist as a real (if
        unused) property, as in the scratch prototype's ``TextureProgram`` this was
        ported from.

        :param value: Rotation quaternion, not used.
        :type value: list[float, float, float, float]
        """

        # No-op -- a peg-board table quad is never rotated, but
        # VBOHandlerBase.render() unconditionally sets program.rotation,
        # so this has to exist as a real (if unused) property, same as
        # the scratch prototype's own TextureProgram this was ported
        # from already established.
        pass

    @property
    @_check_types.do
    def quad_size_px(self) -> tuple[float, float]:
        """
        Write-only ``quadSizePx`` uniform.

        :returns: Nothing, reading is not supported.
        :rtype: tuple[float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @quad_size_px.setter
    @_check_types.do
    def quad_size_px(self, value: tuple[float, float]) -> None:
        """
        Set the pixel size of the captured widget this quad displays.

        ``objects_pegboard.table.Table`` sets this from its own ``_texture_px_size``
        every time it re-grabs, so the fragment shader's rounded-corner clip (see
        ``cornerRadiusPx``) can convert its normalized UV into real pixels and get a
        consistent radius regardless of how big the captured widget is.

        :param value: Width and height in pixels.
        :type value: tuple[float, float]
        """

        GL.glUniform2f(self._quad_size_px, *value)

    @property
    @_check_types.do
    def corner_radius_px(self) -> tuple[float, float, float, float]:
        """
        Write-only ``cornerRadiusPx`` uniform.

        :returns: Nothing, reading is not supported.
        :rtype: tuple[float, float, float, float]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @corner_radius_px.setter
    @_check_types.do
    def corner_radius_px(self, value: tuple[float, float, float, float]) -> None:
        """
        Set the radius of each corner of the quad.

        The radii are in the SAME pixel units as ``quad_size_px`` and given as
        ``(top-left, top-right, bottom-right, bottom-left)``, each 0 disabling
        clipping on that one corner (all 4 zero draws a plain rectangle). See
        ``roundedRectDist`` in ``fragment.frag``. The peg board table's own quad
        leaves this at all 0s (its earlier native-chrome-rounding workaround turned
        out to be a mispositioned capture rect letting the QMdiArea's own gray
        background bleed in, not real corner rounding -- fixed at the capture step
        instead, see ``mdi_host.py``); the selection border quad rounds only its top
        2 corners, matching the table's own native top-corner rounding
        (Kevin, 2026-09-16).

        :param value: The four corner radii in pixels.
        :type value: tuple[float, float, float, float]
        """

        GL.glUniform4f(self._corner_radius_px, *value)

    @property
    @_check_types.do
    def ring_thickness_px(self) -> float:
        """
        Write-only ``ringThicknessPx`` uniform.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @ring_thickness_px.setter
    @_check_types.do
    def ring_thickness_px(self, value: float) -> None:
        """
        Set the width of the ring drawn instead of a filled quad.

        0 (the default) draws a normal filled rounded rect. Above 0 keeps only a ring
        this many units wide along the inside of the outer rounded-rect boundary. See
        the comment in ``fragment.frag`` for why the selection border uses this rather
        than relying on the table's own opaque draw to punch a hole through a plain
        filled quad.

        :param value: Ring width in the units of ``quad_size_px``.
        :type value: float
        """

        GL.glUniform1f(self._ring_thickness_px, float(value))

    @property
    @_check_types.do
    def bottom_corner_trim_px(self) -> float:
        """
        Write-only ``bottomCornerTrimPx`` uniform.

        :returns: Nothing, reading is not supported.
        :rtype: float

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @bottom_corner_trim_px.setter
    @_check_types.do
    def bottom_corner_trim_px(self, value: float) -> None:
        """
        Set the size of the notch cut from the bottom corners.

        A plain square notch is discarded at ONLY the bottom-left and bottom-right
        corners; 0 disables it. See the comment in ``fragment.frag`` for why: the peg
        board table's captured native chrome leaves a faint curved line right at those
        two (otherwise square) corners.

        :param value: Notch size in the units of ``quad_size_px``.
        :type value: float
        """

        GL.glUniform1f(self._bottom_corner_trim_px, float(value))

