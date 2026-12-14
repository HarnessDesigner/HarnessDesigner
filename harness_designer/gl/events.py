# © 2025-2026 Kevin G. Schlosser

"""
GL event system — wx → PySide6

The EVT_GL_* constants are plain strings that match the Qt Signal names
declared on the canvas classes.  Passing one to canvas.connect() or
editor.connect() directly selects the right signal:

    editor3d.connect(EVT_GL_OBJECT_SELECTED, self._on_obj_selected_3d)

The event data classes (GLEvent, GLObjectEvent, GLKeyEvent,
GLCaptureLostEvent) are plain Python objects that carry all contextual
information (positions, button state, the GL object that was hit, etc.)
to the handler.  They are emitted through the matching Qt Signal and
received directly by the connected handler — no conversion step needed.
"""

from typing import Union as _Union
from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtGui
from PySide6 import QtWidgets
from PySide6 import QtCore

from ..geometry import point as _point
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import objects as _objects
    from .canvas_3d import camera as _camera3d
    from .canvas_schematic import camera as _camera2d
    from .canvas_base import canvas_base as _canvas_base


# ---------------------------------------------------------------------------
# EVT_GL_* constants — plain strings matching the Signal names on the canvas.
# Pass directly to editor.connect() / canvas.connect().
# ---------------------------------------------------------------------------

EVT_GL_OBJECT_SELECTED = 'gl_object_selected'
EVT_GL_OBJECT_UNSELECTED = 'gl_object_unselected'
EVT_GL_OBJECT_ACTIVATED = 'gl_object_activated'
EVT_GL_OBJECT_RIGHT_CLICK = 'gl_object_right_click'
# Right click released over empty space (nothing pickable under the cursor).
EVT_GL_EMPTY_RIGHT_CLICK = 'gl_empty_right_click'
EVT_GL_OBJECT_RIGHT_DCLICK = 'gl_object_right_dclick'
EVT_GL_OBJECT_MIDDLE_CLICK = 'gl_object_middle_click'
EVT_GL_OBJECT_MIDDLE_DCLICK = 'gl_object_middle_dclick'
EVT_GL_OBJECT_AUX1_CLICK = 'gl_object_aux1_click'
EVT_GL_OBJECT_AUX1_DCLICK = 'gl_object_aux1_dclick'
EVT_GL_OBJECT_AUX2_CLICK = 'gl_object_aux2_click'
EVT_GL_OBJECT_AUX2_DCLICK = 'gl_object_aux2_dclick'
EVT_GL_OBJECT_DRAG = 'gl_object_drag'

EVT_GL_KEY_DOWN = 'gl_key_down'
EVT_GL_KEY_UP = 'gl_key_up'

EVT_GL_MOUSE_MOVE = 'gl_mouse_move'

EVT_GL_CAPTURE_LOST = 'gl_capture_lost'

EVT_GL_LEFT_DOWN = 'gl_left_down'
EVT_GL_LEFT_UP = 'gl_left_up'
EVT_GL_LEFT_DCLICK = 'gl_left_dclick'

EVT_GL_RIGHT_DOWN = 'gl_right_down'
EVT_GL_RIGHT_UP = 'gl_right_up'
EVT_GL_RIGHT_DCLICK = 'gl_right_dclick'

EVT_GL_MIDDLE_DOWN = 'gl_middle_down'
EVT_GL_MIDDLE_UP = 'gl_middle_up'
EVT_GL_MIDDLE_DCLICK = 'gl_middle_dclick'

EVT_GL_AUX1_DOWN = 'gl_aux1_down'
EVT_GL_AUX1_UP = 'gl_aux1_up'
EVT_GL_AUX1_DCLICK = 'gl_aux1_dclick'

EVT_GL_AUX2_DOWN = 'gl_aux2_down'
EVT_GL_AUX2_UP = 'gl_aux2_up'
EVT_GL_AUX2_DCLICK = 'gl_aux2_dclick'

EVT_GL_DRAG = 'gl_drag'

EVT_GL_CAMERA_ZOOM = 'gl_camera_zoom'
EVT_GL_CAMERA_ORBIT = 'gl_camera_orbit'
EVT_GL_CAMERA_WALK = 'gl_camera_walk'
EVT_GL_CAMERA_TRUCKPEDISTAL = 'gl_camera_truckpedistal'
EVT_GL_CAMERA_ROTATE = 'gl_camera_rotate'
EVT_GL_CAMERA_RESET = 'gl_camera_reset'
EVT_GL_CAMERA_DOLLY = 'gl_camera_dolly'


