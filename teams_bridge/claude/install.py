"""Adding the bridge to Claude Code (~/.claude/settings.json and two slash commands) and removing it.

Installing again is safe: our hooks and commands are replaced (from whatever checkout or package
they came, e.g. before a move), everything else is kept. settings.json is only written if it could be read:
a file with a syntax error is left alone. A settings.json that is a link (e.g. to your dotfiles)
stays one, with its mode.
"""
import json
import os
import shlex
import sys

from .. import procs
from ..config import HOME, write_json

SETTINGS = os.path.join(HOME, ".claude", "settings.json")
COMMANDS = os.path.join(HOME, ".claude", "commands")
LAUNCHER = procs.LAUNCHER
MARK = "teams-bridge"  # in our slash commands, and (or "teams_bridge") in our hook commands

WEEK = 7 * 86400
HOOKS = (  # event, extra fields; the bridge itself decides how long a listener waits
    ("Stop", {"asyncRewake": True, "timeout": WEEK}),
    ("PermissionRequest", {"timeout": WEEK}),
    ("UserPromptSubmit", {"timeout": 10}),
    ("SessionEnd", {"timeout": 5}),
    ("SessionStart", {"asyncRewake": True, "timeout": WEEK}),  # (it listens, like Stop)
)
SLASH = {  # name: (description, argument hint, the command run, what Claude says)
    "away": ("away mode for this session: now, after N minutes of waiting, or off", "[minutes|off]",
             ("away", "$ARGUMENTS"),
             "Repeat the line above in one short sentence (away mode is for this session only). Nothing else."),
    "back": ("back: this session stops posting to Teams", "", ("back",),
             "Say in one short sentence that this session no longer posts to Teams; replies there still arrive."),
}


def command(*args):
    """How Claude Code runs us: the launcher of a checkout, or the installed package (pip/pipx)."""
    argv = procs.bridge(*args, launcher=LAUNCHER)
    return " ".join('"%s"' % a if a in (sys.executable, LAUNCHER) else a for a in argv)


class SettingsError(Exception):
    """settings.json cannot be read: nothing is changed."""


def load(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except ValueError as e:
        raise SettingsError("%s is not valid JSON (%s). Fix it, then run this again; nothing was changed." % (path, e))
    if not isinstance(data, dict):
        raise SettingsError("%s does not hold a JSON object; nothing was changed." % path)
    return data


def save(path, data):
    """Write through a link, keeping the file's mode."""
    real = os.path.realpath(path)
    mode = os.stat(real).st_mode & 0o777 if os.path.exists(real) else None
    write_json(real, data)
    if mode is not None:
        os.chmod(real, mode)


def ours(cmd):
    """One of our hook commands: `... teams-bridge" hook` (a checkout) or `... -m teams_bridge hook` (a package)."""
    return cmd.rstrip().endswith(" hook") and ("teams-bridge" in cmd or "-m teams_bridge" in cmd)


def our_commands(settings):
    return sorted(x.get("command", "") for groups in settings.get("hooks", {}).values()
                  for g in groups for x in g.get("hooks", []) if ours(x.get("command", "")))


def remove_ours(settings):
    hooks = settings.get("hooks", {})
    for ev in list(hooks):
        groups = [dict(g, hooks=[x for x in g.get("hooks", []) if not ours(x.get("command", ""))])
                  for g in hooks[ev]]
        hooks[ev] = [g for g in groups if g["hooks"]]
        if not hooks[ev]:
            del hooks[ev]


def install(settings_path=SETTINGS, commands_dir=COMMANDS):
    """Add (or update) the hooks and the commands. Returns {"before": "none", "same" or "other"
    (hooks of another version or place), "skipped": your own command files left alone, "backup":
    the copy of your settings made now, or None}."""
    settings = load(settings_path)
    before = json.dumps(settings, sort_keys=True)
    old = our_commands(settings)
    backup = None
    if os.path.exists(settings_path) and not old and not os.path.exists(settings_path + ".bak"):
        backup = settings_path + ".bak"
        write_json(backup, settings)  # the settings as they were before the bridge
    remove_ours(settings)
    for ev, extra in HOOKS:
        hook = dict({"type": "command", "command": command("hook")}, **extra)
        settings.setdefault("hooks", {}).setdefault(ev, []).append({"hooks": [hook]})
    if json.dumps(settings, sort_keys=True) != before:
        save(settings_path, settings)
    os.makedirs(commands_dir, exist_ok=True)
    skipped = []
    for name, (description, hint, args, text) in SLASH.items():
        path = os.path.join(commands_dir, name + ".md")
        if os.path.exists(path) and not is_our_file(path):
            skipped.append(path)  # your own /away or /back: leave it alone
            continue
        with open(path, "w", encoding="utf-8") as f:
            f.write("---\ndescription: %s %s\nargument-hint: %s\nallowed-tools: Bash\n---\n!`%s`\n\n%s\n"
                    % (MARK, description, hint, command(*args), text))
    same = old and json.dumps(settings, sort_keys=True) == before
    return {"before": "same" if same else "other" if old else "none", "skipped": skipped, "backup": backup}


def is_our_file(path):
    with open(path, encoding="utf-8") as f:
        return MARK in f.read()


def uninstall(settings_path=SETTINGS, commands_dir=COMMANDS):
    settings = load(settings_path)
    before = json.dumps(settings, sort_keys=True)
    remove_ours(settings)
    if not settings.get("hooks", True):
        del settings["hooks"]
    if json.dumps(settings, sort_keys=True) != before:
        save(settings_path, settings)
    for name in SLASH:
        path = os.path.join(commands_dir, name + ".md")
        if os.path.exists(path) and is_our_file(path):
            os.remove(path)


def installed(settings_path=SETTINGS):
    try:
        return bool(our_commands(load(settings_path)))
    except SettingsError:
        return False


def problems(settings_path=SETTINGS):
    """Why the installed hooks would not run (the Python or the checkout they name is gone), or
    that they come from another place than this one: run install again."""
    try:
        cmds = set(our_commands(load(settings_path)))
    except SettingsError as e:
        return [str(e)]
    found = []
    for cmd in cmds:
        words = [x.strip('"') for x in shlex.split(cmd, posix=os.name != "nt")]  # (Windows: quotes stay)
        files = [x for x in words if "/" in x or os.sep in x or x.endswith("teams-bridge")]
        found += ["missing: %s" % x for x in files if not os.path.exists(x)]
    if cmds and cmds != {command("hook")}:
        found.append("installed from another place or version (%s)" % sorted(cmds)[0])
    return found
