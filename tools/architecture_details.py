"""Draws docs/architecture-details.svg, everything on one page: python3 tools/architecture_details.py"""
from svgkit import arrow, box, card, label, num, save, start, text

W, H = 1500, 2010
start(W, H)
text(20, 34, "agent-teams-bridge: in detail", 22, "bold")
text(420, 34, "Everything is outbound HTTPS polling from your machine: nothing has to reach it from outside, and it works behind a proxy.", 12, color="#555")

# ---------------- machine
box(20, 56, 900, 1035, "#f6f8fa", "#57606a", 14, sw=2)
text(36, 80, "Your machine", 15, "bold")
text(150, 80, "(each machine runs its own bridge and knows nothing of the others; the channel is all they share)", 11.5, color="#555")

# Claude Code sessions
box(52, 102, 430, 268, "#ffffff", "#b6bcc4", 10)          # a second session behind
box(40, 94, 430, 268, "#fff8e6", "#d4a72c", 10, sw=2)
text(54, 116, "Claude Code session (terminal)", 14, "bold")
text(54, 133, "several per machine, each with its own Teams thread and away mode", 11, color="#6e5a14")
hooks = [("Stop", "asyncRewake, 7-day timeout: runs in the background, the terminal stays free"),
         ("PermissionRequest", "AskUserQuestion and permissions, next to the terminal dialog"),
         ("UserPromptSubmit", "you typed: that is /back for this session, the turn moves on"),
         ("SessionEnd", "the session's listeners quit; the watcher takes over"),
         ("SessionStart", "open again (e.g. after a reboot): not the watcher's; listens like Stop")]
for i, (h, d) in enumerate(hooks):
    y = 144 + i * 38
    box(54, y, 402, 34, "#ffffff", "#d4a72c", 6)
    text(64, y + 14, "hook: " + h, 12, "bold", "#6e5a14")
    text(64, y + 28, d, 10.5, color="#444")
text(54, 342, "teams_bridge/claude/  — the agent adapter: hooks, transcript, install, claude -p --resume", 10.5, color="#6e5a14", italic=True)

# right side of the machine: you at the terminal
card(500, 94, 400, 120, "You at the terminal", [
    "/away: away now · /away N: after N minutes of waiting",
    "/away off: never by itself · /back (or just type): back",
    "teams-bridge status · setup · login · install · uninstall · test · away default N"], fill="#ffffff", stroke="#b6bcc4", width=66)
card(500, 230, 400, 132, "Headless Claude (claude -p, Agent SDK)", [
    "Left alone by the hooks: nobody waits at a terminal there (CLAUDE_CODE_ENTRYPOINT=sdk-…).",
    "Exception: the watcher's own runs (TEAMS_BRIDGE_RESUMED=<session>) still bring their permission requests to Teams."],
    fill="#ffffff", stroke="#b6bcc4", width=72)

# core
box(40, 412, 868, 600, "#eef4ff", "#1f6feb", 12, sw=2)
text(54, 434, "Bridge core — teams_bridge/  (does not depend on the agent)", 14, "bold", "#0b3d91")
card(56, 450, 270, 196, "listener.py", [
    "One per waiting session, in the background.",
    "Posts what the session waits for — only while it is away.",
    "Hands your reply to exactly one listener (session lock, by message id); a pending question or permission gets it first.",
    "Quits when: the turn moves on · the session ends · Claude's pid is gone · the dialog was answered at the terminal · 7 days · uninstall."],
    fill="#ffffff", stroke="#1f6feb", width=44)
card(340, 450, 268, 196, "away.py — per session", [
    "back ──▶ away:  waited 10 min (away_after_minutes) · /away · /unmute",
    "away ──▶ back:  typing · /back · /mute (mute: also no 10-minute rule)",
    "What changes in the thread is told there.",
    "Terminal and Teams times are put on one scale: Teams message ids are server times (ms); the machine's clock is corrected from Graph's Date headers."],
    fill="#ffffff", stroke="#1f6feb", width=44)
card(622, 450, 272, 196, "teams.py · graph.py", [
    "Reads the channel's 50 newest posts with replies — once per machine for all sessions (channel.json cache + lock): every 8 s while a session is away, else 30 s; waits out throttling (429).",
    "Posts through the webhook; falls back to Graph (as you).",
    "Only your own account's messages count.",
    "Login: device code, refresh token; scope .default."],
    fill="#ffffff", stroke="#1f6feb", width=45)
