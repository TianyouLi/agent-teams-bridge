"""Waiting for you in a session's thread, for any agent: the agent's hooks call listen() when the
session waits for you (its turn ended, or it asks a question or a permission).

A listener posts to Teams only while its session is away (away.py): after a /away for this
session, or once it has waited a while for you. Your reply is handed to exactly one listener of
the session (under its lock, by message id); a waiting request gets it before the end-of-turn
listener.
"""
import os
import time
import urllib.error

from . import away, config, graph, procs, sessions, teams, watch


AWAY_NOTE = ("📲 This session is away now: your replies here reach it on %s, as if you typed them at its "
             "terminal (they show there too)")


def listen(c, sid, cwd, turn, title, lines, pid=None, program="", answered=None, resumed=False, request=False):
    """Wait for your reply in the session's thread, posting title and lines while you are away.

    pid, program: the agent's process, to notice that it went away; answered(): true when the wait
    is over for another reason (e.g. the dialog was answered at the terminal); resumed: a headless
    run of an ended session (you are away); request: a question or permission, not the end of a turn.

    Returns your text, or None when this wait is over: the session moved on to another turn, it
    ended, answered() said so, or max_wait_seconds passed."""
    parent, start = os.getppid(), time.time()
    if not resumed:  # (a headless run is the watcher's)
        sessions.update(sid, cwd, lambda d: d.update(listener={"pid": os.getpid(), "at": start}))
    posted, gone_away = False, resumed
    while time.time() < start + c["max_wait_seconds"]:
        s = sessions.load(sid, cwd)
        if s["turn"] != turn or config.off():  # (off: uninstalled)
            return None
        if s["ended"] and not resumed:  # (its end started the watcher)
            return None
        if os.getppid() != parent or (pid and not procs.alive(pid, program)):
            if not resumed:  # the agent is gone without a word: the watcher takes over
                watch.ensure(c)
            return None
        if answered and answered():
            return None
        try:  # the watcher and the listeners look after each other (see watch.needed)
            watch.ensure(c)
        except Exception as e:  # noqa: BLE001
            config.log("starting the watcher failed:", repr(e))
        gone_away = resumed or away.is_away(s) or away.due(c, s, time.time() - start, graph.teams_now())
        try:
            me = graph.my_id()
            # the first time, a fresh read: everything already in the thread then counts as old
            snap = teams.snapshot(c, 0 if not s["last"] else c["poll_seconds"] if gone_away else teams.idle_pause(c))
            messages, root = teams.thread_messages(c, s, snap)
            commands = teams.new_commands(messages, me, s)
            if not s["last"] or root != s["root"] or commands:
                s, said = sessions.update(sid, cwd, lambda d: note_thread(c, d, root, messages, commands))
                for line in said:
                    s = remember(sid, cwd, s, teams.post(c, s, line, []))
            if away.due(c, s, time.time() - start, graph.teams_now()):  # nobody answered for a while
                why = "it waited %s for you" % away.minutes(away.delay(c, s))
                s = sessions.update(sid, cwd, lambda d: sessions.set_local(d, "/away", teams.local_now(), why)
                                    if away.due(c, d, time.time() - start, graph.teams_now()) else d)
            gone_away = resumed or away.is_away(s)
            teams.list_sessions(c, snap, me)
            teams.answer_strays(c, snap, me)
            teams.answer_help(c, snap, me)
            if not resumed and s["announced"] != s["local"]["word"] and sessions.update(sid, cwd, switch):
                posted = False  # after a /back, a new /away posts again
                if not gone_away and s["root"]:
                    s = remember(sid, cwd, s, teams.post(c, s, "🔕 This session stopped posting here", [
                        "(%s; replies here still reach it; %s)" % (s["local"].get("why") or "/back", away.mode(c, s)),
                        "/unmute: it posts again"]))
            if gone_away and not posted:
                first, new = False, [False]
                if not resumed and s["noted"] != s["local"]["id"]:  # maybe the first post since it became away
                    def period(d):  # (decided under the lock: another listener of the session may be first)
                        if d["noted"] != d["local"]["id"]:
                            new[0] = start_period(d, "in this thread" not in (d["local"].get("why") or ""))
                            new.append(True)
                        return d
                    s = sessions.update(sid, cwd, period)
                    first = len(new) > 1
                new = new[0]
                note = [AWAY_NOTE % teams.host()] if first else []
                s = remember(sid, cwd, s, teams.post(c, s, title, lines + note, new=new, where=s["answer_in"]))
                posted = True
            new = teams.new_replies(messages, me, s)
            if new and (request or s["pending"] != turn):  # a waiting request goes first
                text = claim(sid, cwd, turn, new, teams.answer_where(s, messages, new))
                if text is not None:
                    acknowledge(c, new)
                    return text
        except graph.LoginError as e:
            config.log("reading Teams failed:", e)
            login_alert(c, s, gone_away)
        except urllib.error.HTTPError as e:
            config.log("reading Teams failed:", e.code, e.reason)
            if e.code == 429:  # throttled: wait as long as Graph asks (5 minutes at most)
                time.sleep(graph.retry_after(e))
        except Exception as e:  # noqa: BLE001  network trouble: keep trying
            config.log("reading Teams failed:", repr(e))
        # (idle: woken as often as before, but the channel is read again only when idle_pause says)
        pause = float(c["poll_seconds"] if gone_away else c["idle_poll_seconds"])
        d = away.delay(c, s)
        if not gone_away and d is not None:  # wake up in time to become away
            due_in = max(start + d * 60 - time.time(), (s["local"]["id"] + d * 60000 - graph.teams_now()) / 1000)
            pause = max(0.05, min(pause, due_in))
        time.sleep(pause)
    if not resumed:  # its wait ran out: the session is deaf now, and the watcher says so to a reply
        try:
            sessions.update(sid, cwd, lambda d: d.update(listener=dict(d["listener"], pid=None))
                            if (d["listener"] or {}).get("pid") == os.getpid() else d)
            watch.ensure(c)
        except Exception as e:  # noqa: BLE001
            config.log("starting the watcher failed:", repr(e))
    return None