# ---------------------------------------------------------------------------
# Mouse-button bitmask constants (previously wx.MOUSE_BTN_*)
# ---------------------------------------------------------------------------

BTN_NONE = 0x00
BTN_LEFT = 0x01
BTN_RIGHT = 0x02
BTN_MIDDLE = 0x04
BTN_AUX1 = 0x08
BTN_AUX2 = 0x10

# Not a real mouse button -- a synthetic flag passed alone (never OR'ed with
# a real button bit) so a direct-call drag/rotation handler can distinguish
# "mouse capture was yanked away" (abort, don't commit) from "the button was
# released normally" (0x00, commit) using the same single int parameter,
# with no second argument and no string/enum type needed.
BTN_CAPTURE_LOST = 0x20


# ---------------------------------------------------------------------------
# Event data classes — wx.CommandEvent → plain Python
# ---------------------------------------------------------------------------

class _GLEventBase:
    """
    Common base for all GL event data objects.

    The method names follow the wx event API the application was ported from.
    """

    @_check_types.do
    def __init__(self, type_: str):
        """
        Create an event of one type.

        :param type_: Event name, one of the ``EVT_GL_*`` constants.
        :type type_: str
        """

        self._type = type_
        self._skipped = False
        self._id = None
        self._obj = None
        self._stop_prop = False

    @_check_types.do
    def GetType(self) -> str:
        """
        Return the event name.

        :returns: One of the ``EVT_GL_*`` constants.
        :rtype: str
        """

        return self._type

    @_check_types.do
    def Skip(self) -> None:
        """
        Mark the event as skipped.

        This only sets the flag that :attr:`GetSkipped` reports.
        """

        self._skipped = True

    @_check_types.do
    def StopPropagation(self) -> None:
        """
        Ask that the event go no further.

        :meth:`ShouldPropagate` returns ``False`` afterwards.
        """

        self._stop_prop = True

    @_check_types.do
    def ShouldPropagate(self) -> bool:
        """
        Tell whether the event may go on.

        :returns: ``False`` once :meth:`StopPropagation` was called.
        :rtype: bool
        """

        return not self._stop_prop

    @_check_types.do
    def SetId(self, id_: int) -> None:
        """
        Set the id of the event.

        :param id_: ``id()`` of the canvas the event comes from.
        :type id_: int
        """

        self._id = id_

    @_check_types.do
    def GetId(self) -> int:
        """
        Return the id of the event.

        :returns: The id, or ``None`` when not set.
        :rtype: int | None
        """

        return self._id

    @_check_types.do
    def SetEventObject(self, obj: "_canvas_base.CanvasBase") -> None:
        """
        Set the canvas the event comes from.

        :param obj: The canvas.
        :type obj: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`
        """

        self._obj = obj

    @_check_types.do
    def GetEventObject(self) -> "_canvas_base.CanvasBase":
        """
        Return the canvas the event comes from.

        :returns: The canvas, or ``None`` when not set.
        :rtype: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase` | None
        """

        return self._obj

    @property
    @_check_types.do
    def GetSkipped(self) -> bool:
        """
        Whether :meth:`Skip` was called.

        :returns: The flag.
        :rtype: bool
        """

        return self._skipped


class GLCaptureLostEvent(_GLEventBase):
    """Emitted when the canvas loses mouse capture."""
    pass


