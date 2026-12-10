# © 2025-2026 Kevin G. Schlosser

"""The decision memory of the concentric-twist packer (``CONCENTRIC_TWIST_DESIGN.md`` section 14.4).

When the packer meets a situation the rules cannot settle, somebody (the user, or the user accepting or correcting an AI
proposal) decides. This module keeps those decisions and finds the ones that resemble a new situation, so they can be
offered as the default or shown to the AI as precedents ("in a similar case the user chose X because Y": evidence, never
a rule).

Qt-free and independent of the database: :class:`DecisionStore` works on any *rows* object (the real one is
:class:`harness_designer.database.global_db.concentric_decision.ConcentricDecisionsTable`; :class:`MemoryRows` is a
plain in-memory stand-in).

Rules this module keeps:

* A decision is tied to a user and never to a project. It holds wire sizes and counts, element kinds and a few numbers,
  never part numbers or row ids (it leaves the machine only as text in a prompt, the disclosure the AI plugins make).
* Closeness is a plain distance on the signature, no model. The kind must be the same; a different kind is never close.
* At most :data:`MAX_PRECEDENTS` go into one prompt, and the wording of a precedent is generated from the record, so the
  user can read exactly what the AI is told.
"""

from typing import Any, Protocol
import datetime
import json
import uuid
import dataclasses

# Who made a decision (the ``source`` column).
SOURCE_USER = 'user'  # the user answered a question
SOURCE_ACCEPTED_AI = 'accepted_ai'  # the user accepted what the AI proposed
SOURCE_CORRECTED_AI = 'corrected_ai'  # the user changed what the AI proposed (the most valuable kind)


__all__ = ['SOURCE_USER', 'SOURCE_ACCEPTED_AI', 'SOURCE_CORRECTED_AI', 'MAX_PRECEDENTS', 'MAX_DISTANCE', 'NEAR_DISTANCE',
           'RULES_VERSION', 'Situation', 'Decision', 'Precedent', 'DecisionStore', 'MemoryRows', 'make_signature',
           'distance', 'precedent_text', 'current_user_id']


# How many precedents go into one prompt. The one place to change it.
MAX_PRECEDENTS = 5

# A decision farther than this (0 = identical, 1 = nothing in common) is not a precedent at all.
MAX_DISTANCE = 0.5

# A decision at or under this is close enough to be OFFERED as the default answer (never applied silently).
NEAR_DISTANCE = 0.1

# Version of the packing rules the decisions are made under; raise it when the rules change in a way that could
# make an old decision wrong.
RULES_VERSION = 1


def _round_mm(value: float) -> float:
    """
    Round a millimetre value to three decimals.

    :param value: The value.
    :type value:  float

    :returns: The rounded value.
    :rtype: float
    """

    return round(float(value), 3)


def make_signature(diameters: list[float] | None = None, *, kinds: dict[str, int] | None = None,
                   numbers: dict[str, float] | None = None, flags: dict[str, str] | None = None) -> dict[str, Any]:
    """
    Build the signature of a situation.

    A part that is empty or not given is left out of the signature.

    :param diameters: Overall diameter in mm of every wire (a cable is one wire)
                      the situation is about.
    :type diameters:  list[float] | None

    :param kinds: How many of each element kind (``'wire'``, ``'cable'``, ...).
    :type kinds:  dict[str, int] | None

    :param numbers: Free numbers, such as
                    ``{'layer': 2, 'left_over': 3, 'core_wires': 4}``.
    :type numbers:  dict[str, float] | None

    :param flags: Categorical values, such as ``{'direction': 'left'}``.
    :type flags:  dict[str, str] | None

    :returns: A JSON-ready dictionary.
    :rtype: dict[str, Any]
    """

    signature: dict[str, Any] = {}

    if diameters:
        signature['sizes'] = sorted((_round_mm(d) for d in diameters), reverse=True)

    if kinds:
        signature['kinds'] = {str(k): int(v) for k, v in sorted(kinds.items())}

    if numbers:
        signature['numbers'] = {str(k): float(v) for k, v in sorted(numbers.items())}

    if flags:
        signature['flags'] = {str(k): str(v) for k, v in sorted(flags.items())}

    return signature


