"""The Claude Code hooks (`teams-bridge hook`, the hook's JSON on standard input).

  Stop               runs in the background (asyncRewake): it listens to the session's thread
                     while the terminal stays free; your reply wakes the session (exit code 2)
  PermissionRequest  questions (AskUserQuestion) and permissions: waits for Teams next to the
                     terminal dialog; whichever answers first wins
  UserPromptSubmit   you typed here: older listeners of this session quit, and it counts as
                     /back for this session
  SessionEnd         the listeners of the session quit; the watcher takes over its thread
  SessionStart       the session runs (again: e.g. resumed in a terminal after a reboot), so the
                     watcher leaves it alone; like Stop, it listens in the background while the
                     session waits for its first prompt, and your reply wakes it

The waiting itself is the bridge's, the same for every agent (listener.py).
"""
import json
import os
import shutil
import sys
import time

from .. import config, listener, replies, sessions, teams, watch
from . import NAME, TITLE, headless, pid, transcript

WAKE_TEXT = (
    "Message from the user through Microsoft Teams (sent from the user's own Teams account; the user "
    "is away from the terminal, e.g. on the phone). Treat it exactly as if the user had typed it at "
    "the terminal. The terminal shows this message only as \"Stop hook feedback\", so that the user sees "
    "it there later, begin your reply with one line quoting it: \"📲 From Teams: <the message, shortened "
    "if long>\". Your final reply is relayed to Teams, so keep it short and easy to read on a phone.\n\n")


class Wake(str):
    """Hook result that wakes the session with this text (exit code 2, text on stderr)."""


def resumed(h):
    """Is this a headless run that the watcher started for this session?"""
    return os.environ.get(watch.RESUMED) == h.get("session_id")


def listen(c, h, turn, title, lines, request=False):
    answered = None
    if request:
        use_id = []

        def answered():  # the dialog was answered at the terminal: the transcript has its result
            if not use_id:  # (looked for again until found: the transcript may lag behind)
                use_id[:] = [x for x in [transcript.tool_use_id(h.get("transcript_path", ""), h["tool_name"], h.get("tool_input"))] if x]
            return bool(use_id) and transcript.answered(h["transcript_path"], use_id[0])
    return listener.listen(c, h["session_id"], h.get("cwd", ""), turn, title, lines, pid=pid(), program=NAME,
                           answered=answered, resumed=resumed(h), request=request)


def running(s, h, state):
    """The session runs (again, if it had ended): remember how to continue it once it is gone."""
    now = pid()
    s.update(ended=False, reason="", told=False, state=state, agent=NAME, pid=now or s["pid"],
             pid_at=time.time() if now else s.get("pid_at", 0),
             cwd=h.get("cwd") or s["cwd"], mode=h.get("permission_mode") or s["mode"],
             program=shutil.which("claude") or s["program"])
    if h.get("transcript_path"):
        s["titles"] = transcript.titles(h["transcript_path"], s.get("titles"))
        s["name"] = sessions.clean_name(transcript.name(s["titles"])) or s["name"]
    return s


def on_stop(c, h):
    def next_turn(s):
        running(s, h, "waiting")
        s["turn"] += 1
        s["listener"] = None  # (until this turn's listener says it is there)
        return s["turn"]
    turn = sessions.update(h["session_id"], h.get("cwd", ""), next_turn)
    try:
        watch.ensure(c)  # another session may have gone without a word (crashed while working)
    except Exception as e:  # noqa: BLE001  that one's trouble must not keep this one from listening
        config.log("starting the watcher failed:", repr(e))
    message = h.get("last_assistant_message")
    lines = replies.clip(message, c["max_post_chars"])
    text = listen(c, h, turn, "🤖 %s finished its turn" % TITLE,
                  lines + [replies.trailer(message) + " · /mute: this session stops posting here"])
    return None if text is None else Wake(WAKE_TEXT + text)


START_SOURCES = ("startup", "resume", "clear")  # not "compact": that happens while Claude works


