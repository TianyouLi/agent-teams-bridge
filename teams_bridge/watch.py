"""Sessions that are no longer running: continue them from Teams, for any agent.

When a session ends (closed terminal, crash, kill, reboot), nothing listens to its thread any
more. One watcher per machine (`teams-bridge watch`, started in the background by the hooks and
at boot) takes over the threads of ended sessions: it says in the thread that the session ended
(if it was away and did not end on purpose), and continues the session with your reply,
headless, as its agent says how (for Claude Code: `claude -p --resume <session>`, in its
directory and permission mode). The answer goes back to the thread; permission requests of that
run come to Teams as usual. Later, at a terminal, the session has the whole conversation.

If the session runs again (you resumed it at a terminal), the watcher leaves it alone.
"""
import os
import subprocess
import threading
import time
import urllib.error

from . import agents, away, config, graph, procs, replies, sessions, teams

WATCHER = os.path.join(config.STATE_DIR, "watch.json")  # {"pid"} of this machine's watcher
RESUMED = "TEAMS_BRIDGE_RESUMED"  # set (to the session id) for an agent the watcher runs


def watched(c):
    """Ended sessions recent enough to be continued: also those that never posted themselves, since
    a script they started may have (a notice, see notice.py), and your reply to it is for them."""
    return [s for s in sessions.all_sessions(within=c["max_wait_seconds"]) if sessions.gone(s) or sessions.deaf(s)]


DEAF = "⚠️ This session is open, but not listening"


def tell_deaf(c, s, snap, me):
    """Your new replies to a session that runs but has no listener: it cannot get them, so say so
    (once), and how to bring it back."""
    messages, _ = teams.thread_messages(c, s, snap)
    since = int(s["listener"]["at"] * 1000)  # (what came before, its listener had)
    new = [m for m in teams.new_replies(messages, me, s) if int(m["id"]) > since]
    if not new:
        return

    def take(d):
        if int(new[-1]["id"]) <= d["last"] or not sessions.deaf(d):
            return False
        d["last"] = int(new[-1]["id"])
        return True
    if sessions.update(s["id"], s["cwd"], take):
        remember(s, teams.post(c, s, DEAF, [
            "Your reply did not reach it, and will not later either.",
            "At its terminal (%s), type anything: when that turn ends, it listens here again. "
            "Then send your reply once more." % teams.host()], where=teams.answer_where(s, messages, new)))


def needed(c):
    """The watcher runs while this machine has a session: one that ended (to be continued), and
    also one that runs, so that a session whose listener disappears is noticed (it is deaf). It
    reads Teams only for the first two; for running sessions it only looks at their state here."""
    return bool(sessions.all_sessions(within=c["max_wait_seconds"]))


def ensure(c):
    """Start this machine's watcher if it is needed and not running. Cheap while it runs: the
    listeners call it as they wait, so that the watcher is never gone for long."""
    w = config.read_json(WATCHER, {})
    if config.off() or procs.alive_any(w.get("pid")) or 0 <= time.time() - w.get("started", 0) < STARTING or not needed(c):
        return
    with config.lock(WATCHER + ".lock"):
        w = config.read_json(WATCHER, {})
        if procs.alive_any(w.get("pid")) or 0 <= time.time() - w.get("started", 0) < STARTING:
            return
        config.write_json(WATCHER, dict(w, started=time.time()))  # (it takes a moment to say it runs)
    procs.start_detached(procs.bridge("watch"), env=procs.clean_env(agents.env_vars()))


STARTING = 30  # seconds: a watcher just started is not started again meanwhile


def take_over():
    """Become the watcher, unless one is running."""
    with config.lock(WATCHER + ".lock"):
        if procs.alive_any(config.read_json(WATCHER, {}).get("pid")):
            return False
        config.write_json(WATCHER, {"pid": os.getpid()})
        return True


def give_up(c, runs):
    """Stop watching when nothing is left (under the lock, so that a newly ended session is not missed)."""
    with config.lock(WATCHER + ".lock"):
        if not config.off() and (needed(c) or any(t.is_alive() for t in runs.values())):
            return False
        if os.path.exists(WATCHER):
            os.remove(WATCHER)
        return True


def watch():
    c = config.load()
    # (not needed: no word in the log, as when cron starts it every 10 minutes for nothing)
    if not (c["team"] and c["channel"]) or config.off() or not needed(c) or not take_over():
        return
    config.log("watcher started")
    runs = {}  # session id -> thread running its agent
    pause = c["poll_seconds"]
    age = pause  # how old a channel read may be
    try:
        while True:
            try:
                if give_up(c, runs):
                    break
                me = graph.my_id()
                todo = [s for s in watched(c) if not (s["id"] in runs and runs[s["id"]].is_alive())]
                if todo:
                    snap = teams.snapshot(c, age)
                    # quick while you are away (or just used it), as a waiting session would be
                    busy = any(away.is_away(s) or time.time() - s["at"] < 600 for s in todo if sessions.gone(s))
                    pause = c["poll_seconds"] if busy else c["idle_poll_seconds"]
                    age = c["poll_seconds"] if busy else teams.idle_pause(c)
                    teams.list_sessions(c, snap, me)
                    teams.answer_strays(c, snap, me)
                    teams.answer_help(c, snap, me)
                for s in todo:
                    try:  # one session's trouble (e.g. its thread was deleted) is not the others'
                        if not sessions.gone(s):
                            tell_deaf(c, s, snap, me)
                            continue
                        text = look(c, s, snap, me)
                    except urllib.error.HTTPError as e:
                        if e.code == 429:
                            raise
                        config.log("watcher:", s["key"], "failed:", e.code, e.reason)
                        continue
                    if text is not None:
                        runs[s["id"]] = threading.Thread(target=run, args=(c, s, text), daemon=True)
                        runs[s["id"]].start()
            except urllib.error.HTTPError as e:
                config.log("watcher: reading Teams failed:", e.code, e.reason)
                if e.code == 429:
                    time.sleep(graph.retry_after(e))
            except Exception as e:  # noqa: BLE001  network, files: keep watching
                config.log("watcher: failed:", repr(e))
            time.sleep(float(pause))
        for t in runs.values():  # let headless runs finish (give_up waits for them anyway)
            t.join()
    finally:
        config.log("watcher stopped")


