# © 2025-2026 Kevin G. Schlosser

"""The provider-agnostic data that goes into and comes out of a Session. See AI_PLUGIN_DESIGN.md.

``Tool`` is what a call site hands a Session (JSON Schema is what both Claude's tool use and
Gemini's function calling take); ``Result`` is what a Job's ``on_complete`` receives. A plugin
converts them to and from its provider's own shapes. Nothing here imports a provider SDK or Qt.
"""

from collections.abc import Callable
from typing import Any

from dataclasses import dataclass

import re

from ... import check_types as _check_types


_TOOL_NAME = re.compile(r'^[A-Za-z0-9_-]{1,64}$')


@dataclass
class Tool:
    """
    A function the AI may ask the application to run.

    * name: Letters, digits, ``_`` and ``-``; up to 64 characters.
    * description: What it does and when to use it, written for the model.
    * input_schema: JSON Schema of the arguments (``type: object``).
    * handler: Called with the arguments dict, on the Session's worker thread.
               Return a string, or anything JSON can hold; raise to report a
               failure to the model. A tool that has to ask the user something
               blocks its own thread until the GUI answers (the plugin's
               ``call_in_gui``).
    * strict: Ask the provider to guarantee the arguments match the schema
              (needs a closed schema: ``additionalProperties: false`` and every
              property in ``required``). A provider that cannot guarantee that
              ignores it.
    """

    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], object]
    strict: bool = False

    @_check_types.do
    def __post_init__(self) -> None:
        """
        Check the tool's name and input schema.

        :raises ValueError: If the name is not 1-64 letters, digits, ``_`` or
                            ``-``, or the schema's ``type`` is not ``object``.
        """

        if not _TOOL_NAME.match(self.name):
            raise ValueError(f'tool name {self.name!r} must be 1-64 letters, digits, "_" or "-"')

        if self.input_schema.get('type') != 'object':
            raise ValueError(f'tool {self.name!r}: input_schema must have "type": "object"')


@dataclass
class Result:
    """
    What a Job's ``on_complete`` receives when the AI is done.

    * text: Everything the AI said, as text.
    * data: The parsed JSON when the Session was created with an
            ``output_schema``, else ``None``.
    * model: The model that produced the answer.
    * input_tokens: Tokens sent, over every request the Job made.
    * output_tokens: Tokens received, over every request the Job made.
    * estimated_cost: US dollars at list prices, or ``None`` when the plugin
                      cannot tell (a free tier).
    """

    text: str
    data: object
    model: str
    input_tokens: int
    output_tokens: int
    estimated_cost: float | None