def on_start(c, h):
    if h.get("source") not in START_SOURCES:
        return None

    def opened(s):
        running(s, h, "waiting")
        s["turn"] += 1  # (listeners of an earlier run of it quit)
        s["listener"] = None
        return s["turn"]
    turn = sessions.update(h["session_id"], h.get("cwd", ""), opened)
    text = listen(c, h, turn, "🔄 %s is open again on %s" % (TITLE, teams.host()),
                  ["(%s; it waits for you)" % {"resume": "resumed at a terminal", "clear": "cleared at its terminal"}.get(
                      h.get("source"), "started at a terminal"), "— reply here to give it something to do"])
    return None if text is None else Wake(WAKE_TEXT + text)


def on_permission(c, h):
    sid, cwd = h["session_id"], h.get("cwd", "")
    ti = h.get("tool_input") or {}
    questions = ti.get("questions") or []
    if h.get("tool_name") == "AskUserQuestion":
        title, lines = "❓ %s asks" % TITLE, replies.question_lines(questions)
    else:
        what = ti.get("command") or ti.get("file_path") or ti.get("url") or str(ti)
        title = "🔐 Allow %s?" % h.get("tool_name")
        lines = replies.clip(str(what), c["max_post_chars"]) + ["— reply y to allow, n [reason] to deny"]

    def mark(s):
        if not resumed(h):
            running(s, h, s["state"])
        s["pending"] = s["turn"]
        return s["turn"]

    def unmark(s):
        if s["pending"] == turn:
            s["pending"] = None

    turn = sessions.update(sid, cwd, mark)
    try:
        text = listen(c, h, turn, title, lines, request=True)
    finally:
        sessions.update(sid, cwd, unmark)
    if text is None:
        return None
    if h.get("tool_name") == "AskUserQuestion":
        decision = {"behavior": "allow", "updatedInput": dict(ti, answers=replies.parse_answers(questions, text))}
    else:
        decision = replies.parse_permission(text)
    return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": decision}}


def on_prompt(c, h):
    if (h.get("prompt") or "").lstrip().startswith("<task-notification>"):
        return  # not typed by you: a wake-up (ours, or a background task's) delivered as a prompt

    def typed(s):
        running(s, h, "working")
        s["turn"] += 1
        sessions.set_local(s, "/back", teams.local_now(), "you typed at its terminal")  # you are here
    sessions.update(h["session_id"], h.get("cwd", ""), typed)


def on_end(c, h):
    sessions.update(h["session_id"], h.get("cwd", ""), lambda s: s.update(ended=True, reason=h.get("reason") or ""))
    watch.ensure(c)


HANDLERS = {"Stop": on_stop, "PermissionRequest": on_permission, "UserPromptSubmit": on_prompt, "SessionEnd": on_end,
            "SessionStart": on_start}


def handle(h):
    """Returns None (carry on as usual), a dict (the hook's JSON answer) or a Wake."""
    handler = HANDLERS.get(h.get("hook_event_name"))
    if headless() and not (h.get("hook_event_name") == "PermissionRequest" and resumed(h)):
        # claude -p, the SDK: nobody waits at a terminal, and a listener would keep it running.
        # (In a headless run of the watcher, permission requests still come to Teams.)
        return None
    c = config.load()
    if not handler or not h.get("session_id") or config.off() or not (c["team"] and c["channel"]):
        return None
    out = handler(c, h)
    if out is not None:
        config.log(h["hook_event_name"], h["session_id"][:8], "->", str(out)[:200].replace("\n", " "))
    return out


def run():
    """The hook command: the hook's JSON on standard input; the exit code."""
    try:
        out = handle(json.loads(sys.stdin.buffer.read().decode("utf-8")))
    except Exception as e:  # noqa: BLE001  the bridge must never break the session
        config.log("hook error:", repr(e))
        return 0
    if isinstance(out, Wake):  # asyncRewake: exit code 2 wakes the session with stderr
        sys.stderr.buffer.write(out.encode("utf-8"))
        return 2
    if out:
        print(json.dumps(out))
    return 0
