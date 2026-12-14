# © 2025-2026 Kevin G. Schlosser

"""The building blocks the Preferences pages are made of.

A *field* ties one ``Config`` setting to one editing widget. Fields are
created from a dotted section path (``'editor_3d.floor.grid'``) and a setting
name, read their value when their widget is built and write it back in
:meth:`Field.apply`, and only when the user changed it: a widget that shows a
rounded value (a spin box with 3 decimals over a stored 0.2039) must not
rewrite settings the user never touched.
"""

from typing import Any

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from .... import config as _config
from .... import check_types as _check_types


@_check_types.do
def section(path: str) -> "_config.ConfigType":
    """
    Return the ``Config`` class at a dotted path.

    :param path: ``'editor_3d.floor.grid'`` for ``Config.editor_3d.floor.grid``.
    :type path: str

    :returns: The settings class of that section.
    :rtype: :class:`~harness_designer.config.ConfigDB`
    """

    found = _config.Config

    for name in path.split('.'):
        found = found[name]

    return found


class ColorButton(QtWidgets.QPushButton):
    """
    A colour swatch button that opens the colour dialog.

    It works on the ``Config`` colour lists of 3 (RGB) or 4 (RGBA) floats in the
    range 0 to 1.

    The value handed in is kept exactly as it was until the user picks a new
    colour, so an untouched button never changes a stored colour through the 8
    bit round trip of ``QColor``.

    Signals:

    * colorChanged: The user picked a colour.
    """

    colorChanged = QtCore.Signal()

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None, value: list[float] | tuple[float, ...]):
        """
        Show a stored colour.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param value: RGB or RGBA components in the range 0 to 1.
        :type value: list[float] | tuple[float, ...]
        """

        super().__init__(parent)

        self._value = [float(item) for item in value]
        self._has_alpha = len(self._value) > 3

        self.setMinimumWidth(110)
        self.setToolTip('Click to choose a colour')
        self.clicked.connect(self._pick)

        self._refresh()

    @_check_types.do
    def _qcolor(self) -> QtGui.QColor:
        """
        Return the value as a Qt colour, clamped to the valid range.

        :returns: The colour, opaque when the value has no alpha.
        :rtype: :class:`~PySide6.QtGui.QColor`
        """

        r, g, b = self._value[:3]

        if self._has_alpha:
            a = self._value[3]
        else:
            a = 1.0

        return QtGui.QColor.fromRgbF(
            min(max(r, 0.0), 1.0), min(max(g, 0.0), 1.0),
            min(max(b, 0.0), 1.0), min(max(a, 0.0), 1.0))

    @_check_types.do
    def _refresh(self) -> None:
        """
        Update the button's text and swatch colour.

        The text is the hex code plus the alpha percentage when there is one.
        """

        color = self._qcolor()

        if color.lightnessF() > 0.5:
            text_color = 'black'
        else:
            text_color = 'white'

        text = color.name(QtGui.QColor.NameFormat.HexRgb).upper()
        if self._has_alpha:
            text += f'  {round(color.alphaF() * 100)}%'

        self.setText(text)

        # The swatch shows the colour itself without its alpha, so the
        # percentage in the text is the only transparency cue.
        opaque = color.name(QtGui.QColor.NameFormat.HexRgb)
        self.setStyleSheet(
            f'background-color: {opaque}; color: {text_color}; '
            'border: 1px solid gray; min-height: 20px;')

    @_check_types.do
    def _pick(self) -> None:
        """
        Let the user choose a new colour.

        The alpha channel is offered only when the value has one.
        """

        options = QtWidgets.QColorDialog.ColorDialogOption(0)
        if self._has_alpha:
            options = QtWidgets.QColorDialog.ColorDialogOption.ShowAlphaChannel

        chosen = QtWidgets.QColorDialog.getColor(
            self._qcolor(), self, 'Choose colour', options)

        if not chosen.isValid():
            return

        value = [chosen.redF(), chosen.greenF(), chosen.blueF()]
        if self._has_alpha:
            value.append(chosen.alphaF())

        self._value = value
        self._refresh()
        self.colorChanged.emit()

    @_check_types.do
    def GetValue(self) -> list[float]:
        """
        Return the current colour.

        :returns: A copy of the components.
        :rtype: list[float]
        """

        return list(self._value)


