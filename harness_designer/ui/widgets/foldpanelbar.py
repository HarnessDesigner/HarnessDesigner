# © 2025-2026 Kevin G. Schlosser

"""
FoldPanelBar, a PySide6 port of the wxPython AGW FoldPanelBar widget.

A fold panel bar is a column (or row) of sections, each with a clickable
caption bar that collapses or expands its content. The method names of the
original are kept::

    bar = FoldPanelBar(parent, agwStyle=FPB_VERTICAL)
    fp = bar.AddFoldPanel("Title", collapsed=False)
    bar.AddFoldPanelWindow(fp, some_widget)
    bar.AddFoldPanelSeparator(fp)
    bar.Collapse(fp)
    bar.Expand(fp)
    bar.ApplyCaptionStyleAll(style)

:class:`CaptionBarStyle` keeps all of its setter and getter methods.
"""

import base64

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui
from ... import check_types as _check_types

# ---------------------------------------------------------------------------
# Embedded icons (same PNG data as the original, decoded once at import)
# ---------------------------------------------------------------------------
_EXPANDED_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAABHNCSVQICAgIfAhkiAAAAEJJ"
    "REFUOI1jZGRiZqAEMFGke1AYwIIu8P/f3/+4FDMyMTNS3QUYBmCzBZ84bQIR3TZcttPOBci2"
    "4rOdKi5gHM0LDACevARXGc9htQAAAABJRU5ErkJggg=="
)
_COLLAPSED_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAABHNCSVQICAgIfAhkiAAAADdJ"
    "REFUOI1jZGRiZqAEMFGke/Ab8P/f3/8D5wKY7YRcQRsXoNuKzxXUdwEu23CJU+wCxtG8wAAA"
    "mvUb+vltJD8AAAAASUVORK5CYII="
)


@_check_types.do
def _load_icon_pixmap(b64: str) -> QtGui.QPixmap:
    """
    Decode a base64 encoded image into a pixmap.

    :param b64: The image data.
    :type b64: str

    :returns: The pixmap.
    :rtype: :class:`~PySide6.QtGui.QPixmap`
    """

    data = base64.b64decode(b64)
    img = QtGui.QImage.fromData(data)
    return QtGui.QPixmap.fromImage(img)


_EXPANDED_PIXMAP: QtGui.QPixmap | None = None
_COLLAPSED_PIXMAP: QtGui.QPixmap | None = None


@_check_types.do
def _get_icons() -> tuple[QtGui.QPixmap, QtGui.QPixmap]:
    """
    The expanded and collapsed arrow icons, decoded on the first call.

    :returns: ``(expanded, collapsed)``.
    :rtype: tuple[QPixmap, QPixmap]
    """

    global _EXPANDED_PIXMAP, _COLLAPSED_PIXMAP

    if _EXPANDED_PIXMAP is None:
        _EXPANDED_PIXMAP = _load_icon_pixmap(_EXPANDED_PNG_B64)
        _COLLAPSED_PIXMAP = _load_icon_pixmap(_COLLAPSED_PNG_B64)

    return _EXPANDED_PIXMAP, _COLLAPSED_PIXMAP


# ---------------------------------------------------------------------------
# Constants (identical values to the originals)
# ---------------------------------------------------------------------------
CAPTIONBAR_NOSTYLE = 0
CAPTIONBAR_GRADIENT_V = 1
CAPTIONBAR_GRADIENT_H = 2
CAPTIONBAR_SINGLE = 3
CAPTIONBAR_RECTANGLE = 4
CAPTIONBAR_FILLED_RECTANGLE = 5

FPB_EXTRA_X = 10
FPB_EXTRA_Y = 4
FPB_BMP_RIGHTSPACE = 2

FPB_SINGLE_FOLD = 0x0001
FPB_COLLAPSE_TO_BOTTOM = 0x0002
FPB_EXCLUSIVE_FOLD = 0x0004
FPB_HORIZONTAL = 0x0008
FPB_VERTICAL = 0x0010

FPB_ALIGN_LEFT = 0
FPB_ALIGN_WIDTH = 1

FPB_DEFAULT_LEFTSPACING = 5
FPB_DEFAULT_RIGHTSPACING = 10
FPB_DEFAULT_SPACING = 8
FPB_DEFAULT_LEFTLINESPACING = 2
FPB_DEFAULT_RIGHTLINESPACING = 2


