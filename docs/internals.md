# How agent-teams-bridge works

For people who change the bridge or connect another agent. Using it is in the
[README](../README.md) and [usage.md](usage.md).

![How it works: a session's listener posts to its Teams thread once nobody answered for 10 minutes, and your reply from the phone wakes the session](architecture.svg)

An agent's hooks tell the bridge when a session waits for you, and the bridge does the rest.

The overview is above; [architecture-details.svg](architecture-details.svg) has everything on one page: each part, the processes of a machine (who starts whom, how long each lives), and the dependencies (what each part needs, and what happens without it). The details:

- **Listening:** while a session waits, a background process listens to its thread
  (`listener.py`). Your reply is handed to the agent (for Claude Code, it wakes the idle session).
  The listener quits when the session moves on, ends, or its process goes away.
- **Away mode:** each session keeps its own: the newest `/away` or `/back` for it, typed at its
  terminal, or `/mute` or `/unmute` replied in its thread, or the one it gave itself after waiting long enough. Teams
  message ids are server times in ms. Things done at a terminal get a time on the same scale:
  this machine's clock, corrected by the offset measured from Graph's Date headers, and never
  before a message already seen. So a `/back` typed here and a `/away` replied from the phone are
  taken in the order you did them. The wait for "away by itself" counts from the start of the
  wait and from your last `/back`.
- **Turns:** each session counts turns (one more each time it waits, and each time you type), so
  a listener of an older turn quits.
- **One reader per reply:** a reply is handed to exactly one listener (under a lock, by message
  id). A pending question or permission gets it before the end-of-turn listener.
- **Finding new messages:** Teams message ids are creation times in milliseconds, so new messages
  are found by id. Your machine's clock doesn't matter.
- **Posts made as you:** when posting through Graph, the ids of the bridge's own posts are
  recorded, so they are never read as your replies.
- **Ended sessions:** a session whose agent says it ended, or whose process is gone, is taken
  over by the watcher (`watch.py`). It runs the agent's headless resume with your reply.
  The agent's own environment variables are removed from what the watcher starts, so it doesn't
  look like an agent inside an agent.
- **Login scope:** login asks for `.default` (whatever your tenant granted the app), because
  asking for a permission the tenant didn't grant fails the whole login.
- **Never breaking the session:** an error is logged, and the agent carries on as if the bridge
  were not there.

The bridge itself does not depend on the agent: the Teams side, away mode, the watcher of ended
sessions. Each agent is connected by a small module of its own.

## Code layout

By function. Everything particular to an agent is in its own directory, e.g. `teams_bridge/claude/`.

| file | |
|---|---|
| `teams_bridge/config.py` | paths, configuration, file helpers and locks |
| `teams_bridge/graph.py` | HTTP, Microsoft login, Graph calls |
| `teams_bridge/teams.py` | the channel: post, read (shared per machine), your replies and commands, `/sessions` |
| `teams_bridge/sessions.py` | what is remembered per session (shared by its hook processes) |
| `teams_bridge/away.py` | away mode of a session: `/away [N\|off]`, `/back`, `/mute`, `/unmute`, away by itself |
| `teams_bridge/replies.py` | your text → answers (no I/O) |
| `teams_bridge/listener.py` | waiting for you in a session's thread: posting, your replies, away mode |
| `teams_bridge/notice.py` | `teams-bridge send`: notices from your scripts |
| `teams_bridge/watch.py` | the watcher: ended sessions, continued headless; deaf ones; started again by the listeners |
| `teams_bridge/procs.py` | processes: is the agent still running, starting in the background |
| `teams_bridge/autostart.py` | starting the watcher at boot (crontab, LaunchAgent, Startup folder) |
| `teams_bridge/agents.py` | the agents the bridge knows |
| `teams_bridge/cli.py` | the `teams-bridge` command |
| `teams_bridge/claude/` | Claude Code: see [claude.md](claude.md#code) |
| `tools/workflow_package.py` | makes `docs/teams-workflow/workflow.zip` from a Power Automate export, naming no one |
| `tools/demo_gif.py` | draws `docs/demo.gif`, the demo at the top (needs Pillow) |

## Adding an agent

An agent needs two things:

1. **A module describing it**, like `teams_bridge/claude/__init__.py`:
   - `NAME`, the name of its program;
   - `TITLE`, its name in posts;
   - `ENV_VARS`, the environment variables it sets for its own processes;
   - `SESSION_VAR`, the variable naming the session a command runs in;
   - `ON_PURPOSE`, the end reasons that mean you ended the session yourself;
   - `pid()`, the id of its process: give it to `listener.listen(pid=…)` and keep it in the
     session, so that a crash or a reboot is noticed;
   - `resume_command()`, `resume_prompt()` and `result()`, how to continue a session headless
     (the prompt goes to its standard input) and read the answer;
   - `at_terminal()`, how you continue it at a terminal.

   List it in `teams_bridge/agents.py`.
2. **Something that tells the bridge when a session waits**, usually the agent's hooks:
   - When a session waits for you, call `listener.listen()` and hand your reply to the agent.
   - When you type, count a turn and record `/back` (`sessions.set_local`).
   - When it ends, set `ended` and call `watch.ensure()`.

   Add its installation to `teams-bridge install`.

   Thread keys are `cc-` and the start of the session id for every agent so far.

## Development

```sh
python3 -m unittest discover -s tests -v
```

The tests run against `tests/mock_teams.py`, a small in-process stand-in for Graph, the Microsoft
login and a Workflows webhook. They need no network, account or agent. CI runs them on Linux,
macOS and Windows. [claude.md](claude.md#trying-it-against-the-mock) shows how to try a
real Claude Code session against the mock.

Coverage (needs `pip install "coverage>=7.10"`; it counts the processes the tests start too):

```sh
python3 -m coverage run -m unittest discover -s tests && python3 -m coverage combine && python3 -m coverage report
```

CI measures it on Linux, macOS and Windows and adds them up, so code for one system counts once
it runs there. The README's badge is that number on master; the CI run's summary has it per file.

Behind a proxy, add `127.0.0.1` to `no_proxy`: Python ignores CIDR entries such as `127.0.0.0/8`.

What changes for users goes into [CHANGELOG.md](../CHANGELOG.md), under Unreleased.
