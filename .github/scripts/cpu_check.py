# © 2025-2026 Kevin G. Schlosser

"""
Report how fast the machine running a build really is.

One busy process is timed, then one per logical processor at the same time.
Run it on a CI runner and on a development machine and compare: a slower "one
process" time means slower processors, and a low speed-up means they are sharing
less hardware than their number suggests.
"""

import os
import platform
import subprocess
import sys
import time

_WORK = 'sum(i * i for i in range(30_000_000))'


def _processor_name() -> str:
    """
    Get the processor's model name.

    :returns: The model name, or what :func:`platform.processor` gives.
    :rtype: str
    """

    if os.path.exists('/proc/cpuinfo'):
        with open('/proc/cpuinfo', encoding='utf-8') as f:
            for line in f:
                if line.startswith('model name'):
                    return line.split(':', 1)[1].strip()

    return platform.processor()


def _run(count: int) -> float:
    """
    Run the busy loop in several processes at once.

    :param count: Number of processes.
    :type count: int

    :returns: Seconds until the last one finished.
    :rtype: float
    """

    start = time.perf_counter()
    workers = [subprocess.Popen([sys.executable, '-I', '-c', _WORK]) for _ in range(count)]

    for worker in workers:
        worker.wait()

    return time.perf_counter() - start


def main():
    """
    Print the processor, the two timings and the speed-up.
    """

    count = os.cpu_count()
    one = _run(1)
    every = _run(count)

    print(f'processor: {_processor_name()}')
    print(f'logical processors: {count}')
    print(f'one process: {one:.1f} s')
    print(f'{count} processes at once: {every:.1f} s')
    print(f'speed-up over running them one at a time: {count * one / every:.1f}x')


if __name__ == '__main__':
    main()