# ---------------------------------------------------------------------------
# CaptionBarStyle  (pure Python — no wx types)
# ---------------------------------------------------------------------------
class CaptionBarStyle:
    """
    The look of a :class:`CaptionBar`: font, colours and background style.

    Each setting remembers whether it was set, so that defaults can be filled in
    for the others.
    """

    @_check_types.do
    def __init__(self):
        """
        Create a style with nothing set and a vertical gradient.
        """

        self._captionFont: QtGui.QFont | None = None
        self._textColour:  QtGui.QColor | None = None
        self._firstColour: QtGui.QColor | None = None
        self._secondColour: QtGui.QColor | None = None

        self._captionFontUsed = False
        self._firstColourUsed = False
        self._secondColourUsed = False
        self._textColourUsed = False
        self._captionStyleUsed = False
        self._captionStyle = CAPTIONBAR_GRADIENT_V

    @_check_types.do
    def ResetDefaults(self) -> None:
        """
        Mark every setting as not set and restore the vertical gradient.
        """

        self._firstColourUsed = False
        self._secondColourUsed = False
        self._textColourUsed = False
        self._captionFontUsed = False
        self._captionStyleUsed = False
        self._captionStyle = CAPTIONBAR_GRADIENT_V

    # Font
    @_check_types.do
    def SetCaptionFont(self, font: QtGui.QFont) -> None:
        """
        Set the caption font.

        :param font: The font.
        :type font: :class:`~PySide6.QtGui.QFont`
        """

        self._captionFont = font
        self._captionFontUsed = True

    @_check_types.do
    def CaptionFontUsed(self) -> bool:
        """
        Whether a caption font has been set.

        :returns: ``True`` when set.
        :rtype: bool
        """

        return self._captionFontUsed

    @_check_types.do
    def GetCaptionFont(self) -> QtGui.QFont:
        """
        The caption font.

        :returns: The font; ``None`` if it was never set.
        :rtype: :class:`~PySide6.QtGui.QFont`
        """

        return self._captionFont

    # First colour
    @_check_types.do
    def SetFirstColour(self, colour: QtGui.QColor) -> None:
        """
        Set the first background colour.

        :param colour: The colour.
        :type colour: :class:`~PySide6.QtGui.QColor`
        """

        self._firstColour = colour
        self._firstColourUsed = True

    @_check_types.do
    def FirstColourUsed(self) -> bool:
        """
        Whether the first colour has been set.

        :returns: ``True`` when set.
        :rtype: bool
        """

        return self._firstColourUsed

    @_check_types.do
    def GetFirstColour(self) -> QtGui.QColor:
        """
        The first background colour.

        :returns: The colour; ``None`` if it was never set.
        :rtype: :class:`~PySide6.QtGui.QColor`
        """

        return self._firstColour

    # Second colour
    @_check_types.do
    def SetSecondColour(self, colour: QtGui.QColor) -> None:
        """
        Set the second background colour.

        :param colour: The colour.
        :type colour: :class:`~PySide6.QtGui.QColor`
        """

        self._secondColour = colour
        self._secondColourUsed = True

    @_check_types.do
    def SecondColourUsed(self) -> bool:
        """
        Whether the second colour has been set.

        :returns: ``True`` when set.
        :rtype: bool
        """

        return self._secondColourUsed

    @_check_types.do
    def GetSecondColour(self) -> QtGui.QColor:
        """
        The second background colour.

        :returns: The colour; ``None`` if it was never set.
        :rtype: :class:`~PySide6.QtGui.QColor`
        """

        return self._secondColour

    # Caption (text) colour
    @_check_types.do
    def SetCaptionColour(self, colour: QtGui.QColor) -> None:
        """
        Set the colour of the caption text.

        :param colour: The colour.
        :type colour: :class:`~PySide6.QtGui.QColor`
        """

        self._textColour = colour
        self._textColourUsed = True

    @_check_types.do
    def CaptionColourUsed(self) -> bool:
        """
        Whether the text colour has been set.

        :returns: ``True`` when set.
        :rtype: bool
        """

        return self._textColourUsed

    @_check_types.do
    def GetCaptionColour(self) -> QtGui.QColor:
        """
        The colour of the caption text.

        :returns: The colour; ``None`` if it was never set.
        :rtype: :class:`~PySide6.QtGui.QColor`
        """

        return self._textColour

    # Caption style
    @_check_types.do
    def SetCaptionStyle(self, style: int) -> None:
        """
        Set how the caption background is drawn.

        :param style: One of the ``CAPTIONBAR_*`` constants.
        :type style: int
        """

        self._captionStyle = style
        self._captionStyleUsed = True

    @_check_types.do
    def CaptionStyleUsed(self) -> bool:
        """
        Whether the background style has been set.

        :returns: ``True`` when set.
        :rtype: bool
        """

        return self._captionStyleUsed

    @_check_types.do
    def GetCaptionStyle(self) -> int:
        """
        How the caption background is drawn.

        :returns: One of the ``CAPTIONBAR_*`` constants.
        :rtype: int
        """

        return self._captionStyle


EmptyCaptionBarStyle = CaptionBarStyle()


