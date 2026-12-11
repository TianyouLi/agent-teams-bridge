"""teams-bridge (agent-teams-bridge): answer your coding agent's sessions (Claude Code) from
Microsoft Teams, e.g. on the phone.

  teams-bridge setup        log in, pick the team and channel, the webhook; then install and test
  teams-bridge setup --webhook
                            set (or check) only the webhook
  teams-bridge invite       a code for your other machines: `teams-bridge setup --join CODE`
                            there takes this machine's team, channel and webhook
  teams-bridge install      add the hooks and the /away, /back commands to ~/.claude, and
                            start the watcher at boot (crontab, LaunchAgent, Startup folder);
                            again: updates them (e.g. after a git pull or a move)
  teams-bridge uninstall [--purge]
                            remove them again; what still runs stops. --purge: also the
                            configuration, the login and the state
  teams-bridge away [N|off]  in a session (the /away command): away now; or once it has
                            waited N minutes; or never by itself
  teams-bridge back         in a session (the /back command): back, it stops posting
  teams-bridge away default N|off
                            how long a session of this machine waits before it becomes away
                            by itself (10 minutes unless you change it)
  teams-bridge status       configuration, login, away mode, sessions of this machine
  teams-bridge test         post a test message and wait for your reply
  teams-bridge login        redo the Microsoft login (device code)
  teams-bridge watch        continue ended sessions from Teams (started by the hooks and at boot)
  teams-bridge hook         run as a Claude Code hook (hook JSON on standard input)
  teams-bridge send [--session ID] [--thread NAME] [--status good|attention|accent] [--big] [--report]
                    TITLE [LINE...]
                            a notice from your scripts, through the webhook (no login needed,
                            nothing written); replies to it reach the session it comes from

Away mode is each session's own. In Teams: /mute or /unmute as a reply in a session's thread
is for that session. /sessions as a new post: every machine lists its sessions; /help (or any
other new post): what you can write there.
"""
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error

from . import agents, autostart, away, config, graph, notice, procs, sessions, teams, watch
from .claude import hooks, install


def choose(what, items, label):
    if not items:
        sys.exit("You have no %s here to choose from: in Teams, create one (see docs/teams-workflow.md)." % what)
    if len(items) == 1:  # nothing to choose
        print("%s: %s" % (what, label(items[0])))
        return items[0]
    for i, x in enumerate(items, 1):
        print("  %2d. %s" % (i, label(x)))
    while True:
        a = input("%s number: " % what).strip()
        if a.isdigit() and 1 <= int(a) <= len(items):
            return items[int(a) - 1]


def yes(question):
    return input("%s [Y/n] " % question).strip().lower() in ("", "y", "yes")


REPO = "https://github.com/TianyouLi/agent-teams-bridge"
WEBHOOK_HELP = """
Notifications on your phone need a Teams workflow, made once for all your machines (5 minutes;
docs/teams-workflow.md has screenshots):
  1. Download %s/raw/master/docs/teams-workflow/workflow.zip
  2. https://make.powerautomate.com: My flows, Import, Import Package (Legacy). Upload the zip,
     pick your Teams connection under Related resources, and Import.
  3. Edit the flow agent-teams-bridge: in its four Teams actions, set Team and Channel to
     %s. Save.
  4. Copy the URL of its trigger, "When a Teams webhook request is received", and paste it here.
Without it the bridge works too, posting as you (Teams doesn't notify you of that).
Later: `teams-bridge setup --webhook`."""


def ask_webhook(c, where):
    """Ask for the webhook link, and check it with a test card. Returns the link, or "" (skipped)."""
    print(WEBHOOK_HELP % (REPO, where))
    while True:
        url = input("webhook URL (Enter to skip): ").strip()
        if not url:
            return ""
        if not url.startswith("https://"):
            print("That is not a link (it begins with https://). Try again, or Enter to skip.")
            continue
        why = notice.send(dict(c, webhook=url), "✅ teams-bridge: the webhook works",
                          ["Posts of your sessions come like this one, and notify your phone."], tries=1)
        if why is None:
            print("Posted a test card through it: your phone should show it in a moment.")
            return url
        print("Posting through it failed (%s). Check the link, or Enter to skip." % why)