class Field:
    """
    One ``Config`` setting and the widget that edits it.

    Subclasses make the widget in :meth:`_create` and read it back in
    :meth:`_read`.

    * path: Dotted ``Config`` section path.
    * name: The setting's name in that section.
    * label: What the row says.
    * restart: The setting is only read when the application starts.
    * changed: ``True`` after :meth:`apply` wrote a new value.
    """

    @_check_types.do
    def __init__(self, path: str, name: str, label: str, restart: bool = False):
        """
        Describe the setting.  No widget is made until :meth:`build`.

        :param path: Dotted ``Config`` section path.
        :type path: str

        :param name: The setting's name in that section.
        :type name: str

        :param label: What the row says.
        :type label: str

        :param restart: The setting is only read when the application starts.
        :type restart: bool
        """

        self.path = path
        self.name = name
        self.label = label
        self.restart = restart

        #: True after :meth:`apply` wrote a new value.
        self.changed = False

        self._initial: Any = None
        self._as_tuple = False

    @_check_types.do
    def build(self, parent: QtWidgets.QWidget) -> QtWidgets.QWidget:
        """
        Make the editing widget showing the stored value.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :returns: The widget.
        :rtype: :class:`~PySide6.QtWidgets.QWidget`
        """

        stored = section(self.path)[self.name]
        self._as_tuple = isinstance(stored, tuple)

        widget = self._create(parent, stored)
        self._initial = self._read()

        return widget

    @_check_types.do
    def _create(self, parent: QtWidgets.QWidget, stored: Any) -> QtWidgets.QWidget:
        """
        Create the widget.  Subclasses must override this.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param stored: Value stored in ``Config``.
        :type stored: typing.Any

        :returns: The widget.
        :rtype: :class:`~PySide6.QtWidgets.QWidget`

        :raises NotImplementedError: Always, in the base class.
        """

        raise NotImplementedError

    @_check_types.do
    def _read(self) -> Any:
        """
        Read the widget's value.  Subclasses must override this.

        :returns: The value.
        :rtype: typing.Any

        :raises NotImplementedError: Always, in the base class.
        """

        raise NotImplementedError

    @_check_types.do
    def apply(self) -> bool:
        """
        Write the widget's value to ``Config`` if the user changed it.

        The value is compared with what the widget showed when it was built, not
        with the stored value.  A setting stored as a tuple is written back as a
        tuple.

        :returns: ``True`` when a new value was written.
        :rtype: bool
        """

        self.changed = False

        value = self._read()
        if value == self._initial:
            return False

        # Lists stay lists and tuples stay tuples, as they were stored.
        if self._as_tuple:
            section(self.path)[self.name] = tuple(value)
        else:
            section(self.path)[self.name] = value

        self._initial = value
        self.changed = True

        return True


class BoolField(Field):
    """
    On or off setting edited with a check box.
    """

    @_check_types.do
    def _create(self, parent: QtWidgets.QWidget, stored: Any) -> QtWidgets.QWidget:
        """
        Create the check box.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param stored: Value stored in ``Config``.
        :type stored: typing.Any

        :returns: The check box.
        :rtype: :class:`~PySide6.QtWidgets.QWidget`
        """

        self._widget = QtWidgets.QCheckBox(parent)
        self._widget.setChecked(bool(stored))

        return self._widget

    @_check_types.do
    def _read(self) -> bool:
        """
        Read the check box.

        :returns: ``True`` when checked.
        :rtype: bool
        """

        return self._widget.isChecked()


