"""Starting the watcher (watch.py) when the machine starts, so that sessions that ended with a
reboot can still be continued from Teams. Nothing else of the bridge needs to run at boot: the
hooks start with the agent, and the watcher stops on its own when nothing is left to watch.

  Linux and other Unix   a line in your crontab: @reboot ... # teams-bridge
  macOS                  a LaunchAgent (at login): ~/Library/LaunchAgents/<LABEL>.plist
  Windows                a command in your Startup folder (at login)

All are your own user's, need no administrator, and are removed by `teams-bridge uninstall`.
"""
import os
import shutil
import subprocess
import sys

from . import procs
from .config import HOME

MARK = "# teams-bridge"
LABEL = "io.github.agent-teams-bridge.watch"
LAUNCH_AGENTS = os.path.join(HOME, "Library", "LaunchAgents")
STARTUP = os.path.join(os.environ.get("APPDATA", HOME), "Microsoft", "Windows", "Start Menu", "Programs", "Startup")


def shell_line(argv):
    return " ".join("'%s'" % a.replace("'", "'\\''") for a in argv)


# ---------------------------------------------------------------- crontab (text in, text out)

def with_line(crontab, line):
    return without_line(crontab) + "%s %s\n" % (line, MARK)


def without_line(crontab):
    kept = [x for x in crontab.splitlines() if not x.rstrip().endswith(MARK)]
    return "".join(x + "\n" for x in kept)


def read_crontab():
    """Your crontab ("" if you have none yet). Raises OSError if it cannot be read: then it must
    not be written either, or it would be lost."""
    p = subprocess.run(["crontab", "-l"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode == 0:
        return p.stdout.decode()
    if b"no crontab" in p.stderr.lower():
        return ""
    raise OSError("`crontab -l` failed: %s" % p.stderr.decode(errors="replace").strip())


def write_crontab(text):
    subprocess.run(["crontab", "-"], input=text.encode(), check=True)


# ---------------------------------------------------------------- the files

def plist(argv):
    items = "".join("<string>%s</string>" % a.replace("&", "&amp;").replace("<", "&lt;") for a in argv)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0"><dict><key>Label</key><string>%s</string>'
            '<key>ProgramArguments</key><array>%s</array><key>RunAtLoad</key><true/></dict></plist>\n'
            % (LABEL, items))


def startup_cmd(argv):
    return '@rem %s\n@start "" /b %s\n' % (MARK, " ".join('"%s"' % a for a in argv))


def where():
    """How this machine starts things: "launchd", "startup" (Windows), "cron", or None."""
    if sys.platform == "darwin":
        return "launchd"
    if os.name == "nt":
        return "startup"
    return "cron" if shutil.which("crontab") else None


def path_of(kind):
    return {"launchd": os.path.join(LAUNCH_AGENTS, LABEL + ".plist"),
            "startup": os.path.join(STARTUP, "teams-bridge-watch.cmd")}.get(kind)


def enable():
    """Start the watcher at boot (or login). Returns a description of what was set up, or None."""
    argv, kind = procs.bridge("watch"), where()
    if kind == "cron":
        write_crontab(with_line(read_crontab(), "@reboot " + shell_line(argv)))
        return "your crontab (@reboot)"
    if kind in ("launchd", "startup"):
        os.makedirs(os.path.dirname(path_of(kind)), exist_ok=True)
        with open(path_of(kind), "w", encoding="utf-8") as f:
            f.write(plist(argv) if kind == "launchd" else startup_cmd(argv))
        return path_of(kind)
    return None


def disable():
    kind = where()
    if kind == "cron":
        text = read_crontab()
        if MARK in text:
            write_crontab(without_line(text))
    elif kind and os.path.exists(path_of(kind)):
        os.remove(path_of(kind))


def enabled():
    kind = where()
    if kind == "cron":
        return MARK in read_crontab()
    return bool(kind) and os.path.exists(path_of(kind))