def _sizes_distance(a: list[float], b: list[float]) -> float:
    """
    Distance between two multisets of wire diameters.

    0 means the same wires and 1 nothing in common. Both lists are sorted
    largest first and compared pair by pair; the shorter one is padded with
    zeros, so a missing wire costs its whole diameter.

    :param a: Diameters of the first situation.
    :type a:  list[float]

    :param b: Diameters of the second situation.
    :type b:  list[float]

    :returns: The distance, from 0 to 1.
    :rtype: float
    """

    if not a and not b:
        return 0.0

    a = sorted(a, reverse=True)
    b = sorted(b, reverse=True)
    n = max(len(a), len(b))
    a = a + [0.0] * (n - len(a))
    b = b + [0.0] * (n - len(b))

    total = sum(max(x, y) for x, y in zip(a, b))

    if total <= 0:
        return 0.0

    return sum(abs(x - y) for x, y in zip(a, b)) / total


def _count_distance(a: dict[str, Any], b: dict[str, Any]) -> float:
    """
    Mean relative difference of two ``{name: number}`` dictionaries.

    A name only one side has counts as 1.

    :param a: First dictionary.
    :type a:  dict[str, Any]

    :param b: Second dictionary.
    :type b:  dict[str, Any]

    :returns: The distance, 0 when identical or both empty.
    :rtype: float
    """

    names = set(a) | set(b)

    if not names:
        return 0.0

    total = 0.0

    for name in names:
        if name not in a or name not in b:
            total += 1.0
            continue

        x, y = float(a[name]), float(b[name])
        scale = max(abs(x), abs(y))
        total += 0.0 if scale == 0 else abs(x - y) / scale

    return total / len(names)


def _flag_distance(a: dict[str, Any], b: dict[str, Any]) -> float:
    """
    Fraction of flag names whose values differ.

    :param a: First flags.
    :type a:  dict[str, Any]

    :param b: Second flags.
    :type b:  dict[str, Any]

    :returns: The distance, 0 when identical or both empty.
    :rtype: float
    """

    names = set(a) | set(b)

    if not names:
        return 0.0

    return sum(1.0 for name in names if a.get(name) != b.get(name)) / len(names)


def distance(a: dict[str, Any], b: dict[str, Any]) -> float:
    """
    Distance between two signatures.

    0 means identical and 1 nothing in common. There are four parts, each worth
    the same fraction of the result and counted only when at least one signature
    has the part: the wire sizes, the element kinds, the free numbers and the
    flags.

    :param a: First signature, see :func:`make_signature`.
    :type a:  dict[str, Any]

    :param b: Second signature.
    :type b:  dict[str, Any]

    :returns: The distance.
    :rtype: float
    """

    parts = []

    if 'sizes' in a or 'sizes' in b:
        parts.append(_sizes_distance(list(a.get('sizes', [])), list(b.get('sizes', []))))

    if 'kinds' in a or 'kinds' in b:
        parts.append(_count_distance(a.get('kinds', {}), b.get('kinds', {})))

    if 'numbers' in a or 'numbers' in b:
        parts.append(_count_distance(a.get('numbers', {}), b.get('numbers', {})))

    if 'flags' in a or 'flags' in b:
        parts.append(_flag_distance(a.get('flags', {}), b.get('flags', {})))

    if not parts:
        return 0.0

    return sum(parts) / len(parts)


@dataclasses.dataclass(frozen=True)
class Situation:
    """
    What the packer could not settle.

    Attributes:

    * kind: The unresolved kind (``'core_tradeoff'``, ``'direction_exception'``,
            ``'branch_grouping'``, ...).
    * signature: See :func:`make_signature`.
    * text: What the user is shown, in words.
    """

    kind: str
    signature: dict[str, Any] = dataclasses.field(default_factory=dict)
    text: str = ''


@dataclasses.dataclass(frozen=True)
class Decision:
    """
    One saved question and answer.

    Attributes:

    * id: Row id of the saved decision.
    * user_id: The user who owns it.
    * kind: Kind of the situation it answered.
    * signature: Signature of that situation.
    * situation: The situation in words.
    * question: The question asked.
    * options: The options offered.
    * answer: The answer given.
    * reason: Why, possibly empty.
    * source: ``SOURCE_USER``, ``SOURCE_ACCEPTED_AI`` or
              ``SOURCE_CORRECTED_AI``.
    * rules_version: ``RULES_VERSION`` at the time it was saved.
    * created_at: UTC time as ``YYYY-MM-DDTHH:MM:SS``.
    """

    id: bytes
    user_id: int
    kind: str
    signature: dict[str, Any]
    situation: str
    question: str
    options: list[str]
    answer: str
    reason: str
    source: str
    rules_version: int
    created_at: str