class IntField(Field):
    """
    Whole number setting edited with a spin box.
    """

    @_check_types.do
    def __init__(self, path: str, name: str, label: str, low: int, high: int,
                 restart: bool = False, special: str = ''):
        """
        Describe the setting and the allowed range.

        :param path: Dotted ``Config`` section path.
        :type path: str

        :param name: The setting's name in that section.
        :type name: str

        :param label: What the row says.
        :type label: str

        :param low: Smallest value.
        :type low: int

        :param high: Largest value.
        :type high: int

        :param restart: The setting is only read when the application starts.
        :type restart: bool

        :param special: Text shown instead of the lowest value, empty for none.
        :type special: str
        """

        super().__init__(path, name, label, restart)
        self._low = low
        self._high = high
        self._special = special

    @_check_types.do
    def _create(self, parent: QtWidgets.QWidget, stored: Any) -> QtWidgets.QWidget:
        """
        Create the spin box.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param stored: Value stored in ``Config``.
        :type stored: typing.Any

        :returns: The spin box.
        :rtype: :class:`~PySide6.QtWidgets.QWidget`
        """

        self._widget = QtWidgets.QSpinBox(parent)
        self._widget.setRange(self._low, self._high)

        # Text shown instead of the lowest value (0 = 'System default').
        if self._special:
            self._widget.setSpecialValueText(self._special)

        self._widget.setValue(int(stored))

        return self._widget

    @_check_types.do
    def _read(self) -> int:
        """
        Read the spin box.

        :returns: The number.
        :rtype: int
        """

        return self._widget.value()


class FloatField(Field):
    """
    Decimal number setting edited with a spin box.
    """

    @_check_types.do
    def __init__(self, path: str, name: str, label: str, low: float,
                 high: float, step: float = 0.1, decimals: int = 3,
                 restart: bool = False, special: str = ''):
        """
        Describe the setting, its range and its precision.

        :param path: Dotted ``Config`` section path.
        :type path: str

        :param name: The setting's name in that section.
        :type name: str

        :param label: What the row says.
        :type label: str

        :param low: Smallest value.
        :type low: float

        :param high: Largest value.
        :type high: float

        :param step: Amount one arrow click changes the value by.
        :type step: float

        :param decimals: Decimal places shown.
        :type decimals: int

        :param restart: The setting is only read when the application starts.
        :type restart: bool

        :param special: Text shown instead of the lowest value, empty for none.
        :type special: str
        """

        super().__init__(path, name, label, restart)
        self._low = low
        self._high = high
        self._step = step
        self._decimals = decimals
        self._special = special

    @_check_types.do
    def _create(self, parent: QtWidgets.QWidget, stored: Any) -> QtWidgets.QWidget:
        """
        Create the spin box.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param stored: Value stored in ``Config``.
        :type stored: typing.Any

        :returns: The spin box.
        :rtype: :class:`~PySide6.QtWidgets.QWidget`
        """

        self._widget = QtWidgets.QDoubleSpinBox(parent)
        self._widget.setDecimals(self._decimals)
        self._widget.setRange(self._low, self._high)
        self._widget.setSingleStep(self._step)

        # Text shown instead of the lowest value (0 = 'Automatic').
        if self._special:
            self._widget.setSpecialValueText(self._special)

        self._widget.setValue(float(stored))

        return self._widget

    @_check_types.do
    def _read(self) -> float:
        """
        Read the spin box.

        :returns: The number.
        :rtype: float
        """

        return self._widget.value()


