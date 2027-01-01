"""
Free-threading check: 32 threads of plain Python spin for one minute.

Nothing is shared between the threads, so only Python itself or the operating system can hold them back.

    C:\\python3.14t\\python3.14t.exe -X gil=0 spin_test.py

An optional number sets the seconds to run: ``spin_test.py 10``.
"""
import os
import sys
import sysconfig
import threading
import time

THREADS = 32
SECONDS = 60.0
REPORT_EVERY = 5.0


def spin(stop_at: float) -> None:
    value = 0

    while time.perf_counter() < stop_at:
        for number in range(100000):
            value = (value + number * number) & 0xFFFF


def gil_on() -> bool:
    return sys._is_gil_enabled()  # NOQA


def main() -> None:
    seconds = SECONDS

    if len(sys.argv) > 1:
        seconds = float(sys.argv[1])

    print(f'Python {sys.version.split()[0]} at {sys.executable}')
    print(f'free-threaded build: {bool(sysconfig.get_config_var("Py_GIL_DISABLED"))}   GIL on: {gil_on()}')
    print(f'logical processors: {os.cpu_count()}   this process may use: {os.process_cpu_count()}')
    print(f'starting {THREADS} threads for {seconds:.0f} s', flush=True)

    began = time.perf_counter()
    first_used = time.process_time()
    threads = [threading.Thread(target=spin, args=(began + seconds,), daemon=True) for _ in range(THREADS)]

    for thread in threads:
        thread.start()

    pause = threading.Event()
    wall, used = began, first_used

    while any(thread.is_alive() for thread in threads):
        pause.wait(min(REPORT_EVERY, max(0.5, began + seconds - time.perf_counter())))
        now_wall, now_used = time.perf_counter(), time.process_time()
        print(f'  at {now_wall - began:3.0f} s: {(now_used - used) / (now_wall - wall):5.1f} cores busy', flush=True)
        wall, used = now_wall, now_used

    for thread in threads:
        thread.join()

    total = time.perf_counter() - began
    print(f'average: {(time.process_time() - first_used) / total:.1f} of {os.cpu_count()} cores   GIL on at the end: {gil_on()}')


if __name__ == '__main__':
    main()
