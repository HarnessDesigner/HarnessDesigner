# © 2025-2026 Kevin G. Schlosser

"""AIBase -- the base an AI backend plugin subclasses. See AI_PLUGIN_DESIGN.md.

``plugins.plugin.AIPlugin`` is this class as a mixin: a concrete backend derives
from ``Plugin`` and ``AIPlugin`` and sits below the plugin's ``RegisterPlugin(...)``
call; the loader then adds it to the plugin's container. See
plugins/PLUGIN_DESIGN.md.
"""

from typing import Any

from . import cancel as _cancel
from . import job as _job
from . import messages as _messages
from . import session as _session
from ... import check_types as _check_types


class AIBase:
    """
    Own Session creation, its thread and Job dispatch for one AI backend.

    A concrete backend implements :meth:`_run`: given the Session, the Job it
    was handed and a fresh
    :class:`~harness_designer.plugins.ai.cancel.CancelToken`, make the real API
    call(s), run any tool loop, call ``job.on_progress`` and ``job.on_usage`` as
    it goes, and call ``job.on_complete(result)`` itself when done. ``_run``
    must NEVER call ``job.on_error`` -- let the error propagate;
    :meth:`_session_loop` is the one place that calls it, so it is only ever
    called once.

    When the Session is steered ("Send now") while ``_run`` is in flight,
    ``cancel.raise_if_cancelled()`` (checked wherever ``_run`` would otherwise
    block or checkpoint) raises ``Cancelled(REASON_STEER)``. ``_run`` is then
    called again for the SAME Job with a fresh token -- it should call
    ``session.take_steer_message()`` near its own start each time, so a retry
    picks up the folded-in message. Rate and concurrency policy (e.g. a
    free-tier backend serializing its own requests) is the concrete backend's
    own business, not this base class's.
    """

    @_check_types.do
    def create_session(
        self,
        *,
        name: str = '',
        system: str | None = None,
        tools: list[_messages.Tool] | None = None,
        output_schema: dict[str, Any] | None = None
    ) -> _session.Session:
        """
        Create a new Session and start its worker thread.

        *system*, *tools* and *output_schema* are fixed for all of the Session's
        Jobs.

        :param name: Name of the Session.
        :type name: str

        :param system: System prompt.
        :type system: str | None

        :param tools: Functions the AI may ask the application to run.
        :type tools: list[:class:`~harness_designer.plugins.ai.messages.Tool`] | None

        :param output_schema: JSON Schema the answer must follow.
        :type output_schema: dict[str, Any] | None

        :returns: The new Session.
        :rtype: :class:`~harness_designer.plugins.ai.session.Session`
        """

        session = _session.Session(name=name, system=system, tools=tools, output_schema=output_schema)
        session._start(self._session_loop)
        return session

    @_check_types.do
    def submit(self, session: _session.Session, job: _job.Job) -> None:
        """
        Queue a Job on a Session.

        This is the only entry point a call site uses; never hand a plugin a Job
        any other way.

        :param session: Session that will run the Job.
        :type session: :class:`~harness_designer.plugins.ai.session.Session`

        :param job: The Job to run.
        :type job: :class:`~harness_designer.plugins.ai.job.Job`
        """

        session._put(job)

    @_check_types.do
    def _session_loop(self, session: _session.Session) -> None:
        """
        Run a Session's queued Jobs one at a time until it is closed.

        This is the body of the Session's thread. A steering cancel re-runs the
        same Job with a fresh token; a close cancel or any other exception is
        reported through ``job.on_error``. Jobs still queued when the Session is
        closed are reported as cancelled without being run. A ``None`` in the
        queue ends the loop.

        :param session: The Session being served.
        :type session: :class:`~harness_designer.plugins.ai.session.Session`
        """

        while True:
            item = session._get()

            if item is None:
                return

            job = item

            # a "Send now" that arrived after the last Job was done is not for this one
            session.take_steer_message()

            while True:
                token = session.current_cancel_token()

                try:
                    token.raise_if_cancelled()
                    self._run(session, job, token)
                except _cancel.Cancelled as error:
                    if error.reason == _cancel.REASON_STEER:
                        continue

                    job.on_error(error)
                except Exception as error:
                    job.on_error(error)

                break

    @_check_types.do
    def _run(self, session: _session.Session, job: _job.Job, cancel: _cancel.CancelToken) -> None:
        """
        Carry out one Job; a concrete backend implements this.

        See the class description for what an implementation must and must not
        do.

        :param session: Session the Job belongs to.
        :type session: :class:`~harness_designer.plugins.ai.session.Session`

        :param job: The Job to carry out.
        :type job: :class:`~harness_designer.plugins.ai.job.Job`

        :param cancel: Token to checkpoint against.
        :type cancel: :class:`~harness_designer.plugins.ai.cancel.CancelToken`

        :raises NotImplementedError: Always, until overridden.
        """

        raise NotImplementedError
