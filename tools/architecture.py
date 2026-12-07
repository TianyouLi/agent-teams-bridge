"""Draws docs/architecture.svg, the overview: python3 tools/architecture.py"""
from svgkit import arrow, box, num, save, start, text

B, R, G, P, Y = "#1f6feb", "#cf222e", "#2da44e", "#8250df", "#d4a72c"
start(1200, 650)
text(24, 38, "agent-teams-bridge: how it works", 22, "bold")
text(24, 60, "Answer a waiting coding-agent session from Teams, e.g. on your phone.", 13, color="#555")


def node(x, y, w, h, title, body, fill, stroke):
    box(x, y, w, h, fill, stroke, 10, sw=2)
    text(x + 14, y + 26, title, 15, "bold")
    text(x + 14, y + 48, body, 12, color="#333", width=int(w / 6.6), lh=17)


def step(x, y, n, color, lines, width=40, anchor="start"):
    num(x, y, n, color)
    text(x + 18 if anchor == "start" else x - 18, y + 4, lines, 12, color="#222", width=width, anchor=anchor, lh=16)


# your machine
box(20, 80, 330, 450, "#f6f8fa", "#57606a", 14, sw=2)
text(36, 104, "Your machine", 14, "bold", "#57606a")
node(40, 118, 290, 96, "Claude Code session", ["in a terminal; several per machine"], "#fff8e6", Y)
node(40, 290, 290, 100, "Listener", ["runs while the session waits for you; stops once it is answered"], "#eef4ff", B)
node(40, 418, 290, 96, "Watcher", ["one per machine; looks after sessions that ended (crash, kill, reboot)"], "#f3f0ff", P)

arrow([(90, 214), (90, 290)], B)
step(90, 250, "1", B, ["its hook starts", "a listener"], 20)
arrow([(280, 290), (280, 214)], G)
step(280, 250, "4", G, ["your reply", "wakes it"], 20, anchor="end")

# Teams
node(640, 80, 260, 450, "Teams channel", [], "#f3f0ff", P)
text(654, 128, "a post when a session goes away:", 12, color="#333")
for i, t in enumerate(["claude myhost · proj · cc-1234abcd-1207-15", "🤖 Claude finished its turn:", "“Tests pass. Shall I open the PR?”",
                       "you: yes, and run the benchmarks first"]):
    text(666, 154 + i * 18, t, 11.5, color="#4b2a99" if i < 3 else "#116329", italic=i == 2)
box(654, 140, 232, 100, "none", "#c9bdf0", 6)
for i, t in enumerate(["claude otherhost · api · cc-9f3e0b21-1207-09", "🔐 Allow Bash?  npm run deploy", "you: n not yet"]):
    text(666, 278 + i * 18, t, 11.5, color="#4b2a99" if i < 2 else "#116329")
box(654, 264, 232, 64, "none", "#c9bdf0", 6)
text(654, 360, ["At most one new post an hour per session; later posts reply to it. Replies reach only the session whose key the post carries. Only your own messages count."], 11.5, color="#555", width=38, lh=16)

# phone
node(960, 200, 220, 210, "You, on the phone", [
    "reply: your next prompt, an answer (2), or y / n",
    "/mute · /unmute: this session stops or starts posting",
    "/sessions: what runs where"], "#effaf1", G)

# arrows across
arrow([(330, 318), (640, 318)], R)
step(370, 282, "2", R, ["it posts, once nobody answered at the terminal for 10 minutes"], 38)
arrow([(640, 362), (330, 362)], P, dash=True)
text(485, 384, "reads the thread every few seconds", 11.5, color="#4b2a99", anchor="middle")
arrow([(900, 305), (960, 305)], G, both=True)
step(930, 280, "3", G, [])
text(930, 335, "notified", 11, color="#116329", anchor="middle")
arrow([(330, 466), (640, 466)], P, both=True)
step(370, 430, "5", P, ["after it ended: your reply continues it headless (claude -p --resume)"], 38)

# three things worth knowing
notes = [("Away, per session", "It posts only after 10 minutes without an answer (/away N, /away off). Typing at the terminal stops it."),
         ("Nothing to open or keep running", "Outbound HTTPS polling only. Processes exist only while a session waits, or after one ended."),
         ("Machines are independent", "Each runs its own bridge; the channel is all they share. Needs Python 3.8+, no packages.")]
for i, (t, d) in enumerate(notes):
    x = 20 + i * 390
    box(x, 548, 380, 74, "#fffbe6", Y, 8, dash=True)
    text(x + 12, 568, t, 12.5, "bold", "#6e5a14")
    text(x + 12, 586, d, 11.5, color="#6e5a14", width=62, lh=15)
text(24, 642, "Processes, files, dependencies: docs/architecture-details.svg", 11.5, color="#555", italic=True)
save("architecture.svg")
