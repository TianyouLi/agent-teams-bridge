# Changelog

What changes from one release to the next, for people who use the bridge. The README and
[docs/usage.md](docs/usage.md) describe how it works now; this file says what is new, changed or fixed. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the version numbers follow
[Semantic Versioning](https://semver.org/) (`version` in `pyproject.toml`, and a tag `vX.Y.Z`
for each release).

When you change something people notice, add a line under **Unreleased**: Added, Changed,
Fixed or Removed. A release then turns Unreleased into its version and date.

## [Unreleased]

### Added

- `teams-bridge invite` prints a code, and `teams-bridge setup --join CODE` sets up another
  machine with it: the same team, channel and webhook, and only a login to do.
- `teams-bridge setup --webhook` sets or checks only the webhook.
- Installing with `pipx install git+https://github.com/TianyouLi/agent-teams-bridge`.

### Changed

- `setup` asks less. A team or channel that is the only one is picked for you. It shows how to
  import the workflow, checks the webhook link with a test card, then installs and sends a test
  message (both by default).

## [0.6.0] - 2026-12-11

The first release. It covers everything below.

### Sessions and Teams

- Every session of a coding agent (Claude Code for now) has its own thread in a Teams channel.
  The thread is a post with the session's machine, directory, name and key; posts made in another
  hour of being away start a new post that carries the same key.
- **Away mode**, per session. With `/away`, or after a session has waited 10 minutes for you
  (`away_after_minutes`), its turns, questions and permission requests are posted to its thread.
  `/back` or typing at the terminal stops this. `/mute` and `/unmute` in the thread do the same
  from the phone.
- **Your reply** in the thread reaches the session as if typed at its terminal, whether it waits
  or works (then it gets the reply when it waits again). 👀 on your reply shows that it arrived.
  You can answer a question or a permission request (`y`, `n [reason]`) from the thread,
  alongside the terminal's own dialog.
- **Ended sessions** (terminal closed, crash, kill, reboot) can still be continued for 7 days. A
  reply in their thread runs the agent headless (`claude -p --resume`) in the session's directory
  and permission mode, and its answer is posted to the thread.
- **A session opened again** (startup, resume, clear) listens at once, e.g. one that tmux
  restores after a reboot.
- **Notices from scripts**: `teams-bridge send [--session ID] [--thread NAME] TITLE [LINE...]`
  posts a card through the webhook (lines beginning with PASS green, with FAIL red), e.g. from a boot test run by root. A reply to a notice
  reaches the session it names, and the answer comes in the notice's thread.
- **In the channel**: `/sessions` makes every machine list its sessions, grouped as waiting,
  working and ended, newest first. Each one links to its thread, opened at the newest message.
  Only the 3 newest ended sessions show; a button shows the rest. `/help`, or any other new post,
  gets the list of what you can write.
- **No reply is lost without a word.** A reply that no session can get is answered: the session
  ended too long ago, is unknown, or the notice names none ("⚠️ No session gets this reply"). So
  is a reply to a session that runs but has no listener left ("⚠️ This session is open, but not
  listening": type anything at its terminal, then send the reply again).

### Running on a machine

- `teams-bridge setup` asks for the team, the channel and the webhook, then logs you in
  (`teams-bridge login`, Microsoft's device code). `teams-bridge install` adds the hooks, the
  `/away` and `/back` commands, and starts the watcher at boot. `uninstall` removes all of it, and
  `status` and `test` show where things stand.
- Posts go through a Teams Workflows webhook, which notifies your phone, or through Graph as you
  as a fallback. Teams is read through Microsoft Graph. It is outbound HTTPS only, works behind a
  proxy, and needs Python 3.8+ with nothing but the standard library. It runs on Linux, macOS
  and Windows.
- A Workflows package to import, `docs/teams-workflow/workflow.zip`, and the steps to build the
  flow by hand (`docs/teams-workflow.md`).
- **One read of the channel per machine**, shared by all its sessions. The channel is read every
  8 s while a session is away. Otherwise it is read every 30 s, and less often the longer the
  channel is quiet, up to every 5 minutes (`max_idle_poll_seconds`). When Graph throttles, the
  bridge waits as long as Graph asks.
- **The watcher and the listeners look after each other.** The watcher runs as long as the
  machine has a session. Every listener starts it again if it is gone, and the watcher notices a
  session whose listener is gone. The crontab (Linux: `@reboot`, and every 10 minutes) or a
  LaunchAgent (macOS) starts the watcher at boot and again later. On Windows it starts at login.
- An expired Microsoft login is told in the waiting session's thread, at most twice a day.

[Unreleased]: https://github.com/TianyouLi/agent-teams-bridge/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/TianyouLi/agent-teams-bridge/releases/tag/v0.6.0
