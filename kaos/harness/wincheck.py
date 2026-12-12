"""Offline Windows test runs in disposable AppContainers (Windows 10+).

Only the newly created snapshot directory receives an ACL. Each launch gets
a random package SID with zero capabilities and a job containing all its
descendants. Never retry as an unrestricted process.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
import ctypes as c
from ctypes.wintypes import BOOL, DWORD, HANDLE, LPWSTR, WORD
import os
from pathlib import Path
import subprocess
import tempfile
import uuid

from kaos.harness import hostos
from kaos.harness.workspace import CommandResult

P = c.c_void_p
SIZE = c.c_size_t


class _Startup(c.Structure):
    _fields_ = [
        ("cb", DWORD), ("reserved", LPWSTR), ("desktop", LPWSTR), ("title", LPWSTR),
        ("coords", DWORD * 7), ("flags", DWORD), ("show", WORD), ("reservedSize", WORD),
        ("reservedData", P), ("stdin", HANDLE), ("stdout", HANDLE), ("stderr", HANDLE),
        ("attributes", P),
    ]


class _Process(c.Structure):
    _fields_ = [("process", HANDLE), ("thread", HANDLE), ("pid", DWORD), ("tid", DWORD)]


class _Capabilities(c.Structure):
    _fields_ = [("sid", P), ("capabilities", P), ("count", DWORD), ("reserved", DWORD)]


def _api(lib, name, result, *types):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = types, result
    return fn


def _check(ok):
    if not ok:
        raise c.WinError(c.get_last_error())
    return ok


@contextmanager
def profile(root: Path):
    """Initialize before checkout, while the destination is still empty."""
    if any(root.iterdir()):
        raise ValueError("AppContainer requires a fresh temporary directory")
    user = c.WinDLL("userenv", use_last_error=True)
    kernel = c.WinDLL("kernel32", use_last_error=True)
    security = c.WinDLL("advapi32", use_last_error=True)
    name = "Kaos.Check." + uuid.uuid4().hex
    sid = P()
    create = _api(user, "CreateAppContainerProfile", c.c_long, LPWSTR, LPWSTR, LPWSTR,
                  P, DWORD, P)
    result = create(name, name, "KAOS regression test", None, 0, c.byref(sid))
    if result != 0:
        raise OSError(f"Cannot create AppContainer ({result:#x})")
    try:
        text = LPWSTR()
        _check(_api(security, "ConvertSidToStringSidW", BOOL, P, P)(sid, c.byref(text)))
        try:
            acl = str(Path(os.environ["SystemRoot"]) / "System32" / "icacls.exe")
            subprocess.run([acl, str(root), "/grant", f"*{text.value}:(OI)(CI)M"],
                           timeout=10, check=True, capture_output=True, **hostos.spawn_kwargs())
        finally:
            _api(kernel, "LocalFree", P, P)(text)
        yield sid
    finally:
        _api(security, "FreeSid", P, P)(sid)
        if _api(user, "DeleteAppContainerProfile", c.c_long, LPWSTR)(name) != 0:
            raise OSError("Cannot remove temporary AppContainer")


def run(repo, command, env, sid, timeout=30):
    import msvcrt

    kernel = c.WinDLL("kernel32", use_last_error=True)
    close = _api(kernel, "CloseHandle", BOOL, HANDLE)
    with ExitStack() as stack:
        job = _check(_api(kernel, "CreateJobObjectW", HANDLE, P, LPWSTR)(None, None))
        stack.callback(close, job)
        # Only the two explicitly inherited I/O handles cross the boundary.
        src = stack.enter_context(open(os.devnull, "rb"))
        out = stack.enter_context(tempfile.TemporaryFile())
        handles = (HANDLE * 2)(*(msvcrt.get_osfhandle(f.fileno()) for f in (src, out)))
        attributes = {
            0x20002: handles,                       # HANDLE_LIST
            0x20009: _Capabilities(sid, None, 0, 0),  # SECURITY_CAPABILITIES
            0x2000D: (HANDLE * 1)(job),             # JOB_LIST
        }
        init = _api(kernel, "InitializeProcThreadAttributeList", BOOL, P, DWORD, DWORD, P)
        size = SIZE()
        init(None, len(attributes), 0, c.byref(size))
        buf = c.create_string_buffer(size.value)
        _check(init(buf, len(attributes), 0, c.byref(size)))
        stack.callback(_api(kernel, "DeleteProcThreadAttributeList", None, P), buf)
        update = _api(kernel, "UpdateProcThreadAttribute", BOOL, P, DWORD, SIZE, P, SIZE, P, P)
        for key, value in attributes.items():
            _check(update(buf, 0, key, c.byref(value), c.sizeof(value), None, None))

        info = _Startup(cb=c.sizeof(_Startup), flags=0x100, stdin=handles[0],
                        stdout=handles[1], stderr=handles[1], attributes=c.addressof(buf))
        proc = _Process()
        env = dict(env, TEMP=env["HOME"], TMP=env["HOME"], USERPROFILE=env["HOME"],
                   LOCALAPPDATA=env["HOME"], APPDATA=env["HOME"], POWERSHELL_TELEMETRY_OPTOUT="1")
        # Node's default realpath walks parent directories up to the drive
        # root. An AppContainer has no access there. Resolve modules lexically.
        env["NODE_OPTIONS"] = "--preserve-symlinks --preserve-symlinks-main"
        for key in ("SystemRoot", "WINDIR", "ComSpec", "PATHEXT", "ProgramFiles", "SystemDrive"):
            if key in os.environ:
                env[key] = os.environ[key]
        block = c.create_unicode_buffer("".join(f"{k}={env[k]}\0" for k in sorted(env, key=str.upper)))
        argv = hostos.shell_argv(command, pipefail=True)
        line = c.create_unicode_buffer(subprocess.list2cmdline(argv))
        create = _api(kernel, "CreateProcessW", BOOL, LPWSTR, LPWSTR, P, P, BOOL,
                      DWORD, P, LPWSTR, P, P)
        flags = hostos.CREATE_NO_WINDOW | 0x80000 | 0x400  # extended startup, Unicode
        with ExitStack() as restore:
            for handle in handles:
                os.set_handle_inheritable(handle, True)
                restore.callback(os.set_handle_inheritable, handle, False)
            _check(create(argv[0], line, None, None, True, flags, block, str(repo),
                          c.byref(info), c.byref(proc)))
            stack.callback(close, proc.process)
            close(proc.thread)
        try:
            status = _api(kernel, "WaitForSingleObject", DWORD, HANDLE, DWORD)(
                proc.process, int(timeout * 1000))
            _check(status in (0, 258))
            code = DWORD()
            _check(_api(kernel, "GetExitCodeProcess", BOOL, HANDLE, P)(proc.process, c.byref(code)))
        finally:
            _check(_api(kernel, "TerminateJobObject", BOOL, HANDLE, DWORD)(job, 124))
        out.seek(0)
        output = out.read(4_000_000).decode("utf-8", errors="replace")
        return CommandResult(124 if status else code.value, output, status == 258, "appcontainer")
