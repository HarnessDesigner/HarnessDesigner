# © 2025-2026 Kevin G. Schlosser

"""Qt dialog helpers for editing MySQL connector settings."""

from typing import Any
from typing import TYPE_CHECKING

from pymysql.constants import CLIENT as _CLIENT
from PySide6 import QtWidgets, QtCore, QtGui

from .... import config as _config
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ....ui.prop_ctrls import events as _prop_events

DBConfig = _config.Config.database
Config = _config.Config.database.mysql

MODE_TOOLTIPS = {
    'ALLOW_INVALID_DATES': 'Do not perform full checking of dates.',
    'ANSI_QUOTES': (
        'Treat " as an identifier quote character (like the ` quote character) '
        'and not as a string quote character.'),
    'ERROR_FOR_DIVISION_BY_ZERO': (
        'Affects handling of division by zero, which includes MOD(N,0).'),
    'HIGH_NOT_PRECEDENCE': (
        'The precedence of the NOT operator is such that expressions such '
        'as NOT a BETWEEN b AND c are parsed as NOT (a BETWEEN b AND c).'),
    'IGNORE_SPACE': 'Permit spaces between a function name and the "(" character.',
    'NO_AUTO_VALUE_ON_ZERO': 'Affects handling of AUTO_INCREMENT columns.',
    'NO_BACKSLASH_ESCAPES': (
        'Disables the use of the backslash character as an escape character '
        'within strings and identifiers.'),
    'NO_DIR_IN_CREATE': (
        'When creating a table, ignore all INDEX DIRECTORY and DATA DIRECTORY directives.'),
    'NO_ENGINE_SUBSTITUTION': (
        'Control automatic substitution of the default storage engine.'),
    'NO_UNSIGNED_SUBTRACTION': (
        'Subtraction between integer values, where one is UNSIGNED, produces unsigned results.'),
    'NO_ZERO_DATE': 'Whether the server permits "0000-00-00" as a valid date.',
    'NO_ZERO_IN_DATE': (
        'Whether the server permits dates in which the year part is nonzero '
        'but the month or day part is 0.'),
    'ONLY_FULL_GROUP_BY': (
        'Reject queries for which the select list, HAVING condition, or ORDER BY list '
        'refer to nonaggregated columns not named in the GROUP BY clause.'),
    'PAD_CHAR_TO_FULL_LENGTH': (
        'Trimming does not occur and retrieved CHAR values are padded to their full length.'),
    'PIPES_AS_CONCAT': (
        'Treat "||" as a string concatenation operator rather than as a synonym for OR.'),
    'REAL_AS_FLOAT': 'Treat REAL as a synonym for FLOAT.',
    'STRICT_ALL_TABLES': 'Enable strict SQL mode for all storage engines.',
    'STRICT_TRANS_TABLES': (
        'Enable strict SQL mode for transactional storage engines.'),
    'TIME_TRUNCATE_FRACTIONAL': (
        'Control whether rounding or truncation occurs when inserting a TIME, DATE, or TIMESTAMP.'),
    'ANSI': 'Equivalent to REAL_AS_FLOAT, PIPES_AS_CONCAT, ANSI_QUOTES, IGNORE_SPACE, ONLY_FULL_GROUP_BY.',
    'TRADITIONAL': (
        'Equivalent to STRICT_TRANS_TABLES, STRICT_ALL_TABLES, NO_ZERO_IN_DATE, '
        'NO_ZERO_DATE, ERROR_FOR_DIVISION_BY_ZERO, and NO_ENGINE_SUBSTITUTION.'),
}

# optional capability flags: PyMySQL already sets the ones the protocol needs
CLIENT_FLAG_TOOLTIPS = {
    'FOUND_ROWS': 'An UPDATE reports the number of rows it matched instead of the number it changed.',
    'IGNORE_SPACE': 'Allow a space between a function name and its "(".',
    'INTERACTIVE': 'Use the server\'s interactive_timeout for an idle connection instead of wait_timeout.',
    'MULTI_STATEMENTS': 'Allow several statements separated by ";" in a single query.',
    'NO_SCHEMA': 'Do not allow the database.table.column form of a name.'
}