# ---------------------------------------------------------------------------
# CaptionBar
# ---------------------------------------------------------------------------
class CaptionBar(QtWidgets.QWidget):
    """
    Clickable caption strip with a collapse / expand arrow.

    Public attributes:

    * caption_toggled: Signal carrying the bar itself, emitted when the user asks
                       to collapse or expand.
    """

    # Emitted when the user clicks to collapse or expand
    caption_toggled: QtCore.SignalInstance = QtCore.Signal(object)   # passes self (the CaptionBar)

    _ICON_W = 16
    _ICON_H = 16

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, caption: str = '',
                 cbstyle: CaptionBarStyle | None = None,
                 rightIndent: int = FPB_BMP_RIGHTSPACE,
                 collapsed: bool = False):
        """
        Create the caption strip.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param caption: Caption text.
        :type caption: str

        :param cbstyle: Style to use; ``None`` for the shared empty style.
        :type cbstyle: :class:`CaptionBarStyle` | None

        :param rightIndent: Gap in pixels between the arrow and the edge.
        :type rightIndent: int

        :param collapsed: ``True`` to start with the collapsed arrow.
        :type collapsed: bool
        """

        super().__init__(parent)
        self.setMinimumSize(20, 20)
        self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.ArrowCursor))
        self.setMouseTracking(True)

        self._caption = caption
        self._collapsed = collapsed
        self._rightIndent = rightIndent
        self._style: CaptionBarStyle = CaptionBarStyle()
        self._expanded_pm, self._collapsed_pm = _get_icons()

        self.ApplyCaptionStyle(cbstyle, applyDefault=True)

    # ------------------------------------------------------------------
    # Style
    # ------------------------------------------------------------------
    @_check_types.do
    def ApplyCaptionStyle(self, cbstyle: CaptionBarStyle | None = None,
                          applyDefault: bool = True) -> None:
        """
        Use a style and repaint.

        :param cbstyle: The style; ``None`` for the shared empty style.
        :type cbstyle: :class:`CaptionBarStyle` | None

        :param applyDefault: ``True`` to fill every unset setting of the style with a
                             default. This changes the style object that was passed.
        :type applyDefault: bool
        """

        if cbstyle is None:
            cbstyle = EmptyCaptionBarStyle

        if applyDefault:
            if not cbstyle.FirstColourUsed():
                cbstyle.SetFirstColour(QtGui.QColor(QtCore.Qt.GlobalColor.white))

            if not cbstyle.SecondColourUsed():

                if self.parent():
                    bg = self.parent().palette().color(self.parent().backgroundRole())
                else:
                    bg = QtGui.QColor(180, 180, 180)

                r = min(255, (bg.red() >> 1) + 20)
                g = min(255, (bg.green() >> 1) + 20)
                b = min(255, (bg.blue() >> 1) + 20)
                cbstyle.SetSecondColour(QtGui.QColor(r, g, b))

            if not cbstyle.CaptionColourUsed():
                cbstyle.SetCaptionColour(QtGui.QColor(QtCore.Qt.GlobalColor.black))

            if not cbstyle.CaptionFontUsed():
                cbstyle.SetCaptionFont(self.font())

            if not cbstyle.CaptionStyleUsed():
                cbstyle.SetCaptionStyle(CAPTIONBAR_GRADIENT_V)

        self._style = cbstyle
        self.update()

    @_check_types.do
    def SetCaptionStyle(self, cbstyle: CaptionBarStyle | None = None,
                        applyDefault: bool = True) -> None:
        """
        Use a style and repaint (same as :meth:`ApplyCaptionStyle`).

        :param cbstyle: The style; ``None`` for the shared empty style.
        :type cbstyle: :class:`CaptionBarStyle` | None

        :param applyDefault: ``True`` to fill unset settings with defaults.
        :type applyDefault: bool
        """

        self.ApplyCaptionStyle(cbstyle, applyDefault)

    @_check_types.do
    def GetCaptionStyle(self) -> CaptionBarStyle:
        """
        The style in use.

        :returns: The style.
        :rtype: :class:`CaptionBarStyle`
        """

        return self._style

    # ------------------------------------------------------------------
    # State
    # ------------------------------------------------------------------
    @_check_types.do
    def IsCollapsed(self) -> bool:
        """
        Whether the bar shows the collapsed state.

        :returns: ``True`` when collapsed.
        :rtype: bool
        """

        return self._collapsed

    @_check_types.do
    def Collapse(self) -> None:
        """
        Switch to the collapsed state and repaint.
        """

        self._collapsed = True
        self.update()

    @_check_types.do
    def Expand(self) -> None:
        """
        Switch to the expanded state and repaint.
        """

        self._collapsed = False
        self.update()

    @_check_types.do
    def SetRightIndent(self, pixels: int) -> None:
        """
        Set the gap between the arrow and the edge.

        :param pixels: The gap; must not be negative.
        :type pixels: int

        :raises AssertionError: *pixels* is negative.
        """

        assert pixels >= 0
        self._rightIndent = pixels
        self.update()

    @_check_types.do
    def SetBoldFont(self) -> None:
        """
        Make the widget's font bold.
        """

        f = self.font()
        f.setBold(True)
        self.setFont(f)

    @_check_types.do
    def SetNormalFont(self) -> None:
        """
        Make the widget's font not bold.
        """

        f = self.font()
        f.setBold(False)
        self.setFont(f)

    @_check_types.do
    def IsVertical(self) -> bool:
        """
        Whether the enclosing bar stacks its panels vertically.

        :returns: The bar's orientation; ``True`` when there is no enclosing bar.
        :rtype: bool
        """

        bar = self._fold_panel_bar()
        if bar is not None:
            return bar.IsVertical()

        return True

    @_check_types.do
    def _fold_panel_bar(self) -> "FoldPanelBar":
        """
        Find the fold panel bar that contains this caption.

        :returns: The first ancestor that is a :class:`FoldPanelBar`, else ``None``.
        :rtype: :class:`FoldPanelBar`
        """

        # CaptionBar -> FoldPanelItem -> (inner panel of) FoldPanelBar
        p = self.parent()
        while p is not None:
            if isinstance(p, FoldPanelBar):
                return p

            p = p.parent()

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------
    @_check_types.do
    def sizeHint(self) -> QtCore.QSize:
        """
        The size needed for the caption text and the arrow.

        :returns: The size; width and height of the text swap when horizontal.
        :rtype: :class:`~PySide6.QtCore.QSize`
        """

        fm = QtGui.QFontMetrics(self._style.GetCaptionFont() or self.font())
        if self.IsVertical():
            tw = fm.horizontalAdvance(self._caption)
            th = fm.height()
        else:
            th = fm.horizontalAdvance(self._caption)
            tw = fm.height()
        w = max(tw, self._ICON_W) + FPB_EXTRA_X
        h = max(th, self._ICON_H) + FPB_EXTRA_Y
        return QtCore.QSize(w, h)

    @_check_types.do
    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        """
        Draw the background, the caption text and the arrow.

        In a horizontal bar the text is drawn rotated by 90 degrees.

        :param event: The paint event.
        :type event: :class:`~PySide6.QtGui.QPaintEvent`
        """

        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, False)
        rect = self.rect()
        vertical = self.IsVertical()

        self._fill_background(painter, rect)

        # Draw caption text
        font = self._style.GetCaptionFont() or self.font()
        painter.setFont(font)
        painter.setPen(
            QtGui.QPen(self._style.GetCaptionColour() or
                       QtGui.QColor(QtCore.Qt.GlobalColor.black)))

        if vertical:
            painter.drawText(4, FPB_EXTRA_Y // 2,
                             rect.width(), rect.height(),
                             QtCore.Qt.AlignmentFlag.AlignVCenter |
                             QtCore.Qt.AlignmentFlag.AlignLeft,
                             self._caption)
        else:
            painter.save()
            painter.translate(FPB_EXTRA_Y // 2, rect.bottom() - 4)
            painter.rotate(-90)
            painter.drawText(0, 0, self._caption)
            painter.restore()

        # Draw collapse/expand icon
        pm = self._collapsed_pm if self._collapsed else self._expanded_pm
        if not pm.isNull():
            iw, ih = pm.width(), pm.height()
            if vertical:
                x = rect.right() - iw - self._rightIndent
                y = (rect.height() - ih) // 2
            else:
                x = (rect.width() - iw) // 2
                y = self._rightIndent

            painter.drawPixmap(x, y, pm)

        painter.end()

    @_check_types.do
    def _fill_background(self, painter: QtGui.QPainter, rect: QtCore.QRect) -> None:
        """
        Paint the background in the style's caption style.

        :param painter: Painter to draw with.
        :type painter: :class:`~PySide6.QtGui.QPainter`

        :param rect: Area to fill.
        :type rect: :class:`~PySide6.QtCore.QRect`
        """

        style = self._style.GetCaptionStyle()
        c1 = self._style.GetFirstColour() or QtGui.QColor(QtCore.Qt.GlobalColor.white)
        c2 = self._style.GetSecondColour() or QtGui.QColor(180, 180, 180)
        vertical = self.IsVertical()

        if style == CAPTIONBAR_GRADIENT_V:
            grad = QtGui.QLinearGradient(rect.left(), rect.top(),
                                         rect.left() if vertical else rect.right(),
                                         rect.bottom() if vertical else rect.top())

            grad.setColorAt(0.0, c1)
            grad.setColorAt(1.0, c2)
            painter.fillRect(rect, QtGui.QBrush(grad))

        elif style == CAPTIONBAR_GRADIENT_H:
            grad = QtGui.QLinearGradient(rect.left(), rect.top(),
                                         rect.right() if vertical else rect.left(),
                                         rect.top() if vertical else rect.bottom())

            grad.setColorAt(0.0, c1)
            grad.setColorAt(1.0, c2)
            painter.fillRect(rect, QtGui.QBrush(grad))

        elif style == CAPTIONBAR_SINGLE:
            painter.fillRect(rect, QtGui.QBrush(c1))

        elif style in (CAPTIONBAR_RECTANGLE, CAPTIONBAR_FILLED_RECTANGLE):
            if style == CAPTIONBAR_RECTANGLE:
                fill = self.parent().palette().window().color()
            else:
                fill = c1

            painter.fillRect(rect, QtGui.QBrush(fill))
            painter.setPen(QtGui.QPen(c2))
            painter.drawRect(rect.adjusted(0, 0, -1, -2))

        else:
            painter.fillRect(rect, QtGui.QBrush(c1))

    # ------------------------------------------------------------------
    # Mouse events
    # ------------------------------------------------------------------
    @_check_types.do
    def _icon_hit(self, pos: QtCore.QPoint) -> bool:
        """
        Whether a position is in the arrow's end of the bar.

        :param pos: Position within the bar.
        :type pos: :class:`~PySide6.QtCore.QPoint`

        :returns: ``True`` when it is.
        :rtype: bool
        """

        rect = self.rect()
        iw = self._ICON_W
        vertical = self.IsVertical()
        if vertical:
            drw = rect.width() - iw - self._rightIndent
            return pos.x() > drw

        return pos.y() < (self._ICON_H + self._rightIndent)

    @_check_types.do
    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Ask for a toggle when the arrow is left clicked.

        :param event: The mouse event.
        :type event: :class:`~PySide6.QtGui.QMouseEvent`
        """

        if (
            event.button() == QtCore.Qt.MouseButton.LeftButton and
            self._icon_hit(event.position().toPoint())
        ):
            self.caption_toggled.emit(self)

        super().mousePressEvent(event)

    @_check_types.do
    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Ask for a toggle on a left double click anywhere on the bar.

        :param event: The mouse event.
        :type event: :class:`~PySide6.QtGui.QMouseEvent`
        """

        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.ArrowCursor))
            self.caption_toggled.emit(self)
        super().mouseDoubleClickEvent(event)

    @_check_types.do
    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Show a pointing hand cursor over the arrow.

        :param event: The mouse event.
        :type event: :class:`~PySide6.QtGui.QMouseEvent`
        """

        if self._icon_hit(event.position().toPoint()):
            self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        else:
            self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.ArrowCursor))
        super().mouseMoveEvent(event)

    @_check_types.do
    def leaveEvent(self, event: QtCore.QEvent) -> None:
        """
        Restore the arrow cursor when the pointer leaves.

        :param event: The leave event.
        :type event: :class:`~PySide6.QtCore.QEvent`
        """

        self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.ArrowCursor))
        super().leaveEvent(event)


# ---------------------------------------------------------------------------
# FoldWindowItem  (pure data / geometry helper — no wx base class)
# ---------------------------------------------------------------------------
class FoldWindowItem:
    """
    Track a single child (window or separator) inside a :class:`FoldPanelItem`.
    """

    @_check_types.do
    def __init__(self, parent: "FoldPanelItem", window: QtWidgets.QWidget | None, **kw):
        """
        Store the child and its layout settings.

        The keyword arguments are:

        * Type: ``'WINDOW'`` or ``'SEPARATOR'`` (required).
        * flags: ``FPB_ALIGN_*`` flags; default ``FPB_ALIGN_WIDTH``.
        * spacing: Gap before the child.
        * leftSpacing: Gap on the left.
        * rightSpacing: Gap on the right.
        * y: Position of a separator line; default 0.
        * colour: Colour of a separator line; default black.

        :param parent: The panel item holding the child.
        :type parent: :class:`FoldPanelItem`

        :param window: The child widget, ``None`` for a separator.
        :type window: :class:`~PySide6.QtWidgets.QWidget` | None

        :param kw: The settings listed above.

        :raises ValueError: ``Type`` is missing or not one of the two values.
        """

        typ = kw.get('Type')

        if typ not in ('WINDOW', 'SEPARATOR'):
            raise ValueError(
                f'FoldWindowItem Type must be WINDOW or SEPARATOR, got {typ!r}')

        self._type = typ
        self._parent = parent
        self._wnd = window
        self._flags = kw.get('flags', FPB_ALIGN_WIDTH)
        self._spacing = kw.get('spacing', FPB_DEFAULT_SPACING)
        self._leftSpacing = kw.get('leftSpacing', FPB_DEFAULT_LEFTSPACING)
        self._rightSpacing = kw.get('rightSpacing', FPB_DEFAULT_RIGHTSPACING)
        self._lineY = kw.get('y',          0)
        self._sepLineColour = kw.get('colour',  QtGui.QColor(QtCore.Qt.GlobalColor.black))
        self._lineLength = 0

    @_check_types.do
    def GetType(self) -> str:
        """
        The kind of child.

        :returns: ``'WINDOW'`` or ``'SEPARATOR'``.
        :rtype: str
        """

        return self._type

    @_check_types.do
    def GetLineY(self) -> int:
        """
        The stored position of a separator line.

        :returns: Position along the panel.
        :rtype: int
        """

        return self._lineY

    @_check_types.do
    def GetLineLength(self) -> int:
        """
        The length of a separator line.

        :returns: Length in pixels, set by :meth:`ResizeItem`.
        :rtype: int
        """

        return self._lineLength

    @_check_types.do
    def GetLineColour(self) -> QtGui.QColor:
        """
        The colour of a separator line.

        :returns: The colour.
        :rtype: :class:`~PySide6.QtGui.QColor`
        """

        return self._sepLineColour

    @_check_types.do
    def GetLeftSpacing(self) -> int:
        """
        The gap on the left of the child.

        :returns: Pixels.
        :rtype: int
        """

        return self._leftSpacing

    @_check_types.do
    def GetRightSpacing(self) -> int:
        """
        The gap on the right of the child.

        :returns: Pixels.
        :rtype: int
        """

        return self._rightSpacing

    @_check_types.do
    def GetSpacing(self) -> int:
        """
        The gap before the child.

        :returns: Pixels.
        :rtype: int
        """

        return self._spacing

    @_check_types.do
    def GetWindowLength(self, vertical: bool = True) -> int:
        """
        The room the child takes along the panel, its gap included.

        :param vertical: ``True`` for a vertical bar (height), else width.
        :type vertical: bool

        :returns: Length in pixels; 0 for a window item without a window.
        :rtype: int
        """

        if self._type == 'WINDOW' and self._wnd:
            sz = self._wnd.size()

            if vertical:
                return sz.height() + self._spacing

            return sz.width() + self._spacing

        elif self._type == 'SEPARATOR':
            return 1 + self._spacing

        return 0

    @_check_types.do
    def ResizeItem(self, size: int, vertical: bool = True) -> None:
        """
        Fit the child across the panel when it is aligned to the panel's width.

        :param size: Available width of a vertical bar, or height of a horizontal one.
        :type size: int

        :param vertical: ``True`` for a vertical bar.
        :type vertical: bool
        """

        if self._flags & FPB_ALIGN_WIDTH:
            my_size = max(10, size - self._leftSpacing - self._rightSpacing)

            if self._type == 'SEPARATOR':
                self._lineLength = my_size
            elif self._wnd:
                if vertical:
                    self._wnd.setFixedWidth(my_size)
                else:
                    self._wnd.setFixedHeight(my_size)


# ---------------------------------------------------------------------------
# FoldPanelItem
# ---------------------------------------------------------------------------
class FoldPanelItem(QtWidgets.QWidget):
    """
    One collapsible section: a caption bar and a content area.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, caption: str = '',
                 cbstyle: CaptionBarStyle | None = None,
                 collapsed: bool = False):
        """
        Create the section and its caption bar.

        :param parent: Parent widget, the fold panel bar.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param caption: Caption text.
        :type caption: str

        :param cbstyle: Caption style; ``None`` for the shared empty style.
        :type cbstyle: :class:`CaptionBarStyle` | None

        :param collapsed: Initial state of the caption bar.
        :type collapsed: bool
        """

        super().__init__(parent)
        self.setMinimumSize(1, 1)

        self._UserSize = 0
        self._PanelSize = 0
        self._LastInsertPos = 0
        self._itemPos = 0
        self._userSized = False
        self._items: list[FoldWindowItem] = []

        if cbstyle is None:
            cbstyle = EmptyCaptionBarStyle

        self._captionBar = CaptionBar(self, caption=caption, cbstyle=cbstyle,
                                      collapsed=collapsed)

        self._captionBar.caption_toggled.connect(self._on_caption_toggle)

        # Initial panel size = caption height
        self._PanelSize = self._captionBar.sizeHint().height()
        self._LastInsertPos = self._PanelSize

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    @_check_types.do
    def _on_caption_toggle(self, bar: CaptionBar) -> None:
        """
        Ask the fold panel bar to collapse or expand this section.

        :param bar: The caption bar that was clicked.
        :type bar: :class:`CaptionBar`
        """

        # Bubble up to FoldPanelBar
        fpb = self._fold_panel_bar()
        if fpb is None:
            return

        if bar.IsCollapsed():
            fpb.Expand(self)
        else:
            fpb.Collapse(self)

    @_check_types.do
    def _fold_panel_bar(self) -> "FoldPanelBar":
        """
        Find the fold panel bar that contains this section.

        :returns: The first ancestor that is a :class:`FoldPanelBar`, else ``None``.
        :rtype: :class:`FoldPanelBar`
        """

        p = self.parent()
        while p is not None:
            if isinstance(p, FoldPanelBar):
                return p

            p = p.parent()

    # ------------------------------------------------------------------
    # Geometry
    # ------------------------------------------------------------------
    @_check_types.do
    def IsVertical(self) -> bool:
        """
        Whether the enclosing bar stacks its panels vertically.

        :returns: The bar's orientation; ``True`` when there is no enclosing bar.
        :rtype: bool
        """

        fpb = self._fold_panel_bar()
        if fpb:
            return fpb.IsVertical()

        return True

    @_check_types.do
    def IsExpanded(self) -> bool:
        """
        Whether the section is expanded.

        :returns: ``True`` when expanded.
        :rtype: bool
        """

        return not self._captionBar.IsCollapsed()

    @_check_types.do
    def GetItemPos(self) -> int:
        """
        The position of the section along the bar.

        :returns: The position last given to :meth:`Reposition`.
        :rtype: int
        """

        return self._itemPos

    @_check_types.do
    def GetPanelLength(self) -> int:
        """
        The length the section takes along the bar.

        :returns: The caption length when collapsed, otherwise the full length.
        :rtype: int
        """

        if self._captionBar.IsCollapsed():
            return self.GetCaptionLength()

        if self._userSized:
            return self._UserSize

        return self._PanelSize

    @_check_types.do
    def GetCaptionLength(self) -> int:
        """
        The length of the caption bar along the fold panel bar.

        :returns: Its height when vertical, its width when horizontal.
        :rtype: int
        """

        sz = self._captionBar.sizeHint()

        if self.IsVertical():
            return sz.height()

        return sz.width()

    @_check_types.do
    def Reposition(self, pos: int) -> int:
        """
        Move the section along the bar.

        :param pos: The new position.
        :type pos: int

        :returns: The length of the section.
        :rtype: int
        """

        vertical = self.IsVertical()
        if vertical:
            self.move(0, pos)
        else:
            self.move(pos, 0)

        self._itemPos = pos

        return self.GetPanelLength()

    @_check_types.do
    def ResizePanel(self) -> None:
        """
        Size the section, its caption and its children to the current state.
        """

        vertical = self.IsVertical()
        parent_size = self.parent().size()

        if self._captionBar.IsCollapsed():
            cap_len = self.GetCaptionLength()
            self._PanelSize = cap_len

            if vertical:
                self.resize(parent_size.width(), cap_len)
                self._captionBar.resize(parent_size.width(),
                                        self._captionBar.sizeHint().height())
            else:
                self.resize(cap_len, parent_size.height())
                self._captionBar.resize(self._captionBar.sizeHint().width(),
                                        parent_size.height())
        else:
            if vertical:
                cap_h = self._captionBar.sizeHint().height()
            else:
                cap_h = self._captionBar.sizeHint().width()

            content_len = self._LastInsertPos
            total = cap_h + content_len
            self._PanelSize = total

            if self._UserSize:
                total = self._UserSize

            if vertical:
                self.resize(parent_size.width(), total)
                self._captionBar.resize(parent_size.width(), cap_h)
            else:
                self.resize(total, parent_size.height())
                self._captionBar.resize(cap_h, parent_size.height())

            # Resize child windows
            if vertical:
                available = parent_size.width()
            else:
                available = parent_size.height()

            for item in self._items:
                item.ResizeItem(available, vertical)

        self.update()

    # ------------------------------------------------------------------
    # Adding content
    # ------------------------------------------------------------------
    @_check_types.do
    def AddWindow(self, window: QtWidgets.QWidget, flags: int = FPB_ALIGN_WIDTH,
                  spacing: int = FPB_DEFAULT_SPACING,
                  leftSpacing: int = FPB_DEFAULT_LEFTLINESPACING,
                  rightSpacing: int = FPB_DEFAULT_RIGHTLINESPACING) -> None:
        """
        Add a widget to the content area below what is already there.

        :param window: The widget; it is reparented to the section.
        :type window: :class:`~PySide6.QtWidgets.QWidget`

        :param flags: ``FPB_ALIGN_*`` flags.
        :type flags: int

        :param spacing: Gap before the widget.
        :type spacing: int

        :param leftSpacing: Gap on the left.
        :type leftSpacing: int

        :param rightSpacing: Gap on the right.
        :type rightSpacing: int
        """

        wi = FoldWindowItem(self, window, Type='WINDOW', flags=flags,
                            spacing=spacing, leftSpacing=leftSpacing,
                            rightSpacing=rightSpacing)

        self._items.append(wi)
        window.setParent(self)

        vertical = self.IsVertical()

        if vertical:
            xpos = leftSpacing
            ypos = self._LastInsertPos + spacing
        else:
            xpos = self._LastInsertPos + spacing
            ypos = leftSpacing

        window.move(xpos, ypos)
        window.show()

        self._LastInsertPos += wi.GetWindowLength(vertical)
        self.ResizePanel()

    @_check_types.do
    def AddSeparator(self, colour: QtGui.QColor | None = None, spacing: int = FPB_DEFAULT_SPACING,
                     leftSpacing: int = FPB_DEFAULT_LEFTSPACING,
                     rightSpacing: int = FPB_DEFAULT_RIGHTSPACING) -> None:
        """
        Add a separator line to the content area.

        :param colour: Line colour; ``None`` for black.
        :type colour: :class:`~PySide6.QtGui.QColor` | None

        :param spacing: Gap before the line.
        :type spacing: int

        :param leftSpacing: Gap on the left.
        :type leftSpacing: int

        :param rightSpacing: Gap on the right.
        :type rightSpacing: int
        """

        if colour is None:
            colour = QtGui.QColor(QtCore.Qt.GlobalColor.black)

        wi = FoldWindowItem(self, window=None, Type='SEPARATOR',
                            flags=FPB_ALIGN_WIDTH, y=self._LastInsertPos,
                            colour=colour, spacing=spacing,
                            leftSpacing=leftSpacing, rightSpacing=rightSpacing)

        self._items.append(wi)
        self._LastInsertPos += wi.GetWindowLength(self.IsVertical())
        self.ResizePanel()

    # ------------------------------------------------------------------
    # Style delegation
    # ------------------------------------------------------------------
    @_check_types.do
    def ApplyCaptionStyle(self, cbstyle: CaptionBarStyle) -> None:
        """
        Apply a style to the section's caption bar.

        :param cbstyle: The style.
        :type cbstyle: :class:`CaptionBarStyle`
        """

        self._captionBar.SetCaptionStyle(cbstyle)

    @_check_types.do
    def GetCaptionStyle(self) -> CaptionBarStyle:
        """
        The style of the section's caption bar.

        :returns: The style.
        :rtype: :class:`CaptionBarStyle`
        """

        return self._captionBar.GetCaptionStyle()

    # ------------------------------------------------------------------
    # Collapse / Expand (called by FoldPanelBar)
    # ------------------------------------------------------------------
    @_check_types.do
    def Collapse(self) -> None:
        """
        Collapse the section and resize it.
        """

        self._captionBar.Collapse()
        self.ResizePanel()

    @_check_types.do
    def Expand(self) -> None:
        """
        Expand the section and resize it.
        """

        self._captionBar.Expand()
        self.ResizePanel()

    # ------------------------------------------------------------------
    # Paint separators
    # ------------------------------------------------------------------
    @_check_types.do
    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        """
        Draw the separator lines.

        :param event: The paint event.
        :type event: :class:`~PySide6.QtGui.QPaintEvent`
        """

        painter = QtGui.QPainter(self)
        vertical = self.IsVertical()

        for item in self._items:
            if item.GetType() == 'SEPARATOR':
                painter.setPen(
                    QtGui.QPen(item.GetLineColour(), 1, QtCore.Qt.PenStyle.SolidLine))

                a = item.GetLeftSpacing()
                b = item.GetLineY() + item.GetSpacing()
                c = item.GetLineLength()
                d = a + c

                if vertical:
                    painter.drawLine(a, b, d, b)
                else:
                    painter.drawLine(b, a, b, d)

        painter.end()