@dataclasses.dataclass(frozen=True)
class Precedent:
    """
    A saved decision and how far it is from the situation looked up.

    Attributes:

    * decision: The saved decision.
    * distance: Distance to the situation, 0 meaning identical.
    """

    decision: Decision
    distance: float

    @property
    def similarity(self) -> float:
        """
        One minus the distance.

        :returns: 1.0 for an identical situation.
        :rtype: float
        """

        return 1.0 - self.distance


class _Rows(Protocol):
    """
    What :class:`DecisionStore` needs from the place the rows live.

    The table class and :class:`MemoryRows` both provide these methods.
    """

    def add(self, **columns: Any) -> bytes:
        """
        Add a row.

        :param columns: Column values of the new row.
        :type columns:  Any

        :returns: Id of the new row.
        :rtype: bytes
        """

        ...

    def records(self, user_id: int, kind: str | None = None) -> list[dict[str, Any]]:
        """
        Return the rows of a user.

        :param user_id: Owner of the rows.
        :type user_id:  int

        :param kind: Only this situation kind, or None for all.
        :type kind:  str | None

        :returns: One dictionary per row.
        :rtype: list[dict[str, Any]]
        """

        ...

    def change(self, user_id: int, db_id: bytes, **columns: Any) -> bool:
        """
        Change columns of one row of a user.

        :param user_id: Owner of the row.
        :type user_id:  int

        :param db_id: Id of the row.
        :type db_id:  bytes

        :param columns: New column values.
        :type columns:  Any

        :returns: True when the row exists.
        :rtype: bool
        """

        ...

    def remove(self, user_id: int, db_id: bytes) -> bool:
        """
        Delete one row of a user.

        :param user_id: Owner of the row.
        :type user_id:  int

        :param db_id: Id of the row.
        :type db_id:  bytes

        :returns: True when the row existed.
        :rtype: bool
        """

        ...

    def remove_all(self, user_id: int) -> int:
        """
        Delete every row of a user.

        :param user_id: Owner of the rows.
        :type user_id:  int

        :returns: How many rows were deleted.
        :rtype: int
        """

        ...


class MemoryRows:
    """
    Rows kept in memory.

    For a throwaway run and for checking the store without a database.
    """

    def __init__(self):
        """
        Start with no rows.
        """

        self._rows: list[dict[str, Any]] = []

    def add(self, **columns: Any) -> bytes:
        """
        Add a row under a new random id.

        :param columns: Column values of the new row.
        :type columns:  Any

        :returns: Id of the new row.
        :rtype: bytes
        """

        row = dict(columns)
        row['id'] = uuid.uuid4().bytes
        self._rows.append(row)
        return row['id']

    def records(self, user_id: int, kind: str | None = None) -> list[dict[str, Any]]:
        """
        Return copies of a user's rows, in the order they were added.

        :param user_id: Owner of the rows.
        :type user_id:  int

        :param kind: Only this situation kind, or None for all.
        :type kind:  str | None

        :returns: One dictionary per row.
        :rtype: list[dict[str, Any]]
        """

        return [dict(r) for r in self._rows if r['user_id'] == user_id and (kind is None or r['kind'] == kind)]

    def change(self, user_id: int, db_id: bytes, **columns: Any) -> bool:
        """
        Change columns of one row of a user.

        :param user_id: Owner of the row.
        :type user_id:  int

        :param db_id: Id of the row.
        :type db_id:  bytes

        :param columns: New column values.
        :type columns:  Any

        :returns: True when the row exists.
        :rtype: bool
        """

        for row in self._rows:
            if row['id'] == db_id and row['user_id'] == user_id:
                row.update(columns)
                return True

        return False

    def remove(self, user_id: int, db_id: bytes) -> bool:
        """
        Delete one row of a user.

        :param user_id: Owner of the row.
        :type user_id:  int

        :param db_id: Id of the row.
        :type db_id:  bytes

        :returns: True when the row existed.
        :rtype: bool
        """

        for row in self._rows:
            if row['id'] == db_id and row['user_id'] == user_id:
                self._rows.remove(row)
                return True

        return False

    def remove_all(self, user_id: int) -> int:
        """
        Delete every row of a user.

        :param user_id: Owner of the rows.
        :type user_id:  int

        :returns: How many rows were deleted.
        :rtype: int
        """

        keep = [r for r in self._rows if r['user_id'] != user_id]
        count = len(self._rows) - len(keep)
        self._rows = keep
        return count