card(56, 660, 270, 178, "sessions/<id>.json", [
    "Per session, under a lock shared by its hook processes:",
    "turn · last handled message id · current post (root, hour) · away state + delay · announced state · pending request · pid + when · cwd · permission mode · ended + reason."],
    fill="#ffffff", stroke="#1f6feb", width=44)
card(340, 660, 268, 178, "watch.py — the watcher", [
    "One per machine; exits when nothing is left to watch.",
    "Ended sessions with a thread (7 days after their last activity): says “⚠️ This session ended” if it was away; your reply ▶ claude -p --resume in its directory and permission mode, through your login shell; posts the answer."],
    fill="#ffffff", stroke="#1f6feb", width=44)
card(622, 660, 272, 178, "autostart.py", [
    "install adds a boot entry, as you, no admin:",
    "@reboot crontab line (Linux) · LaunchAgent (macOS) · Startup folder (Windows).",
    "It starts the watcher, for sessions that ended with the reboot."],
    fill="#ffffff", stroke="#1f6feb", width=45)
box(56, 852, 838, 74, "#ffffff", "#1f6feb", 8, dash=True)
text(68, 872, "Files", 12.5, "bold", "#0b3d91")
text(68, 890, ["~/.config/agent-teams-bridge/config.json — team, channel, webhook link (a secret), away_after_minutes, poll intervals; mode 0600",
               "~/.cache/agent-teams-bridge/ — token.json (0600), sessions/, channel.json, clock.json, answered.json, watch.json, bridge.log"], 11, color="#333", lh=16)
text(56, 952, "Other agents (e.g. Codex): a module like claude/__init__.py (program, environment, headless resume) + hooks that call listener.listen(); listed in agents.py.", 11, color="#0b3d91", italic=True)
text(56, 972, "Errors are logged and never break the session: the agent carries on as if the bridge were not there.", 11, color="#0b3d91", italic=True)

# ---------------- Microsoft 365
box(960, 56, 300, 600, "#f3f0ff", "#8250df", 14, sw=2)
text(976, 80, "Microsoft 365", 15, "bold", "#4b2a99")
card(976, 96, 268, 118, "Microsoft Graph", [
    "GET …/channels/{id}/messages?$top=50&$expand=replies",
    "POST a reply as you (fallback: arrives without a notification)"], fill="#ffffff", stroke="#8250df", width=44)
card(976, 236, 268, 148, "Workflows webhook", [
    "POST {\"thread\": \"cc-1234abcd-1207-15]\", card}",
    "Finds the recent post with that key and hour and replies to it; empty: a new post.",
    "Posts as Flow bot, so your phone is notified.  (docs/teams-workflow.md)"], fill="#ffffff", stroke="#8250df", width=44)
card(976, 410, 268, 230, "Private channel", [
    "A post when a session goes away (≤ 1 an hour):",
    "[claude myhost · myproject · cc-1234abcd-1207-15]",
    "🤖 Claude finished its turn …",
    "❓ Claude asks … / 🔐 Allow Bash?",
    "🔕 stopped posting · ⚠️ ended",
    "",
    "/sessions as a new post: each machine with a waiting or ended session replies."], fill="#ffffff", stroke="#8250df", width=44)

# ---------------- phone
box(1290, 300, 190, 300, "#effaf1", "#2da44e", 14, sw=2)
text(1304, 324, "You, on the phone", 14, "bold", "#116329")
text(1304, 346, ["Reply in a session's thread:",
                 "• anything: the next prompt",
                 "• 2 · 1,3 · words: answers",
                 "• y · n reason: permission",
                 "• /mute · /unmute",
                 "",
                 "New post in the channel:",
                 "• /sessions",
                 "",
                 "In a thread of an ended",
                 "session: your reply",
                 "continues it headless."], 11, color="#1a4d2e", lh=17)

# ---------------- arrows (the main loop)
B, R, G, P = "#1f6feb", "#cf222e", "#2da44e", "#8250df"
arrow([(110, 322), (110, 450)], B)                                # 1 Stop -> listener
label(124, 392, "1", ["Stop starts a listener"], 40)
arrow([(300, 450), (300, 322)], G)                                # 5 wake
label(314, 392, "5", ["your reply wakes it"], 44, G)
arrow([(894, 490), (930, 490), (930, 160), (976, 160)], P)        # 2 read via Graph
label(930, 420, "2", [], 10, P)
arrow([(894, 580), (945, 580), (945, 300), (976, 300)], R)        # 3 post via webhook
label(945, 540, "3", [], 10, R)
arrow([(1110, 384), (1110, 410)], R)                              # webhook -> channel
arrow([(1244, 470), (1290, 470)], G, both=True)                   # channel <-> phone
label(1266, 452, "4", [], 10, G)
arrow([(1244, 440), (1252, 440), (1252, 150), (1244, 150)], P, dash=True)  # channel read by graph
arrow([(456, 253), (482, 253), (482, 450)], "#444")               # UserPromptSubmit -> away
arrow([(456, 297), (490, 297), (490, 404), (615, 404), (615, 730), (608, 730)], "#444", dash=True)  # SessionEnd -> watcher
arrow([(622, 790), (608, 790)], "#444")                           # autostart -> watcher