@_check_types.do
def _file_browse_button(parent: QtWidgets.QWidget, label: str, initial_value: str = '') -> tuple[QtWidgets.QWidget, QtWidgets.QLineEdit]:
    """
    Build a row holding a label, a path field and a browse button.

    :param parent: Widget the row is created under.
    :type parent: :class:`PySide6.QtWidgets.QWidget`

    :param label: Text of the label, also used in the chooser title.
    :type label: str

    :param initial_value: Path shown in the field at the start.
    :type initial_value: str

    :returns: The row widget and its line edit.
    :rtype: tuple[:class:`PySide6.QtWidgets.QWidget`,
            :class:`PySide6.QtWidgets.QLineEdit`]
    """

    widget = QtWidgets.QWidget(parent)
    row = QtWidgets.QHBoxLayout(widget)
    row.setContentsMargins(0, 0, 0, 0)
    lbl = QtWidgets.QLabel(label, widget)
    row.addWidget(lbl)
    edit = QtWidgets.QLineEdit(widget)
    edit.setText(initial_value or '')
    row.addWidget(edit, 1)
    btn = QtWidgets.QPushButton('...', widget)
    btn.setFixedWidth(28)

    @_check_types.do
    def _browse() -> None:
        """
        Let the user pick a file and put its path in the line edit.

        The field is left alone when the chooser is cancelled.
        """

        path, _ = QtWidgets.QFileDialog.getOpenFileName(widget, f'Select {label}')
        if path:
            edit.setText(path)

    btn.clicked.connect(_browse)
    row.addWidget(btn)
    return widget, edit