def acknowledge(c, new):
    """👀 on your replies just taken: on the phone you see that they arrived and are passed on to
    the agent, without a post of its own. Only a sign: if it fails, the reply goes on all the same."""
    for m in new:
        try:
            teams.react(c, m)
        except Exception as e:  # noqa: BLE001
            config.log("reacting to the reply failed:", repr(e))
            return


def login_alert(c, s, gone_away):
    """Without a login, Teams cannot be read, but a webhook still posts: say so, twice a day at most."""
    if not (gone_away and c["webhook"]) or time.time() - config.read_json(config.LOGIN_ALERT, {}).get("at", 0) < 12 * 3600:
        return
    try:
        config.write_json(config.LOGIN_ALERT, {"at": time.time()})
        teams.post(c, s, "⚠️ teams-bridge on %s cannot read Teams" % teams.host(), [
            "Its Microsoft login expired: run `teams-bridge login` there. Until then your replies do not arrive."])
    except Exception as e:  # noqa: BLE001
        config.log("login alert failed:", repr(e))


def switch(s):
    """Record that the session's away state is told now; True if it changed (only one listener sees True)."""
    if s["announced"] == s["local"]["word"]:
        return False
    s["announced"] = s["local"]["word"]
    return True


def note_thread(c, s, root, messages, commands):
    """Take in what is new in the thread. Returns (session, confirmations to post)."""
    said = []
    s["root"] = s["root"] or root
    if not s["last"]:  # first time: what is already in the thread is old
        s["last"] = max([1] + [int(m["id"]) for m in messages])
        s["commands_seen"] = max(s["commands_seen"], s["last"])
        return s, said
    for mid, command in commands:
        if mid > s["commands_seen"]:
            s["commands_seen"] = mid
            if command[0] not in away.THREAD:
                said.append(away.HINT)
            elif mid > s["local"]["id"]:  # not older than what you did at the terminal
                said.append(away.apply(c, s, command, mid, "%s in this thread" % command[0]))
    return s, [x for x in said if x]


def hour():
    """The mark of a new post: the day and hour (local time), e.g. 1207-15 for Dec 7, 15:00-15:59.
    Plain ASCII and of fixed length, so that one never contains another."""
    return time.strftime("%m%d-%H")


def start_period(s, new):
    """It became away: its next post says so. new (away from the terminal, not by /unmute in the
    thread): that post is a new one in the channel, which notifies you, unless the session already
    started one this hour (at most one an hour, so the channel does not fill up); the later posts
    reply to it. Returns whether a new post is started."""
    s["noted"] = s["local"]["id"]
    if new and s["part"] != hour():
        s["part"], s["root"] = hour(), ""
        return True
    return False


def remember(sid, cwd, s, m):
    """A post made as you (Graph, not the webhook) is remembered, so it is not taken for your reply."""
    return sessions.update(sid, cwd, lambda d: note_post(d, m)) if m else s


def note_post(s, m):
    s["root"] = s["root"] or m.get("replyToId") or m["id"]  # (a reply: the post it replies to)
    s["mine"] = (s["mine"] + [m["id"]])[-100:]
    return s


def claim(sid, cwd, turn, new, where=None):
    """Take the new replies for this listener, unless another listener took them first. where:
    the thread they came from, if not the session's own; its answers go there."""
    def take(s):
        if s["turn"] != turn or int(new[-1]["id"]) <= s["last"]:
            return None
        s["last"], s["state"], s["answer_in"] = int(new[-1]["id"]), "working", where
        return "\n\n".join(teams.plain(m) for m in new)  # quick follow-ups count as one message
    return sessions.update(sid, cwd, take)
