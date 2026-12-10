# © 2025-2026 Kevin G. Schlosser

"""Compatibility stub preserved for legacy imports."""
from . import check_types as _check_types


# monkey_patch.py
#
# Under wxPython on Windows 10/11, there was a bug in wxWidgets where window
# size and position were not calculated correctly due to invisible window
# borders. This entire module existed to work around that bug by patching
# wx.Frame and wx.Dialog with corrected geometry methods.
#
# Under PySide6 / Qt, this bug does not exist. Qt's QMainWindow and QDialog
# handle geometry correctly on all platforms natively. This module is kept as
# a no-op stub so that the import in __init__.py continues to work without
# modification.

# Previously exported by this module — kept as a no-op for any callers.
@_check_types.do
def get_offsets(_hwnd: object) -> tuple[int, int, int, int]:
    """
    Return zero window border offsets.

    Kept as a no-op for callers of the old wxPython workaround. Qt positions and
    sizes its windows correctly, so there is nothing to correct.

    :param _hwnd: Native window handle. It is ignored.
    :type _hwnd: object

    :returns: Four zero offsets.
    :rtype: tuple[int, int, int, int]
    """

    return 0, 0, 0, 0
