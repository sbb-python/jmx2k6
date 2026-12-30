"""Run a load generator so that it and all of its descendants can be stopped."""

import os
import signal
import subprocess
import threading
import time
from collections.abc import Mapping

_POLL_SECONDS = 0.2
_DRAIN_SECONDS = 10


class RunCancelled(Exception):
    pass


if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    _CREATE_SUSPENDED = 0x00000004
    _KILL_ON_JOB_CLOSE = 0x00002000
    _EXTENDED_LIMIT_INFORMATION = 9

    class _BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BasicLimits),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll = ctypes.WinDLL("ntdll")
    _kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
    ]
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]


class _ProcessTree:
    def __init__(self, command: list[str], env: Mapping[str, str]) -> None:
        self._job = None
        options: dict = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "text": True,
            "env": dict(env),
        }
        if os.name != "nt":
            self.process = subprocess.Popen(command, start_new_session=True, **options)
            return
        # The job also kills the tree if this process dies. Starting suspended
        # stops the child from spawning descendants before it joins the job.
        self._job = _kernel32.CreateJobObjectW(None, None)
        if not self._job:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            limits = _ExtendedLimits()
            limits.BasicLimitInformation.LimitFlags = _KILL_ON_JOB_CLOSE
            if not _kernel32.SetInformationJobObject(
                self._job, _EXTENDED_LIMIT_INFORMATION,
                ctypes.byref(limits), ctypes.sizeof(limits),
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            self.process = subprocess.Popen(
                command,
                creationflags=subprocess.CREATE_NO_WINDOW | _CREATE_SUSPENDED,
                **options,
            )
            handle = int(self.process._handle)
            if not _kernel32.AssignProcessToJobObject(self._job, handle):
                error = ctypes.WinError(ctypes.get_last_error())
                self.process.kill()
                self.process.communicate()
                raise error
            _ntdll.NtResumeProcess(handle)
        except BaseException:
            self.close()
            raise

    def kill(self) -> None:
        if self._job:
            _kernel32.TerminateJobObject(self._job, 1)
        elif os.name != "nt":
            try:
                os.killpg(self.process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        try:
            self.process.communicate(timeout=_DRAIN_SECONDS)
        except subprocess.TimeoutExpired:
            self.process.kill()

    def close(self) -> None:
        if self._job:
            _kernel32.CloseHandle(self._job)
            self._job = None


def run_process(
    command: list[str],
    *,
    timeout: float,
    env: Mapping[str, str],
    cancel_event: threading.Event | None = None,
) -> subprocess.CompletedProcess[str]:
    cancel_event = cancel_event or threading.Event()
    if cancel_event.is_set():
        raise RunCancelled()
    tree = _ProcessTree(command, env)
    deadline = time.monotonic() + timeout
    finished = False
    try:
        while True:
            try:
                stdout, stderr = tree.process.communicate(timeout=_POLL_SECONDS)
                break
            except subprocess.TimeoutExpired:
                if cancel_event.is_set():
                    raise RunCancelled() from None
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(command, timeout) from None
        finished = True
    finally:
        try:
            if not finished:
                tree.kill()
        finally:
            tree.close()
    return subprocess.CompletedProcess(command, tree.process.returncode, stdout, stderr)