class VectorField(Field):
    """
    A fixed number of floats in a row, such as a position.
    """

    @_check_types.do
    def __init__(self, path: str, name: str, label: str, low: float,
                 high: float, step: float = 1.0, decimals: int = 2,
                 restart: bool = False):
        """
        Describe the setting, the range and the precision of its components.

        :param path: Dotted ``Config`` section path.
        :type path: str

        :param name: The setting's name in that section.
        :type name: str

        :param label: What the row says.
        :type label: str

        :param low: Smallest value of a component.
        :type low: float

        :param high: Largest value of a component.
        :type high: float

        :param step: Amount one arrow click changes a component by.
        :type step: float

        :param decimals: Decimal places shown.
        :type decimals: int

        :param restart: The setting is only read when the application starts.
        :type restart: bool
        """

        super().__init__(path, name, label, restart)
        self._low = low
        self._high = high
        self._step = step
        self._decimals = decimals
        self._spins: list[QtWidgets.QDoubleSpinBox] = []

    @_check_types.do
    def _create(self, parent: QtWidgets.QWidget, stored: Any) -> QtWidgets.QWidget:
        """
        Create one spin box per component, prefixed X, Y, Z and W.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param stored: Sequence of numbers stored in ``Config``.
        :type stored: typing.Any

        :returns: The widget holding the spin boxes.
        :rtype: :class:`~PySide6.QtWidgets.QWidget`
        """

        widget = QtWidgets.QWidget(parent)
        layout = QtWidgets.QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)

        self._spins = []

        for axis, item in zip('XYZW', stored):
            spin = QtWidgets.QDoubleSpinBox(widget)
            spin.setPrefix(f'{axis}: ')
            spin.setDecimals(self._decimals)
            spin.setRange(self._low, self._high)
            spin.setSingleStep(self._step)
            spin.setValue(float(item))

            layout.addWidget(spin)
            self._spins.append(spin)

        return widget

    @_check_types.do
    def _read(self) -> list[float]:
        """
        Read the spin boxes.

        :returns: One number per component.
        :rtype: list[float]
        """

        return [spin.value() for spin in self._spins]


class ColorField(Field):
    """
    Colour setting edited with a :class:`ColorButton`.
    """

    @_check_types.do
    def _create(self, parent: QtWidgets.QWidget, stored: Any) -> QtWidgets.QWidget:
        """
        Create the colour button.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param stored: Colour stored in ``Config``.
        :type stored: typing.Any

        :returns: The button.
        :rtype: :class:`~PySide6.QtWidgets.QWidget`
        """

        self._widget = ColorButton(parent, stored)

        return self._widget

    @_check_types.do
    def _read(self) -> list[float]:
        """
        Read the colour button.

        :returns: The colour components.
        :rtype: list[float]
        """

        return self._widget.GetValue()


class ChoiceField(Field):
    """
    Setting chosen from a drop down list.

    A stored value that is not among the choices is added as its own entry, so
    opening the dialog and pressing OK never replaces it.
    """

    @_check_types.do
    def __init__(self, path: str, name: str, label: str,
                 choices: list[tuple[str, Any]], restart: bool = False):
        """
        Describe the setting and its choices.

        :param path: Dotted ``Config`` section path.
        :type path: str

        :param name: The setting's name in that section.
        :type name: str

        :param label: What the row says.
        :type label: str

        :param choices: ``(label, value)`` pairs.
        :type choices: list[tuple[str, typing.Any]]

        :param restart: The setting is only read when the application starts.
        :type restart: bool
        """

        super().__init__(path, name, label, restart)
        self._choices = choices

    @_check_types.do
    def _create(self, parent: QtWidgets.QWidget, stored: Any) -> QtWidgets.QWidget:
        """
        Create the combo box and select the stored value.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param stored: Value stored in ``Config``.
        :type stored: typing.Any

        :returns: The combo box.
        :rtype: :class:`~PySide6.QtWidgets.QWidget`
        """

        self._widget = QtWidgets.QComboBox(parent)

        for text, value in self._choices:
            self._widget.addItem(text, value)

        index = self._widget.findData(stored)
        if index < 0:
            self._widget.addItem(str(stored), stored)
            index = self._widget.count() - 1

        self._widget.setCurrentIndex(index)

        return self._widget

    @_check_types.do
    def _read(self) -> Any:
        """
        Read the selected choice.

        :returns: The value of the selected entry.
        :rtype: typing.Any
        """

        return self._widget.currentData()


