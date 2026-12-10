# © 2025-2026 Kevin G. Schlosser

"""
Schema of the ``concentric_decisions`` global table.

One row per question the user answered while a concentric-twist cable was being laid out (see
``CONCENTRIC_TWIST_DESIGN.md`` section 14). The rows are what the AI is later shown as precedents for a situation the
rules cannot settle.

The table is deliberately NOT keyed to a project: a decision is about wire sizes and counts, never about the row of one
project, so what the user taught the application in one harness is available in the next. It is created by the
application itself on first run if missing (like ``resource_state``) and starts empty; it is NOT part of the downloaded
catalog build, because it holds the user's data, not catalog data.

On the MySQL backend a decision belongs to the user who made it (``user_id``, the same user id the global row id
carries); every read filters on the current user. On SQLite there is one user.
"""

from .. import db_connectors as _con


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'concentric_decisions',
    id_field,

    # ``app_users.id`` of the user the decision belongs to (see database/id_generator.py).
    _con.IntField('user_id', default='0', no_null=True),

    # The situation kind the rules reported as unresolved ('core_tradeoff', 'direction_exception', ...).
    _con.TextField('kind', no_null=True),

    # JSON object: the structured description the closeness of two situations is measured on (wire sizes, element
    # kinds, numbers). Wire sizes and counts only, never part numbers or row ids.
    _con.TextField('signature', default="'{}'", no_null=True),

    # What the user saw, the question, the options as offered (a JSON list), the answer and the user's reason.
    _con.TextField('situation', default="''", no_null=True),
    _con.TextField('question', default="''", no_null=True),
    _con.TextField('options', default="'[]'", no_null=True),
    _con.TextField('answer', default="''", no_null=True),
    _con.TextField('reason', default="''", no_null=True),

    # Who made the decision: 'user', 'accepted_ai' or 'corrected_ai' (concentric/decisions.py).
    _con.TextField('source', default="'user'", no_null=True),

    # Version of the packing rules the decision was made under, so an old decision can be told from a recent one.
    _con.IntField('rules_version', default='0', no_null=True),

    # UTC, ISO-8601, 'YYYY-MM-DDTHH:MM:SS'.
    _con.TextField('created_at', default="''", no_null=True)
)
