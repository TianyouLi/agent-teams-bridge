# agent-teams-bridge

[![test](https://github.com/TianyouLi/agent-teams-bridge/actions/workflows/test.yml/badge.svg)](https://github.com/TianyouLi/agent-teams-bridge/actions/workflows/test.yml)
[![coverage](https://raw.githubusercontent.com/TianyouLi/agent-teams-bridge/badges/coverage.svg?sanitize=true)](https://github.com/TianyouLi/agent-teams-bridge/actions/workflows/test.yml)

**Answer your coding agent from your phone.** When Claude Code finishes a turn, asks a question
or wants a permission while you are away, it posts to Microsoft Teams. You reply there, and the
session goes on as if you had typed at its terminal. You don't need a laptop, VPN or SSH.

![Demo: Claude finishes its turn in the terminal, the answer arrives on the phone, a reply from the phone gets 👀 and reaches Claude, and /sessions lists the sessions with links to their threads](docs/demo.gif)

<sub>An illustration (drawn by `tools/demo_gif.py`), not a screen recording.</sub>

- **Nothing to do before you leave.** A session that has waited 10 minutes for you posts by
  itself. `/away` makes it post at once.
- **One thread per session**, on every machine. Your reply goes to that session only. 👀 on your
  reply shows that it arrived.
- **Questions and permissions** too: reply `2` to pick an option, `y` to allow, `n why` to deny.
- **Nothing is lost.** A session that ended (closed terminal, crash, reboot) is continued
  headless when you reply. A reply that no session can take gets an answer saying so.
- **Easy to run.** Outbound HTTPS only: it works behind a proxy, and nothing has to reach your
  machine. Python 3.8+, standard library only. Linux, macOS, Windows.

Works with **Claude Code** ([details](docs/claude.md)); other agents can be added
([how](docs/internals.md#adding-an-agent)). New in each release: [CHANGELOG.md](CHANGELOG.md).

## Quick start

1. **In Teams, once:** make a private channel for your sessions
   ([how](docs/teams-workflow.md#1-create-a-private-channel)).
2. **On your machine:**

   ```sh
   pipx install git+https://github.com/TianyouLi/agent-teams-bridge
   teams-bridge setup
   ```

   `setup` takes you through the rest:
   - the Microsoft login: open the link and enter the code;
   - the team and channel (picked for you if there is only one);
   - the webhook that makes your phone ring. It shows how to import
     [the ready-made workflow](docs/teams-workflow/workflow.zip) in 4 steps, and checks the link
     you paste with a test card. You can skip it and add it later with `setup --webhook`.
   - Claude Code's hooks and the start at boot;
   - a test message, which waits for your reply from the phone.

   No pipx? Use `git clone https://github.com/TianyouLi/agent-teams-bridge ~/agent-teams-bridge`,
   then `python3 ~/agent-teams-bridge/bin/teams-bridge setup`.
3. **Restart your Claude Code sessions.** That is all.

**More machines:** run `teams-bridge invite` on one that is set up, and
`teams-bridge setup --join CODE` on the new one; it only asks you to log in. The code holds the
webhook link, so pass it only between your own machines.

**Updating:** `pipx upgrade agent-teams-bridge` (or `git pull`), then `teams-bridge install` again. It keeps everything of yours and
tells you whether anything changed; only then do running sessions need a restart.
**Removing:** `teams-bridge uninstall` (`--purge` also removes the configuration and the login).

## Everyday use

| Where | You write | What happens |
|---|---|---|
| leaving | nothing | a session that has waited 10 minutes for you starts posting to its thread |
| session's terminal | `/away` | it posts at once (`/away 30`: after 30 minutes; `/away off`: only after `/away`) |
| session's terminal | `/back`, or anything you type | it stops posting |
| session's thread | your reply | it reaches the session as your next prompt, answer or permission |
| session's thread | `/mute`, `/unmute` | it stops posting there, or posts again |
| a new post in the channel | `/sessions` | every machine lists its sessions, grouped as waiting, working and ended, each a link to its thread |
| a new post in the channel | `/help`, or anything else | the list of what you can write |
| a script | `teams-bridge send TITLE [LINE...]` | a notice in the channel; replies to it reach the session that ran the script |

What you see after a reply:

| You see | It means |
|---|---|
| 👀 on your reply | it arrived and was passed on to the session |
| "▶️ Continuing this session headless" | the session had ended; it goes on in the background and answers in the thread |
| "⚠️ No session gets this reply" | the session ended over 7 days ago, is unknown, or the post names none |
| "⚠️ This session is open, but not listening" | type anything at its terminal, then send the reply again |
| nothing yet | the bridge reads Teams less often when the channel is quiet: give it up to 5 minutes |

All the details, e.g. several machines, reboots, notices from scripts, how often Teams is read,
and every configuration key, are in [docs/usage.md](docs/usage.md).

## Troubleshooting

Start with **`teams-bridge status`**: configuration, login, hooks, away mode, and this machine's
sessions. The log is `~/.cache/agent-teams-bridge/bridge.log`.

| Problem | What to do |
|---|---|
| Posts arrive, but the phone doesn't ring | Without a webhook, the bridge posts as you, and Teams doesn't notify you of your own posts. Set up the workflow (step 1) and give its link to `setup` (or `webhook` in `config.json`). |
| No post when I'm away | The session must have waited 10 minutes, or had `/away`. Was it restarted after `install`? `status` shows its away mode. |
| My reply got no 👀 | Reply in the session's own thread (its posts end with its key, e.g. `cc-0e025f15`). After a quiet hour, the first reply can take up to 5 minutes. Check `status` and the log. |
| "This session is open, but not listening" | Its background listener is gone. Type anything at its terminal; when that turn ends, it listens again. |
| "login expired" in a thread, or in `status` | Run `teams-bridge login` on that machine. |
| `status` says the hooks point to a missing Python or checkout | Run `teams-bridge install` again. |
| `setup` or `login` fails behind a proxy | Set `https_proxy`. Set `no_proxy` too if you use one; Python ignores CIDR entries such as `127.0.0.0/8` in it. |
| Login fails with AADSTS errors | Your tenant may block the default app. Register your own public client and set `client_id` ([Security](#security)). |
| Something else | `teams-bridge test` checks the whole loop. Please open an [issue](https://github.com/TianyouLi/agent-teams-bridge/issues) with the log lines. |

## Security

- **Your account only:** only your own messages are taken, from the account that logged in.
  Others in the channel can't steer your sessions.
- **A reply is a prompt:** it can do what you could do at the terminal. If the agent may run
  commands without asking, so may a reply. Use a channel only you, or people you trust, can post in.
- **Tokens:** the login token and the webhook link are kept with mode 0600 in your home
  directory. The webhook link is a secret: anyone who has it can post to the channel. The default
  app (Microsoft Graph Command Line Tools) often gets more permissions than the bridge needs,
  because your tenant decides what it grants. You can use your own app registration with least
  privilege instead. Set `client_id`; it needs the delegated
  permissions `ChannelMessage.Read.All`, `ChannelMessage.Send`, `Team.ReadBasic.All` and
  `Channel.ReadBasic.All`.

## More

- [docs/usage.md](docs/usage.md): everything about using it, the configuration, known limitations
- [docs/claude.md](docs/claude.md): what is particular to Claude Code
- [docs/teams-workflow.md](docs/teams-workflow.md): the Teams workflow, step by step
- [docs/internals.md](docs/internals.md): how it works, the code, adding an agent, development
- [CHANGELOG.md](CHANGELOG.md): what is new in each release
