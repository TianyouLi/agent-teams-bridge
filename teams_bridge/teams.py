"""The Teams channel: posting, reading (one read shared by all sessions of this machine), your
replies and commands in a session's thread, and /sessions.

/away and /back are replies in a session's thread, for that session only (away.py). /sessions
posted in the channel: every machine answers with its sessions. The machines know nothing of
each other: the channel is all they share."""
import re
import socket
import time
import urllib.error

from . import away, config, graph, sessions

COMMANDS = away.WORDS + ("/sessions",)  # never taken for a reply to a session
HOUR = 3600 * 1000


def host():
    return socket.gethostname().split(".")[0]


def channel(c):
    return "/teams/%s/channels/%s/messages" % (c["team"], c["channel"])


# ---------------------------------------------------------------- posting

def tag(s):
    """What the session's current post carries: its key, and the mark of its away period if any
    (each period has a post of its own). Its replies are found by the key alone, in every post."""
    return s["key"] + ("-" + s["part"] if s.get("part") else "")


HEADING = re.compile(r"(cc-[0-9A-Za-z]{8})(-\d{4}-\d{2})?\]")  # the end of a post's first line


def marks(text):
    """(key, tag) of the session a post belongs to, from its first line ("[... · KEY-HOUR]"), the
    first such mark in it: a key quoted further down (e.g. in an answer) does not count."""
    m = HEADING.search(text)
    return (m.group(1), m.group(1) + (m.group(2) or "")) if m else (None, None)


def heading(s):
    return "[%s%s]" % (sessions.title(s), "-" + s["part"] if s.get("part") else "")


def card(s, title, lines, new=False):
    blocks = [{"type": "TextBlock", "text": t, "wrap": True} for t in [heading(s), "**%s**" % title] + lines]
    # "thread" is for a Workflows flow that replies to the post containing it, and starts a new
    # post when it is empty; a plain "post card to a channel" flow ignores it and always starts a
    # new post, which works as well.
    # (with the "]" that ends the first line, so that a key quoted in another post's text does not match)
    return {"type": "message", "thread": "" if new else tag(s) + "]", "attachments": [{
        "contentType": "application/vnd.microsoft.card.adaptive", "content": {
            "type": "AdaptiveCard", "version": "1.4", "body": blocks,
            "fallbackText": "\n".join([heading(s), title] + lines)}}]}


def escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def post(c, s, title, lines, new=False):
    """Post to the session's thread (new: as a new post in the channel, which notifies you):
    through the webhook if configured, otherwise (or if that fails) through Graph as you. Returns
    the new message if it went through Graph, else None."""
    if c["webhook"]:
        try:
            graph.http(c["webhook"], card(s, title, lines, new))
            return None
        except (socket.timeout, TimeoutError) as e:  # it may have arrived: posting again could double it
            config.log("webhook timed out, not posting again:", repr(e))
            return None
        except Exception as e:  # noqa: BLE001
            config.log("webhook failed, posting through Graph:", repr(e))
    html = "<p><i>%s</i><br><b>%s</b></p>" % (escape(heading(s)), escape(title))
    html += "".join("<p>%s</p>" % escape(x) for x in lines)
    path = channel(c) + ("/%s/replies" % s["root"] if s["root"] and not new else "")
    return graph.call(c, path, {"body": {"contentType": "html", "content": html}})


# ---------------------------------------------------------------- reading

def snapshot(c, max_age):
    """The channel's 50 newest posts with their replies. Read at most once per max_age seconds
    per machine, however many sessions are waiting."""
    def fresh(snap):
        return snap and 0 <= time.time() - snap["at"] < max_age

    snap = config.read_json(config.CHANNEL_CACHE)
    if fresh(snap):
        return snap["value"]
    with config.lock(config.CHANNEL_CACHE + ".lock", stale_seconds=90):
        snap = config.read_json(config.CHANNEL_CACHE)  # another session may have just read it
        if fresh(snap):
            return snap["value"]
        value = graph.call(c, channel(c) + "?$top=50&$expand=replies").get("value", [])
        config.write_json(config.CHANNEL_CACHE, {"at": time.time(), "value": value})
        return value


SEEN = "👀"  # the reaction that says "your reply arrived and is passed on"