def setup(args=()):
    c = config.load()
    if list(args) == ["--webhook"]:
        if not (c["team"] and c["channel"]):
            sys.exit("Run `teams-bridge setup` first.")
        c["webhook"] = ask_webhook(c, "your channel")
        config.write_json(config.CONFIG, c)
        print("saved", config.CONFIG)
        return
    joined = join_code(args[1]) if len(args) == 2 and args[0] == "--join" else None
    if args and joined is None:
        sys.exit("Unknown arguments: setup %s" % " ".join(args))
    c.update(joined or {})
    config.write_json(config.CONFIG, c)
    try:
        graph.my_id()
    except Exception:  # noqa: BLE001  no token yet, or it expired
        graph.login()
    if joined:
        graph.call(c, teams.channel(c) + "?$top=1")  # (you can read it: you are a member)
        print("Joined the team, channel and webhook of your other machine.")
    else:
        team = choose("team", graph.call(c, "/me/joinedTeams")["value"], lambda t: t["displayName"])
        chans = graph.call(c, "/teams/%s/channels" % team["id"])["value"]
        ch = choose("channel", chans, lambda x: "%s (%s)" % (x["displayName"], x.get("membershipType", "")))
        c["team"], c["channel"] = team["id"], ch["id"]
        graph.call(c, teams.channel(c) + "?$top=1")
        c["webhook"] = ask_webhook(c, "%s / %s" % (team["displayName"], ch["displayName"]))
    config.write_json(config.CONFIG, c)
    print("saved", config.CONFIG)
    print("Your other machines: `teams-bridge invite` here gives the code for `teams-bridge setup --join`.")
    if yes("\nAdd the hooks to Claude Code now?"):
        main(["install"])
    if yes("\nSend a test message now, and wait for your reply from the phone?"):
        selftest()
    print("Done. A session that waits 10 minutes for you posts by itself; /away: at once.")


CODE = "tb1."  # (a version: what the code holds may change)


def invite():
    """A code that sets up another machine like this one: team, channel, webhook, and the app if
    it is not the default."""
    c, default = config.load(), dict(config.DEFAULTS)
    if not (c["team"] and c["channel"]):
        sys.exit("Run `teams-bridge setup` first.")
    keys = ["team", "channel", "webhook"] + [k for k in ("client_id", "tenant") if c[k] != default[k]]
    data = json.dumps({k: c[k] for k in keys}, separators=(",", ":")).encode()
    print("On your other machine, after installing the bridge there:\n")
    print("  teams-bridge setup --join " + CODE + base64.urlsafe_b64encode(data).decode().rstrip("="))
    if c["webhook"]:
        print("\nThe code holds the webhook link, which lets anyone post to the channel: give it only to")
        print("your own machines (not in a chat or a ticket).")


def join_code(code):
    if not code.startswith(CODE):
        sys.exit("That is not a code from `teams-bridge invite`.")
    try:
        raw = code[len(CODE):]
        data = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
    except ValueError:
        sys.exit("That code is broken (cut short when copied?): run `teams-bridge invite` again.")
    if not isinstance(data, dict) or not (data.get("team") and data.get("channel")):
        sys.exit("That code is broken: run `teams-bridge invite` again.")
    return {k: data[k] for k in ("team", "channel", "webhook", "client_id", "tenant") if k in data}


def set_away(word, arg):
    """/away or /back for the Claude Code session this runs in (the slash commands run it there)."""
    c, sid = config.load(), next((os.environ[a.SESSION_VAR] for a in agents.AGENTS.values()
                                  if os.environ.get(a.SESSION_VAR)), None)
    if not sid:
        sys.exit("Away mode is each session's own: use /away or /back in a session, or /mute or /unmute "
                 "in its Teams thread. (`teams-bridge away default N|off`: the default for this machine.)")
    try:
        teams.snapshot(c, 0)  # also brings the clock offset up to date
    except Exception as e:  # noqa: BLE001  offline, not logged in: the change is this machine's own
        config.log("away: reading Teams failed:", repr(e))
    command = (word, arg)

    def change(s):
        said = away.apply(c, s, command, teams.local_now(), "%s at its terminal" % word)
        return said, away.mode(c, s)
    said, mode = sessions.update(sid, os.getcwd(), change)
    print("This session: %s." % (said[2:].lstrip() if said else mode))


def set_default(arg):
    if not os.path.exists(config.CONFIG):
        sys.exit("Run `teams-bridge setup` first.")
    c = config.read_json(config.CONFIG, {})
    c["away_after_minutes"] = arg
    config.write_json(config.CONFIG, c)
    print("Sessions of this machine become away after %s of waiting." % away.minutes(arg) if arg != "off" else
          "Sessions of this machine become away only after /away.")


def status():
    c = config.load()
    print("config:   ", config.CONFIG if os.path.exists(config.CONFIG) else "missing: run `teams-bridge setup`")
    print("channel:  ", c["channel"] or "-", "| posts via", "webhook" if c["webhook"] else "Graph (as you)")
    print("hooks:    ", "installed" if install.installed() else "not installed")
    for problem in install.problems():
        print("           %s: run `teams-bridge install` again" % problem)
    if os.path.exists(config.OFF):
        print("           uninstalled: `teams-bridge install` turns it on again")
    try:
        print("at boot:  ", "the watcher starts" if autostart.enabled() else "nothing starts")
    except OSError as e:
        print("at boot:   unknown (%s)" % e)
    try:
        print("login:     ok (%s...)" % graph.my_id()[:8])
    except Exception as e:  # noqa: BLE001
        print("login:     FAILED", e)
    d = away.delay(c, sessions.new("-", ""))
    print("away:      after %s of waiting (per session: /away N|off)" % away.minutes(d) if d is not None else
          "away:      only after /away")
    for s in sessions.all_sessions(within=c["max_wait_seconds"]):
        print("session:   " + away.describe(c, s))


