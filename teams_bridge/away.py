"""Away mode, for each session on its own: does it post to Teams when it waits for you?

A session is away from a /away until you are back: you type at its terminal, or send /back.
While it is not away, it becomes away by itself once it has waited a while for you (10 minutes
unless you say otherwise): nobody answered at the terminal, so it posts.

At the terminal (the /away and /back commands run `teams-bridge away|back`):

  /away          away now
  /away N        become away after waiting N minutes (this session)
  /away off      never by itself; only after /away
  /back          back: stops posting (typing at the terminal does the same)

In the session's Teams thread, where you are away anyway, the words are about the posts:

  /mute          stop posting here, also after a long wait (= /back and /away off)
  /unmute        post again, at once (= /away, with the usual delay later)

Nothing here concerns other sessions, on this machine or on others.

Replies in the thread reach the session in any case: away mode only decides whether it posts.
"""
import re

from .sessions import gone, set_local, title

TERMINAL = ("/away", "/back")
THREAD = ("/mute", "/unmute")
WORDS = TERMINAL + THREAD
HINT = "ℹ️ In Teams, use /mute (this session stops posting here) or /unmute; /away and /back are for its terminal"


def parse(text):
    """(word, argument) for "/away", "/away 5", "/away off", "/back", "/mute", "/unmute"; else None.
    The argument: None (now), minutes (a number), or "off"."""
    m = re.match(r"\s*(/away|/back|/mute|/unmute)(?![\w/])\s*(\S*)", (text or "").lower())
    if not m:
        return None
    word, arg = m.groups()
    if word != "/away" or not arg:
        return word, None
    if arg == "off":
        return word, "off"
    try:
        minutes = float(arg)
    except ValueError:
        return None
    return (word, minutes) if minutes >= 0 else None


def delay(c, s):
    """Minutes of waiting after which the session becomes away, or None (never)."""
    d = s["delay"] if s["delay"] is not None else c["away_after_minutes"]
    return None if d in ("off", None, "") else float(d)


def is_away(s):
    return s["local"]["word"] == "/away"


def due(c, s, waited_seconds, now):
    """Has the session waited long enough to become away by itself? Counted from the start of the
    wait, and from your last /back (or typing): now and s["local"]["id"] are Teams times (ms)."""
    d = delay(c, s)
    return not is_away(s) and d is not None and waited_seconds >= d * 60 and now - s["local"]["id"] >= d * 60000


def minutes(d):
    return ("%g minute" % d) + ("" if d == 1 else "s")


def apply(c, s, command, when, why):
    """Apply a parsed command to the session (at time `when`, a Teams time). Returns a sentence
    saying what changed, for a confirmation, or None when the away state itself changed (the
    session tells that by posting, or by saying it stopped)."""
    word, arg = command
    if word in ("/mute", "/unmute"):
        was = s["local"]["word"], s["delay"]
        s["delay"] = "off" if word == "/mute" else None
        if s["local"]["word"] != ("/back" if word == "/mute" else "/away"):  # (already so: nothing new to tell)
            set_local(s, "/back" if word == "/mute" else "/away", when, why)
        if s["local"]["word"] != was[0]:
            return None  # the session says it stopped, or posts what it waits for
        return ("🔕 This session does not post here; /unmute: it posts again" if word == "/mute" else
                "🔔 This session posts here when it waits for you; /mute: it stops")
    if arg is None:
        set_local(s, word, when, why)
        return None
    s["delay"] = arg
    if arg == "off":
        return "⏸️ This session no longer posts by itself; /away (or /unmute in its thread) makes it post"
    return "⏱️ This session posts once it has waited %s for you" % minutes(arg)


def mode(c, s):
    if is_away(s):
        return "away"
    d = delay(c, s)
    return "posts after %s of waiting" % minutes(d) if d is not None else "posts only after /away or /unmute"


def describe(c, s):
    """One line about the session, e.g. for /sessions."""
    where = title(s).split(" · ", 1)[-1]  # DIRECTORY · NAME · KEY
    if gone(s):
        return "%s: ended%s" % (where, " — reply in its thread to continue it" if s["root"] else "")
    state = {"waiting": "waiting for you", "working": "working"}.get(s["state"], "running")
    return "%s: %s (%s)" % (where, state, mode(c, s))