# ---------------------------------------------------------------------------
# FoldPanelBar
# ---------------------------------------------------------------------------
class FoldPanelBar(QtWidgets.QWidget):
    """
    Container for multiple collapsible :class:`FoldPanelItem` sections.

    Replacement for ``wx.lib.agw.foldpanelbar.FoldPanelBar``.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None, agwStyle: int = 0):
        """
        Create an empty bar.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param agwStyle: ``FPB_*`` style flags; vertical when no orientation is given.
        :type agwStyle: int
        """

        super().__init__(parent)

        if not agwStyle & (FPB_HORIZONTAL | FPB_VERTICAL):
            agwStyle |= FPB_VERTICAL

        self._isVertical = bool(agwStyle & FPB_VERTICAL)
        self._agwStyle = agwStyle
        self._panels: list[FoldPanelItem] = []
        self._cbstyle: CaptionBarStyle | None = None

        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                           QtWidgets.QSizePolicy.Policy.Expanding)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    @_check_types.do
    def IsVertical(self) -> bool:
        """
        Whether the sections are stacked vertically.

        :returns: ``True`` when vertical.
        :rtype: bool
        """

        return self._isVertical

    @_check_types.do
    def AddFoldPanel(self, caption: str = '', collapsed: bool = False,
                     foldIcons: None = None,   # NOQA IGNORED
                     cbstyle: CaptionBarStyle | None = None) -> FoldPanelItem:
        """
        Add a new section after the existing ones.

        :param caption: Caption text.
        :type caption: str

        :param collapsed: Initial state of the caption bar.
        :type collapsed: bool

        :param foldIcons: Ignored; kept from the original API.
        :type foldIcons: None

        :param cbstyle: Caption style.
        :type cbstyle: :class:`CaptionBarStyle` | None

        :returns: The new section.
        :rtype: :class:`FoldPanelItem`
        """

        if cbstyle is None:
            cbstyle = EmptyCaptionBarStyle
        else:
            cbstyle = self._cbstyle

        item = FoldPanelItem(
            self, caption=caption, cbstyle=cbstyle, collapsed=collapsed)

        pos = 0
        if self._panels:
            last = self._panels[-1]
            pos = last.GetItemPos() + last.GetPanelLength()

        item.Reposition(pos)
        item.show()
        self._panels.append(item)

        return item

    @_check_types.do
    def AddFoldPanelWindow(self, panel: FoldPanelItem, window: QtWidgets.QWidget,
                           flags: int = FPB_ALIGN_WIDTH,
                           spacing: int = FPB_DEFAULT_SPACING,
                           leftSpacing: int = FPB_DEFAULT_LEFTLINESPACING,
                           rightSpacing: int = FPB_DEFAULT_RIGHTLINESPACING) -> int:
        """
        Add a widget to a section.

        :param panel: The section.
        :type panel: :class:`FoldPanelItem`

        :param window: The widget.
        :type window: :class:`~PySide6.QtWidgets.QWidget`

        :param flags: ``FPB_ALIGN_*`` flags.
        :type flags: int

        :param spacing: Gap before the widget.
        :type spacing: int

        :param leftSpacing: Gap on the left.
        :type leftSpacing: int

        :param rightSpacing: Gap on the right.
        :type rightSpacing: int

        :returns: Always 0.
        :rtype: int

        :raises ValueError: *panel* does not belong to this bar.
        """

        if panel not in self._panels:
            raise ValueError(
                f'Invalid panel passed to AddFoldPanelWindow: {panel!r}')

        panel.AddWindow(window, flags, spacing, leftSpacing, rightSpacing)

        return 0

    @_check_types.do
    def AddFoldPanelSeparator(self, panel: FoldPanelItem, colour: QtGui.QColor | None = None,
                              spacing: int = FPB_DEFAULT_SPACING,
                              leftSpacing: int = FPB_DEFAULT_LEFTLINESPACING,
                              rightSpacing: int = FPB_DEFAULT_RIGHTLINESPACING) -> int:
        """
        Add a separator line to a section.

        :param panel: The section.
        :type panel: :class:`FoldPanelItem`

        :param colour: Line colour; ``None`` for black.
        :type colour: :class:`~PySide6.QtGui.QColor` | None

        :param spacing: Gap before the line.
        :type spacing: int

        :param leftSpacing: Gap on the left.
        :type leftSpacing: int

        :param rightSpacing: Gap on the right.
        :type rightSpacing: int

        :returns: Always 0.
        :rtype: int

        :raises ValueError: *panel* does not belong to this bar.
        """

        if panel not in self._panels:
            raise ValueError(
                f'Invalid panel passed to AddFoldPanelSeparator: {panel!r}')

        panel.AddSeparator(colour, spacing, leftSpacing, rightSpacing)

        return 0

    @_check_types.do
    def Collapse(self, foldpanel: FoldPanelItem) -> None:
        """
        Collapse a section and move the others accordingly.

        :param foldpanel: The section.
        :type foldpanel: :class:`FoldPanelItem`

        :raises ValueError: *foldpanel* does not belong to this bar.
        """

        if foldpanel not in self._panels:
            raise ValueError(
                f'Invalid panel passed to Collapse: {foldpanel!r}')

        foldpanel.Collapse()
        self.RefreshPanelsFrom(foldpanel)

    @_check_types.do
    def Expand(self, foldpanel: FoldPanelItem) -> None:
        """
        Expand a section and move the others accordingly.

        With ``FPB_SINGLE_FOLD`` or ``FPB_EXCLUSIVE_FOLD`` every other section is
        collapsed first.

        :param foldpanel: The section.
        :type foldpanel: :class:`FoldPanelItem`

        :raises ValueError: *foldpanel* does not belong to this bar.
        """

        if foldpanel not in self._panels:
            raise ValueError(f'Invalid panel passed to Expand: {foldpanel!r}')

        if self._agwStyle & (FPB_SINGLE_FOLD | FPB_EXCLUSIVE_FOLD):
            for p in self._panels:
                p.Collapse()

        foldpanel.Expand()

        if self._agwStyle & FPB_EXCLUSIVE_FOLD:
            self.RepositionCollapsedToBottom()
            self.RefreshPanelsFrom(self._panels[0])
        elif self._agwStyle & FPB_SINGLE_FOLD:
            self.RefreshPanelsFrom(self._panels[0])
        else:
            self.RefreshPanelsFrom(foldpanel)

    @_check_types.do
    def ApplyCaptionStyle(self, foldpanel: FoldPanelItem,  # NOQA
                          cbstyle: CaptionBarStyle) -> None:
        """
        Apply a style to one section's caption bar.

        :param foldpanel: The section.
        :type foldpanel: :class:`FoldPanelItem`

        :param cbstyle: The style.
        :type cbstyle: :class:`CaptionBarStyle`
        """

        foldpanel.ApplyCaptionStyle(cbstyle)

    @_check_types.do
    def ApplyCaptionStyleAll(self, cbstyle: CaptionBarStyle) -> None:
        """
        Apply a style to every section and remember it for the bar.

        :param cbstyle: The style.
        :type cbstyle: :class:`CaptionBarStyle`
        """

        for p in self._panels:
            self.ApplyCaptionStyle(p, cbstyle)

        self._cbstyle = cbstyle

    @_check_types.do
    def GetCaptionStyle(self, foldpanel: FoldPanelItem) -> CaptionBarStyle:  # NOQA
        """
        The style of a section's caption bar.

        :param foldpanel: The section.
        :type foldpanel: :class:`FoldPanelItem`

        :returns: The style.
        :rtype: :class:`CaptionBarStyle`
        """

        return foldpanel.GetCaptionStyle()

    @_check_types.do
    def GetFoldPanel(self, item: int) -> FoldPanelItem:
        """
        The section at an index.

        :param item: Index of the section.
        :type item: int

        :returns: The section.
        :rtype: :class:`FoldPanelItem`

        :raises ValueError: The index is out of range.
        """

        try:
            return self._panels[item]
        except IndexError:
            raise ValueError(
                f'Index {item} out of range (0..{len(self._panels)-1})')

    @_check_types.do
    def GetCount(self) -> int:
        """
        The number of sections.

        :returns: Section count.
        :rtype: int
        """

        return len(self._panels)

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------
    @_check_types.do
    def RefreshPanelsFrom(self, item: FoldPanelItem) -> None:
        """
        Reposition the sections after one of them changed length.

        With ``FPB_COLLAPSE_TO_BOTTOM`` or ``FPB_EXCLUSIVE_FOLD`` all expanded
        sections are placed from the start and the collapsed ones at the end;
        otherwise the sections after *item* are moved.

        :param item: The section that changed.
        :type item: :class:`FoldPanelItem`

        :raises ValueError: *item* does not belong to this bar.
        """

        try:
            i = self._panels.index(item)
        except ValueError:
            raise ValueError(
                f'Invalid panel passed to RefreshPanelsFrom: {item!r}')

        if self._agwStyle & (FPB_COLLAPSE_TO_BOTTOM | FPB_EXCLUSIVE_FOLD):
            offset = 0
            for p in self._panels:
                if p.IsExpanded():
                    offset += p.Reposition(offset)

            self.RepositionCollapsedToBottom()
        else:
            pos = self._panels[i].GetItemPos() + self._panels[i].GetPanelLength()
            for j in range(i + 1, len(self._panels)):
                pos += self._panels[j].Reposition(pos)

        self.update()

    @_check_types.do
    def RepositionCollapsedToBottom(self) -> None:
        """
        Place the collapsed sections at the far end of the bar.

        If everything does not fit they follow the expanded sections instead.
        """

        vertical = self._isVertical
        total = self.height() if vertical else self.width()

        collapsed_len, expanded_len, _ = (
            self.GetPanelsLength(0, 0))

        if total - expanded_len - collapsed_len < 0:
            offset = expanded_len
        else:
            offset = total - collapsed_len

        for p in self._panels:
            if not p.IsExpanded():
                offset += p.Reposition(offset)

    @_check_types.do
    def GetPanelsLength(self, collapsed: int, expanded: int) -> tuple[int, int, int]:
        """
        Add up the lengths of the collapsed and expanded sections.

        :param collapsed: Starting value of the collapsed total.
        :type collapsed: int

        :param expanded: Starting value of the expanded total.
        :type expanded: int

        :returns: ``(collapsed total, expanded total, total of all sections)``.
        :rtype: tuple[int, int, int]
        """

        value = 0
        for p in self._panels:
            length = p.GetPanelLength()
            value += length

            if p.IsExpanded():
                expanded += length
            else:
                collapsed += length

        return collapsed, expanded, value

    @_check_types.do
    def RedisplayFoldPanelItems(self) -> None:
        """
        Resize and repaint every section.
        """

        for p in self._panels:
            p.ResizePanel()
            p.update()

    # ------------------------------------------------------------------
    # Qt events
    # ------------------------------------------------------------------
    @_check_types.do
    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        """
        Lay the sections out again after the bar changes size.

        :param event: The resize event.
        :type event: :class:`~PySide6.QtGui.QResizeEvent`
        """

        super().resizeEvent(event)

        if self._agwStyle & (FPB_COLLAPSE_TO_BOTTOM | FPB_EXCLUSIVE_FOLD):
            self.RepositionCollapsedToBottom()

        self.RedisplayFoldPanelItems()
