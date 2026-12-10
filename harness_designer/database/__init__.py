# © 2025-2026 Kevin G. Schlosser

"""
Everything that talks to a database.

The package is made of these parts:

* db_connectors: One connector abstraction over SQLite and MySQL.
* global_db: The shared parts catalog (table names are singular).
* project_db: The data of a project (table names are prefixed ``pjt_``).
* create_database: Table definitions and helpers that create and fill the
                   tables of both schemas.
* common_db: Mixins shared by the two schemas.
* id_generator: The row ids of both schemas.
* config_db: SQLite table wrappers for settings.

Settings that persist between restarts of the program (window size and
position, the last project loaded and so on) are not part of the catalog or
of a project: they are specific to where the program is run. They are
declared as classes in :mod:`harness_designer.config`, which creates the
tables and columns it needs on the fly::

    from .. import config as _config


    class Config(metaclass=_config.ConfigDB):
        position = (0, 0)

        class nested(metaclass=_config.ConfigDB):
            size = (1024, 768)


    Config.position = (300, 500)
    print(Config.nested.size)

An attribute whose name starts with ``_`` is not stored. Stored values
replace the defaults written in the class when the program starts, and a
changed value is saved when it is assigned.
"""