# ---------------- legend of the numbers
box(960, 676, 520, 415, "#ffffff", "#d0d7de", 12)
text(976, 700, "The main loop", 14, "bold")
steps = [
    ("1", B, "The turn ends. The Stop hook (asyncRewake) starts a listener in the background; the terminal stays free, and whichever answers first wins: you at the terminal, or you in Teams."),
    ("2", P, "The listener reads the channel through Graph (one shared read per machine). It sees the session's thread by its key cc-…, your commands there, and your replies."),
    ("3", R, "While the session is away (it waited 10 minutes, or /away), it posts what it waits for: Claude's last reply, a question, or a permission — through the webhook."),
    ("4", G, "Teams notifies your phone; you reply in the thread."),
    ("5", G, "The next read finds your reply; the listener exits with code 2 and your text on stderr, which wakes the idle session with it (for a question or permission: the hook's decision)."),
]
y = 722
for n, col, t in steps:
    num(990, y + 1, n, col)
    y = text(1010, y + 5, t, 11.5, width=70, color="#333") + 6
text(976, y + 8, "Also", 12.5, "bold")
y = text(976, y + 26, [
    "• Typing at the terminal (UserPromptSubmit) is /back for that session: it stops posting and says so.",
    "• When a session ends or its Claude process is gone, the watcher takes over its thread (dashed).",
    "• Several sessions: each listener only takes replies in its own thread."], 11.5, width=82, color="#333", lh=16)


# ---------------- processes
Y0 = 1130
box(20, Y0, 1460, 490, "#fbfbfb", "#57606a", 14, sw=2)
text(36, Y0 + 26, "Processes on one machine: who starts whom, and how long each lives", 15, "bold")
text(560, Y0 + 26, "No daemon, no sockets, no IPC: short-lived processes that sleep between reads and meet only in files, under locks.", 11.5, color="#555")
def proc(x, y, w, h, title, sub, fill, stroke, life=None):
    box(x, y, w, h, fill, stroke, 7)
    text(x + 8, y + 16, title, 11.5, "bold", "#222")
    yy = text(x + 8, y + 31, sub, 10.5, color="#444", width=int(w / 5.6))
    if life:
        text(x + w - 8, y + 16, life, 10.5, "bold", "#9a6700", anchor="end")
def life_tag(x, y, t):
    text(x, y, t, 10.5, "bold", "#9a6700")

# session 1
SX = 40
box(SX, Y0 + 44, 520, 300, "#fff8e6", "#d4a72c", 10)
text(SX + 12, Y0 + 64, "Terminal 1 ▸ claude   (interactive; its pid = CLAUDE_PID)", 12.5, "bold", "#6e5a14")
text(SX + 12, Y0 + 80, "Claude Code runs every hook as a child: sh -c '… teams-bridge hook' ▸ python3", 10.5, color="#6e5a14")
hy = Y0 + 92
proc(SX + 14, hy, 492, 56, "hook Stop  (asyncRewake) = the end-of-turn listener",
     "runs in the background while the session is idle; posts while away, polls the thread; exit 2 + your text wakes the session",
     "#ffffff", "#1f6feb", "≤ 7 days")
proc(SX + 14, hy + 62, 492, 56, "hook PermissionRequest = the dialog listener",
     "while a question or permission dialog is open (Claude waits for it next to the terminal dialog); prints the decision",
     "#ffffff", "#1f6feb", "≤ 7 days")
proc(SX + 14, hy + 124, 240, 48, "hook UserPromptSubmit", "turn + 1, /back; then exits", "#ffffff", "#d4a72c", "≤ 10 s")
proc(SX + 266, hy + 124, 240, 48, "hook SessionEnd", "ended + reason; starts the watcher", "#ffffff", "#d4a72c", "≤ 5 s")
text(SX + 14, hy + 196, ["A listener quits by itself when: its turn is over (turn counter), the session ended, its parent",
                         "changed or CLAUDE_PID is gone (crash, kill: then it starts the watcher), the dialog was answered",
                         "at the terminal (transcript), 7 days passed, or after uninstall."], 10.5, color="#333", lh=14)
