# © 2025-2026 Kevin G. Schlosser

"""The AI side of the concentric-twist packer (``CONCENTRIC_TWIST_DESIGN.md`` sections 14.3 and 14.4).

The solver (:mod:`harness_designer.concentric.pack`) computes every layout the rules allow that no other layout beats;
which of them the user wants depends on what they care about (strain in the core against fillers, rings and diameter),
and that is what an earlier answer of theirs is evidence of. This module hands that choice to whichever AI plugin is
active, through the provider-agnostic contract (``plugins/ai``: a Session, Tools and a Job; nothing here knows Claude or
Gemini), and gets back a RECOMMENDATION: the AI never decides alone, never computes geometry and never sees a part number
or a row id (it is told wire sizes and counts).

What the AI is given:

* the system prompt, built once for the Session: a digest of the rules, what is the user's call, and the saved decisions
  for similar situations as precedents (:func:`harness_designer.concentric.decisions.precedent_text`);
* the candidate layouts, numbered, as text;
* four tools: ``get_layout`` (the layers of one candidate), ``filter_layouts`` (which candidates meet limits the AI sets),
  ``recall_decisions`` (the saved decisions again, nothing new is read from the database on the worker thread) and
  ``ask_user`` (a question for the user, which blocks the worker thread, never the GUI).

What comes back: ``{"layout": <candidate number>, "explanation": <short text>}``. The caller shows it as the preselected
answer; what the user then picks is saved as ``accepted_ai`` (the same) or ``corrected_ai`` (a different one, the most
valuable kind) by ``handlers.concentric_handler``.

Qt-free: the caller provides ``ask_user`` (which shows a dialog) and ``on_done`` (called on the Session's worker thread;
the caller moves to the GUI thread itself).
"""

from collections.abc import Callable
from typing import Any
import dataclasses
import json

from ..plugins import ai as _ai
from . import decisions as _decisions
from . import pack as _pack


__all__ = ['Proposal', 'AskedQuestion', 'recommend', 'describe_layout', 'SYSTEM_RULES', 'OUTPUT_SCHEMA']


MAX_QUESTIONS = 2  # the AI may ask the user at most this many questions per recommendation

OUTPUT_SCHEMA: dict[str, Any] = {
    'type': 'object',
    'properties': {
        'layout': {'type': 'integer', 'description': 'The number of the recommended candidate layout.'},
        'explanation': {'type': 'string', 'description': 'One to three sentences: why, in terms the user cares about.'},
    },
    'required': ['layout', 'explanation'],
    'additionalProperties': False,
}

SYSTEM_RULES = """\
You help a wire-harness designer choose how to twist a multi-wire cable concentrically: wires are laid in layers round a \
core, each layer wound the opposite way to the one inside it.

The application has already worked out, by fixed rules, every valid layout that no other valid layout beats on all of: \
wires in the core, fillers, rings (layers outside the core) and outer diameter. Facts about the rules, so you do not \
suggest things the application does not do:
- Large wires and multi-conductor cables (a cable counts as one wire) go in the core, at most 7 wires. Each layer uses the \
wire size of the layer inside it or a smaller one.
- A layer the wires cannot fill is finished with a lay length between 8x and 12x, by stepping down to a smaller wire \
inside the same layer, by putting those wires into the gaps of the layers inside, or with filler wires (the last resort). \
Fillers never go in gaps.
- Fewer wires in the core means less strain when the cable bends. Fewer fillers means less dead weight and a more \
compact cable. These pull in different directions, and how much each matters is the USER'S choice, which is why you are \
asked: you recommend, the user decides.

Your job: recommend ONE of the candidate layouts. Use the earlier decisions of this user (precedents, below, if any) as \
evidence of what they prefer; they are evidence, not rules, so say so when you differ from them. Do not invent numbers: \
use the tools to look at a layout or filter the candidates. Ask the user a question (ask_user) only when the precedents \
cannot tell you which they would prefer AND the choice matters; ask at most two, and keep each short with clear options. \
Never mention part numbers or ids: you are not given any. Answer only with the JSON the schema asks for.\
"""


