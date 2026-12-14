# © 2025-2026 Kevin G. Schlosser

"""How outside knowledge gets into a conversation.

A :class:`ContextProvider` supplies pieces of background -- rules of the
domain, facts about the open project, things the user has said before --
that belong in front of Claude when a conversation starts. This is the seam
where, later, what the concentric-twisting feature has learned from the
user's decisions plugs in (see CLAUDE_API_DESIGN.md).

Providers are asked ONCE, when the conversation is created, and what they
return becomes part of its frozen system prompt. They are never asked again
for that conversation: changing the system prompt mid-conversation would
invalidate Claude's thinking and the prompt cache (use ``Conversation.note``
for anything learned later).
"""

from dataclasses import dataclass

from .... import check_types as _check_types


@dataclass(frozen=True)
class ContextBlock:
    """
    One titled piece of background.

    * title: Short heading Claude sees above the text.
    * text: The background itself.
    """

    title: str
    text: str


class ContextProvider:
    """
    Base class for something that can say what Claude should know.
    """

    @property
    @_check_types.do
    def name(self) -> str:
        """
        Name of the provider, for logs and error messages.

        :returns: The class name.
        :rtype: str
        """

        return type(self).__name__

    @_check_types.do
    def blocks(self, topic: str) -> list[ContextBlock]:
        """
        Return the background relevant to a topic; subclasses implement this.

        The result must be deterministic for a given state, because it is part
        of the cached prompt prefix.

        :param topic: Free text describing what the conversation is about;
                      providers may ignore it.
        :type topic: str

        :returns: The blocks of background.
        :rtype: list[:class:`ContextBlock`]

        :raises NotImplementedError: Unless overridden.
        """

        raise NotImplementedError


class StaticContext(ContextProvider):
    """
    Fixed background text, for the simple cases (and for tests).
    """

    @_check_types.do
    def __init__(self, title: str, text: str):
        """
        Store the one block of text this provider supplies.

        :param title: Heading of the block.
        :type title: str

        :param text: The background itself.
        :type text: str
        """

        self._block = ContextBlock(title, text)

    @_check_types.do
    def blocks(self, topic: str) -> list[ContextBlock]:
        """
        Return the stored block, whatever the topic.

        :param topic: Ignored.
        :type topic: str

        :returns: A list holding the one block.
        :rtype: list[:class:`ContextBlock`]
        """

        return [self._block]


@_check_types.do
def compose_system(system: str | None, providers: list[ContextProvider], topic: str) -> str | None:
    """
    Build the frozen system prompt of a conversation.

    It is *system* followed by every provider's blocks, under a "Background"
    heading, in the order the providers were given. Blocks with blank text are
    left out.

    :param system: The base system prompt.
    :type system: str | None

    :param providers: Sources of background, each asked once.
    :type providers: list[:class:`ContextProvider`]

    :param topic: What the conversation is about, passed to every provider.
    :type topic: str

    :returns: The prompt, or ``None`` when there is nothing to say.
    :rtype: str | None
    """

    parts: list[str] = []
    if system and system.strip():
        parts.append(system.strip())

    sections: list[str] = []
    for provider in providers:
        for block in provider.blocks(topic):
            if block.text.strip():
                sections.append(f'## {block.title}\n{block.text.strip()}')

    if sections:
        parts.append('# Background\n\n' + '\n\n'.join(sections))

    if not parts:
        return None

    return '\n\n'.join(parts)