# session 2
box(SX, Y0 + 356, 520, 62, "#fff8e6", "#d4a72c", 10, dash=True)
text(SX + 12, Y0 + 376, "Terminal 2 ▸ claude …   Terminal 3 ▸ claude …", 12.5, "bold", "#6e5a14")
text(SX + 12, Y0 + 394, "Each session has the same hook processes of its own, its own sessions/<id>.json and its own thread.",
     10.5, color="#6e5a14")
text(SX + 12, Y0 + 408, "Sessions never talk to each other.", 10.5, color="#6e5a14")
text(SX, Y0 + 446, ["Headless claude -p / Agent SDK started by you: hooks return at once (no processes stay)."],
     10.5, color="#555", italic=True)

# files in the middle
FX = 590
box(FX, Y0 + 44, 300, 374, "#eef4ff", "#1f6feb", 10, dash=True)
text(FX + 12, Y0 + 64, "Shared files (~/.cache/agent-teams-bridge)", 12, "bold", "#0b3d91")
files = [("sessions/<id>.json + .lock", "one per session: turn, away, pending dialog, pid … every hook of the session reads and writes it under its lock"),
         ("channel.json + .lock", "the latest read of the channel: whoever finds it older than the poll interval reads Graph; everyone else uses it. One read per machine, however many listeners"),
         ("answered.json + .lock", "/sessions posts this machine answered (a reply goes to one listener: sessions/<id>.json)"),
         ("watch.json + .lock", "the watcher's pid: at most one watcher per machine"),
         ("token.json · clock.json", "login (refreshed under a lock) · server clock offset")]
yy = Y0 + 84
for t, d in files:
    text(FX + 12, yy, t, 11, "bold", "#0b3d91")
    yy = text(FX + 12, yy + 14, d, 10.5, color="#333", width=50) + 8

# watcher
WX = 920
box(WX, Y0 + 44, 540, 374, "#f3f0ff", "#8250df", 10)
text(WX + 12, Y0 + 64, "teams-bridge watch  (the watcher: 0 or 1 per machine)", 12.5, "bold", "#4b2a99")
text(WX + 12, Y0 + 80, ["Detached: own process session, no terminal, survives the hook and the session that started it."],
     10.5, color="#4b2a99")
text(WX + 12, Y0 + 100, "Started by (whoever first sees an ended session; watch.json keeps it to one):", 11, "bold", "#333")
text(WX + 22, Y0 + 116, ["• the SessionEnd hook   • a listener whose claude died   • a Stop hook (another session crashed)",
                         "• at boot: @reboot crontab line / LaunchAgent / Startup folder"], 10.5, color="#333", lh=14)
text(WX + 12, Y0 + 156, "Loop: every 8 s or 30 s, reads the channel (same cache), looks at the threads of ended sessions;", 10.5, color="#333")
text(WX + 12, Y0 + 170, "exits when none is left (7 days after a session's last activity) or after uninstall.", 10.5, color="#333")
proc(WX + 14, Y0 + 186, 512, 50, "one thread per reply being handled  (the watcher's only threads)",
     "posts “▶️ Continuing …”, waits for the child below, posts its answer; the main loop keeps polling", "#ffffff", "#8250df")
proc(WX + 34, Y0 + 244, 492, 50, "login shell -lic 'claude …' ▸ claude -p --resume <id> -- <your reply>",
     "headless, in the session's directory and mode; one turn, then it exits. TEAMS_BRIDGE_RESUMED=<id>",
     "#ffffff", "#d4a72c", "one turn")
proc(WX + 54, Y0 + 302, 472, 50, "its hook PermissionRequest = a dialog listener",
     "the only hook that works headless, and only in the watcher's runs: asks in the thread, y / n",
     "#ffffff", "#1f6feb", "≤ the turn")
text(WX + 12, Y0 + 372, ["Another reply in the thread: another turn, another claude -p. claude --resume <id> at a terminal",
                         "makes it an interactive session again (Terminal 1 above), and the watcher lets it go."], 10.5, color="#4b2a99", lh=14)

# arrows between the columns
arrow([(560, Y0 + 120), (590, Y0 + 120)], "#1f6feb", both=True)
arrow([(920, Y0 + 120), (890, Y0 + 120)], "#1f6feb")
arrow([(546, Y0 + 240), (575, Y0 + 240), (575, Y0 + 430), (905, Y0 + 430), (905, Y0 + 110), (920, Y0 + 110)], "#444", dash=True)
text(740, Y0 + 446, "SessionEnd, or a listener whose claude died: starts the watcher (detached)", 10.5, color="#444", anchor="middle")

