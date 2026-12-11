"""The Teams channel: posting, reading (one read shared by all sessions of this machine), your
replies and commands in a session's thread, and /sessions.

/away and /back are replies in a session's thread, for that session only (away.py). /sessions
posted in the channel: every machine answers with its sessions. The machines know nothing of
each other: the channel is all they share."""
import json
import re
import socket
import time
import urllib.error
import urllib.parse

from . import away, config, graph, sessions

COMMANDS = away.WORDS + ("/sessions", "/help")  # never taken for a reply to a session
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


def card(s, title, lines, new=False, mark=None):
    blocks = [{"type": "TextBlock", "text": t, "wrap": True} for t in [heading(s), "**%s**" % title] + lines]
    # "thread" is for a Workflows flow that replies to the post containing it, and starts a new
    # post when it is empty; a plain "post card to a channel" flow ignores it and always starts a
    # new post, which works as well.
    # (with the "]" that ends the first line, so that a key quoted in another post's text does not match)
    # mark: what another thread of the session carries (a notice's first line), to reply there
    return {"type": "message", "thread": "" if new else mark or tag(s) + "]", "attachments": [{
        "contentType": "application/vnd.microsoft.card.adaptive", "content": {
            "type": "AdaptiveCard", "version": "1.4", "body": blocks,
            "fallbackText": "\n".join([heading(s), title] + lines)}}]}


def escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def post(c, s, title, lines, new=False, where=None):
    """Post to the session's thread (new: as a new post in the channel, which notifies you; where:
    in another thread of the session, see answer_where): through the webhook if configured,
    otherwise (or if that fails) through Graph as you. Returns the new message if it went through
    Graph, else None."""
    where = None if new else where
    if c["webhook"]:
        try:
            graph.http(c["webhook"], card(s, title, lines, new, where and where["mark"]))
            return None
        except (socket.timeout, TimeoutError) as e:  # it may have arrived: posting again could double it
            config.log("webhook timed out, not posting again:", repr(e))
            return None
        except Exception as e:  # noqa: BLE001
            config.log("webhook failed, posting through Graph:", repr(e))
    html = "<p><i>%s</i><br><b>%s</b></p>" % (escape(heading(s)), escape(title))
    html += "".join("<p>%s</p>" % escape(x) for x in lines)
    root = where["root"] if where else s["root"]
    path = channel(c) + ("/%s/replies" % root if root and not new else "")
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
        now, mark = time.time(), fingerprint(value)
        changed = snap["changed"] if snap and snap.get("mark") == mark and "changed" in snap else now
        config.write_json(config.CHANNEL_CACHE, {"at": now, "value": value, "mark": mark, "changed": changed})
        return value


def fingerprint(value):
    """What tells one read of the channel from another: its posts and replies, and their edits."""
    return sorted("%s %s" % (m.get("id"), m.get("lastModifiedDateTime")) for p in value for m in [p] + (p.get("replies") or []))


def idle_pause(c):
    """How often the channel is read while no session is away: idle_poll_seconds, slower the longer
    nothing has changed in the channel (a quarter of the quiet time), up to max_idle_poll_seconds.
    The first post or reply seen brings it back to idle_poll_seconds, on every session of the machine."""
    low = float(c["idle_poll_seconds"])
    high = max(low, float(c.get("max_idle_poll_seconds") or low))
    snap = config.read_json(config.CHANNEL_CACHE) or {}
    quiet = time.time() - snap.get("changed", time.time())
    return min(high, max(low, quiet / 4))


SEEN = "👀"  # the reaction that says "your reply arrived and is passed on"


def react(c, m, reaction=SEEN):
    """React to a message in the channel (as you): quiet, no post and no notification."""
    parent = m.get("replyToId")
    path = channel(c) + ("/%s/replies/%s" % (parent, m["id"]) if parent else "/%s" % m["id"])
    graph.call(c, path + "/setReaction", {"reactionType": reaction})


def acknowledge(c, new):
    """👀 on your replies just taken: on the phone you see that they arrived and are passed on to
    the agent, without a post of its own. Only a sign: if it fails, the reply goes on all the same."""
    for m in new:
        try:
            react(c, m)
        except Exception as e:  # noqa: BLE001
            config.log("reacting to the reply failed:", repr(e))
            return


