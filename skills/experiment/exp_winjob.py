"""A Windows job object through ctypes: the few calls `exp_group.py` needs.

A process in a job passes the job on to every process it starts, and `TerminateJobObject` ends them
all, whether or not their parents are still running. Imported on Windows only.
"""

from __future__ import annotations

import ctypes
import subprocess
from ctypes import wintypes

CREATE_SUSPENDED = 0x00000004
_KILL_ON_JOB_CLOSE = 0x00002000
_ERROR_MORE_DATA = 234
_PROCESS_IDS = 3  # JobObjectBasicProcessIdList
_EXTENDED_LIMITS = 9  # JobObjectExtendedLimitInformation


class _ProcessIds(ctypes.Structure):
    _fields_ = [
        ("NumberOfAssignedProcesses", wintypes.DWORD),
        ("NumberOfProcessIdsInList", wintypes.DWORD),
        ("ProcessIdList", ctypes.c_size_t * 4096),
    ]


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
        ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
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
        ("IoInfo", ctypes.c_ulonglong * 6),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
_kernel32.CreateJobObjectW.restype = wintypes.HANDLE
_kernel32.SetInformationJobObject.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    wintypes.LPVOID,
    wintypes.DWORD,
]
_kernel32.SetInformationJobObject.restype = wintypes.BOOL
_kernel32.QueryInformationJobObject.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    wintypes.LPVOID,
    wintypes.DWORD,
    wintypes.LPDWORD,
]
_kernel32.QueryInformationJobObject.restype = wintypes.BOOL
_kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
_kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
_kernel32.TerminateJobObject.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL
_ntdll = ctypes.WinDLL("ntdll")
_ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
_ntdll.NtResumeProcess.restype = ctypes.c_long


def _checked(ok) -> None:
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())


class Job:
    """A job whose processes all die when it is killed or its last handle closes."""

    def __init__(self) -> None:
        self.handle = _kernel32.CreateJobObjectW(None, None)
        _checked(self.handle)
        limits = _ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = _KILL_ON_JOB_CLOSE
        _checked(
            _kernel32.SetInformationJobObject(
                self.handle, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)
            )
        )

    def add(self, child: subprocess.Popen) -> None:
        _checked(_kernel32.AssignProcessToJobObject(self.handle, int(child._handle)))

    def pids(self) -> list[int]:
        """The processes in the job that still run (the first 4096 of them)."""
        info = _ProcessIds()
        if not _kernel32.QueryInformationJobObject(
            self.handle, _PROCESS_IDS, ctypes.byref(info), ctypes.sizeof(info), None
        ):
            if ctypes.get_last_error() != _ERROR_MORE_DATA:
                raise ctypes.WinError(ctypes.get_last_error())
        return list(info.ProcessIdList[: info.NumberOfProcessIdsInList])

    def kill(self) -> None:
        _kernel32.TerminateJobObject(self.handle, 1)  # a failure shows as pids still running

    def close(self) -> None:
        _kernel32.CloseHandle(self.handle)


def resume(child: subprocess.Popen) -> None:
    """Let a process created suspended run: `Popen` has closed its thread's handle by now."""
    status = _ntdll.NtResumeProcess(int(child._handle))
    if status < 0:
        raise OSError(f"NtResumeProcess failed: 0x{status & 0xFFFFFFFF:08x}")
