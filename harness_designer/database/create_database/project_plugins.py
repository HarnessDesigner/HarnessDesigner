# © 2025-2026 Kevin G. Schlosser

"""
Schema for ``pjt_project_plugins``: the plugins a project lists.

One row per plugin. A row has NO project column: like every ``pjt_*`` table its id carries the project it belongs
to, so a project only ever sees its own rows.

``plugin_id`` is the plugin's GUID (``RegisterPlugin(plugin_id=...)``, canonical lower case text); the name and the
version are what the plugin was called and which version it was when it was listed, so a project that is opened where
the plugin is not installed can still say what is missing. ``required`` says whether the project cannot be used
without the plugin; a plugin is a helper (0) unless someone marks it.
"""

from .. import db_connectors as _con


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_project_plugins',
    pjt_id_field,
    _con.TextField('plugin_id', no_null=True),
    _con.TextField('name', default='""', no_null=True),
    _con.TextField('version', default='""', no_null=True),
    _con.IntField('required', default='0', no_null=True)
)