class TextField(Field):
    """
    Text setting edited in a line edit.
    """

    @_check_types.do
    def _create(self, parent: QtWidgets.QWidget, stored: Any) -> QtWidgets.QWidget:
        """
        Create the line edit.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param stored: Value stored in ``Config``.
        :type stored: typing.Any

        :returns: The line edit.
        :rtype: :class:`~PySide6.QtWidgets.QWidget`
        """

        self._widget = QtWidgets.QLineEdit(parent)
        self._widget.setText(str(stored))

        return self._widget

    @_check_types.do
    def _read(self) -> str:
        """
        Read the line edit.

        :returns: The text.
        :rtype: str
        """

        return self._widget.text()


class PathField(Field):
    """
    A path in a text box with a Browse button, for a folder or a file.
    """

    @_check_types.do
    def __init__(self, path: str, name: str, label: str, directory: bool = True,
                 restart: bool = False):
        """
        Describe the path setting.

        :param path: Dotted ``Config`` section path.
        :type path: str

        :param name: The setting's name in that section.
        :type name: str

        :param label: What the row says.
        :type label: str

        :param directory: ``True`` to browse for a folder, ``False`` for a file.
        :type directory: bool

        :param restart: The setting is only read when the application starts.
        :type restart: bool
        """

        super().__init__(path, name, label, restart)
        self._directory = directory

    @_check_types.do
    def _create(self, parent: QtWidgets.QWidget, stored: Any) -> QtWidgets.QWidget:
        """
        Create the text box and Browse button.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param stored: Path stored in ``Config``.
        :type stored: typing.Any

        :returns: The widget holding both.
        :rtype: :class:`~PySide6.QtWidgets.QWidget`
        """

        widget = QtWidgets.QWidget(parent)
        layout = QtWidgets.QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)

        self._edit = QtWidgets.QLineEdit(widget)
        self._edit.setText(str(stored))

        browse = QtWidgets.QPushButton('Browse...', widget)
        browse.clicked.connect(self._browse)

        layout.addWidget(self._edit, 1)
        layout.addWidget(browse)

        return widget

    @_check_types.do
    def _browse(self) -> None:
        """
        Ask for a folder or file and put it into the text box.
        """

        if self._directory:
            chosen = QtWidgets.QFileDialog.getExistingDirectory(
                self._edit, self.label, self._edit.text())
        else:
            chosen, _ = QtWidgets.QFileDialog.getSaveFileName(
                self._edit, self.label, self._edit.text())

        if chosen:
            self._edit.setText(chosen)

    @_check_types.do
    def _read(self) -> str:
        """
        Read the text box.

        :returns: The path.
        :rtype: str
        """

        return self._edit.text()


# Short builders the pages are written with. Every one takes the section path
# and the setting name first, as string literals: tools/checks that verify the
# pages against ``config.py`` rely on that.

@_check_types.do
def boolean(path: str, name: str, label: str, restart: bool = False) -> BoolField:
    """
    Create a :class:`BoolField`.

    :param path: Dotted ``Config`` section path.
    :type path: str

    :param name: The setting's name in that section.
    :type name: str

    :param label: What the row says.
    :type label: str

    :param restart: The setting is only read when the application starts.
    :type restart: bool

    :returns: The field.
    :rtype: BoolField
    """

    return BoolField(path, name, label, restart)


@_check_types.do
def integer(path: str, name: str, label: str, low: int, high: int,
            restart: bool = False, special: str = '') -> IntField:
    """
    Create an :class:`IntField`.

    :param path: Dotted ``Config`` section path.
    :type path: str

    :param name: The setting's name in that section.
    :type name: str

    :param label: What the row says.
    :type label: str

    :param low: Smallest value.
    :type low: int

    :param high: Largest value.
    :type high: int

    :param restart: The setting is only read when the application starts.
    :type restart: bool

    :param special: Text shown instead of the lowest value.
    :type special: str

    :returns: The field.
    :rtype: IntField
    """

    return IntField(path, name, label, low, high, restart, special)