def selftest():
    c = config.load()
    s = sessions.new("test%s" % time.strftime("%H%M%S"), "teams-bridge test")
    me, start = graph.my_id(), time.time()
    teams.snapshot(c, 0)  # (brings the clock offset up to date)
    s["last"] = graph.teams_now() - 2000  # a reply from now on counts, however soon it comes
    m = teams.post(c, s, "👋 teams-bridge test", ["Reply in this thread within 5 minutes."])
    if m:
        s["root"], s["mine"] = m["id"], [m["id"]]
    print("posted [%s], waiting for your reply ..." % s["thread"], flush=True)
    while time.time() - start < 300:
        messages, s["root"] = teams.thread_messages(c, s, teams.snapshot(c, 0))
        new = teams.new_replies(messages, me, s)
        if new:
            text = teams.plain(new[-1])
            print("your reply:", text)
            teams.post(c, s, "✅ got it", [text])
            return
        time.sleep(float(c["poll_seconds"]))
    sys.exit("no reply in 5 minutes; see " + config.LOG)


def do_install():
    try:
        done = install.install()
    except install.SettingsError as e:
        sys.exit(str(e))
    config.set_off(False)  # (after an uninstall)
    for path in done["skipped"]:
        run = " ".join(procs.bridge())
        print("Kept your own %s; in a session, `! %s away` or `! %s back` do the same." % (path, run, run))
    print({"none": "Installed the hooks in %s and /away, /back.",
           "other": "Updated the hooks in %s and /away, /back.",
           "same": "The hooks in %s and /away, /back were up to date."}[done["before"]] % install.SETTINGS)
    if done["backup"]:
        print("Your settings as they were before:", done["backup"])
    try:
        at_boot = autostart.enable()
    except (OSError, subprocess.CalledProcessError) as e:
        at_boot = None
        print("Could not set up the start at boot (%s)." % e)
    if at_boot:
        print("At boot, the watcher continues sessions that ended with the reboot: %s." % at_boot)
    if done["before"] != "same":
        print("Restart running Claude Code sessions to load them.")
    if not os.path.exists(config.CONFIG):
        print("Next: `teams-bridge setup` (team, channel, login).")


def do_uninstall(purge):
    try:
        install.uninstall()
    except install.SettingsError as e:
        sys.exit(str(e))
    try:
        autostart.disable()
    except (OSError, subprocess.CalledProcessError) as e:
        print("Could not remove the start at boot (%s); remove it yourself." % e)
    config.set_off(True)  # listeners and the watcher that still run stop within one read
    print("Removed the hooks, /away, /back and the start at boot. What still runs stops within a minute")
    print("(at its next read of Teams).")
    if purge:
        config.purge()
        print("Removed", config.CONFIG_DIR, "and", config.STATE_DIR, "(configuration, login, state).")
    else:
        print("Your configuration and login stay in", config.CONFIG_DIR, "and", config.STATE_DIR,
              "(`teams-bridge uninstall --purge` removes them).")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "help"
    if cmd == "hook":
        sys.exit(hooks.run())  # (never fails the session: hooks.run handles every error itself)
    try:
        command(cmd, argv)
    except graph.LoginError as e:
        sys.exit(str(e))
    except urllib.error.HTTPError as e:
        sys.exit("Microsoft Graph refused it: HTTP %d %s (more in %s)" % (e.code, e.reason, config.LOG))
    except OSError as e:  # no network, proxy, files
        sys.exit("Failed: %s" % e)
    except (EOFError, KeyboardInterrupt):
        sys.exit("\nStopped.")


def command(cmd, argv):
    if cmd == "away" and argv[1:2] == ["default"] and len(argv) == 3 and away.parse("/away " + argv[2]):
        set_default(away.parse("/away " + argv[2])[1])
    elif cmd in ("away", "back") and away.parse(" ".join(["/" + cmd] + argv[1:])):
        set_away(*away.parse(" ".join(["/" + cmd] + argv[1:])))
    elif cmd == "install":
        do_install()
    elif cmd == "uninstall" and argv[1:] in ([], ["--purge"]):
        do_uninstall(argv[1:] == ["--purge"])
    elif cmd == "setup":
        setup(argv[1:])
    elif cmd in ("status", "test", "login", "watch", "invite"):
        {"status": status, "test": selftest, "login": graph.login, "watch": watch.watch, "invite": invite}[cmd]()
    elif cmd == "send":
        notice.main(argv[1:])
    elif cmd in ("help", "-h", "--help"):
        print(__doc__)
    else:
        sys.stderr.write(__doc__)
        sys.exit("\nUnknown command or arguments: %s" % " ".join(argv))
