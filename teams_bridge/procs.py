"""Processes, on every platform: is a session's agent still running, and starting the bridge
in the background so that it outlives the hook (and the session) that started it."""
import os
import subprocess
import sys


def alive_any(pid):
    """Is process pid running?"""
    if not pid:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        handle = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(handle, ctypes.byref(code))
        k.CloseHandle(handle)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def alive(pid, name):
    """Is the agent's process pid (its program called name) running? After a reboot, its pid may
    belong to something else: where the command line can be read (Linux), it must mention name."""
    if not alive_any(pid):
        return False
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            return name.encode() in f.read()
    except OSError:
        return True


_BOOT = []


def boot_time():
    """When this machine started (seconds since the epoch), or None if it cannot be told."""
    if not _BOOT:
        _BOOT.append(_read_boot_time())
    return _BOOT[0]


def _read_boot_time():
    import time
    try:
        if os.name == "nt":
            import ctypes
            k = ctypes.windll.kernel32
            k.GetTickCount64.restype = ctypes.c_ulonglong
            return time.time() - k.GetTickCount64() / 1000.0
        if sys.platform.startswith("linux"):
            with open("/proc/stat", encoding="ascii") as f:
                return float(next(x.split()[1] for x in f if x.startswith("btime ")))
        out = subprocess.run(["sysctl", "-n", "kern.boottime"], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=5).stdout.decode()  # "{ sec = 1765..., usec = ... } ..."
        return float(out.split("sec =")[1].split(",")[0])
    except Exception:  # noqa: BLE001  (an unusual system: then only the pid is checked)
        return None


def started_before_boot(when):
    """Did something recorded at `when` (time.time()) happen before this machine last started?
    Then a pid recorded with it belongs to a process that is gone, whoever has that pid now."""
    boot = boot_time()
    return bool(when and boot and boot > when + 60)


def clean_env(drop=(), **extra):
    """This environment without the variables in drop (an agent's own, which a program started
    from the bridge must not inherit), with extra added."""
    env = {k: v for k, v in os.environ.items() if k not in drop}
    env.update(extra)
    return env


def login_shell():
    """Your login shell (POSIX), or "" (Windows)."""
    try:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_shell
    except (ImportError, KeyError):
        return ""


LAUNCHER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "teams-bridge")


def bridge(*args, launcher=LAUNCHER):
    """The command line that runs the bridge with this Python: the checkout's launcher or the package."""
    return [sys.executable, "-I"] + ([launcher] if os.path.exists(launcher) else ["-m", "teams_bridge"]) + list(args)


NO_DETACH = "TEAMS_BRIDGE_NO_DETACH"  # set by the tests: what their hook processes would start, is not


def start_detached(argv, env=None):
    """Start argv on its own: no terminal, not in the hook's process group."""
    if os.environ.get(NO_DETACH):
        return
    kw = ({"creationflags": 0x00000008 | 0x00000200} if os.name == "nt"  # DETACHED_PROCESS, NEW_PROCESS_GROUP
          else {"start_new_session": True})
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     env=env, close_fds=True, **kw)