class SQLOptionsDialog(QtWidgets.QDialog):

    """
    Dialog for editing the MySQL connector settings.

    It covers host and port, the timeouts, TLS, the database name, the SQL modes
    and the optional client flags; the login is asked by
    :class:`~harness_designer.database.db_connectors.mysql_connector.connector.LoginDialog`.
    The size and position of the dialog are remembered. The values are not saved
    by the dialog itself; read them with :meth:`GetValue`.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the widgets and fill them from the current settings.

        :param parent: Parent widget of the dialog.
        :type parent: :class:`PySide6.QtWidgets.QWidget`
        """

        super().__init__(parent,
                         QtCore.Qt.Dialog | QtCore.Qt.WindowStaysOnTopHint | QtCore.Qt.WindowCloseButtonHint)
        self.setWindowTitle('MySQL Options')
        w, h = Config.settings_dialog.size
        self.resize(w, h)

        if Config.settings_dialog.pos:
            self.move(*Config.settings_dialog.pos)

        self.resizeEvent = self._on_size
        self.moveEvent = self._on_move

        outer = QtWidgets.QVBoxLayout(self)

        top_row = QtWidgets.QHBoxLayout()

        # Connection Settings
        con_group = QtWidgets.QGroupBox('Connection Settings', self)
        con_lay = QtWidgets.QVBoxLayout(con_group)

        con_lay.addWidget(QtWidgets.QLabel('Host:', con_group))
        self.host_ctrl = QtWidgets.QLineEdit(Config.host, con_group)
        con_lay.addWidget(self.host_ctrl)

        con_lay.addWidget(QtWidgets.QLabel('Port:', con_group))
        self.port_ctrl = QtWidgets.QSpinBox(con_group)
        self.port_ctrl.setRange(1, 65535)
        self.port_ctrl.setValue(Config.port)
        con_lay.addWidget(self.port_ctrl)

        top_row.addWidget(con_group)

        # Misc Settings
        misc_group = QtWidgets.QGroupBox('Misc Settings', self)
        misc_lay = QtWidgets.QVBoxLayout(misc_group)

        @_check_types.do
        def _timeout_spin(parent: QtWidgets.QWidget, label: str, value: int | None) -> QtWidgets.QSpinBox:
            """
            Add a labelled timeout spin box row to the Misc Settings group.

            :param parent: Widget that owns the label and the spin box.
            :type parent: :class:`PySide6.QtWidgets.QWidget`

            :param label: Label text.
            :type label: str

            :param value: Initial timeout in seconds; ``None`` shows 0.
            :type value: int | None

            :returns: The spin box, limited to 0 through 60.
            :rtype: :class:`PySide6.QtWidgets.QSpinBox`
            """

            r = QtWidgets.QHBoxLayout()
            r.addWidget(QtWidgets.QLabel(label, parent))
            sp = QtWidgets.QSpinBox(parent)
            sp.setRange(0, 60)
            sp.setValue(value or 0)
            r.addWidget(sp)
            misc_lay.addLayout(r)
            return sp

        self.write_timeout_ctrl = _timeout_spin(
            misc_group, 'Write Timeout (sec):', Config.write_timeout)
        self.read_timeout_ctrl = _timeout_spin(
            misc_group, 'Read Timeout (sec):', Config.read_timeout)
        self.connection_timeout_ctrl = _timeout_spin(
            misc_group, 'Connection Timeout (sec):', Config.connection_timeout)

        top_row.addWidget(misc_group)
        outer.addLayout(top_row)

        mid_row = QtWidgets.QHBoxLayout()

        # SSL
        ssl_group = QtWidgets.QGroupBox('SSL', self)
        ssl_lay = QtWidgets.QVBoxLayout(ssl_group)

        ssl_top = QtWidgets.QHBoxLayout()
        ssl_en_lbl = QtWidgets.QLabel('Enable:', ssl_group)
        ssl_top.addWidget(ssl_en_lbl)
        self.ssl_enabled_ctrl = QtWidgets.QCheckBox(ssl_group)
        self.ssl_enabled_ctrl.setChecked(not Config.ssl_disabled)
        self.ssl_enabled_ctrl.stateChanged.connect(self._on_ssl_enabled)
        ssl_top.addWidget(self.ssl_enabled_ctrl)

        self.tls_12_label = QtWidgets.QLabel('Use TLS 1.2:', ssl_group)
        ssl_top.addWidget(self.tls_12_label)
        self.tls_12_ctrl = QtWidgets.QCheckBox(ssl_group)
        self.tls_12_ctrl.setChecked('TLSv1.2' in Config.tls_versions)
        ssl_top.addWidget(self.tls_12_ctrl)

        self.tls_13_label = QtWidgets.QLabel('Use TLS 1.3:', ssl_group)
        ssl_top.addWidget(self.tls_13_label)
        self.tls_13_ctrl = QtWidgets.QCheckBox(ssl_group)
        self.tls_13_ctrl.setChecked('TLSv1.3' in Config.tls_versions)
        ssl_top.addWidget(self.tls_13_ctrl)
        ssl_lay.addLayout(ssl_top)

        for w in (self.tls_12_ctrl, self.tls_13_ctrl):
            w.setToolTip('With only one version selected the server must offer TLS, using that version.')

        ssl_key_widget, self.ssl_key_file_ctrl = _file_browse_button(
            ssl_group, 'Key File:', Config.ssl_key or '')
        ssl_lay.addWidget(ssl_key_widget)

        ssl_cert_widget, self.ssl_cert_file_ctrl = _file_browse_button(
            ssl_group, 'Certificate File:', Config.ssl_cert or '')
        ssl_lay.addWidget(ssl_cert_widget)

        vc_row = QtWidgets.QHBoxLayout()
        self.ssl_verify_cert_label = QtWidgets.QLabel('Verify Certificate:', ssl_group)
        vc_row.addWidget(self.ssl_verify_cert_label)
        self.ssl_verify_cert_ctrl = QtWidgets.QCheckBox(ssl_group)
        self.ssl_verify_cert_ctrl.setChecked(Config.ssl_verify_cert)
        vc_row.addWidget(self.ssl_verify_cert_ctrl)
        ssl_lay.addLayout(vc_row)

        ssl_ca_widget, self.ssl_ca_file_ctrl = _file_browse_button(
            ssl_group, 'CA File:', Config.ssl_ca or '')
        ssl_lay.addWidget(ssl_ca_widget)

        vi_row = QtWidgets.QHBoxLayout()
        self.ssl_verify_identity_label = QtWidgets.QLabel('Verify Identity:', ssl_group)
        vi_row.addWidget(self.ssl_verify_identity_label)
        self.ssl_verify_identity_ctrl = QtWidgets.QCheckBox(ssl_group)
        self.ssl_verify_identity_ctrl.setChecked(Config.ssl_verify_identity)
        vi_row.addWidget(self.ssl_verify_identity_ctrl)
        ssl_lay.addLayout(vi_row)

        ssl_enabled = not Config.ssl_disabled
        for w in (self.tls_12_ctrl, self.tls_13_ctrl, ssl_key_widget,
                  ssl_cert_widget, self.ssl_verify_cert_ctrl,
                  ssl_ca_widget, self.ssl_verify_identity_ctrl):
            w.setEnabled(ssl_enabled)

        ssl_lay.addStretch(1)
        mid_row.addWidget(ssl_group)

        # Database Settings
        db_group = QtWidgets.QGroupBox('Database Settings', self)
        db_lay = QtWidgets.QVBoxLayout(db_group)

        db_name_row = QtWidgets.QHBoxLayout()
        db_name_row.addWidget(QtWidgets.QLabel('Database Name:', db_group))
        self.database_name_ctrl = QtWidgets.QLineEdit(Config.database_name or '', db_group)
        db_name_row.addWidget(self.database_name_ctrl)
        db_lay.addLayout(db_name_row)

        # SQL Modes
        sql_modes_group = QtWidgets.QGroupBox('SQL Modes', db_group)
        sql_modes_lay = QtWidgets.QVBoxLayout(sql_modes_group)
        modes_scroll = QtWidgets.QScrollArea(sql_modes_group)
        modes_scroll.setWidgetResizable(True)
        modes_container = QtWidgets.QWidget()
        gbs = QtWidgets.QGridLayout(modes_container)

        current_modes = Config.sql_mode
        modes = list(MODE_TOOLTIPS)
        self.available_modes = {}
        row_count = -1

        for i, name in enumerate(modes):
            is_set = name in current_modes
            label = QtWidgets.QLabel(name + ': ', modes_container)
            ctrl = QtWidgets.QCheckBox(modes_container)
            ctrl.setChecked(is_set)
            label.setToolTip(MODE_TOOLTIPS[name])
            ctrl.setToolTip(MODE_TOOLTIPS[name])
            if not i % 2:
                row_count += 1
                gbs.addWidget(label, row_count, 0)
                gbs.addWidget(ctrl, row_count, 1)
            else:
                gbs.addWidget(label, row_count, 2)
                gbs.addWidget(ctrl, row_count, 3)
            self.available_modes[name] = ctrl

        modes_scroll.setWidget(modes_container)
        sql_modes_lay.addWidget(modes_scroll)
        db_lay.addWidget(sql_modes_group)

        # Client Flags
        client_flags_group = QtWidgets.QGroupBox('Client Flags', db_group)
        cf_lay = QtWidgets.QVBoxLayout(client_flags_group)
        cf_scroll = QtWidgets.QScrollArea(client_flags_group)
        cf_scroll.setWidgetResizable(True)
        cf_container = QtWidgets.QWidget()
        cf_gbs = QtWidgets.QGridLayout(cf_container)

        available_client_flags = {}
        for name, description in CLIENT_FLAG_TOOLTIPS.items():
            available_client_flags[name] = dict(description=description, value=getattr(_CLIENT, name))

        row_count = -1
        for i, (name, flag_data) in enumerate(list(available_client_flags.items())):
            is_set = bool(Config.extra_client_flags & flag_data['value'])
            label = QtWidgets.QLabel(name + ': ', cf_container)
            ctrl = QtWidgets.QCheckBox(cf_container)
            ctrl.setChecked(is_set)
            label.setToolTip(flag_data['description'])
            ctrl.setToolTip(flag_data['description'])
            if not i % 2:
                row_count += 1
                cf_gbs.addWidget(label, row_count, 0)
                cf_gbs.addWidget(ctrl, row_count, 1)
            else:
                cf_gbs.addWidget(label, row_count, 2)
                cf_gbs.addWidget(ctrl, row_count, 3)
            flag_data['ctrl'] = ctrl

        cf_scroll.setWidget(cf_container)
        cf_lay.addWidget(cf_scroll)
        db_lay.addWidget(client_flags_group)

        self.available_client_flags = available_client_flags
        mid_row.addWidget(db_group)
        outer.addLayout(mid_row)

        btn_box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, self)
        btn_box.accepted.connect(self.accept)
        btn_box.rejected.connect(self.reject)
        outer.addWidget(btn_box)

    @_check_types.do
    def GetValue(self) -> dict[str, Any]:
        """
        Return the settings as they are chosen in the dialog.

        :returns: A dict keyed by the names of the ``database.mysql`` settings.
        :rtype: dict[str, Any]
        """

        tls_versions = []
        if self.tls_12_ctrl.isChecked():
            tls_versions.append('TLSv1.2')
        if self.tls_13_ctrl.isChecked():
            tls_versions.append('TLSv1.3')

        @_check_types.do
        def _timeout(ctrl: QtWidgets.QSpinBox) -> int | None:
            """
            Return a timeout spin box value, ``None`` standing for no timeout.

            :param ctrl: Spin box to read.
            :type ctrl: :class:`PySide6.QtWidgets.QSpinBox`

            :returns: The value in seconds, or ``None`` when it is 0.
            :rtype: int | None
            """

            v = ctrl.value()
            return None if v == 0 else v

        sql_mode = [name for name, ctrl in self.available_modes.items()
                    if ctrl.isChecked()]

        client_flags = 0
        for value in self.available_client_flags.values():
            if value['ctrl'].isChecked():
                client_flags |= value['value']

        return dict(
            host=self.host_ctrl.text(),
            port=self.port_ctrl.value(),
            ssl_verify_identity=self.ssl_verify_identity_ctrl.isChecked(),
            ssl_verify_cert=self.ssl_verify_cert_ctrl.isChecked(),
            ssl_key=self.ssl_key_file_ctrl.text(),
            ssl_disabled=not self.ssl_enabled_ctrl.isChecked(),
            ssl_cert=self.ssl_cert_file_ctrl.text(),
            ssl_ca=self.ssl_ca_file_ctrl.text(),
            tls_versions=tls_versions,
            write_timeout=_timeout(self.write_timeout_ctrl),
            read_timeout=_timeout(self.read_timeout_ctrl),
            connection_timeout=_timeout(self.connection_timeout_ctrl),
            extra_client_flags=client_flags,
            sql_mode=sql_mode,
            database_name=self.database_name_ctrl.text(),
        )

    @_check_types.do
    def _on_size(self, evt: QtGui.QResizeEvent) -> None:
        """
        Remember the dialog size when it is resized.

        :param evt: The resize event.
        :type evt: :class:`PySide6.QtGui.QResizeEvent`
        """

        s = evt.size()
        Config.settings_dialog.size = (s.width(), s.height())
        super().resizeEvent(evt)

    @_check_types.do
    def _on_move(self, evt: QtGui.QMoveEvent) -> None:
        """
        Remember the dialog position when it is moved.

        :param evt: The move event.
        :type evt: :class:`PySide6.QtGui.QMoveEvent`
        """

        p = evt.pos()
        Config.settings_dialog.pos = (p.x(), p.y())
        super().moveEvent(evt)

    @_check_types.do
    def _on_ssl_enabled(self, state: int) -> None:
        """
        Enable or disable the TLS controls to match the Enable check box.

        :param state: Check state of the Enable check box; zero means unchecked.
        :type state: int
        """

        value = bool(state)
        for w in (self.tls_12_ctrl, self.tls_13_ctrl,
                  self.ssl_key_file_ctrl, self.ssl_cert_file_ctrl,
                  self.ssl_verify_cert_ctrl, self.ssl_ca_file_ctrl,
                  self.ssl_verify_identity_ctrl,
                  self.ssl_verify_identity_label, self.ssl_verify_cert_label,
                  self.tls_12_label, self.tls_13_label):
            w.setEnabled(value)
