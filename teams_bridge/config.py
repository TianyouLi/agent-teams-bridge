"""Where things live, the configuration, and small file helpers."""
import contextlib
import json
import os
import time

HOME = os.path.expanduser("~")
CONFIG_DIR = os.environ.get("TEAMS_BRIDGE_CONFIG") or os.path.join(HOME, ".config", "agent-teams-bridge")
STATE_DIR = os.environ.get("TEAMS_BRIDGE_STATE") or os.path.join(HOME, ".cache", "agent-teams-bridge")
CONFIG = os.path.join(CONFIG_DIR, "config.json")
TOKEN = os.path.join(STATE_DIR, "token.json")
SESSIONS = os.path.join(STATE_DIR, "sessions")
CHANNEL_CACHE = os.path.join(STATE_DIR, "channel.json")  # the last channel read, shared by the sessions
ANSWERED = os.path.join(STATE_DIR, "answered.json")      # channel posts this machine answered (/sessions)
CLOCK = os.path.join(STATE_DIR, "clock.json")            # this machine's clock against the server's
LOGIN_ALERT = os.path.join(STATE_DIR, "login-alert.json")  # when "log in again" was last posted
LOG = os.path.join(STATE_DIR, "bridge.log")
OFF = os.path.join(STATE_DIR, "uninstalled")              # uninstall: everything still running stops

DEFAULTS = {
    # "Microsoft Graph Command Line Tools", a Microsoft public client many tenants already allow.
    # If yours does not, register your own public client with the delegated permissions listed
    # in the README (Security) and put its id here.
    "client_id": "14d82eec-204b-4c2f-b7e8-296a70dab67e",
    "tenant": "organizations",
    "graph": "https://graph.microsoft.com/v1.0",
    "login": "https://login.microsoftonline.com",
    "team": "",
    "channel": "",
    # Your own posts do not notify your phone; posts from a Teams "Workflows" webhook to the same
    # channel do. With a webhook set, the bridge posts through it (Graph is the fallback).
    "webhook": "",
    "away_after_minutes": 10,        # a session waiting this long becomes away and posts ("off": never)
    "poll_seconds": 8,               # how often Teams is read while you are away
    "idle_poll_seconds": 30,         # ... and otherwise (to notice /away and late replies)
    "max_idle_poll_seconds": 300,    # ... slower and slower, up to this, while the channel is quiet
    "max_wait_seconds": 7 * 86400,   # a session stops listening after this long
    "max_post_chars": 3500,
    # how an ended session is continued: through this shell ("": your login shell), as your
    # terminal would start claude; "none": run claude itself
    "shell": "",
}


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    """Atomic write, readable by you only (tokens, webhook URL)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.chmod(tmp, 0o600)
        for attempt in range(20):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:  # Windows: someone is reading path just now
                if attempt == 19:
                    raise
                time.sleep(0.05)
    finally:
        if os.path.exists(tmp):  # (disk full, or the replace failed)
            os.remove(tmp)


@contextlib.contextmanager
def lock(path, stale_seconds=30):
    """A lock file shared by the hook processes of all sessions (works on every platform).

    The file names its holder (pid), so a holder that was killed (a hook past its timeout) does
    not block the others: its lock is taken over at once. A lock whose holder cannot be told, or
    seems alive for far too long (its pid reused), is taken over after stale_seconds."""
    from . import procs
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mine = "%d %f" % (os.getpid(), time.time())
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, mine.encode())
            break
        except (FileExistsError, PermissionError) as e:
            if isinstance(e, PermissionError) and (os.name != "nt" or time.time() - float(mine.split()[1]) > 30):
                raise  # a directory you cannot write to (on Windows: also, briefly, a lock being removed)
            try:
                age = time.time() - os.path.getmtime(path)
                if age < 1:  # held briefly, as usual: do not open it (on Windows that blocks removing it)
                    time.sleep(0.02)
                    continue
                with open(path, encoding="utf-8") as f:
                    holder = f.read().split()
                pid = int(holder[0]) if holder else 0
                if (pid and not procs.alive_any(pid)) or age > (10 * stale_seconds if pid else stale_seconds):
                    os.remove(path)
            except (OSError, ValueError):
                pass
            time.sleep(0.02)
    try:
        yield
    finally:
        os.close(fd)
        for attempt in range(25):  # only our own: after a takeover, the file is someone else's
            try:
                with open(path, encoding="utf-8") as f:
                    ours = f.read() == mine
                if ours:
                    os.remove(path)
                break
            except FileNotFoundError:
                break
            except OSError:  # Windows: a waiter is reading it just now
                time.sleep(0.02)


def off():
    """Uninstalled (or the configuration was removed): listeners and the watcher stop, hooks do nothing."""
    return os.path.exists(OFF) or not os.path.exists(CONFIG)


def set_off(value):
    if value:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(OFF, "w", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S\n"))
        return
    if os.path.exists(OFF):
        os.remove(OFF)


def purge():
    """Remove the configuration, the login and the state."""
    import shutil
    for d in (CONFIG_DIR, STATE_DIR):
        shutil.rmtree(d, ignore_errors=True)


def load():
    c = read_json(CONFIG, {})
    return dict(DEFAULTS, **(c if isinstance(c, dict) else {}))


def log(*words):
    """Append to bridge.log. Never raises: logging an error must not become one."""
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(w) for w in words) + "\n")
    except Exception:  # noqa: BLE001  (unwritable, disk full)
        pass
