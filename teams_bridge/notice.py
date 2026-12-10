"""Notices from your scripts: `teams-bridge send`, e.g. when a test run on a machine finishes.

A card is posted through the Workflows webhook (your phone is notified). A notice comes from a
session (the one that started the script): its first line ends with the session's key, so that
your replies to it reach that session, as replies in the session's own thread do; once it has
ended, the watcher continues it headless and answers in the notice's thread. It needs no
Microsoft login and writes no file, so that it can run anywhere, also as root at boot with a
configuration of its own (TEAMS_BRIDGE_CONFIG).

  --session ID    the session it comes from: its id or key (cc-XXXXXXXX); run in a session
                  (CLAUDE_CODE_SESSION_ID), that one. Without a session the notice is still posted
                  (with a warning), and a reply to it gets an answer saying it reaches no session
  --thread NAME   the card begins with "[NAME / KEY]" and replies to the newest post beginning so,
                  or starts it (NAME may also be a session's KEY-HOUR: it then goes to that post)
  --status good|attention|accent
                  the card is green, red or blue
  --big           a large title
  --report        an investigation report: a large blue title "🔎 Investigation report: TITLE",
                  and a first line saying that nothing was changed
  Lines beginning with PASS are green, with FAIL red.
"""
import os
import re
import socket
import sys
import time

from . import agents, config, graph, sessions

STATUSES = ("good", "attention", "accent")
SESSION = re.compile(r"cc-[0-9A-Za-z]{8}(-\d{4}-\d{2})?")  # a session's KEY or KEY-HOUR, as in teams.HEADING
REPORT = ("This is an investigation report, not a test result: no code was changed, nothing was rearmed "
          "or rebooted; the next step waits for your decision.")


def heading(thread, key):
    """The first line: "[NAME / KEY]", "[KEY]" without a thread, "[KEY-HOUR]" for a session's
    post. It ends with the session's key, which is how the bridge finds the session of a reply.
    (Plain ASCII around the name: the workflow looks for the whole line, see thread_mark.)"""
    if SESSION.fullmatch(thread or ""):
        return "[%s]" % thread
    return "[%s]" % " / ".join(x for x in (thread, key) if x)


def thread_mark(thread, key=""):
    """What the workflow looks for in the channel's posts (it replies to the newest post containing
    it): the whole first line "[NAME / KEY]", so that "build" does not find "[nightly-build / KEY]".
    A session's post begins "[AGENT HOST · DIRECTORY · KEY-HOUR]": for its KEY-HOUR only the end
    of that line, which is unique by itself (and the "·" would not match: it is escaped in the post)."""
    return thread + "]" if SESSION.fullmatch(thread) else heading(thread, key)


def card(title, lines, thread="", status="", big=False, report=False, session=""):
    """The webhook's message: an adaptive card. session: the id or key of the session it comes from."""
    key = sessions.key_of(session) if session else ""
    if report:
        status, big, title, lines = "accent", True, "🔎 Investigation report: " + title, [REPORT] + list(lines)
    lines = [x for x in lines if x.strip()]

    def color(text):
        return {"color": "Good"} if text.startswith("PASS") else {"color": "Attention"} if text.startswith("FAIL") else {}
    first = heading(thread, key) if thread or key else ""
    items = [{"type": "TextBlock", "text": first, "isSubtle": True, "wrap": True}] if first else []
    head = {"type": "TextBlock", "text": title, "weight": "Bolder", "wrap": True}
    if big:
        head["size"] = "Large"
    if status in STATUSES:
        head["color"] = status.capitalize()
    items += [head, {"type": "TextBlock", "text": socket.gethostname(), "isSubtle": True, "spacing": "None", "wrap": True}]
    items += [dict({"type": "TextBlock", "text": x, "wrap": True, "spacing": "Small"}, **color(x)) for x in lines]
    body = [{"type": "Container", "style": status, "bleed": True, "items": items}] if status in STATUSES else items
    plain = "\n".join(([first] if first else []) + [title] + lines)  # previews, copied text
    msg = {"type": "message", "summary": title, "attachments": [{
        "contentType": "application/vnd.microsoft.card.adaptive", "contentUrl": None, "content": {
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard",
            "version": "1.4", "body": body, "fallbackText": plain}}]}
    if thread:
        msg["thread"] = thread_mark(thread, key)
    return msg


def send(c, title, lines, tries=3, pause=10, **how):
    """Post the notice. Returns None, or why it could not be posted (after `tries` tries)."""
    if not c["webhook"]:
        return "no webhook in %s" % config.CONFIG
    why = None
    for attempt in range(tries):
        try:
            graph.http(c["webhook"], card(title, lines, **how), clock=False)
            return None
        except Exception as e:  # noqa: BLE001  no network yet (at boot), proxy, timeout
            why = repr(e)
        if attempt < tries - 1:
            time.sleep(pause)
    return why


def main(args):
    """teams-bridge send [--session ID] [--thread NAME] [--status S] [--big] [--report] TITLE [LINE...]"""
    how, args = {}, list(args)
    while args and args[0].startswith("--"):
        opt = args.pop(0)
        if opt in ("--session", "--thread", "--status") and args:
            how[opt[2:]] = args.pop(0)
        elif opt in ("--big", "--report"):
            how[opt[2:]] = True
        else:
            sys.exit("send: unknown option %s\n%s" % (opt, main.__doc__))
    if not args:
        sys.exit("send: a title is needed\n" + main.__doc__)
    if how.get("status", "good") not in STATUSES:
        sys.exit("send: --status is good, attention or accent")
    how["session"] = how.get("session") or next((os.environ[a.SESSION_VAR] for a in agents.AGENTS.values()
                                                 if os.environ.get(a.SESSION_VAR)), "")
    if not how["session"] and not SESSION.fullmatch(how.get("thread", "")):
        # (still posted: a notice that cannot be answered is better than none)
        sys.stderr.write("send: no session (--session ID, the session that started the script): "
                         "replies to this notice reach no session\n")
    why = send(config.load(), args[0], args[1:], **how)
    if why:
        sys.exit("send: could not post %r: %s" % (args[0], why))
