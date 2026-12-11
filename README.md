# agent-teams-bridge

[![test](https://github.com/TianyouLi/agent-teams-bridge/actions/workflows/test.yml/badge.svg)](https://github.com/TianyouLi/agent-teams-bridge/actions/workflows/test.yml)
[![coverage](https://raw.githubusercontent.com/TianyouLi/agent-teams-bridge/badges/coverage.svg?sanitize=true)](https://github.com/TianyouLi/agent-teams-bridge/actions/workflows/test.yml)

Answer your coding agent's sessions from Microsoft Teams, e.g. on your phone, without a laptop,
VPN or SSH. A session doesn't sit there waiting for you while you are out.

![Demo: Claude finishes its turn in the terminal, the answer arrives on the phone, a reply from the phone gets 👀 and reaches Claude, and /sessions lists the sessions with links to their threads](docs/demo.gif)

<sub>An illustration, drawn by `tools/demo_gif.py`; not a screen recording.</sub>

![How it works: a session's listener posts to its Teams thread once nobody answered for 10 minutes, and your reply from the phone wakes the session](docs/architecture.svg)

More: [the details](docs/architecture-details.svg) (each part, the processes of a machine, the dependencies). What is new in each release: [CHANGELOG.md](CHANGELOG.md).

The bridge itself does not depend on the agent: the Teams side, away mode, the watcher of ended
sessions. Each agent is connected by a small module of its own.

| Agent | | Documentation |
|---|---|---|
| Claude Code | supported | [docs/claude.md](docs/claude.md) |
| others (e.g. Codex) | can be added | [Adding an agent](#adding-an-agent) |

This page covers what is the same for every agent. [docs/teams-workflow.md](docs/teams-workflow.md)
is the one-time setup in Teams.

Everything is outbound HTTPS polling: nothing has to reach your machine from outside, and it
works behind a proxy. It needs Python 3.8+ and only the standard library. It runs on Linux,
macOS and Windows.

## What you get

Each session listens to its own thread in the background whenever it waits for you. The terminal
stays free, and whichever answers first wins: you at the terminal, or you in Teams.

| The session waits for | In Teams you see | You reply |
|---|---|---|
| your next prompt (turn finished) | the agent's last reply | anything: it is your next prompt |
| an answer to a question | the question and numbered options | `2`, `1,3`, or your own words |
| a permission | the command or file | `y`, or `n [reason]` |

(What an agent can wait for depends on the agent; see its page.)

**Away mode** decides only whether a session *posts*; replies to its earlier posts arrive in any
case. Every session has its own, on every machine: one session being away changes nothing for
the others. A session becomes away by itself once it has waited 10 minutes for you, so you need
no command before you leave. It stays away until you are back and type at its terminal.

At the terminal, the words are about you:

| typed in the session | |
|---|---|
| `/away` | away now: it posts whenever it waits for you |
| `/away N` | it becomes away once it has waited N minutes (instead of 10) |
| `/away off` | it never becomes away by itself; only `/away` does that |
| `/back`, or typing anything | back: it stops posting |

In Teams, where you are away anyway, they are about the posts:

| replied in the session's thread | |
|---|---|
| `/mute` | it stops posting here, also after a long wait; your replies still reach it |
| `/unmute` | it posts again, at once (and later after the usual wait) |

`/away` or `/back` replied in a thread changes nothing, and is not passed on to the session
either: you get a hint to use `/mute` or `/unmute`. `teams-bridge away default N|off` changes
the 10 minutes for the sessions of the machine that have no `/away N`, `/away off` or `/mute` of
their own (`away_after_minutes` in the configuration).
What changes in a session's thread is told there: `/mute` and `/unmute` are confirmed, a session
that starts posting posts what it is waiting for, with a line saying that it is away and that your
replies reach it on that machine as if typed at its terminal, and one that stops posting (also because you
typed at its terminal) says so the next time it waits. `/away N`, `/away off` and
`away default` are confirmed at the terminal only.

## Install

1. **Teams, once:** a private channel, and a Workflows webhook so that your phone is notified.
   [docs/teams-workflow.md](docs/teams-workflow.md) shows how, step by step, with screenshots.
   The workflow is also ready to import into Power Automate,
   [docs/teams-workflow/workflow.zip](docs/teams-workflow/workflow.zip): then you only pick your
   Teams connection, team and channel.
2. **The bridge, on each machine:**

   ```sh
   git clone https://github.com/TianyouLi/agent-teams-bridge.git ~/agent-teams-bridge
   python3 ~/agent-teams-bridge/bin/teams-bridge setup
   ```

   `setup` takes you through the Microsoft login (device code: open the link, enter the code),
   the choice of team and channel, and the webhook link. Press Enter to skip the link; the
   bridge then posts as you, without notifications. At the end it offers `teams-bridge install`,
   which connects your agent (see its page) and starts the watcher at boot.
3. **Check the whole loop:**

   ```sh
   python3 ~/agent-teams-bridge/bin/teams-bridge test    # posts a message and waits for your reply
   ```

You can also install it as a package with `pipx install ~/agent-teams-bridge`. That gives you a
`teams-bridge` command.

**Installing again** is always safe, and is how you update. Run `teams-bridge install` after a
`git pull`, after moving the checkout, after changing between the checkout and the package, or
after a new Python. Our hooks, commands and boot entry are replaced, and everything else of yours
is kept. It tells you whether anything changed; only then do running sessions need a restart.
`teams-bridge status` says when the installed hooks point to a Python or checkout that is gone.
Nothing is written that could not be read first: a `settings.json` with a syntax error, or a
crontab that `crontab -l` cannot show, is left alone with a message. A `settings.json` that is a
link (e.g. into your dotfiles) stays a link, with its mode.

**Uninstalling:** `teams-bridge uninstall` removes the hooks, the commands and the boot entry.
Listeners and the watcher that still run stop at their next read of Teams, within a minute. Your
configuration and login stay, so `install` turns it all on again.
`teams-bridge uninstall --purge` also removes them (`~/.config/agent-teams-bridge` and
`~/.cache/agent-teams-bridge`).

**Phone notifications:** the bridge reads replies as you, through Microsoft Graph. Teams doesn't
notify you about your own posts, so posts made as you arrive silently. Posts from a Teams
Workflows webhook do notify you. The workflow replies to the session's current post, found by
the key and hour in the `thread` field, or starts a new post when the field is empty. Give the link to `setup`, or put it in
`config.json` as `webhook`.

## Use

| | |
|---|---|
| leave: nothing to do | a session that waits 10 minutes for you posts to its thread |
| `/away` in a session before you leave | that session posts at once |
| `/back` or typing in the session, `/mute` in its thread | that session stops posting |
| `/sessions` as a new post in the channel | each machine with a waiting or ended session replies with its sessions (directory, name, key), grouped as waiting, working and ended, newest first. Each links to its thread: tap it and reply there. Only the 3 newest ended sessions show; a button shows the rest |
| `/help` as a new post, or a new post of anything else | a reply listing what you can write in the channel (no session gets a new post); `/help` in a session's thread too |
| a reply in a session's thread | 👀 on your reply: it arrived and is passed on to the session |
| a reply in the thread of a session that ended | the session goes on headless and answers in the thread |
| `teams-bridge status` | configuration, login, away mode, this machine's sessions |

- **A new post when you are away:** when a session becomes away (you left, or typed `/away`), it
  starts a new post in the channel, so that your phone notifies you; while it stays away (also
  past the hour), its posts are replies to that post. At most one new post an hour per session:
  back and away again within the same hour, it goes on in that hour's post. The post is named
  `AGENT HOST · DIRECTORY · KEY-HOUR`, e.g. `claude myhost · myproject · cc-0e025f15-1207-15`
  (Dec 7, 15:00 to 15:59). `/unmute` in a thread stays in that thread.
- **Several sessions:** a reply only reaches the session whose key its post carries in its first
  line, in any of the session's posts among the channel's 50 newest, and in its current post
  however old, or in a notice of a script it started. A reply anywhere else reaches no session,
  and gets an answer saying so (see [Where your reply goes](#where-your-reply-goes)).
- **Several machines:** use the same channel everywhere. On each machine, copy
  `~/.config/agent-teams-bridge/config.json` to the same place, then run `teams-bridge login`
  and `teams-bridge install`. The machines know nothing of each other: each runs on its own, and
  the channel is all they share. That is why `/sessions` is a channel post, answered by each
  machine that reads the channel at the time: one with a session waiting for you, or with an
  ended session it looks after (a machine where nothing waits reads nothing). A `/sessions`
  older than an hour is not answered any more.
- **A session that ended** (terminal closed, crash, kill, reboot) is not lost. One watcher per
  machine (`teams-bridge watch`) takes over its thread for 7 days, and the threads of the notices
  its scripts sent (also when it never posted itself). The hooks start it in the
  background, and `install` also starts it at boot. If the session was away and did not end on
  purpose, its thread says "⚠️ This session ended". Your reply there continues the session
  headless, in its directory and permission mode, and the answer is posted to the thread. Later,
  at a terminal, the session has the whole conversation. If you resume it at a terminal, the
  watcher leaves it alone. How a session is continued depends on its agent (for Claude Code,
  `claude -p --resume`).
- **At boot**, `install` starts the watcher under your own user, with no administrator needed:
  lines in your crontab (Linux: `@reboot`, and every 10 minutes), a LaunchAgent (macOS: at login,
  and every 10 minutes), or a command in the Startup folder (Windows, at login). `uninstall`
  removes it. A watcher started while one runs, or with nothing to do, stops at once. It starts the agent through your login shell
  (`<your shell> -lic '<agent> …'`, the shell of your account), the way your terminal does. So
  whatever your shell sets up for the agent applies there too, such as a wrapper function, its
  login or PATH. A shell that is not sh-like (e.g. fish), and `"shell": "none"`, run the agent's
  program directly.
- **Ending the wait:** a listener quits when the session moves on, ends, or its process goes away,
  and after `teams-bridge uninstall`.
- **The watcher and the listeners look after each other:** the watcher runs as long as the
  machine has a session (one that ended less than 7 days ago, or one that runs). For a running
  session it only checks its state on the machine, and reads nothing from Teams. Every listener
  starts the watcher again when it is gone. The watcher notices a running session whose listener
  is gone, and tells your reply so. If both were killed at once, the crontab or LaunchAgent
  starts the watcher again within 10 minutes (not on Windows).
- **Expired login:** Microsoft logins expire, e.g. after 90 days without use. Then Teams can't be
  read. With a webhook set up, a waiting session still says so in its thread, at most twice a
  day: run `teams-bridge login` on that machine.
- **Notices from your scripts:** `teams-bridge send [--session ID] [--thread NAME]
  [--status good|attention|accent] [--big] [--report] TITLE [LINE...]` posts a card through the
  webhook, e.g. when an unattended test run finishes. A notice comes from the session that
  started the script: `--session` names it (its id or key; run in a session, it is that
  session's own), and the card's first line ends with its key, `[NAME / cc-0e025f15]`. Without
  one it is still posted, with a warning. Your
  replies to a notice reach that session as replies in its own thread do: a session that is
  still running gets them, one that ended (e.g. the machine rebooted) is continued headless by
  the watcher, and the answer comes back in the notice's thread. A reply that no session will
  take (a notice that names none, a session unknown on its machine or ended too long ago) gets
  an answer saying so, once, from the machine the post names. The same `--thread NAME`
  replies to the newest post beginning `[NAME / KEY]` (`build` does not find `[nightly-build /
  KEY]`), or starts one; a session's KEY-HOUR, e.g. `cc-0e025f15-1207-15`, goes to that session's
  post. Lines beginning with PASS are green, with FAIL red. It needs no login and writes no
  file; it tries 3 times, 10 s apart, and exits 1 if it could not post. For root, e.g. at boot,
  give it a configuration of its own, a `config.json` holding only `{"webhook": "…"}` (mode
  0600) in `TEAMS_BRIDGE_CONFIG`, and the session's id with `--session` (sudo does not pass on
  `CLAUDE_CODE_SESSION_ID`).
- **Load:** the sessions of one machine share a single read of the channel. That is one read
  every 8 s while a session is away, however many sessions there are. Otherwise it is every 30 s
  at first, and slower the longer nothing is new in the channel (a quarter of the quiet time, at
  most every 5 minutes). Any new post or reply makes it quick again, and so does a session
  becoming away. So after a long quiet stretch, the first reply may take up to 5 minutes to be
  seen; the ones after it come quickly.
  When Graph throttles, the bridge waits as long as Graph asks (at most 5 minutes).

### Where your reply goes

Whatever state the session is in, a reply in its thread, or in a notice of a script it started
(`teams-bridge send`), is never silently lost:

| The session | What happens to your reply | What you see in Teams |
|---|---|---|
| waits for you (its turn ended, or it asks something) | it gets the reply at once, as if typed at its terminal (where it shows as "Stop hook feedback") | 👀 on your reply; its answer, if it is away |
| is working | it gets the reply as soon as it waits again; several replies come as one message | 👀 then; its answer, if it is away |
| was opened again in a terminal, e.g. by a script after a reboot | it gets the reply at once, while it waits for its first prompt | 👀; its answer, if it is away |
| runs and waits, but its listener is gone (killed, or it waited 7 days) | it can't get the reply | "⚠️ This session is open, but not listening": type anything at its terminal, then send the reply again |
| ended (terminal closed, crash, kill, reboot) less than 7 days ago | the watcher continues it headless (`claude -p --resume`), in its directory and permission mode | 👀 on your reply, "▶️ Continuing this session headless", then its answer |
| ended longer ago, or is unknown on its machine (its state was removed) | nothing runs | "⚠️ No session gets this reply" (for one that ended: how to continue it at a terminal) |
| none: the post names no session (e.g. a notice sent without `--session`) | nothing runs | "⚠️ No session gets this reply" |
| none: you wrote a new post in the channel, not a reply | nothing runs | "ℹ️ teams-bridge: what you can write here", the list of what works |

- **The answer comes where you asked:** a reply in a notice's thread is answered there; once you
  reply in the session's own thread again, its posts go back there.
- **A session's answers come to Teams while it is away** (after `/away`, or once it waited 10
  minutes for you; see above), as all its posts do. Your reply reaches it in any case, away or
  not; to get its answers on the phone, use `/away` before you leave, or `/unmute` in its thread.
- **Old replies don't come back:** each session takes only what is newer than what it already
  had. A session that never read Teams (it never waited while away, e.g. it only started a
  script) takes only what you wrote after it last ran.
- **Answers of the bridge itself** come once, for what is less than an hour old. "No session
  gets this reply" comes from the machine the post names (its host is in a session's post, and
  in a notice); the list for a new post from the first machine that sees it. A machine reads the
  channel while one of its sessions waits, or for a session that ended or is deaf (its watcher).
- **Rebooting a machine:** its watcher starts at boot; its first reads may fail until the network
  is up, and are tried again. A session that is not opened again counts as ended, and the watcher
  continues it when you reply. A session opened again in a terminal (e.g. restored by tmux) runs
  again, and the watcher leaves it alone; if you replied before it was opened, the watcher may have
  continued it headless first, and the terminal then shows that part of the conversation too.
- **How long:** a waiting session listens for 7 days (`max_wait_seconds`); the watcher continues
  an ended one for 7 days after it last ran.

## Configuration

`~/.config/agent-teams-bridge/config.json`. `setup` fills in the first three keys.

| key | default | |
|---|---|---|
| `team`, `channel` | | where the threads go |
| `webhook` | `""` | Workflows webhook for posting; Graph (as you) when empty or failing |
| `away_after_minutes` | `10` | a session that waited this long becomes away; `"off"`: only `/away` |
| `poll_seconds` | `8` | how often the channel is read while a session is away (once per machine) |
| `idle_poll_seconds` | `30` | ... and otherwise, to notice `/away` and late replies |
| `max_idle_poll_seconds` | `300` | ... slower and slower while the channel is quiet, up to this; `0`: always `idle_poll_seconds` |
| `max_wait_seconds` | `604800` | 7 days: how long a session listens for a reply, the watcher looks after an ended session, and a headless run may take |
| `max_post_chars` | `3500` | longer replies are cut, the rest stays in the terminal |
| `shell` | `""` (your login shell) | how an ended session is continued; `"none"`: run the agent itself |
| `client_id`, `tenant` | Microsoft Graph Command Line Tools, `organizations` | for your own app registration |
| `graph`, `login` | Microsoft's | other endpoints (the tests point them to the mock) |

The login token, the session state and a log (`bridge.log`) are in
`~/.cache/agent-teams-bridge/` (also: the last read of the channel, the clock offset, the
`/sessions` posts answered, the watcher's pid, when the login alert was last posted, and the
`uninstalled` mark). `TEAMS_BRIDGE_CONFIG` and `TEAMS_BRIDGE_STATE` move these
directories.

## Security

- **Your account only:** only messages from the account that logged in are accepted, replies as
  well as `/mute` and `/unmute`. Other members of the channel can't steer your sessions.
- **Treat replies as your prompts:** a reply has the power of a prompt you type yourself. If the
  agent may run commands without asking, so may a reply. Use a channel only you (or people you
  trust) can post in.
- **Token permissions:** the default public client often gets many more delegated Graph
  permissions than the bridge needs, because your tenant decides what is granted. The token is
  stored with mode 0600, but anything running as you can read it. For a least-privilege setup,
  register your own public-client app and set `client_id`. It needs only the delegated
  permissions `ChannelMessage.Read.All` and `ChannelMessage.Send`, plus `Team.ReadBasic.All` and
  `Channel.ReadBasic.All` so that `setup` can list your teams and channels.
- **The webhook URL is a secret:** anyone with it can post to the channel. It is kept in
  `config.json` (mode 0600).

## How it works

An agent's hooks tell the bridge when a session waits for you, and the bridge does the rest.

The [overview](docs/architecture.svg) is at the top of this page; [docs/architecture-details.svg](docs/architecture-details.svg) has everything on one page: each part, the processes of a machine (who starts whom, how long each lives), and the dependencies (what each part needs, and what happens without it). The details:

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

### Code layout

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
| `teams_bridge/claude/` | Claude Code: see [docs/claude.md](docs/claude.md#code) |
| `tools/workflow_package.py` | makes `docs/teams-workflow/workflow.zip` from a Power Automate export, naming no one |
| `tools/demo_gif.py` | draws `docs/demo.gif`, the demo at the top (needs Pillow) |

### Adding an agent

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

## Known limitations

- **A long tool you allow at the terminal:** the bridge sees that a permission was answered at the
  terminal when the tool's result is in the transcript. If the tool runs longer than the away
  delay (10 minutes), the request is also posted to Teams; ignore it there.
- **Windows Fast Startup:** a session counts as ended when its process is gone, or when its
  process id was recorded before the machine last started (another program may have that id now).
  Shutting down with Fast Startup is a hibernation, so the start time stays; a session whose id
  another program got then looks alive until that program ends. A restart is not affected.
- **A headless run that hangs** keeps the session busy for up to `max_wait_seconds`; replies to it
  wait until then.
- **One machine per state directory:** `~/.cache/agent-teams-bridge` must not be shared between
  machines (e.g. a home directory on NFS): process ids and locks are those of one machine. Set
  `TEAMS_BRIDGE_STATE` to a local directory there.

## Development

```sh
python3 -m unittest discover -s tests -v
```

The tests run against `tests/mock_teams.py`, a small in-process stand-in for Graph, the Microsoft
login and a Workflows webhook. They need no network, account or agent. CI runs them on Linux,
macOS and Windows. [docs/claude.md](docs/claude.md#trying-it-against-the-mock) shows how to try a
real Claude Code session against the mock.

Coverage (needs `pip install "coverage>=7.10"`; it counts the processes the tests start too):

```sh
python3 -m coverage run -m unittest discover -s tests && python3 -m coverage combine && python3 -m coverage report
```

CI measures it on Linux, macOS and Windows and adds them up, so code for one system counts once
it runs there. The badge above is that number on master; the CI run's summary has it per file.

Behind a proxy, add `127.0.0.1` to `no_proxy`: Python ignores CIDR entries such as `127.0.0.0/8`.