@_check_types.do
def real(path: str, name: str, label: str, low: float, high: float,
         step: float = 0.1, decimals: int = 3, restart: bool = False,
         special: str = '') -> FloatField:
    """
    Create a :class:`FloatField`.

    :param path: Dotted ``Config`` section path.
    :type path: str

    :param name: The setting's name in that section.
    :type name: str

    :param label: What the row says.
    :type label: str

    :param low: Smallest value.
    :type low: float

    :param high: Largest value.
    :type high: float

    :param step: Amount one arrow click changes the value by.
    :type step: float

    :param decimals: Decimal places shown.
    :type decimals: int

    :param restart: The setting is only read when the application starts.
    :type restart: bool

    :param special: Text shown instead of the lowest value.
    :type special: str

    :returns: The field.
    :rtype: FloatField
    """

    return FloatField(path, name, label, low, high, step, decimals, restart, special)


@_check_types.do
def vector(path: str, name: str, label: str, low: float, high: float,
           step: float = 1.0, decimals: int = 2, restart: bool = False) -> VectorField:
    """
    Create a :class:`VectorField`.

    :param path: Dotted ``Config`` section path.
    :type path: str

    :param name: The setting's name in that section.
    :type name: str

    :param label: What the row says.
    :type label: str

    :param low: Smallest value of a component.
    :type low: float

    :param high: Largest value of a component.
    :type high: float

    :param step: Amount one arrow click changes a component by.
    :type step: float

    :param decimals: Decimal places shown.
    :type decimals: int

    :param restart: The setting is only read when the application starts.
    :type restart: bool

    :returns: The field.
    :rtype: VectorField
    """

    return VectorField(path, name, label, low, high, step, decimals, restart)


@_check_types.do
def color(path: str, name: str, label: str, restart: bool = False) -> ColorField:
    """
    Create a :class:`ColorField`.

    :param path: Dotted ``Config`` section path.
    :type path: str

    :param name: The setting's name in that section.
    :type name: str

    :param label: What the row says.
    :type label: str

    :param restart: The setting is only read when the application starts.
    :type restart: bool

    :returns: The field.
    :rtype: ColorField
    """

    return ColorField(path, name, label, restart)


@_check_types.do
def choice(path: str, name: str, label: str, choices: list[tuple[str, Any]],
           restart: bool = False) -> ChoiceField:
    """
    Create a :class:`ChoiceField`.

    :param path: Dotted ``Config`` section path.
    :type path: str

    :param name: The setting's name in that section.
    :type name: str

    :param label: What the row says.
    :type label: str

    :param choices: ``(label, value)`` pairs.
    :type choices: list[tuple[str, typing.Any]]

    :param restart: The setting is only read when the application starts.
    :type restart: bool

    :returns: The field.
    :rtype: ChoiceField
    """

    return ChoiceField(path, name, label, choices, restart)


@_check_types.do
def text(path: str, name: str, label: str, restart: bool = False) -> TextField:
    """
    Create a :class:`TextField`.

    :param path: Dotted ``Config`` section path.
    :type path: str

    :param name: The setting's name in that section.
    :type name: str

    :param label: What the row says.
    :type label: str

    :param restart: The setting is only read when the application starts.
    :type restart: bool

    :returns: The field.
    :rtype: TextField
    """

    return TextField(path, name, label, restart)


@_check_types.do
def folder(path: str, name: str, label: str, restart: bool = False) -> PathField:
    """
    Create a :class:`PathField` that browses for a folder.

    :param path: Dotted ``Config`` section path.
    :type path: str

    :param name: The setting's name in that section.
    :type name: str

    :param label: What the row says.
    :type label: str

    :param restart: The setting is only read when the application starts.
    :type restart: bool

    :returns: The field.
    :rtype: PathField
    """

    return PathField(path, name, label, True, restart)


@_check_types.do
def file(path: str, name: str, label: str, restart: bool = False) -> PathField:
    """
    Create a :class:`PathField` that browses for a file.

    :param path: Dotted ``Config`` section path.
    :type path: str

    :param name: The setting's name in that section.
    :type name: str

    :param label: What the row says.
    :type label: str

    :param restart: The setting is only read when the application starts.
    :type restart: bool

    :returns: The field.
    :rtype: PathField
    """

    return PathField(path, name, label, False, restart)