def first_line(m):
    """The first line of a post: of its card (a webhook's post), else of its text."""
    for a in m.get("attachments") or []:
        try:
            content = json.loads(a.get("content") or "")
        except ValueError:
            continue
        todo = list(content.get("body") or []) if isinstance(content, dict) else []
        while todo:
            b = todo.pop(0)
            if isinstance(b, dict) and b.get("items"):
                todo[:0] = b["items"]
            elif isinstance(b, dict) and b.get("text"):
                return b["text"].strip()
    return (plain(m).splitlines() or [""])[0].strip()


def answer_where(s, messages, new):
    """Where the answer to your replies new goes: None (the session's own thread), or, when you
    replied in another of its threads (a notice of a script it started), that thread:
    {"root": its id, "mark": its first line, which the workflow looks for}."""
    root = new[-1].get("replyToId") if new else None
    if not root or root == s["root"]:
        return None
    post = next((m for m in messages if m["id"] == root), None)
    line = first_line(post) if post else ""
    if not (line.startswith("[") and line.endswith("]") and all(ord(ch) < 128 for ch in line)):
        return None  # (not a line the workflow can find again: the session's own thread then)
    return {"root": root, "mark": line}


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


def list_sessions(c, snap, me):
    """Answer the newest /sessions you posted in the channel with the sessions of this machine."""
    mid = max([int(m["id"]) for m in snap if from_me(m, me) and first_word(m) == "/sessions"], default=0)
    if not mid or config.read_json(config.ANSWERED, {}).get("listed", 0) >= mid:
        return
    found = [s for s in sessions.all_sessions(within=c["max_wait_seconds"]) if not (s["ended"] and not s["root"])]
    answer_once(c, "listed", mid, session_list(c, snap, found))


SHOWN_ENDED = 3  # ended sessions listed; the others behind "show more"


def session_list(c, snap, found):
    """The card that answers /sessions: the sessions by state, newest first, each with a link to its
    thread (to reply there); of the ended ones, the newest few, the others folded."""
    urls = {p["id"]: last_url(c, p) for p in snap}
    found = sorted(found, key=lambda s: -s["at"])
    groups = [("⏳ Waiting for you", [s for s in found if not sessions.gone(s) and s["state"] == "waiting"]),
              ("⚙️ Working", [s for s in found if not sessions.gone(s) and s["state"] != "waiting"]),
              ("💤 Ended (reply in its thread to continue it)", [s for s in found if sessions.gone(s)])]
    body = [{"type": "TextBlock", "text": "🖥️ **%s**" % host(), "wrap": True}]
    if not found:
        body.append(text_block("(none)"))
    for name, group in groups:
        if not group:
            continue
        body.append(dict(text_block("**%s**" % name), spacing="Medium"))
        shown, more = (group[:SHOWN_ENDED], group[SHOWN_ENDED:]) if name.startswith("💤") else (group, [])
        body += [text_block(session_line(c, s, urls)) for s in shown]
        if more:
            body.append({"type": "Container", "id": "more", "isVisible": False,
                         "items": [text_block(session_line(c, s, urls)) for s in more]})
            body.append({"type": "ActionSet", "actions": [{
                "type": "Action.ToggleVisibility", "title": "%d more ended" % len(more), "targetElements": ["more"]}]})
    return {"type": "AdaptiveCard", "version": "1.4", "body": body,
            "fallbackText": "\n".join(b["text"] for b in body if b.get("text"))}


def text_block(text):
    return {"type": "TextBlock", "text": text, "wrap": True, "spacing": "Small"}


def session_line(c, s, urls):
    """"• [DIRECTORY · NAME](link to its thread) · KEY (mode)" (no link: it has no thread yet)."""
    where, key = sessions.title(s).split(" · ", 1)[-1].rsplit(" · ", 1)
    where = md(where)
    if s["root"]:
        where = "[%s](%s)" % (where, urls.get(s["root"]) or message_url(c, s["root"], s["root"]))
    return "• %s · %s%s" % (where, key, "" if sessions.gone(s) else " (%s)" % away.mode(c, s))


def md(text):
    """Text that cannot end a link's text in a card's markdown."""
    return text.replace("[", "(").replace("]", ")")


def last_url(c, p):
    """A link to the newest message of post p's thread (its newest reply, or the post itself):
    Teams opens the thread there."""
    m = max([p] + [r for r in p.get("replies") or [] if not r.get("deletedDateTime")], key=lambda m: int(m["id"]))
    return m.get("webUrl") or message_url(c, m["id"], p["id"])