class GLCameraEvent(_GLEventBase):
    """
    Emitted when the camera moves.

    Carries the camera, the cursor position in the canvas and the mouse buttons held.
    """

    @classmethod
    @_check_types.do
    def from_canvas(cls, type_: str, canvas: "_canvas_base.CanvasBase") -> _Union["GLCameraEvent", None]:
        """
        Build a camera event from the current cursor and button state.

        :param type_: Event name, one of the ``EVT_GL_CAMERA_*`` constants.
        :type type_: str

        :param canvas: Canvas whose camera moved.
        :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`

        :returns: The event, or ``None`` when the cursor is not over the canvas.
        :rtype: :class:`GLCameraEvent` | None
        """

        global_pos = QtGui.QCursor.pos()
        local_pos = canvas.mapFromGlobal(global_pos)

        if not canvas.rect().contains(local_pos):
            return None

        instance = cls(type_)

        instance.SetEventObject(canvas)
        instance.SetCamera(canvas.camera)
        instance.SetId(id(canvas))

        mouse_pos = _point.Point(local_pos.x(), local_pos.y())
        instance.SetPosition(mouse_pos)

        btns = QtWidgets.QApplication.mouseButtons()
        flags = BTN_NONE

        if btns & QtCore.Qt.MouseButton.LeftButton:
            flags |= BTN_LEFT

        if btns & QtCore.Qt.MouseButton.MiddleButton:
            flags |= BTN_MIDDLE

        if btns & QtCore.Qt.MouseButton.RightButton:
            flags |= BTN_RIGHT

        if btns & QtCore.Qt.MouseButton.XButton1:
            flags |= BTN_AUX1

        if btns & QtCore.Qt.MouseButton.XButton2:
            flags |= BTN_AUX2

        instance.SetMouseButtons(flags)

        return instance

    @_check_types.do
    def __init__(self, type_: str):
        """
        Create a camera event with empty data.

        :param type_: Event name, one of the ``EVT_GL_*`` constants.
        :type type_: str
        """

        super().__init__(type_)
        self._mouse_pos = None
        self._mouse_buttons: int = BTN_NONE
        self._camera = None

    @_check_types.do
    def GetCamera(self) -> _Union["_camera2d.Camera", "_camera3d.Camera"]:
        """
        Return the camera that moved.

        :returns: The camera, or ``None`` when not set.
        :rtype: :class:`~harness_designer.gl.canvas_schematic.camera.Camera` | :class:`~harness_designer.gl.canvas_3d.camera.Camera` | None
        """

        return self._camera

    @_check_types.do
    def SetCamera(self, value: _Union["_camera2d.Camera", "_camera3d.Camera"]) -> None:
        """
        Set the camera that moved.

        :param value: The camera.
        :type value: :class:`~harness_designer.gl.canvas_schematic.camera.Camera` | :class:`~harness_designer.gl.canvas_3d.camera.Camera`
        """

        self._camera = value

    @_check_types.do
    def RightIsDown(self) -> bool:
        """
        Tell whether the right button is held.

        :returns: ``True`` when the right button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_RIGHT)

    @_check_types.do
    def LeftIsDown(self) -> bool:
        """
        Tell whether the left button is held.

        :returns: ``True`` when the left button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_LEFT)

    @_check_types.do
    def MiddleIsDown(self) -> bool:
        """
        Tell whether the middle button is held.

        :returns: ``True`` when the middle button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_MIDDLE)

    @_check_types.do
    def Aux1IsDown(self) -> bool:
        """
        Tell whether the first extra (X1) button is held.

        :returns: ``True`` when the first extra (X1) button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_AUX1)

    @_check_types.do
    def Aux2IsDown(self) -> bool:
        """
        Tell whether the second extra (X2) button is held.

        :returns: ``True`` when the second extra (X2) button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_AUX2)

    @_check_types.do
    def SetMouseButtons(self, buttons: int) -> None:
        """
        Set the mouse buttons held.

        :param buttons: OR of the ``BTN_*`` flags.
        :type buttons: int
        """

        self._mouse_buttons = buttons

    @_check_types.do
    def GetMouseButtons(self) -> int:
        """
        Return the mouse buttons held.

        :returns: OR of the ``BTN_*`` flags.
        :rtype: int
        """

        return self._mouse_buttons

    @_check_types.do
    def GetPosition(self) -> _point.Point:
        """
        Return the cursor position in the canvas.

        :returns: The position, or ``None`` when not set.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        return self._mouse_pos

    @_check_types.do
    def SetPosition(self, pos: _point.Point) -> None:
        """
        Set the cursor position in the canvas.

        :param pos: Position in widget coordinates.
        :type pos: :class:`~harness_designer.geometry.point.Point`
        """

        self._mouse_pos = pos


