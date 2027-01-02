# © 2025-2026 Kevin G. Schlosser

"""
Put the example project into a parts database that has just been downloaded.

``example_project.sql``, beside this module, holds the project and what it needs in the parts it uses. It is written by
``make_example_sql.py`` in the repository root.
"""

import os
import sqlite3

from .. import check_types as _check_types


_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'example_project.sql')

# the application's own stand-in models, the folder objects/objects_3d/terminal.py takes them from
_MODELS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'models'))


@_check_types.do
def _generic_model(file_name: str) -> str:
    """
    Give the full path of one of the application's own stand-in models.

    :param file_name: Name of a file in the ``models`` folder.
    :type file_name: str

    :returns: Where that file is in this installation.
    :rtype: str
    """

    return os.path.join(_MODELS, file_name)


@_check_types.do
def models(database_path: str) -> list[tuple[bytes, str, str]]:
    """
    Give the models that the parts of a database's projects use.

    Right after :func:`install`, on a database just downloaded, these are the models of the example project.

    :param database_path: The SQLite database file.
    :type database_path: str

    :returns: ``(model id, manufacturer, part number)``, one entry for each model.
    :rtype: list[tuple[bytes, str, str]]
    """

    found = {}
    connection = sqlite3.connect(database_path, timeout=30)

    try:
        names = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]

        for table in names:
            columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')]

            # the parts that have a model and that a project can place
            if 'model3d_id' not in columns or f'pjt_{table}' not in names:
                continue

            rows = connection.execute(
                f'SELECT c.model3d_id, m.name, c.part_number FROM "{table}" c '
                f'JOIN "pjt_{table}" p ON p.part_id = c.id '
                f'JOIN models3d model ON model.id = c.model3d_id '
                f'LEFT JOIN manufacturers m ON m.id = c.mfg_id '
                f"WHERE c.model3d_id != zeroblob(16) AND COALESCE(model.path, '') != ''")

            for model_id, mfg, part_number in rows:
                found.setdefault(model_id, (model_id, str(mfg), str(part_number)))
    finally:
        connection.close()

    return list(found.values())


@_check_types.do
def install(database_path: str) -> None:
    """
    Add the example project to a database.

    The project tables have to exist. The script is one transaction: when a statement fails, nothing of it is kept.

    :param database_path: The SQLite database file.
    :type database_path: str
    """

    with open(_SCRIPT, 'r', encoding='utf-8') as file:
        script = file.read()

    # a connection of its own: the script is one transaction, apart from what the application is writing
    connection = sqlite3.connect(database_path, timeout=30)

    try:
        connection.create_function('generic_model', 1, _generic_model)
        connection.executescript(script)
    finally:
        # closing rolls back what has not been committed
        connection.close()
