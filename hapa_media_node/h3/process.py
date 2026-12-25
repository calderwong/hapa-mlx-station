"""Bounded subprocess ownership. No shell, inherited loaders or inference retries."""
from __future__ import annotations

import os
import selectors
import signal
import subprocess
import time
from pathlib import Path
from threading import Event
from typing import Callable


def child_environment():
    # GPU runtime inherits no provider tokens, Python/Node hooks, or VPIPE plugins.
    env = {k: os.environ[k] for k in ("HOME", "TMPDIR", "LANG", "LC_ALL") if k in os.environ}
    env.update(PATH="/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin", HAPA_H3_ROLE="backend", NO_COLOR="1")
    return env


class Cancelled(Exception):
    pass


def stop_process(process: subprocess.Popen):
    # Always close the group, even when its leader has just exited.
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait(timeout=5)


def run_owned(argv: list[str], *, cwd: Path, timeout: float, cancel: Event,
              on_output: Callable[[str], None], max_output: int = 16 * 1024 * 1024,
              pass_fds: tuple[int, ...] = (), environment: dict[str, str] | None = None) -> None:
    if not Path(argv[0]).is_absolute():
        raise ValueError("Child executable must be absolute")
    process = None
    started = time.monotonic()
    total = 0
    with selectors.DefaultSelector() as selector:
        try:
            if cancel.is_set():
                raise Cancelled("Cancelled before dispatch")
            process = subprocess.Popen(argv, cwd=cwd, env=child_environment() if environment is None else environment, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True,
                                       pass_fds=pass_fds)
            os.set_blocking(process.stdout.fileno(), False)
            selector.register(process.stdout, selectors.EVENT_READ)
            while selector.get_map() or process.poll() is None:
                if cancel.is_set():
                    raise Cancelled("Generation cancelled")
                if time.monotonic() - started > timeout:
                    raise TimeoutError(f"Backend exceeded {timeout:g} seconds")
                for key, _ in selector.select(timeout=0.2):
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    total += len(chunk)
                    if total > max_output:
                        raise RuntimeError("Backend exceeded the bounded log limit")
                    on_output(chunk.decode("utf-8", errors="replace"))
            if process.wait(timeout=2) != 0:
                raise RuntimeError(f"Backend exited with code {process.returncode}; inspect the job log")
        finally:
            if process is not None:
                stop_process(process)
                process.stdout.close()


def capture(argv: list[str], *, cwd: Path, timeout: float = 30) -> str:
    output: list[str] = []
    run_owned(argv, cwd=cwd, timeout=timeout, cancel=Event(), on_output=output.append, max_output=2 * 1024 * 1024)
    return "".join(output)
