# Claude Code

What is particular to Claude Code. For everything else, see the [README](../README.md) and [usage.md](usage.md).

The bridge connects to Claude Code through its [hooks](https://code.claude.com/docs/en/hooks),
so it works with any login: Claude.ai, Console, Amazon Bedrock, Vertex AI.

## Install

`teams-bridge install` (or the last step of `teams-bridge setup`) does three things:

- It adds the hooks to `~/.claude/settings.json`. Your other settings and hooks are kept, and
  the settings as they were before the bridge are saved as `settings.json.bak`.
- It adds the `/away` and `/back` slash commands to `~/.claude/commands`. If you have your own
  commands of those names, they are kept; type `! teams-bridge away` or `! teams-bridge back` in
  the session instead (`install` prints the full command if `teams-bridge` is not on your PATH).
- It starts the watcher at boot (see [usage.md](usage.md#in-the-channel-and-at-the-terminal)).

Restart running Claude Code sessions so that they load the hooks and the commands. Running
`install` again replaces our hooks and commands and keeps everything else (see [usage.md](usage.md#installing-again-uninstalling-notifications) for
updates, moves and uninstalling). `teams-bridge uninstall` removes our hooks and commands;
`settings.json.bak` stays.

## What Claude Code can wait for

| Claude Code waits for | In Teams you see | You reply |
|---|---|---|
| your next prompt (turn finished) | Claude's last reply | anything: it is your next prompt |
| an answer to a question (`AskUserQuestion`) | the question and numbered options | `2`, `1,3`, or your own words |
| a permission | the command or file | `y`, or `n [reason]` |

A reply from Teams goes into the running session, and Claude answers in the same conversation.
Claude Code shows it in the terminal only as a folded "Stop hook feedback", so
Claude is asked to begin its answer with a line quoting it ("📲 From Teams: …"): when you are
back, the terminal shows what you said from the phone. Only a session that ended is continued
headless (see below). A question or permission waits in Teams next to the terminal dialog, and
whichever answers first wins. A post ends with "reply here to answer" when Claude asked you something. Otherwise it says
that nothing is needed from you.

**The session's name** is in the first line of its posts and in `/sessions`, between the
directory and the key: the name you gave it with `/rename`, else the title Claude Code made for
it (read from the session's transcript, at each turn). A rename shows from the next post on; the
thread stays the same, since replies are found by the key.

`/away` and `/back` typed in a session run `teams-bridge away …` and `teams-bridge back` for that
session, through the slash commands. In its Teams thread, use `/mute` and `/unmute` (see
[usage.md](usage.md)).

## The hooks

| Hook | What it does |
|---|---|
| `Stop` (`asyncRewake`) | runs in the background; posts `last_assistant_message` while the session is away; your reply makes it exit with code 2, which wakes the idle session with your text |
| `PermissionRequest` | questions (`AskUserQuestion`) and permissions; waits next to the terminal dialog and answers with `decision` (`updatedInput.answers` for questions); quits when the transcript shows the dialog was answered at the terminal |
| `UserPromptSubmit` | you typed: older listeners of the session quit, and it counts as `/back` for the session (wake-ups, which Claude Code passes here as `<task-notification>`, don't count) |
| `SessionEnd` | the session's listeners quit, and the watcher takes over its thread |
| `SessionStart` (`asyncRewake`) | on `startup`, `resume` and `clear`: the session runs (again), so the watcher leaves it alone, e.g. when a script resumes it in a terminal after a reboot; like `Stop`, it then listens in the background while the session waits for its first prompt, and your reply wakes it. Not on `compact`, which happens while Claude works |

What the hooks rely on:

- **Its process:** Claude Code tells its hooks its pid (`CLAUDE_PID`). So listeners notice when
  it goes away without a `SessionEnd` (crash, kill), and the watcher notices after a reboot: a pid
  recorded before the machine last started is gone, whoever has that pid now.
- **Headless Claude** (`claude -p`, the Agent SDK) is left alone: nobody waits at a terminal
  there, and a listener in the background would keep `claude -p` from exiting. Headless sessions
  are told apart by `CLAUDE_CODE_ENTRYPOINT` (`sdk-…`; interactive: `cli`).
- **Hooks quit on their own:** Claude Code doesn't stop a waiting `Stop` hook when you type, nor
  a `PermissionRequest` hook when you answer the dialog at the terminal. A turn counter and the
  transcript tell them.
- **The session's commands:** `CLAUDE_CODE_SESSION_ID` names the session that `/away` and `/back`
  run in.

## Continuing an ended session

The watcher continues a Claude Code session with your reply like this:

```sh
cd <its directory> && echo "<a line saying it comes from Teams> <your reply>" |
    <your login shell> -lic 'claude "$@"' claude -p --output-format json --resume <session> \
    --permission-mode <its mode>
```

(with `--allow-dangerously-skip-permissions` added for the mode `bypassPermissions`, which
Claude Code requires for it.)

- **Through your login shell,** so that what it sets up for Claude applies, also at boot. For
  example, a `claude` wrapper function that logs in to Bedrock: `exec claude` would skip the
  function, so the bridge calls `claude` without `exec`. A login shell that is not sh-like (e.g.
  fish) is left out: `claude` is then run directly.
- **JSON output,** so that lines printed by your shell's start-up files don't matter.
- **The prompt on standard input,** not as an argument: on Windows, `claude` is often a `.cmd`
  file, and cmd.exe cuts an argument at its first line break.
- **Same session id** (no `--fork-session`): later, `claude --resume <session>` at a terminal has
  the whole conversation, including what was done from Teams.
- **Permission requests of that run come to Teams:** the watcher sets `TEAMS_BRIDGE_RESUMED` to
  the session, and the hooks of that headless run answer only those.
- **Not announced** when the session ended on purpose at the terminal (`/exit`, `/clear`,
  logout). A reply in its thread still continues it.

## Code

| file | |
|---|---|
| `teams_bridge/claude/__init__.py` | what the bridge needs to know about Claude Code: its program and variables, `claude -p --resume` |
| `teams_bridge/claude/hooks.py` | the hooks, on top of the bridge's listener |
| `teams_bridge/claude/transcript.py` | noticing that a dialog was answered at the terminal |
| `teams_bridge/claude/install.py` | `~/.claude/settings.json` and the `/away`, `/back` commands |

## Trying it against the mock

A real Claude Code session against `tests/mock_teams.py`:

```sh
python3 tests/mock_teams.py 18765 &                          # mock Teams
export TEAMS_BRIDGE_CONFIG=/tmp/tb/cfg TEAMS_BRIDGE_STATE=/tmp/tb/state no_proxy=$no_proxy,127.0.0.1
python3 -c "import sys; sys.path.insert(0, 'tests'); from mock_teams import configure; configure('/tmp/tb/cfg', '/tmp/tb/state', 'http://127.0.0.1:18765')"
python3 -c "from teams_bridge.claude import install; install.install('/tmp/tb/settings.json', '/tmp/tb/commands')"
claude --settings /tmp/tb/settings.json                      # then, from another shell:
# in the session: let a turn finish: it posts at once (see below)
curl -s 127.0.0.1:18765/_threads                             # what was posted
curl -s -X POST 127.0.0.1:18765/_reply -d '{"thread": "cc-XXXXXXXX", "text": "hello"}'
```

`configure` sets `away_after_minutes` to 0 and the poll interval to 0.05 s, for the tests: a
waiting session posts at once.
