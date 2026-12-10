# © 2025-2026 Kevin G. Schlosser

"""
Pools of worker threads that download and convert resources in the background.
"""

from typing import Any

import os
import sys
import threading
import time

from .. import logger as _logger


# How long a thread that was started for a busy spell waits with nothing
# queued before it ends. The first thread of a pool never ends.
IDLE_EXPIRY = 120.0


def max_threads() -> int:
    """
    The most threads one pool may run: one less than the logical processors,
    so a processor stays free for the main thread. Never less than one.

    :returns: The thread limit.
    :rtype: int
    """

    if sys.version_info >= (3, 13):
        # honours the CPU affinity of the process
        processors = os.process_cpu_count()
    else:
        processors = os.cpu_count()

    if processors is None:
        return 1

    return max(1, processors - 1)


class Job:
    """
    One piece of work for a pool.
    """

    def __init__(self, key: Any, resource: Any, priority: int,
                 data: dict[str, Any]):

        """
        :param key: The database object the work is for. A pool holds one
                    job per key.
        :type key: Any

        :param resource: The resource state row that records how the work
                         is going.
        :type resource: Any

        :param priority: Lower numbers are done first.
        :type priority: int

        :param data: Plain values the handler needs and error reports carry.
        :type data: dict[str, Any]
        """

        self.key = key
        self.resource = resource
        self.priority = priority
        self.data = data


class Handler:
    """
    What a pool does with its jobs. One handler serves all of a pool's
    threads, so anything it keeps has to be safe to share.
    """

    def open(self) -> Any:
        """
        Called on a thread when it starts. Whatever it returns is handed to
        that thread's ``run`` calls and to ``close``.

        :returns: This thread's state.
        :rtype: Any
        """

        raise NotImplementedError

    def close(self, state: Any) -> None:
        """
        Called on a thread when it ends.

        :param state: What ``open`` returned on this thread.
        :type state: Any
        """

        raise NotImplementedError

    def run(self, state: Any, job: Job) -> None:
        """
        Do one job. Reports its own progress and errors.

        :param state: What ``open`` returned on this thread.
        :type state: Any

        :param job: The job to do.
        :type job: Job
        """

        raise NotImplementedError

    def fail(self, job: Job, err_no: int, err_msg: str, trace: str) -> None:
        """
        Report a job that could not be done at all: ``run`` raised, or the
        thread could not start.

        :param job: The job that failed.
        :type job: Job

        :param err_no: Error number.
        :type err_no: int

        :param err_msg: Error text.
        :type err_msg: str

        :param trace: The traceback text, or an empty string.
        :type trace: str
        """

        raise NotImplementedError


class _Worker(threading.Thread):
    """
    A pool thread with a queue of its own. Everything a worker shares with
    the pool is guarded by the pool's lock.
    """

    def __init__(self, pool: "WorkerPool", name: str):
        self.pool = pool
        self.queue: list[Job] = []
        self.running: Job | None = None
        self.wake = threading.Condition(pool.lock)

        threading.Thread.__init__(self, name=name)
        self.daemon = True

    @property
    def pending(self) -> int:
        """
        The jobs this thread still has to finish, the one it is on included.
        """

        if self.running is None:
            return len(self.queue)

        return len(self.queue) + 1

    def enqueue(self, job: Job) -> None:
        """
        Queue a job behind those of the same or better priority. Called with
        the pool's lock held.

        :param job: The job to queue.
        :type job: Job
        """

        index = len(self.queue)

        while index > 0 and self.queue[index - 1].priority > job.priority:
            index -= 1

        self.queue.insert(index, job)
        self.wake.notify()

    def _next_job(self) -> Job | None:
        """
        Wait for the next job. Returns ``None`` when the thread is to end:
        the pool is stopping, or it was started for a busy spell and nothing
        was queued for ``IDLE_EXPIRY`` seconds. The thread is taken out of
        the pool's list in the same locked step, so no job can be queued to
        a thread that is about to end.
        """

        pool = self.pool
        deadline = None

        with pool.lock:
            while not self.queue:
                if pool.stopping:
                    pool.workers.remove(self)
                    return None

                if pool.workers[0] is self:
                    self.wake.wait()
                    continue

                if deadline is None:
                    deadline = time.monotonic() + IDLE_EXPIRY

                remaining = deadline - time.monotonic()

                if remaining <= 0.0:
                    pool.workers.remove(self)
                    return None

                self.wake.wait(remaining)

            job = self.queue.pop(0)
            self.running = job

            return job

    def _give_up(self, err_msg: str, trace: str) -> None:
        """
        This thread cannot work: fail everything queued to it.
        """

        pool = self.pool

        with pool.lock:
            pool.workers.remove(self)
            jobs = self.queue
            self.queue = []

        for job in jobs:
            pool.handler.fail(job, -20000, err_msg, trace)

    def run(self) -> None:
        pool = self.pool
        handler = pool.handler

        try:
            state = handler.open()
        except Exception as err:  # NOQA
            _logger.traceback(err, pool.name)
            self._give_up('Unable to start a worker thread', repr(err))

            return

        try:
            while True:
                job = self._next_job()

                if job is None:
                    break

                try:
                    handler.run(state, job)
                except Exception as err:  # NOQA
                    _logger.traceback(err, pool.name)
                    handler.fail(job, -10000, 'Unknown Error', repr(err))
                finally:
                    with pool.lock:
                        self.running = None
        finally:
            handler.close(state)