# counts
text(36, Y0 + 466, "How many: per session at most one listener per wait (end of turn, or an open dialog), plus a few-second hook when you type or quit · per machine 0–1 watcher, plus one claude -p per reply it is handling · nothing at all while no session waits and nothing ended.",
     11, "bold", "#333")

# ---------------- dependencies
D0 = 1640
box(20, D0, 1460, 350, "#fbfbfb", "#57606a", 14, sw=2)
text(36, D0 + 26, "Dependencies: what each part needs, and what happens without it", 15, "bold")
text(560, D0 + 26, "No pip packages, no daemon of its own, no administrator. Only outbound HTTPS.", 11.5, color="#555")
cols = [
 ("Python 3.8+, standard library only", "#1f6feb", "#eef4ff", [
   "pyproject: dependencies = [] (nothing to pip install)",
   "urllib: HTTPS to Graph, login and the webhook; follows HTTPS_PROXY / no_proxy",
   "threading: only in the watcher (one per reply)",
   "lock files: os.open(O_CREAT|O_EXCL) naming the holder's pid: a killed holder's lock is taken over at once",
   "Windows: ctypes kernel32 (is a pid alive) · POSIX: pwd (your login shell)",
   "boot time (/proc/stat · sysctl · GetTickCount64): a pid recorded before the last start is gone; Linux also checks /proc/<pid>/cmdline"],
  "The hooks run this exact Python (python3 -I path): after a new Python, run install again; status warns."),
 ("Claude Code (the agent)", "#d4a72c", "#fff8e6", [
   "hooks: Stop with asyncRewake · PermissionRequest · UserPromptSubmit · SessionEnd",
   "hook input: session_id, cwd, permission_mode, transcript_path, last_assistant_message",
   "variables: CLAUDE_PID · CLAUDE_CODE_ENTRYPOINT · CLAUDE_CODE_SESSION_ID",
   "claude -p --resume … --output-format json, on PATH of your login shell",
   "~/.claude/settings.json (hooks) · ~/.claude/commands (/away, /back)",
   "any login: Claude.ai, Console, Bedrock, Vertex"],
  "Everything Claude-specific is in teams_bridge/claude/; another agent brings its own."),
 ("The operating system", "#57606a", "#ffffff", [
   "boot start: crontab + a running cron (Linux) · LaunchAgent (macOS) · Startup folder (Windows)",
   "your login shell (sh-like): <shell> -lic 'claude …' sets up PATH, wrappers, the agent's login",
   "detached processes: start_new_session / DETACHED_PROCESS",
   "a writable home: ~/.config and ~/.cache (or TEAMS_BRIDGE_CONFIG / _STATE)"],
  "No crontab: no start at boot; sessions ended by a reboot are watched again as soon as any session's Stop hook runs. \"shell\": \"none\" runs claude without the login shell."),
 ("Microsoft 365", "#8250df", "#f3f0ff", [
   "Entra ID: device-code login, public client (Graph Command Line Tools, or client_id of your own app); your tenant must allow it",
   "delegated: ChannelMessage.Read.All, ChannelMessage.Send (+ Team/Channel.ReadBasic.All for setup)",
   "Teams: a private channel with the Threads layout",
   "Workflows (Power Automate) webhook: optional"],
  "No webhook: it posts as you, without a phone notification. Login expired (~90 days unused): with a webhook the thread says so; run teams-bridge login."),
]
x, w = 36, 352
for title, stroke, fill, items, note in cols:
    box(x, D0 + 44, w - 12, 196, fill, stroke, 10)
    text(x + 10, D0 + 64, title, 12.5, "bold")
    yy = D0 + 82
    for it in items:
        yy = text(x + 10, yy, "• " + it, 10.5, color="#333", width=60, lh=13.5) + 3
    box(x, D0 + 248, w - 12, 52, "#fffbe6", "#d4a72c", 8, dash=True)
    text(x + 10, D0 + 264, note, 10.5, color="#6e5a14", width=60, lh=13.5)
    x += w + 10
text(36, D0 + 326, "Install and development only: git · pipx + setuptools ≥ 61 (only for pipx install) · tests: unittest + tests/mock_teams.py (standard library, no network) · CI: Python 3.8 and 3.13 on Linux, macOS, Windows · the diagrams: tools/architecture.py, tools/architecture_details.py", 11, "bold", "#333")


save("architecture-details.svg")
