"""Safe subprocess execution: argv lists only (no shell), minimal env,
per-job working directory, resource limits and hard timeouts."""
from __future__ import annotations

import os
import resource
import signal
import subprocess
from pathlib import Path


class ToolError(RuntimeError):
    """User-facing processing error (message is safe to show)."""


def _limits(mem_mb: int | None, cpu_s: int, fsize_mb: int):
    def apply():
        os.setsid()
        if mem_mb:
            resource.setrlimit(resource.RLIMIT_AS, (mem_mb * 1024 * 1024, mem_mb * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 5))
        resource.setrlimit(resource.RLIMIT_FSIZE, (fsize_mb * 1024 * 1024, fsize_mb * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    return apply


def run(argv: list[str], cwd: Path, timeout: int = 240, mem_mb: int | None = 1024, fsize_mb: int = 500,
        env_extra: dict | None = None) -> subprocess.CompletedProcess:
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(cwd), "TMPDIR": str(cwd), "LANG": "C.UTF-8",
           "OMP_THREAD_LIMIT": "1"}
    if env_extra:
        env.update(env_extra)
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, preexec_fn=_limits(mem_mb, timeout, fsize_mb), close_fds=True)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        raise ToolError("Processing took too long and was stopped.") from None
    return subprocess.CompletedProcess(argv, proc.returncode, out[-4000:], err[-4000:])