def message_url(c, mid, root):
    """A link that opens message mid of the thread of post root in Teams."""
    return "https://teams.microsoft.com/l/message/%s/%s?groupId=%s&parentMessageId=%s" % (
        urllib.parse.quote(c["channel"], safe=""), mid, urllib.parse.quote(c["team"], safe=""), root)


def answer_once(c, name, mid, card):
    """Reply card to the channel post mid, once per machine (name: which kind of answer), if recent
    (a post of yours: through Graph, as you)."""
    if not mid or graph.teams_now() - mid > HOUR:
        return
    with config.lock(config.ANSWERED + ".lock"):
        known = config.read_json(config.ANSWERED, {})
        if known.get(name, 0) >= mid:
            return
        config.write_json(config.ANSWERED, dict(known, **{name: mid}))
    graph.call(c, channel(c) + "/%d/replies" % mid, {
        "body": {"contentType": "html", "content": '<attachment id="1"></attachment>'},
        "attachments": [{"id": "1", "contentType": "application/vnd.microsoft.card.adaptive",
                         "content": json.dumps(card)}]})


HELP = "ℹ️ teams-bridge: what you can write here"
HELP_LINES = [
    "• A reply in a session's thread, or under a notice of a script it started: it goes to that "
    "session, as if typed at its terminal (👀 shows that it arrived).",
    "• /mute or /unmute, as a reply in a session's thread: it stops or starts posting there.",
    "• /sessions as a new post: every machine lists its sessions (waiting, working, ended).",
    "• /help as a new post: this list.",
    "A new post of anything else reaches no session (each session has its own thread).",
    "At a session's terminal: /away and /back; on a machine: teams-bridge status.",
]


def answer_help(c, snap, me):
    """Your new posts in the channel (not in a thread) that are not /sessions: /help, or anything
    else, which no session gets, are answered with what you can write here. Once: not by this
    machine again, nor by another one once an answer is in the post's replies."""
    now = graph.teams_now()
    done = config.read_json(config.ANSWERED, {}).get("help", [])
    for p in snap:
        if not from_me(p, me) or p["id"] in done or now - int(p["id"]) > HOUR or first_word(p) == "/sessions":
            continue
        text = (p["body"].get("content") or "") + "".join(a.get("content") or "" for a in p.get("attachments") or [])
        if marks(text)[0] or any(HELP in (r["body"].get("content") or "") for r in p.get("replies", [])):
            continue  # a session's post (made as you), or answered already
        with config.lock(config.ANSWERED + ".lock"):
            known = config.read_json(config.ANSWERED, {})
            if p["id"] in known.get("help", []):
                continue
            config.write_json(config.ANSWERED, dict(known, help=(known.get("help", []) + [p["id"]])[-50:]))
        reply_in(c, p["id"], None, HELP, HELP_LINES)  # (as you: a post of yours has nothing the workflow could find)
    # /help as a reply in a thread of this machine (not passed to the session: answered here)
    for p in snap:
        text = (p["body"].get("content") or "") + "".join(a.get("content") or "" for a in p.get("attachments") or [])
        asked = [r for r in p.get("replies", []) if from_me(r, me) and first_word(r) == "/help"
                 and r["id"] not in done and now - int(r["id"]) < HOUR]
        if not asked or host() not in text:
            continue
        with config.lock(config.ANSWERED + ".lock"):
            known = config.read_json(config.ANSWERED, {})
            if asked[-1]["id"] in known.get("help", []):
                continue
            config.write_json(config.ANSWERED, dict(known, help=(known.get("help", []) + [r["id"] for r in asked])[-50:]))
        line, mark = first_line(p), marks(text)[1]
        where = line if line.startswith("[") and line.endswith("]") and all(ord(ch) < 128 for ch in line) else \
            mark + "]" if mark else ""
        m = reply_in(c, p["id"], where, HELP, HELP_LINES)
        if m:  # posted as you: not a reply of yours (strays, sessions)
            with config.lock(config.ANSWERED + ".lock"):
                known = config.read_json(config.ANSWERED, {})
                config.write_json(config.ANSWERED, dict(known, strays=(known.get("strays", []) + [m["id"]])[-200:]))