def react(c, m, reaction=SEEN):
    """React to a message in the channel (as you): quiet, no post and no notification."""
    parent = m.get("replyToId")
    path = channel(c) + ("/%s/replies/%s" % (parent, m["id"]) if parent else "/%s" % m["id"])
    graph.call(c, path + "/setReaction", {"reactionType": reaction})


def plain(m):
    """Text of a message (Teams sends HTML)."""
    t = m["body"].get("content") or ""
    if m["body"].get("contentType") == "html":
        t = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", t)
        t = re.sub(r"<[^>]+>", "", t)
        for a, b in (("&nbsp;", " "), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&#39;", "'"), ("&amp;", "&")):
            t = t.replace(a, b)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def first_word(m):
    words = plain(m).lower().split()
    return words[0] if words else ""


def from_me(m, me):
    return ((m.get("from") or {}).get("user") or {}).get("id") == me and not m.get("deletedDateTime")


def answer_once(c, name, mid, text):
    """Reply text (lines) to the channel post mid, once per machine (name: which kind of answer), if recent."""
    if not mid or graph.teams_now() - mid > HOUR:
        return
    with config.lock(config.ANSWERED + ".lock"):
        known = config.read_json(config.ANSWERED, {})
        if known.get(name, 0) >= mid:
            return
        config.write_json(config.ANSWERED, dict(known, **{name: mid}))
    html = "<br>".join(escape(x) for x in text.split("\n"))
    graph.call(c, channel(c) + "/%d/replies" % mid, {"body": {"contentType": "html", "content": html}})


def list_sessions(c, snap, me):
    """Answer the newest /sessions you posted in the channel with the sessions of this machine."""
    mid = max([int(m["id"]) for m in snap if from_me(m, me) and first_word(m) == "/sessions"], default=0)
    if not mid or config.read_json(config.ANSWERED, {}).get("listed", 0) >= mid:
        return
    found = [s for s in sessions.all_sessions(within=c["max_wait_seconds"]) if not (s["ended"] and not s["root"])]
    lines = ["• " + away.describe(c, s) for s in found] or ["(none)"]
    answer_once(c, "listed", mid, "🖥️ %s:\n%s" % (host(), "\n".join(lines)))


def local_now():
    """A time for something you did here just now: not before anything this machine has seen."""
    snap = config.read_json(config.CHANNEL_CACHE, {"value": []})["value"]
    seen = [int(m["id"]) for p in snap for m in [p] + p.get("replies", [])]
    return max([graph.teams_now()] + [i + 1 for i in seen])


def thread_messages(c, s, snap):
    """Messages of the session: posts carrying its key (of every away period), and their replies.
    Returns (messages, root): root, the post its posts now reply to (of the current period)."""
    out, root, root_seen = [], s["root"], False
    for p in snap:  # (newest first)
        text = (p["body"].get("content") or "") + "".join(a.get("content") or "" for a in p.get("attachments") or [])
        key, mark = marks(text)
        if p["id"] == root or key == s["key"]:
            root = root or (p["id"] if mark == tag(s) else None)
            root_seen = root_seen or p["id"] == root
            out += [p] + [dict(r, replyToId=r.get("replyToId") or p["id"]) for r in p.get("replies", [])]
    if root and not root_seen:  # newer posts pushed the thread out of the 50 newest
        try:
            out += [dict(r, replyToId=r.get("replyToId") or root)
                    for r in graph.call(c, channel(c) + "/%s/replies?$top=50" % root).get("value", [])]
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            # the thread was deleted: forget it, so that the next post starts a new one
            config.log("thread of", s["key"], "is gone")
            sessions.update(s["id"], s["cwd"], lambda d: d.update(root=None))
            root = None
    return out, root


def new_commands(messages, me, s):
    """/away and /back you replied in the session's thread and not handled yet: [(id, command)], oldest first."""
    found = [(int(m["id"]), away.parse(plain(m))) for m in messages
             if from_me(m, me) and int(m["id"]) > s["commands_seen"]]
    return sorted((i, cmd) for i, cmd in found if cmd)


def new_replies(messages, me, s):
    """Your messages in the thread not handled yet (leaving out /away, /back, /sessions and our own posts)."""
    mine = set(s["mine"])
    return sorted((m for m in messages if from_me(m, me) and int(m["id"]) > s["last"]
                   and m["id"] not in mine and first_word(m) not in COMMANDS), key=lambda m: int(m["id"]))
