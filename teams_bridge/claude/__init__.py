"""Claude Code: what the bridge needs to know about it.

The rest of the bridge does not depend on the agent. An agent is a module like this one, listed in
agents.py: the name of its program, its environment variables, and how to continue one of its
sessions headless. Its hooks (or whatever tells the bridge that a session waits) live next to it:
here hooks.py, with install.py to add them to ~/.claude, and transcript.py.
"""
import json
import os

NAME = "claude"     # in the session state ("agent"), and the name of its program
TITLE = "Claude"    # in posts

# set by Claude Code for its own process tree; a Claude started from the bridge must not inherit them
ENV_VARS = ("CLAUDECODE", "CLAUDE_PID", "CLAUDE_PROJECT_DIR", "CLAUDE_EFFORT", "AI_AGENT",
            "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_SESSION_ATTENDED",
            "CLAUDE_CODE_EXECPATH", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_CHILD_NOTES_DIR",
            "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN")
SESSION_VAR = "CLAUDE_CODE_SESSION_ID"  # the session a command runs in (e.g. the /away command)
ON_PURPOSE = ("clear", "logout", "prompt_input_exit")  # SessionEnd reasons: you ended it at the terminal

RESUMED_TEXT = (
    "Message from the user through Microsoft Teams. The session had ended and is continued headless "
    "(claude -p) because of this message; the user is away from the terminal, e.g. on the phone. Treat it "
    "exactly as if the user had typed it. Your final reply is relayed to Teams, so keep it short.\n\n")


def pid():
    """The pid of the session's Claude Code process (it tells its hooks), or None."""
    value = os.environ.get("CLAUDE_PID", "")
    return int(value) if value.isdigit() else None


def headless():
    """claude -p, the Agent SDK: nobody waits at a terminal."""
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk")


def at_terminal(s):
    """How to continue the session at a terminal."""
    return "cd %s && claude --resume %s" % (s["cwd"] or "~", s["id"])


POSIX_SHELLS = ("sh", "bash", "zsh", "ksh", "dash", "ash", "mksh")


def resume_prompt(text):
    """What a headless run of the session is given, on its standard input: your reply, said to come
    from Teams. (Not as an argument: on Windows, `claude` is often a .cmd file, and cmd.exe cuts an
    argument at its first line break.)"""
    return RESUMED_TEXT + text


def resume_command(c, s, shell):
    """claude -p --resume (the prompt comes on standard input), started the way your terminal
    starts it: through your login shell (shell), so that what it sets up for Claude (a wrapper
    function, its login, PATH) is there, also after a reboot. Without a shell, claude itself."""
    args = ["-p", "--output-format", "json", "--resume", s["id"]]
    if s["mode"]:
        args += ["--permission-mode", s["mode"]]
        if s["mode"] == "bypassPermissions":
            args += ["--allow-dangerously-skip-permissions"]
    if shell and os.path.basename(shell) not in POSIX_SHELLS:
        shell = ""  # e.g. fish: 'claude "$@"' is not its language; run claude itself
    if shell:
        return [shell, "-lic", 'claude "$@"', "claude"] + args
    return [s["program"] or "claude"] + args


def result(out):
    """Claude's answer and whether it is an error, from its JSON output (the shell may print
    other lines first). None if there is none."""
    for line in reversed(out.strip().splitlines()):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and "result" in r:
            return str(r["result"]), bool(r.get("is_error"))
    return None