@dataclasses.dataclass(frozen=True)
class AskedQuestion:
    """
    A question the AI put to the user while it worked, and the answer.

    Kept so that it can be saved in the decision memory.

    Attributes:

    * question: The question as the user saw it.
    * options: The answers offered; empty for free text.
    * answer: What the user answered.
    * reason: The reason the user gave, if any.
    """

    question: str
    options: list[str]
    answer: str
    reason: str = ''


@dataclasses.dataclass(frozen=True)
class Proposal:
    """
    What the AI recommends.

    Attributes:

    * index: Index into ``Result.layouts`` / ``Unresolved.layouts``.
    * explanation: Why, in a few sentences.
    * asked: The questions the AI asked on the way.
    * model: Name of the model that answered, empty if not reported.
    """

    index: int  # index into ``Result.layouts`` / ``Unresolved.layouts``
    explanation: str
    asked: list[AskedQuestion] = dataclasses.field(default_factory=list)
    model: str = ''


def _size(value: float) -> str:
    """
    Format a diameter with four significant digits.

    :param value: Diameter in millimetres.
    :type value:  float

    :returns: The formatted number.
    :rtype: str
    """

    return f'{value:.4g}'


def describe_layout(layout: _pack.Layout, diameters: dict[Any, float]) -> str:
    """
    Describe a layout as text for the AI.

    Only sizes and counts are written, never an id.

    :param layout: The layout to describe.
    :type layout:  :class:`~harness_designer.concentric.pack.Layout`

    :param diameters: Diameter of every element, keyed by element id.
    :type diameters:  dict[Any, float]

    :returns: A summary line followed by one line per layer.
    :rtype: str
    """

    lines = [f'{layout.describe()}.']

    for layer in layout.layers:
        sizes: dict[float, int] = {}

        for wire in layer.element_ids:
            sizes[diameters[wire]] = sizes.get(diameters[wire], 0) + 1

        valley: dict[float, int] = {}

        for wire in layer.valley_ids:
            valley[diameters[wire]] = valley.get(diameters[wire], 0) + 1

        wires = ', '.join(f'{count} x {_size(d)}' for d, count in sorted(sizes.items(), reverse=True)) or 'no wires'
        text = (f'  {"core" if layer.kind == "core" else "ring " + str(layer.index)}: {wires}; fillers {layer.fillers}; '
                f'diameter {_size(layer.diameter)}; lay {layer.lay_ratio:g}x, {layer.direction} hand')

        if valley:
            text += '; in its gaps: ' + ', '.join(f'{count} x {_size(d)}' for d, count in sorted(valley.items(), reverse=True))

        lines.append(text)

    return '\n'.join(lines)


class _RecommendJob(_ai.Job):
    """
    One recommendation job.

    It reports to ``on_done`` once, from the Session's worker thread.
    """

    def __init__(self, instruction: str, layouts: int, asked: list[AskedQuestion],
                 on_done: Callable[[Proposal | None, Exception | None], None]):
        """
        Create the job.

        :param instruction: The prompt sent to the AI.
        :type instruction:  str

        :param layouts: Number of candidate layouts, used to check the answer.
        :type layouts:  int

        :param asked: List the ``ask_user`` tool appends to; copied into the
                      proposal.
        :type asked:  list[:class:`AskedQuestion`]

        :param on_done: Called with ``(proposal, None)`` or ``(None, error)``.
        :type on_done:  Callable[[:class:`Proposal` | None, Exception | None], None]
        """

        super().__init__(name='Concentric layout', instruction=instruction)
        self._layouts = layouts
        self._asked = asked
        self._on_done = on_done

    def on_complete(self, result: Any) -> None:
        """
        Turn the AI's answer into a :class:`Proposal` and report it.

        The structured data is used if present, otherwise the text is parsed as
        JSON. An answer in the wrong form, or naming a layout that does not exist,
        is reported as a ``ValueError``.

        :param result: The result object of the finished job.
        :type result:  Any
        """

        data = result.data

        if data is None:
            try:
                data = json.loads(result.text)
            except (TypeError, ValueError):
                data = None

        try:
            index = int(data['layout'])
            explanation = str(data['explanation']).strip()
        except (TypeError, KeyError, ValueError):
            self._on_done(None, ValueError('the AI did not answer in the expected form'))
            return

        # the AI numbers the candidates from 1, as it was told
        index -= 1

        if not 0 <= index < self._layouts:
            self._on_done(None, ValueError(f'the AI chose a layout that does not exist ({index + 1})'))
            return

        self._on_done(Proposal(index, explanation, list(self._asked), getattr(result, 'model', '')), None)

    def on_error(self, error: Exception) -> None:
        """
        Report a failed job.

        :param error: What went wrong.
        :type error:  Exception
        """

        self._on_done(None, error)