STRAY = "⚠️ No session gets this reply"


def answer_strays(c, snap, me):
    """Your recent replies that no session will take, in a thread of this machine (its session's
    posts or its scripts' notices name its host): each gets an answer saying so, once, so that you
    are not left waiting. A session that exists takes its replies, also later (a listener when it
    waits again, the watcher once it ended); one that is unknown here, or ended longer ago than
    the watcher looks after, does not, nor does a post that names no session."""
    from . import agents
    known = {s["key"]: s for s in sessions.all_sessions()}
    done = config.read_json(config.ANSWERED, {}).get("strays", [])
    now = graph.teams_now()
    for p in snap:
        text = (p["body"].get("content") or "") + "".join(a.get("content") or "" for a in p.get("attachments") or [])
        by_bridge = (p.get("from") or {}).get("application") or (from_me(p, me) and marks(text)[0])
        if host() not in text or not by_bridge:
            continue  # another machine's, or not the bridge's (e.g. a post of yours: see answer_help)
        new = [m for m in p.get("replies", []) if from_me(m, me) and m["id"] not in done
               and now - int(m["id"]) < HOUR and first_word(m) not in COMMANDS]
        if not new:
            continue
        key, mark = marks(text)
        s = known.get(key)
        if key is None:
            why = ["This post names no session: a notice sent without --session (e.g. by an older "
                   "teams-bridge). Ask in the session's own thread, or at its terminal."]
        elif not s:
            why = ["Session %s is not known on %s any more (its state was removed)." % (key, host())]
        elif sessions.gone(s) and time.time() - s["at"] > c["max_wait_seconds"]:
            why = ["Session %s ended more than %d days ago; the watcher no longer continues it." % (
                key, c["max_wait_seconds"] // 86400), "At a terminal: " + agents.of(s).at_terminal(s)]
        else:
            continue  # its session takes it
        quote = " ".join(plain(new[-1]).split())
        lines = why + ["Your reply: “%s”" % (quote if len(quote) <= 200 else quote[:199] + "…")]
        with config.lock(config.ANSWERED + ".lock"):
            known_now = config.read_json(config.ANSWERED, {})
            if any(m["id"] in known_now.get("strays", []) for m in new):
                continue  # another process of this machine answered it just now
            config.write_json(config.ANSWERED, dict(known_now, strays=(known_now.get("strays", []) + [m["id"] for m in new])[-200:]))
        line = first_line(p)
        where = line if line.startswith("[") and line.endswith("]") and all(ord(ch) < 128 for ch in line) else \
            mark + "]" if mark else ""
        m = reply_in(c, p["id"], where, STRAY, lines)
        if m:  # posted as you: not a reply of yours to answer again
            with config.lock(config.ANSWERED + ".lock"):
                known_now = config.read_json(config.ANSWERED, {})
                config.write_json(config.ANSWERED, dict(known_now, strays=(known_now.get("strays", []) + [m["id"]])[-200:]))


def reply_in(c, root, mark, title, lines):
    """A reply in the thread of post root: through the webhook (mark: what the workflow looks for
    to find the thread), else through Graph as you (returns the message then)."""
    if c["webhook"] and mark:
        try:
            graph.http(c["webhook"], {"type": "message", "thread": mark, "attachments": [{
                "contentType": "application/vnd.microsoft.card.adaptive", "content": {
                    "type": "AdaptiveCard", "version": "1.4",
                    "body": [{"type": "TextBlock", "text": "**%s**" % title, "wrap": True}] +
                            [{"type": "TextBlock", "text": x, "wrap": True} for x in lines],
                    "fallbackText": "\n".join([title] + lines)}}]})
            return None
        except (socket.timeout, TimeoutError) as e:
            config.log("webhook timed out, not posting again:", repr(e))
            return None
        except Exception as e:  # noqa: BLE001
            config.log("webhook failed, posting through Graph:", repr(e))
    html = "<p><b>%s</b></p>" % escape(title) + "".join("<p>%s</p>" % escape(x) for x in lines)
    return graph.call(c, channel(c) + "/%s/replies" % root, {"body": {"contentType": "html", "content": html}})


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
                   and m["id"] not in mine and first_word(m) not in COMMANDS
                   and not plain(m).startswith((HELP, STRAY))), key=lambda m: int(m["id"]))  # (ours, as you)
