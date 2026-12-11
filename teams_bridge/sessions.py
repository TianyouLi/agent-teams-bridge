"""What the bridge remembers about each session of a coding agent (Claude Code, ...).

Several processes of one session may run at once (the background Stop listener, a permission
request, the prompt hook), so every change goes through update(), under a lock.

  key       "cc-" + the start of the session id; every post carries it (plain ASCII)
  thread    "AGENT HOST · DIRECTORY · KEY", the title of the session's posts (with its name, see title())
  name      the session's name as its agent knows it (e.g. given with /rename), or ""
  root      id of the session's first post in Teams
  last      newest Teams message id already handled; ids are creation times in ms
  mine      ids of posts made as you (Graph), which must not be read back as your replies
  turn      +1 at each Stop and each prompt you type: a listener of an older turn quits
  local     its away state (away.py), the newest /away or /back: typed at its terminal (typing
            anything counts as /back), replied in its thread, or because it waited long enough;
            {"word", "id", "why"}, where id is a Teams time (ms), so that a /back typed here and
            a /away replied in Teams are taken in the right order
  delay     minutes of waiting after which it becomes away; None: the configured default; "off"
  commands_seen  id of the newest /away or /back in its thread already handled
  announced the session's away state as last told in Teams ("/away" or "/back")
  pending   turn of a permission request waiting for Teams: the Stop listener leaves replies to it
  state     "waiting" (for you) or "working"
  ended     the session has ended (e.g. SessionEnd); reason: the reason its agent gave
  agent     which agent it is (agents.py), "claude"
  pid       its agent's process: if that is gone without the agent saying so, it crashed or was killed
  pid_at    when pid was recorded: a pid from before the machine last started is gone, whoever has it now
  part      the current away period's mark: each time the session becomes away it starts a new post
            in the channel (which notifies you), at most one an hour: KEY-part, e.g. cc-1d495dee-1207-15
            (Dec 7, 15:00-15:59); its later posts reply to that post
  noted     the away period (local id) whose first post was made, saying the session is away
  cwd, mode, program
            how to continue it later: its directory, permission mode and the agent's program
  told      its end was announced in its thread
  answer_in where its answers go when you last replied in another of its threads, a notice of a
            script it started: {"root", "mark"} (teams.answer_where), or None: its own thread
  at        last change (time.time())
"""
import os
import re
import socket
import time

from . import config, procs


def path(sid):
    return os.path.join(config.SESSIONS, re.sub(r"[^\w-]", "_", sid) + ".json")


def key_of(sid):
    """The key of a session: "cc-" + the start of its id. A key itself stays as it is."""
    if re.fullmatch(r"cc-[0-9A-Za-z]{8}", sid or ""):
        return sid
    return "cc-" + re.sub(r"[^A-Za-z0-9]", "", sid or "")[:8]


def new(sid, cwd, agent="claude"):
    key = key_of(sid)
    where = os.path.basename((cwd or "").rstrip("/\\")) or "/"
    return {"id": sid, "key": key, "thread": "%s %s · %s · %s" % (agent, socket.gethostname().split(".")[0], where, key),
            "root": "", "last": 0, "mine": [], "turn": 0, "local": {"word": "/back", "id": 0, "why": ""},
            "delay": None, "commands_seen": 0,
            "announced": "/back", "pending": None, "state": "", "ended": False, "reason": "", "pid": None, "pid_at": 0, "part": "", "noted": 0,
            "agent": agent, "cwd": cwd or "", "mode": "", "program": "", "told": False, "at": 0, "name": "", "answer_in": None,
            "listener": None}  # {"pid", "at"}: the process that last listened for it


NAME_CHARS = 40  # of a session's name in its posts


def clean_name(text):
    """A name fit for the first line of a post: one line, short, and no brackets (the line ends with
    "KEY]", which a name must not imitate)."""
    text = " ".join(re.sub(r"[\[\]]", " ", text or "").split())
    return text if len(text) <= NAME_CHARS else text[:NAME_CHARS - 1].rstrip() + "…"


def title(s):
    """"AGENT HOST · DIRECTORY · NAME · KEY": the thread with the session's name, if it has one."""
    if not s.get("name"):
        return s["thread"]
    head, key = s["thread"].rsplit(" · ", 1)
    return "%s · %s · %s" % (head, s["name"], key)


def load(sid, cwd=""):
    return dict(new(sid, cwd), **config.read_json(path(sid), {}))


def update(sid, cwd, change):
    """Apply change(session) under the session's lock and save; returns what change returns."""
    with config.lock(path(sid) + ".lock"):
        s = load(sid, cwd)
        out = change(s)
        s["at"] = time.time()
        config.write_json(path(sid), s)
    return out


def set_local(s, word, when, why):
    """Record a /away or /back for this session only; later than anything recorded before."""
    s["local"] = {"word": word, "id": max(int(when), s["local"]["id"] + 1), "why": why}
    return s


def all_sessions(within=None):
    """The sessions of this machine (changed in the last `within` seconds)."""
    if not os.path.isdir(config.SESSIONS):
        return []
    found = [config.read_json(os.path.join(config.SESSIONS, f)) for f in sorted(os.listdir(config.SESSIONS))
             if f.endswith(".json")]
    found = [dict(new(x["id"], x.get("cwd", "")), **x) for x in found if x and x.get("id")]
    return [x for x in found if within is None or time.time() - x["at"] < within]


def deaf(s):
    """The session runs and waits for you, but nothing listens for it: the process that did is
    gone (killed, or its wait ran out). Your replies would reach no one."""
    who = s.get("listener")
    return bool(who and s["state"] == "waiting" and not gone(s)
                and (procs.started_before_boot(who.get("at")) or not procs.alive_any(who.get("pid"))))


def gone(s):
    """The session is no longer running: it ended, or its agent's process disappeared."""
    return bool(s["ended"] or (s["pid"] and (procs.started_before_boot(s.get("pid_at"))
                                             or not procs.alive(s["pid"], s["agent"]))))