class GLEvent(_GLEventBase):
    """
    Mouse-position event on a GL canvas.

    Carries the cursor position in the canvas, the matching world position and the
    mouse buttons held.
    """

    @_check_types.do
    def __init__(self, type_: str):
        """
        Create a mouse event with empty data.

        :param type_: Event name, one of the ``EVT_GL_*`` constants.
        :type type_: str
        """

        super().__init__(type_)
        self._mouse_pos = None
        self._world_pos = None
        self._mouse_buttons: int = BTN_NONE

    @_check_types.do
    def RightIsDown(self) -> bool:
        """
        Tell whether the right button is held.

        :returns: ``True`` when the right button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_RIGHT)

    @_check_types.do
    def LeftIsDown(self) -> bool:
        """
        Tell whether the left button is held.

        :returns: ``True`` when the left button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_LEFT)

    @_check_types.do
    def MiddleIsDown(self) -> bool:
        """
        Tell whether the middle button is held.

        :returns: ``True`` when the middle button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_MIDDLE)

    @_check_types.do
    def Aux1IsDown(self) -> bool:
        """
        Tell whether the first extra (X1) button is held.

        :returns: ``True`` when the first extra (X1) button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_AUX1)

    @_check_types.do
    def Aux2IsDown(self) -> bool:
        """
        Tell whether the second extra (X2) button is held.

        :returns: ``True`` when the second extra (X2) button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_AUX2)

    @_check_types.do
    def SetMouseButtons(self, buttons: int) -> None:
        """
        Set the mouse buttons held.

        :param buttons: OR of the ``BTN_*`` flags.
        :type buttons: int
        """

        self._mouse_buttons = buttons

    @_check_types.do
    def GetMouseButtons(self) -> int:
        """
        Return the mouse buttons held.

        :returns: OR of the ``BTN_*`` flags.
        :rtype: int
        """

        return self._mouse_buttons

    @_check_types.do
    def GetPosition(self) -> _point.Point:
        """
        Return the cursor position in the canvas.

        :returns: The position, or ``None`` when not set.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        return self._mouse_pos

    @_check_types.do
    def SetPosition(self, pos: _point.Point) -> None:
        """
        Set the cursor position in the canvas.

        :param pos: Position in widget coordinates.
        :type pos: :class:`~harness_designer.geometry.point.Point`
        """

        self._mouse_pos = pos

    @_check_types.do
    def GetWorldPosition(self) -> _point.Point:
        """
        Return the world position under the cursor.

        :returns: The position, or ``None`` when not set.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        return self._world_pos

    @_check_types.do
    def SetWorldPosition(self, pos: _point.Point) -> None:
        """
        Set the world position under the cursor.

        :param pos: Unprojected cursor position.
        :type pos: :class:`~harness_designer.geometry.point.Point`
        """

        self._world_pos = pos


class GLObjectEvent(_GLEventBase):
    """
    Mouse interaction with a specific GL object.

    Like :class:`GLEvent`, plus the object that was hit.
    """

    @_check_types.do
    def __init__(self, type_: str):
        """
        Create an object event with empty data.

        :param type_: Event name, one of the ``EVT_GL_*`` constants.
        :type type_: str
        """

        super().__init__(type_)
        self._gl_object = None
        self._mouse_pos = None
        self._world_pos = None
        self._mouse_buttons: int = BTN_NONE

    @_check_types.do
    def RightIsDown(self) -> bool:
        """
        Tell whether the right button is held.

        :returns: ``True`` when the right button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_RIGHT)

    @_check_types.do
    def LeftIsDown(self) -> bool:
        """
        Tell whether the left button is held.

        :returns: ``True`` when the left button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_LEFT)

    @_check_types.do
    def MiddleIsDown(self) -> bool:
        """
        Tell whether the middle button is held.

        :returns: ``True`` when the middle button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_MIDDLE)

    @_check_types.do
    def Aux1IsDown(self) -> bool:
        """
        Tell whether the first extra (X1) button is held.

        :returns: ``True`` when the first extra (X1) button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_AUX1)

    @_check_types.do
    def Aux2IsDown(self) -> bool:
        """
        Tell whether the second extra (X2) button is held.

        :returns: ``True`` when the second extra (X2) button is down.
        :rtype: bool
        """

        return bool(self._mouse_buttons & BTN_AUX2)

    @_check_types.do
    def SetMouseButtons(self, buttons: int) -> None:
        """
        Set the mouse buttons held.

        :param buttons: OR of the ``BTN_*`` flags.
        :type buttons: int
        """

        self._mouse_buttons = buttons

    @_check_types.do
    def GetMouseButtons(self) -> int:
        """
        Return the mouse buttons held.

        :returns: OR of the ``BTN_*`` flags.
        :rtype: int
        """

        return self._mouse_buttons

    @_check_types.do
    def GetPosition(self) -> _point.Point:
        """
        Return the cursor position in the canvas.

        :returns: The position, or ``None`` when not set.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        return self._mouse_pos

    @_check_types.do
    def SetPosition(self, pos: _point.Point) -> None:
        """
        Set the cursor position in the canvas.

        :param pos: Position in widget coordinates.
        :type pos: :class:`~harness_designer.geometry.point.Point`
        """

        self._mouse_pos = pos

    @_check_types.do
    def GetWorldPosition(self) -> _point.Point:
        """
        Return the world position under the cursor.

        :returns: The position, or ``None`` when not set.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        return self._world_pos

    @_check_types.do
    def SetWorldPosition(self, pos: _point.Point) -> None:
        """
        Set the world position under the cursor.

        :param pos: Unprojected cursor position.
        :type pos: :class:`~harness_designer.geometry.point.Point`
        """

        self._world_pos = pos

    @_check_types.do
    def GetGLObject(self) -> "_objects.ObjectBase":
        """
        Return the object that was hit.

        :returns: The object, or ``None``.
        :rtype: :class:`~harness_designer.objects.ObjectBase` | None
        """

        return self._gl_object

    @_check_types.do
    def SetGLObject(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Set the object that was hit.

        :param obj: The object, or ``None``.
        :type obj: :class:`~harness_designer.objects.ObjectBase` | None
        """

        self._gl_object = obj