def look(c, s, snap, me):
    """Tell that the session ended (once), and return your new reply in its thread, if any."""
    if not s["last"]:
        # it never read Teams (no listener ever ran for it): what you wrote before it last ran is
        # not for it now, only what came after (e.g. a reply to a notice of the script it started)
        since = int(s["at"] * 1000)
        sessions.update(s["id"], s["cwd"], lambda d: d.update(last=d["last"] or since))
        s["last"] = since
    messages, root = teams.thread_messages(c, s, snap)
    if root and not s["root"]:  # its newest post, which no listener saw (posted just before it ended)
        sessions.update(s["id"], s["cwd"], lambda d: d.update(root=d["root"] or root))
        s["root"] = root
    if not s["told"]:
        sessions.update(s["id"], s["cwd"], lambda d: d.update(told=True))
        if s["reason"] not in agents.of(s).ON_PURPOSE and away.is_away(s):
            why = "its terminal was closed or it was stopped" if s["ended"] else "it crashed, was killed, or the machine restarted"
            remember(s, teams.post(c, s, "⚠️ This session ended", [
                "(%s)" % why, "Nothing is lost. If you want it to go on, reply here: it resumes headless on %s and answers here." % teams.host(),
                "At a terminal: " + agents.of(s).at_terminal(s)]))
    new = teams.new_replies(messages, me, s)
    if not new:
        return None

    where = teams.answer_where(s, messages, new)

    def take(d):
        if int(new[-1]["id"]) <= d["last"] or not sessions.gone(d):
            return None
        d["last"], d["answer_in"] = int(new[-1]["id"]), where
        return "\n\n".join(teams.plain(m) for m in new)
    text = sessions.update(s["id"], s["cwd"], take)
    if text is not None:
        teams.acknowledge(c, new)  # 👀, as a listener does: it arrived and goes to the agent
    return text


def remember(s, m):
    if m:  # posted as you through Graph: not to be read back as your reply
        sessions.update(s["id"], s["cwd"], lambda d: d.update(root=d["root"] or m.get("replyToId") or m["id"],
                                                              mine=(d["mine"] + [m["id"]])[-100:]))


def run(c, s, text):
    """Continue the session with text, headless, and post its answer to the thread. Never raises:
    it runs in a thread of its own, whose errors would go nowhere."""
    where = sessions.load(s["id"], s["cwd"])["answer_in"]  # (where you replied: the answer goes there)
    try:
        resume(c, s, text, where)
    except Exception as e:  # noqa: BLE001
        config.log("watcher: continuing", s["key"], "failed:", repr(e))
        try:
            remember(s, teams.post(c, s, "⚠️ Could not continue the session", [
                "(%s)" % e, "Your reply was: " + text[:500], "Reply again to try once more."], where=where))
        except Exception as e2:  # noqa: BLE001
            config.log("watcher: telling it failed too:", repr(e2))


def resume(c, s, text, where=None):
    agent = agents.of(s)
    config.log("resuming", s["id"][:8], "headless")
    try:
        remember(s, teams.post(c, s, "▶️ Continuing this session headless on %s" % teams.host(), ["(it answers here)"],
                               where=where))
    except Exception as e:  # noqa: BLE001  only a notice: go on with your reply
        config.log("watcher: posting the notice failed:", repr(e))
    cwd = s["cwd"] if os.path.isdir(s["cwd"]) else config.HOME
    try:
        shell = "" if c["shell"] == "none" else c["shell"] or procs.login_shell()
        p = subprocess.run(agent.resume_command(c, s, shell), cwd=cwd,
                           env=procs.clean_env(agents.env_vars(), **{RESUMED: s["id"]}),
                           input=agent.resume_prompt(text).encode("utf-8"), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=c["max_wait_seconds"])
        out, err = p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        out, err = "", str(e)
    answer = agent.result(out)
    if answer and not answer[1] and answer[0].strip():
        title, lines = "🤖 %s replied (headless)" % agent.TITLE, replies.clip(answer[0].strip(), c["max_post_chars"])
    else:
        why = (answer[0] if answer else "") or err or out or "no answer"
        title, lines = "⚠️ Could not continue the session", replies.clip(why.strip()[-1500:], 1500)
    trailer = "%s · at a terminal: %s" % (replies.trailer(answer[0] if answer else ""), agent.at_terminal(s))
    try:
        remember(s, teams.post(c, s, title, lines + [trailer], where=where))
    except Exception as e:  # noqa: BLE001
        config.log("watcher: posting the answer failed:", repr(e))