def _decision(row: dict[str, Any]) -> Decision:
    """
    Build a :class:`Decision` from a stored row.

    Signature or options text that cannot be parsed becomes empty.

    :param row: Column values of the row.
    :type row:  dict[str, Any]

    :returns: The decision.
    :rtype: :class:`Decision`
    """

    def loads(text: Any, fallback: Any) -> Any:
        """
        Parse JSON text, with a fallback.

        :param text: The stored text.
        :type text:  Any

        :param fallback: Returned when *text* cannot be parsed.
        :type fallback:  Any

        :returns: The parsed value or *fallback*.
        :rtype: Any
        """

        try:
            return json.loads(text)
        except (TypeError, ValueError):
            return fallback

    signature = loads(row['signature'], {})
    options = loads(row['options'], [])

    return Decision(
        id=row['id'], user_id=row['user_id'], kind=row['kind'],
        signature=signature if isinstance(signature, dict) else {},
        situation=row['situation'], question=row['question'],
        options=[str(o) for o in options] if isinstance(options, list) else [],
        answer=row['answer'], reason=row['reason'], source=row['source'],
        rules_version=row['rules_version'], created_at=row['created_at'])


def _now() -> str:
    """
    Current UTC time as stored in ``created_at``.

    :returns: ``YYYY-MM-DDTHH:MM:SS``.
    :rtype: str
    """

    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')


class DecisionStore:
    """
    The saved decisions of ONE user.

    Rows of another user are never read, changed or deleted.
    """

    def __init__(self, rows: _Rows, user_id: int):
        """
        Open the decision memory of a user.

        :param rows: Where the rows live: the table class, or :class:`MemoryRows`.
        :type rows:  :class:`_Rows`

        :param user_id: The user the decisions belong to (see
                        :func:`current_user_id`).
        :type user_id:  int
        """

        self._rows = rows
        self._user_id = user_id

    @property
    def user_id(self) -> int:
        """
        The user the decisions belong to.

        :returns: The user id.
        :rtype: int
        """

        return self._user_id

    def record(self, situation: Situation, question: str, options: list[str], answer: str, reason: str = '',
               source: str = SOURCE_USER) -> Decision:
        """
        Save an answer.

        :param situation: What was unresolved.
        :type situation:  :class:`Situation`

        :param question: The question as the user saw it.
        :type question:  str

        :param options: The options as they were offered.
        :type options:  list[str]

        :param answer: The chosen option, or the user's own words.
        :type answer:  str

        :param reason: Why (optional).
        :type reason:  str

        :param source: ``SOURCE_USER``, ``SOURCE_ACCEPTED_AI`` or
                       ``SOURCE_CORRECTED_AI``.
        :type source:  str

        :returns: The saved decision.
        :rtype: :class:`Decision`

        :raises ValueError: The source is unknown or the situation has no kind.
        """

        if source not in (SOURCE_USER, SOURCE_ACCEPTED_AI, SOURCE_CORRECTED_AI):
            raise ValueError(f'unknown decision source {source!r}')

        if not situation.kind:
            raise ValueError('a decision needs the kind of situation it answers')

        db_id = self._rows.add(
            user_id=self._user_id, kind=situation.kind,
            signature=json.dumps(situation.signature, sort_keys=True),
            situation=situation.text, question=question, options=json.dumps(list(options)),
            answer=answer, reason=reason, source=source, rules_version=RULES_VERSION, created_at=_now())

        return next(d for d in self.all() if d.id == db_id)

    def all(self, kind: str | None = None) -> list[Decision]:
        """
        Return every saved decision of the user.

        :param kind: Only this situation kind, or None for all.
        :type kind:  str | None

        :returns: The decisions, oldest first (what the viewer lists).
        :rtype: list[:class:`Decision`]
        """

        return [_decision(r) for r in self._rows.records(self._user_id, kind)]

    def edit(self, decision_id: bytes, *, answer: str | None = None, reason: str | None = None) -> bool:
        """
        Change the answer and/or reason of a saved decision.

        This is the viewer's edit. An argument left at None is not changed.

        :param decision_id: Id of the decision.
        :type decision_id:  bytes

        :param answer: New answer.
        :type answer:  str | None

        :param reason: New reason.
        :type reason:  str | None

        :returns: True when the decision exists.
        :rtype: bool
        """

        columns = {}

        if answer is not None:
            columns['answer'] = answer

        if reason is not None:
            columns['reason'] = reason

        return self._rows.change(self._user_id, decision_id, **columns)

    def delete(self, decision_id: bytes) -> bool:
        """
        Delete one decision.

        :param decision_id: Id of the decision.
        :type decision_id:  bytes

        :returns: True when it existed.
        :rtype: bool
        """

        return self._rows.remove(self._user_id, decision_id)

    def forget_everything(self) -> int:
        """
        Delete every decision of the user.

        :returns: How many were deleted.
        :rtype: int
        """

        return self._rows.remove_all(self._user_id)

    def similar(self, situation: Situation, limit: int = MAX_PRECEDENTS,
                max_distance: float = MAX_DISTANCE) -> list[Precedent]:
        """
        Return the saved decisions that resemble a situation, closest first.

        Only decisions of the same kind count; a tie in distance goes to the more
        recent decision.

        :param situation: The new situation.
        :type situation:  :class:`Situation`

        :param limit: At most this many are returned.
        :type limit:  int

        :param max_distance: Decisions farther than this are not precedents.
        :type max_distance:  float

        :returns: The precedents.
        :rtype: list[:class:`Precedent`]
        """

        found = []

        for decision in self.all(situation.kind):
            d = distance(situation.signature, decision.signature)

            if d <= max_distance:
                found.append(Precedent(decision, d))

        found.sort(key=lambda p: (p.distance, _newest_first(p.decision.created_at)))
        return found[:max(0, limit)]

    def default_for(self, situation: Situation) -> Precedent | None:
        """
        Return the precedent close enough to be offered as the default.

        The default is never applied silently.

        :param situation: The new situation.
        :type situation:  :class:`Situation`

        :returns: The closest precedent within ``NEAR_DISTANCE``, or None.
        :rtype: :class:`Precedent` | None
        """

        found = self.similar(situation, limit=1, max_distance=NEAR_DISTANCE)
        return found[0] if found else None


