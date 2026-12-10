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
    return round(float(value), 3)


def make_signature(diameters: list[float] | None = None, *, kinds: dict[str, int] | None = None,
                   numbers: dict[str, float] | None = None, flags: dict[str, str] | None = None) -> dict[str, Any]:
    """Build the signature of a situation.

    :param diameters: Overall diameter in mm of every wire (a cable is one wire) the situation is about.
    :param kinds: How many of each element kind (``'wire'``, ``'cable'``, ...).
    :param numbers: Free numbers, such as ``{'layer': 2, 'left_over': 3, 'core_wires': 4}``.
    :param flags: Categorical values, such as ``{'direction': 'left'}``.
    :returns: A JSON-ready dictionary.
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
    """The distance between two multisets of wire diameters: 0 = the same wires, 1 = nothing in common.

    Both lists are sorted largest first and compared pair by pair; the shorter one is padded with zeros, so a missing
    wire costs its whole diameter.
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
    """Mean relative difference of two ``{name: number}`` dictionaries; a name only one side has counts as 1."""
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
    names = set(a) | set(b)

    if not names:
        return 0.0

    return sum(1.0 for name in names if a.get(name) != b.get(name)) / len(names)


def distance(a: dict[str, Any], b: dict[str, Any]) -> float:
    """The distance between two signatures: 0 = identical, 1 = nothing in common.

    Four parts, each worth the same fraction of the result, counted only when at least one signature has the part:
    the wire sizes, the element kinds, the free numbers and the flags.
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
    """What the packer could not settle.

    :ivar kind: The unresolved kind (``'core_tradeoff'``, ``'direction_exception'``, ``'branch_grouping'``, ...).
    :ivar signature: See :func:`make_signature`.
    :ivar text: What the user is shown, in words.
    """

    kind: str
    signature: dict[str, Any] = dataclasses.field(default_factory=dict)
    text: str = ''


@dataclasses.dataclass(frozen=True)
class Decision:
    """One saved question and answer."""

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
    """A saved decision and how far it is from the situation it was looked up for (0 = identical)."""

    decision: Decision
    distance: float

    @property
    def similarity(self) -> float:
        return 1.0 - self.distance


class _Rows(Protocol):
    """What :class:`DecisionStore` needs from the place the rows live (the same four-plus methods as the table class)."""

    def add(self, **columns: Any) -> bytes: ...

    def records(self, user_id: int, kind: str | None = None) -> list[dict[str, Any]]: ...

    def change(self, user_id: int, db_id: bytes, **columns: Any) -> bool: ...

    def remove(self, user_id: int, db_id: bytes) -> bool: ...

    def remove_all(self, user_id: int) -> int: ...


class MemoryRows:
    """Rows kept in memory: for a throwaway run and for checking the store without a database."""

    def __init__(self):
        self._rows: list[dict[str, Any]] = []

    def add(self, **columns: Any) -> bytes:
        row = dict(columns)
        row['id'] = uuid.uuid4().bytes
        self._rows.append(row)
        return row['id']

    def records(self, user_id: int, kind: str | None = None) -> list[dict[str, Any]]:
        return [dict(r) for r in self._rows if r['user_id'] == user_id and (kind is None or r['kind'] == kind)]

    def change(self, user_id: int, db_id: bytes, **columns: Any) -> bool:
        for row in self._rows:
            if row['id'] == db_id and row['user_id'] == user_id:
                row.update(columns)
                return True

        return False

    def remove(self, user_id: int, db_id: bytes) -> bool:
        for row in self._rows:
            if row['id'] == db_id and row['user_id'] == user_id:
                self._rows.remove(row)
                return True

        return False

    def remove_all(self, user_id: int) -> int:
        keep = [r for r in self._rows if r['user_id'] != user_id]
        count = len(self._rows) - len(keep)
        self._rows = keep
        return count


def _decision(row: dict[str, Any]) -> Decision:
    def loads(text: Any, fallback: Any) -> Any:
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
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')


class DecisionStore:
    """The saved decisions of ONE user (rows of another user are never read, changed or deleted)."""

    def __init__(self, rows: _Rows, user_id: int):
        """
        :param rows: Where the rows live: the table class, or :class:`MemoryRows`.
        :param user_id: The user the decisions belong to (see :func:`current_user_id`).
        """
        self._rows = rows
        self._user_id = user_id

    @property
    def user_id(self) -> int:
        return self._user_id

    def record(self, situation: Situation, question: str, options: list[str], answer: str, reason: str = '',
               source: str = SOURCE_USER) -> Decision:
        """Save an answer.

        :param situation: What was unresolved.
        :param question: The question as the user saw it.
        :param options: The options as they were offered.
        :param answer: The chosen option, or the user's own words.
        :param reason: Why (optional).
        :param source: ``SOURCE_USER``, ``SOURCE_ACCEPTED_AI`` or ``SOURCE_CORRECTED_AI``.
        :returns: The saved decision.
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
        """Every saved decision of the user, oldest first (what the viewer lists)."""
        return [_decision(r) for r in self._rows.records(self._user_id, kind)]

    def edit(self, decision_id: bytes, *, answer: str | None = None, reason: str | None = None) -> bool:
        """Change the answer and/or reason of a saved decision (the viewer's edit). ``True`` when it exists."""
        columns = {}

        if answer is not None:
            columns['answer'] = answer

        if reason is not None:
            columns['reason'] = reason

        return self._rows.change(self._user_id, decision_id, **columns)

    def delete(self, decision_id: bytes) -> bool:
        """Delete one decision. ``True`` when it existed."""
        return self._rows.remove(self._user_id, decision_id)

    def forget_everything(self) -> int:
        """Delete every decision of the user. Returns how many."""
        return self._rows.remove_all(self._user_id)

    def similar(self, situation: Situation, limit: int = MAX_PRECEDENTS,
                max_distance: float = MAX_DISTANCE) -> list[Precedent]:
        """The saved decisions that resemble ``situation``, the closest first.

        Only decisions of the same kind count; a tie in distance goes to the more recent decision.

        :param situation: The new situation.
        :param limit: At most this many are returned.
        :param max_distance: Decisions farther than this are not precedents.
        """
        found = []

        for decision in self.all(situation.kind):
            d = distance(situation.signature, decision.signature)

            if d <= max_distance:
                found.append(Precedent(decision, d))

        found.sort(key=lambda p: (p.distance, _newest_first(p.decision.created_at)))
        return found[:max(0, limit)]

    def default_for(self, situation: Situation) -> Precedent | None:
        """The precedent close enough to be OFFERED as the default answer (never applied silently), if any."""
        found = self.similar(situation, limit=1, max_distance=NEAR_DISTANCE)
        return found[0] if found else None


def _newest_first(created_at: str) -> tuple[int, ...]:
    """A sort key that puts the newest first among equal distances (ISO strings compare as text)."""
    return tuple(-ord(c) for c in created_at)


_SOURCE_WORDS = {
    SOURCE_USER: 'the user chose',
    SOURCE_ACCEPTED_AI: 'the user accepted the AI proposal',
    SOURCE_CORRECTED_AI: 'the user corrected the AI proposal to',
}


def precedent_text(precedents: list[Precedent]) -> str:
    """The text of the precedents as the AI is told them (generated from the records, so the user can read it).

    :returns: An empty string when there are no precedents.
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
    """The id of the user the application is running as.

    The user id is embedded in every global row id (``database/id_generator.py``; on MySQL the server chooses it), so
    the user is read from a freshly generated one; that works on both backends and never depends on a project.

    :param connector: The active database connector.
    """
    from ..database import id_generator as _id_generator

    return _id_generator.unpack_user_id(_id_generator.generate_global_row_id(connector).bytes)