def recommend(
    plugin: Any,
    elements: list[_pack.Element],
    question: _pack.Unresolved,
    store: _decisions.DecisionStore,
    ask_user: Callable[[str, list[str]], tuple[str, str] | None],
    on_done: Callable[[Proposal | None, Exception | None], None],
) -> _ai.Session:
    """
    Ask the AI to recommend a layout for a ``core_tradeoff`` question.

    A Session is created on the plugin with the rules (and the saved precedents
    of similar situations) as its system prompt and four tools, and the job is
    submitted to it.

    :param plugin: An active AI plugin instance (an ``AIBase``), used through
                   ``create_session`` and ``submit``.
    :type plugin:  Any

    :param elements: The cable's wires (only their diameters are used).
    :type elements:  list[:class:`~harness_designer.concentric.pack.Element`]

    :param question: The ``core_tradeoff`` question; its ``layouts`` are the
                     candidates.
    :type question:  :class:`~harness_designer.concentric.pack.Unresolved`

    :param store: The user's decision memory; read ONCE here, so the worker
                  thread never touches the database.
    :type store:  :class:`~harness_designer.concentric.decisions.DecisionStore`

    :param ask_user: Shows the user a question and blocks until answered:
                     ``(question, options) -> (answer, reason)``, or None when
                     the user declines. Called on the Session's worker thread;
                     the caller is responsible for moving to the GUI thread.
    :type ask_user:  Callable[[str, list[str]], tuple[str, str] | None]

    :param on_done: Called exactly once, on the worker thread, with the proposal
                    or the error.
    :type on_done:  Callable[[:class:`Proposal` | None, Exception | None], None]

    :returns: The Session. The caller closes it when the user cancels.
    :rtype: :class:`~harness_designer.plugins.ai.Session`
    """

    layouts = question.layouts
    diameters = {e.id: e.diameter for e in elements}
    precedents = store.similar(question.situation)
    precedent_block = _decisions.precedent_text(precedents)
    recalled = [p for p in precedents]
    asked: list[AskedQuestion] = []

    system = SYSTEM_RULES

    if precedent_block:
        system += '\n\n' + precedent_block

    def get_layout(arguments: dict[str, Any]) -> str:
        """
        Tool: describe the layers of one candidate layout.

        :param arguments: Tool arguments; ``layout`` is the candidate number, from 1.
        :type arguments:  dict[str, Any]

        :returns: The layout as text.
        :rtype: str

        :raises ValueError: There is no candidate with that number.
        """

        number = int(arguments['layout'])

        if not 1 <= number <= len(layouts):
            raise ValueError(f'there are {len(layouts)} candidates, numbered from 1')

        return describe_layout(layouts[number - 1], diameters)

    def filter_layouts(arguments: dict[str, Any]) -> str:
        """
        Tool: list the candidates that meet limits the AI sets.

        :param arguments: Optional limits ``max_core_wires``, ``max_fillers``,
                          ``max_rings`` and ``max_outer_diameter``.
        :type arguments:  dict[str, Any]

        :returns: The matching candidate numbers, or a message that none match.
        :rtype: str
        """

        limits = {
            'core wires': ('max_core_wires', lambda l: l.core_wires),
            'fillers': ('max_fillers', lambda l: l.fillers),
            'rings': ('max_rings', lambda l: l.rings),
            'outer diameter': ('max_outer_diameter', lambda l: l.outer_diameter),
        }
        keep = []

        for number, layout in enumerate(layouts, 1):
            if all(arguments.get(key) is None or measure(layout) <= arguments[key] + 1e-9
                   for key, measure in limits.values()):
                keep.append(number)

        if not keep:
            return 'No candidate meets those limits.'

        return 'Candidates that meet the limits: ' + ', '.join(str(n) for n in keep)

    def recall_decisions(arguments: dict[str, Any]) -> str:
        """
        Tool: repeat the earlier decisions for a similar situation.

        :param arguments: Tool arguments; ``limit`` is how many, at most
                          ``MAX_PRECEDENTS``.
        :type arguments:  dict[str, Any]

        :returns: The precedent text, or a message that there are none.
        :rtype: str
        """

        limit = max(1, min(int(arguments.get('limit') or _decisions.MAX_PRECEDENTS), _decisions.MAX_PRECEDENTS))
        text = _decisions.precedent_text(recalled[:limit])
        return text or 'There are no earlier decisions for a similar situation.'

    def ask(arguments: dict[str, Any]) -> str:
        """
        Tool: ask the user one question and wait for the answer.

        At most ``MAX_QUESTIONS`` are asked; an answered question is recorded.

        :param arguments: Tool arguments ``question`` and, optionally, ``options``.
        :type arguments:  dict[str, Any]

        :returns: The user's answer, with the reason if one was given, or a message
                  telling the AI to decide on its own.
        :rtype: str
        """

        if len(asked) >= MAX_QUESTIONS:
            return 'You have already asked the user the most questions allowed. Decide from what you know.'

        text = str(arguments['question']).strip()
        options = [str(o) for o in (arguments.get('options') or [])]
        answer = ask_user(text, options)

        if answer is None:
            return 'The user declined to answer. Decide from what you know.'

        asked.append(AskedQuestion(text, options, answer[0], answer[1]))
        return answer[0] if not answer[1] else f'{answer[0]} (reason given: {answer[1]})'

    tools = [
        _ai.Tool('get_layout', 'The layers of one candidate layout: wires by size, fillers, diameter, lay, wires in gaps.',
                 {'type': 'object', 'properties': {'layout': {'type': 'integer', 'description': 'Candidate number, from 1.'}},
                  'required': ['layout']}, get_layout),
        _ai.Tool('filter_layouts', 'Which candidates meet limits you set (any limit may be left out).',
                 {'type': 'object', 'properties': {
                     'max_core_wires': {'type': 'integer'}, 'max_fillers': {'type': 'integer'},
                     'max_rings': {'type': 'integer'}, 'max_outer_diameter': {'type': 'number'}}}, filter_layouts),
        _ai.Tool('recall_decisions', 'The earlier decisions of this user in similar situations, again.',
                 {'type': 'object', 'properties': {'limit': {'type': 'integer', 'description': 'At most 5.'}}},
                 recall_decisions),
        _ai.Tool('ask_user', 'Ask the user one short question and wait for the answer. Only when it really matters.',
                 {'type': 'object', 'properties': {
                     'question': {'type': 'string'},
                     'options': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Answers to choose from; '
                                                                                               'leave empty for free text.'}},
                  'required': ['question']}, ask),
    ]

    candidates = '\n\n'.join(f'Candidate {n}:\n{describe_layout(layout, diameters)}' for n, layout in enumerate(layouts, 1))
    instruction = (f'{question.situation.text}\n\nThe cable has {len(elements)} wires. Diameters are in millimetres.\n\n'
                   f'{candidates}\n\nRecommend one candidate (by its number) and explain why in one to three sentences.')

    session = plugin.create_session(name='Concentric layout', system=system, tools=tools, output_schema=OUTPUT_SCHEMA)
    plugin.submit(session, _RecommendJob(instruction, len(layouts), asked, on_done))
    return session