def _newest_first(created_at: str) -> tuple[int, ...]:
    """
    Sort key that puts the newest time first.

    ISO time strings compare as text, so each character code is negated.

    :param created_at: A ``created_at`` value.
    :type created_at:  str

    :returns: The key.
    :rtype: tuple[int, ...]
    """

    return tuple(-ord(c) for c in created_at)


_SOURCE_WORDS = {
    SOURCE_USER: 'the user chose',
    SOURCE_ACCEPTED_AI: 'the user accepted the AI proposal',
    SOURCE_CORRECTED_AI: 'the user corrected the AI proposal to',
}


def precedent_text(precedents: list[Precedent]) -> str:
    """
    Write the precedents as the AI is told them.

    The text is generated from the records, so the user can read it.

    :param precedents: The precedents, closest first.
    :type precedents:  list[:class:`Precedent`]

    :returns: The text, empty when there are no precedents.
    :rtype: str
    """

    if not precedents:
        return ''

    lines = ['Earlier decisions of this user in similar situations. They are evidence of what the user wants, not rules: '
             'you may propose something different, but say why.']

    for number, precedent in enumerate(precedents, 1):
        d = precedent.decision
        lines.append('')
        lines.append(f'Precedent {number} ({round(precedent.similarity * 100)} % similar, kind {d.kind}):')

        if d.situation:
            lines.append(f'  Situation: {d.situation}')

        lines.append(f'  Question: {d.question}')

        if d.options:
            lines.append(f'  Options: {" | ".join(d.options)}')

        lines.append(f'  Result: {_SOURCE_WORDS.get(d.source, "the user chose")} "{d.answer}"')

        if d.reason:
            lines.append(f'  Reason given: {d.reason}')

    return '\n'.join(lines)


def current_user_id(connector: Any) -> int:
    """
    Return the id of the user the application is running as.

    The user id is embedded in every global row id
    (``database/id_generator.py``; on MySQL the server chooses it), so it is read
    from a freshly generated one; that works on both backends and never depends
    on a project.

    :param connector: The active database connector.
    :type connector:  Any

    :returns: The user id.
    :rtype: int
    """

    from ..database import id_generator as _id_generator

    return _id_generator.unpack_user_id(_id_generator.generate_global_row_id(connector).bytes)