class WorkerPool:
    """
    Threads that work through a queue of jobs.

    The first thread starts with the pool and never ends; it sleeps while it
    has nothing to do. Jobs go to the first thread with fewer than
    ``queue_limit`` jobs waiting. When every thread has that many, one more
    thread is started for the job, until there are ``max_threads()``. After
    that the thread with the fewest jobs gets it, the first of them when
    several are equal, so the limit is only where new threads start.

    A thread that finishes its queue waits ``IDLE_EXPIRY`` seconds for more
    work and then ends, unless it is the first thread.
    """

    def __init__(self, name: str, handler: Handler, queue_limit: int):

        """
        :param name: Used for the thread names and the log.
        :type name: str

        :param handler: What is done with each job.
        :type handler: Handler

        :param queue_limit: Jobs queued to a thread before the next job
                            goes to another one.
        :type queue_limit: int
        """

        self.name = name
        self.handler = handler
        self.queue_limit = queue_limit
        self.lock = threading.Lock()
        self.workers: list[_Worker] = []
        self.stopping = False
        self._started = False
        self._serial = 0

    def start(self) -> None:
        """
        Start the first thread.

        :raises RuntimeError: Raised when the pool was already started.
        """

        with self.lock:
            if self._started:
                raise RuntimeError(f'{self.name} pool is already started')

            self._started = True
            self._spawn()

    def _spawn(self) -> _Worker:
        """
        Start another thread. Called with the lock held.
        """

        self._serial += 1

        worker = _Worker(self, f'{self.name}-{self._serial}')
        self.workers.append(worker)
        worker.start()

        return worker

    def add(self, job: Job) -> None:
        """
        Queue a job. A job for an object that is already queued replaces the
        queued one when its priority is better, and is dropped otherwise; a
        job for an object that is being worked on is dropped.

        :param job: The job to queue.
        :type job: Job

        :raises RuntimeError: Raised when the pool was not started.
        """

        with self.lock:
            if not self._started:
                raise RuntimeError(f'{self.name} pool is not started')

            if self.stopping:
                return

            for worker in self.workers:
                if worker.running is not None and worker.running.key == job.key:
                    return

            for worker in self.workers:
                for queued in worker.queue:
                    if queued.key != job.key:
                        continue

                    if queued.priority <= job.priority:
                        return

                    worker.queue.remove(queued)

                    break

            target = None

            for worker in self.workers:
                if worker.pending < self.queue_limit:
                    target = worker
                    break

            if target is None:
                if len(self.workers) < max_threads():
                    target = self._spawn()
                else:
                    target = self.workers[0]

                    for worker in self.workers[1:]:
                        if worker.pending < target.pending:
                            target = worker

            target.enqueue(job)

    @property
    def thread_count(self) -> int:
        """
        The threads running now.
        """

        with self.lock:
            return len(self.workers)

    @property
    def pending(self) -> int:
        """
        The jobs queued or being worked on, over all threads.
        """

        with self.lock:
            return sum(worker.pending for worker in self.workers)

    def stop(self) -> None:
        """
        Drop what is queued and tell the threads to end. A job that is being
        worked on is finished first.
        """

        with self.lock:
            self.stopping = True

            for worker in self.workers:
                worker.queue.clear()
                worker.wake.notify()

    @property
    def is_stopped(self) -> bool:
        """
        True when no thread is left.
        """

        with self.lock:
            return not self.workers