class GLKeyEvent(_GLEventBase):
    """
    Keyboard event on a GL canvas.

    Carries the key codes, the modifier keys, the cursor position when the key
    event was made and the active mouse event, if a button was held.
    """

    @_check_types.do
    def __init__(self, type_: str):
        """
        Create a key event with empty data.

        :param type_: Event name, one of the ``EVT_GL_*`` constants.
        :type type_: str
        """

        super().__init__(type_)
        self._pos = None
        self._world_pos = None
        self._mouse_event: GLObjectEvent | GLEvent | None = None
        self._alt_down = False
        self._cmd_down = False
        self._ctrl_down = False
        self._modifiers = 0
        self._meta_down = False
        self._raw_ctrl_down = False
        self._shift_down = False
        self._key_code: int = 0
        self._raw_key_code: int = 0
        self._raw_key_flags: int = 0
        self._unicode_key: int = 0

    @_check_types.do
    def GetMouseEvent(self) -> GLObjectEvent | GLEvent | None:
        """
        Return the mouse event that was active when the key event was made.

        :returns: The mouse event, or ``None``.
        :rtype: :class:`GLObjectEvent` | :class:`GLEvent` | None
        """

        return self._mouse_event

    @_check_types.do
    def SetMouseEvent(self, evt: GLObjectEvent | GLEvent | None) -> None:
        """
        Set the mouse event that is active.

        :param evt: The mouse event, or ``None``.
        :type evt: :class:`GLObjectEvent` | :class:`GLEvent` | None
        """

        self._mouse_event = evt

    @_check_types.do
    def AltDown(self) -> bool:
        """
        Tell whether Alt is held.

        :returns: The flag.
        :rtype: bool
        """

        return self._alt_down

    @_check_types.do
    def SetAltDown(self, value: bool) -> None:
        """
        Set whether Alt is held.

        :param value: The flag.
        :type value: bool
        """

        self._alt_down = value

    @_check_types.do
    def CmdDown(self) -> bool:
        """
        Tell whether Command (set from Qt's Control modifier) is held.

        :returns: The flag.
        :rtype: bool
        """

        return self._cmd_down

    @_check_types.do
    def SetCmdDown(self, value: bool) -> None:
        """
        Set whether Command (set from Qt's Control modifier) is held.

        :param value: The flag.
        :type value: bool
        """

        self._cmd_down = value

    @_check_types.do
    def ControlDown(self) -> bool:
        """
        Tell whether Control is held.

        :returns: The flag.
        :rtype: bool
        """

        return self._ctrl_down

    @_check_types.do
    def SetControlDown(self, value: bool) -> None:
        """
        Set whether Control is held.

        :param value: The flag.
        :type value: bool
        """

        self._ctrl_down = value

    @_check_types.do
    def GetModifiers(self) -> int:
        """
        Return all held modifiers.

        :returns: The value of Qt's keyboard modifier flags.
        :rtype: int
        """

        return self._modifiers

    @_check_types.do
    def SetModifiers(self, modifiers: int) -> None:
        """
        Set all held modifiers.

        :param modifiers: Value of Qt's keyboard modifier flags.
        :type modifiers: int
        """

        self._modifiers = modifiers

    @_check_types.do
    def MetaDown(self) -> bool:
        """
        Tell whether Meta is held.

        :returns: The flag.
        :rtype: bool
        """

        return self._meta_down

    @_check_types.do
    def SetMetaDown(self, value: bool) -> None:
        """
        Set whether Meta is held.

        :param value: The flag.
        :type value: bool
        """

        self._meta_down = value

    @_check_types.do
    def RawControlDown(self) -> bool:
        """
        Tell whether raw Control (set from Qt's Control modifier) is held.

        :returns: The flag.
        :rtype: bool
        """

        return self._raw_ctrl_down

    @_check_types.do
    def SetRawControlDown(self, value: bool) -> None:
        """
        Set whether raw Control (set from Qt's Control modifier) is held.

        :param value: The flag.
        :type value: bool
        """

        self._raw_ctrl_down = value

    @_check_types.do
    def ShiftDown(self) -> bool:
        """
        Tell whether Shift is held.

        :returns: The flag.
        :rtype: bool
        """

        return self._shift_down

    @_check_types.do
    def SetShiftDown(self, value: bool) -> None:
        """
        Set whether Shift is held.

        :param value: The flag.
        :type value: bool
        """

        self._shift_down = value

    @_check_types.do
    def GetKeyCode(self) -> int:
        """
        Return the key code.

        :returns: The Qt key code.
        :rtype: int
        """

        return self._key_code

    @_check_types.do
    def SetKeyCode(self, code: int) -> None:
        """
        Set the key code.

        :param code: Qt key code.
        :type code: int
        """

        self._key_code = code

    @_check_types.do
    def GetRawKeyCode(self) -> int:
        """
        Return the platform's key code.

        :returns: The native virtual key.
        :rtype: int
        """

        return self._raw_key_code

    @_check_types.do
    def SetRawKeyCode(self, code: int) -> None:
        """
        Set the platform's key code.

        :param code: Native virtual key.
        :type code: int
        """

        self._raw_key_code = code

    @_check_types.do
    def GetRawKeyFlags(self) -> int:
        """
        Return the platform's raw key flags.

        :returns: The native scan code.
        :rtype: int
        """

        return self._raw_key_flags

    @_check_types.do
    def SetRawKeyFlags(self, flags: int) -> None:
        """
        Set the platform's raw key flags.

        :param flags: Native scan code.
        :type flags: int
        """

        self._raw_key_flags = flags

    @_check_types.do
    def GetUnicodeKey(self) -> int:
        """
        Return the character the key produced.

        :returns: Its code point, ``0`` when the key produced no text.
        :rtype: int
        """

        return self._unicode_key

    @_check_types.do
    def SetUnicodeKey(self, key: int) -> None:
        """
        Set the character the key produced.

        :param key: Code point, ``0`` for none.
        :type key: int
        """

        self._unicode_key = key

    @_check_types.do
    def GetPosition(self) -> _point.Point:
        """
        Return the cursor position in the canvas.

        :returns: The position, or ``None`` when not set.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        return self._pos

    @_check_types.do
    def SetPosition(self, pos: _point.Point) -> None:
        """
        Set the cursor position in the canvas.

        :param pos: Position in widget coordinates.
        :type pos: :class:`~harness_designer.geometry.point.Point`
        """

        self._pos = pos

    @_check_types.do
    def GetWorldPosition(self) -> _point.Point:
        """
        Return the world position under the cursor.

        :returns: The position, or ``None`` when not set.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        return self._world_pos

    @_check_types.do
    def SetWorldPosition(self, pos: _point.Point) -> None:
        """
        Set the world position under the cursor.

        :param pos: Unprojected cursor position.
        :type pos: :class:`~harness_designer.geometry.point.Point`
        """

        self._world_pos = pos
