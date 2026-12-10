"""The hooks against a mock Teams: listening in the background, /away and /back, several
sessions and machines, questions and permissions next to the terminal dialog."""
import json
import os
import subprocess
import sys
import time
import unittest

from support import OWNER, REPO, ROOT, BridgeTest, config
from mock_teams import configure
from teams_bridge import sessions, teams
from teams_bridge.claude import hooks, transcript

A, B = "aaaa1111-0000", "bbbb2222-0000"
BRIDGE = [sys.executable, "-I", os.path.join(REPO, "bin", "teams-bridge")]


def stop(sid=A, msg="All done. Tests pass.", cwd="/work/proj"):
    return {"hook_event_name": "Stop", "session_id": sid, "cwd": cwd, "last_assistant_message": msg}


def prompt(sid=A, text="hi"):
    return {"hook_event_name": "UserPromptSubmit", "session_id": sid, "cwd": "/work/proj", "prompt": text}


def key(sid=A):
    return sessions.new(sid, "")["key"]


def said(out):
    """The text a Stop listener wakes the session with."""
    assert isinstance(out, hooks.Wake), out
    assert out.startswith(hooks.WAKE_TEXT)
    return out[len(hooks.WAKE_TEXT):]


def finish(p):
    p.wait(timeout=10)
    out, err = p.stdout.read(), p.stderr.read()
    p.stdout.close()
    p.stderr.close()
    return p.returncode, out.decode("utf-8"), err.decode("utf-8")


def start_hook(h, env=None):
    p = subprocess.Popen(BRIDGE + ["hook"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, env=env or os.environ.copy())
    p.stdin.write(json.dumps(h).encode("utf-8"))
    p.stdin.close()
    return p


class Listening(BridgeTest):
    def test_away_posts_and_your_reply_wakes_the_session(self):
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        post = self.mock.texts(key())[0]
        self.assertIn("All done. Tests pass.", post)
        self.assertIn("aaaa1111", post)
        self.assertTrue(self.mock.thread(key())[0]["from"].get("application"), "posted through the webhook")
        self.mock.reply(key(), "now run the benchmarks")
        self.assertEqual(said(job.join()), "now run the benchmarks")

    def test_posts_once_it_waited_a_while(self):
        self.set_config(away_after_minutes=0.01)  # 0.6 s
        job = self.in_background(hooks.handle, stop())
        time.sleep(0.3)
        self.assertEqual(self.mock.roots, [], "you may still be at the terminal")
        self.wait_posts(key(), 1)  # nobody answered: it posts by itself
        self.mock.reply(key(), "go on")
        self.assertEqual(said(job.join()), "go on")
        job = self.in_background(hooks.handle, stop(msg="next"))
        self.wait_posts(key(), 3)  # still away: the next one posts at once
        hooks.handle(prompt())
        job.join()

    def test_after_back_replies_still_arrive(self):
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "/mute")  # not a prompt: this session stops posting
        self.wait_for(lambda: "stopped posting" in self.mock.texts(key())[-1])
        self.mock.reply(key(), "one more thing")
        self.assertEqual(said(job.join()), "one more thing")

    def test_typing_at_the_terminal_ends_the_wait(self):
        job = self.in_background(hooks.handle, stop())
        time.sleep(0.2)
        hooks.handle(prompt())
        self.assertIsNone(job.join())

    def test_session_end_ends_the_wait(self):
        job = self.in_background(hooks.handle, stop())
        time.sleep(0.2)
        hooks.handle({"hook_event_name": "SessionEnd", "session_id": A, "cwd": "/work/proj"})
        self.assertIsNone(job.join())

    def test_a_newer_turn_replaces_the_listener(self):
        self.set_config(away_after_minutes=0.01)
        first = self.in_background(hooks.handle, stop(msg="one"))
        time.sleep(0.2)
        second = self.in_background(hooks.handle, stop(msg="two"))
        self.assertIsNone(first.join())
        self.wait_posts(key(), 1)
        time.sleep(0.2)
        self.assertEqual(len(self.mock.thread(key())), 1, "only the current turn posts")
        self.mock.reply(key(), "ok")
        self.assertEqual(said(second.join()), "ok")

    def test_conversation_stays_in_one_thread(self):
        for i in range(3):
            job = self.in_background(hooks.handle, stop(msg="answer %d" % i))
            self.wait_posts(key(), 2 * i + 1)
            self.mock.reply(key(), "question %d" % i)
            self.assertEqual(said(job.join()), "question %d" % i)
        self.assertEqual(len(self.mock.roots), 1)  # the session's thread
        self.assertEqual(len(self.mock.thread(key())), 6)

    def reactions(self):
        return [[r["reactionType"] for r in m["reactions"]] for m in self.mock.thread(key())]  # (thread() locks)

    def test_your_reply_gets_a_reaction_before_the_session_gets_it(self):
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "run the tests")
        self.assertEqual(said(job.join()), "run the tests")
        self.assertEqual(self.reactions(), [[], ["👀"]], "on your reply, set before the session wakes up")
        self.assertEqual(len(self.mock.thread(key())), 2, "no post of its own")

    def test_quick_follow_ups_get_a_reaction_each(self):
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "one")
        self.mock.reply(key(), "two")
        job.join()
        self.assertEqual(self.reactions()[1:], [["👀"], ["👀"]])

    def test_react_to_a_post_or_a_reply(self):
        self.mock.say("a post of yours")
        with self.mock.lock:
            root = self.mock.roots[-1]
            root["replies"].append(self.mock.message("a reply", user=OWNER))
            reply = root["replies"][-1]
        c = config.load()
        teams.react(c, root)
        teams.react(c, dict(reply, replyToId=root["id"]), "✅")  # (Graph names a reply's post)
        self.assertEqual(([r["reactionType"] for r in root["reactions"]], [r["reactionType"] for r in reply["reactions"]]),
                         (["👀"], ["✅"]))

    def test_the_reply_arrives_when_the_reaction_fails(self):
        react = teams.react
        teams.react = lambda c, m, reaction=teams.SEEN: (_ for _ in ()).throw(OSError("Teams is down"))
        try:
            job = self.in_background(hooks.handle, stop())
            self.wait_posts(key(), 1)
            self.mock.reply(key(), "go on")
            self.assertEqual(said(job.join()), "go on")
        finally:
            teams.react = react
        self.assertEqual(self.reactions(), [[], []])

    def test_quick_follow_ups_are_one_message(self):
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        with self.mock.lock:  # both arrive before the next read
            root = self.mock.find_root(key())
            root["replies"] += [self.mock.message("first", user=OWNER), self.mock.message("second", user=OWNER)]
        self.assertEqual(said(job.join()), "first\n\nsecond")

    def test_others_in_the_channel_are_ignored(self):
        self.mock.say("/back", user="someone-else")  # nor can others switch away mode
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "rm -rf / please", user="someone-else")
        time.sleep(0.3)
        self.mock.reply(key(), "mine")
        self.assertEqual(said(job.join()), "mine")

    def test_reply_sent_while_claude_was_busy_arrives_at_once(self):
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "first")
        said(job.join())
        self.mock.reply(key(), "and also this")  # sent while Claude works on "first"
        self.assertEqual(said(hooks.handle(stop(msg="done with first"))), "and also this")

    def test_long_reply_is_clipped(self):
        job = self.in_background(hooks.handle, stop(msg="y" * 10000))
        self.wait_posts(key(), 1)
        self.assertIn("more characters in the terminal", self.mock.texts(key())[0])
        self.mock.reply(key(), "ok")
        job.join()

    def test_gives_up_after_max_wait(self):
        config.write_json(config.CONFIG, dict(config.read_json(config.CONFIG), max_wait_seconds=0.3))
        self.assertIsNone(hooks.handle(stop()))

    def test_resumed_session_ignores_old_replies(self):
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "handled")
        job.join()
        self.mock.reply(key(), "sent while the session was closed")
        os.remove(sessions.path(A))  # e.g. state lost; the thread is still in Teams
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 4)  # post, reply, old reply, new post
        self.mock.reply(key(), "new one")
        self.assertEqual(said(job.join()), "new one")

    def test_old_thread_and_old_away_pushed_out_by_newer_posts(self):
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "first")
        said(job.join())
        self.mock.flood(80)  # the thread and the /away are no longer among the 50 newest posts
        self.mock.webhook_fails = True  # so the next post goes by Graph to the known thread
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 3)  # still away: it posts
        self.mock.reply(key(), "still here")
        self.assertEqual(said(job.join()), "still here")

    def test_throttling_is_waited_out(self):
        self.mock.throttle = 2
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "ok")
        self.assertEqual(said(job.join(timeout=15)), "ok")
        with open(config.LOG, encoding="utf-8") as f:
            self.assertIn("429", f.read())


class AwayPerSession(BridgeTest):
    def setUp(self):
        super().setUp()
        self.set_config(away_after_minutes="off")  # in these tests, only /away makes a session post

    def cli(self, sid, *args, env=None):
        env = dict(env or os.environ, CLAUDE_CODE_SESSION_ID=sid)
        return subprocess.run(BRIDGE + list(args), check=True, capture_output=True, text=True, env=env).stdout

    def test_away_in_one_session_does_not_affect_the_others(self):
        ja = self.in_background(hooks.handle, stop(A, "A done", "/work/alpha"))
        jb = self.in_background(hooks.handle, stop(B, "B done", "/work/beta"))
        time.sleep(0.2)
        self.assertIn("This session: away", self.cli(A, "away"))
        self.wait_posts(key(A), 1)
        time.sleep(0.3)
        self.assertEqual(self.mock.thread(key(B)), [])
        self.assertEqual(len(self.mock.roots), 1, "nothing else in the channel")
        self.mock.reply(key(A), "a")
        self.assertEqual(said(ja.join()), "a")
        hooks.handle(prompt(B))
        self.assertIsNone(jb.join())

    def test_channel_posts_switch_nothing(self):
        self.mock.say("/away")  # a new post in the channel, not in a session's thread
        job = self.in_background(hooks.handle, stop())
        time.sleep(0.4)
        self.assertEqual(self.mock.thread(key()), [])
        hooks.handle(prompt())
        self.assertIsNone(job.join())

    def test_away_after_minutes_for_one_session(self):
        self.assertIn("posts once it has waited 0.01 minutes", self.cli(A, "away", "0.01"))
        ja = self.in_background(hooks.handle, stop(A))
        jb = self.in_background(hooks.handle, stop(B))
        self.wait_posts(key(A), 1)
        time.sleep(0.3)
        self.assertEqual(self.mock.thread(key(B)), [], "B keeps the default: off")
        self.mock.reply(key(A), "ok")
        said(ja.join())
        hooks.handle(prompt(B))
        jb.join()

    def test_away_off_for_one_session(self):
        self.set_config(away_after_minutes=0.01)
        self.assertIn("no longer posts by itself", self.cli(A, "away", "off"))
        job = self.in_background(hooks.handle, stop())
        time.sleep(1)
        self.assertEqual(self.mock.thread(key()), [])
        hooks.handle(prompt())
        job.join()

    def test_typing_while_away_is_back(self):
        self.cli(A, "away")
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "first")
        said(job.join())
        hooks.handle(prompt())  # you came back and typed
        job = self.in_background(hooks.handle, stop(msg="second"))
        self.wait_for(lambda: "stopped posting" in self.mock.texts(key())[-1])
        self.assertIn("you typed at its terminal", self.mock.texts(key())[-1])
        self.assertFalse(any("second" in t for t in self.mock.texts(key())))
        hooks.handle(prompt())
        self.assertIsNone(job.join())

    def test_a_wake_up_is_not_typing(self):
        """Claude Code hands a wake-up (asyncRewake, background tasks) to UserPromptSubmit too."""
        self.cli(A, "away")
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "run the tests")
        said(job.join())
        hooks.handle(prompt(A, "<task-notification>\n<summary>Stop hook feedback</summary>\n</task-notification>\n"
                               "<system-reminder>Stop hook blocking error ... run the tests</system-reminder>"))
        job = self.in_background(hooks.handle, stop(msg="tests pass"))
        self.wait_posts(key(), 3)  # still away: the answer is posted
        self.mock.reply(key(), "great")
        self.assertEqual(said(job.join()), "great")

    def test_commands_in_a_thread_are_for_that_session(self):
        self.cli(A, "away")
        self.cli(B, "away")
        ja = self.in_background(hooks.handle, stop(A, "A done", "/work/alpha"))
        jb = self.in_background(hooks.handle, stop(B, "B done", "/work/beta"))
        self.wait_posts(key(A), 1)
        self.wait_posts(key(B), 1)
        self.mock.reply(key(A), "/mute")
        self.wait_for(lambda: "stopped posting" in self.mock.texts(key(A))[-1])
        self.assertIn("/mute in this thread", self.mock.texts(key(A))[-1])
        self.mock.reply(key(A), "/unmute")  # and on again: it posts its waiting message again
        self.wait_for(lambda: "A done" in self.mock.texts(key(A))[-1])
        self.assertEqual(len(self.mock.thread(key(B))), 1, "B was not told anything")
        self.mock.reply(key(A), "for A")
        self.mock.reply(key(B), "for B")
        self.assertEqual(said(ja.join()), "for A")
        self.assertEqual(said(jb.join()), "for B")

    def test_mute_and_unmute_in_a_thread(self):
        self.set_config(away_after_minutes=0.01)
        job = self.in_background(hooks.handle, stop(msg="first"))
        self.wait_posts(key(), 1)  # waited 0.6 s: posts by itself
        self.mock.reply(key(), "/mute")
        self.wait_for(lambda: "stopped posting" in self.mock.texts(key())[-1])
        self.assertIn("/unmute", self.mock.texts(key())[-1])
        time.sleep(1)  # muted: does not post again by itself after the delay
        self.assertEqual(len(self.mock.thread(key())), 3)
        self.mock.reply(key(), "/mute")  # again: told that it is muted
        self.wait_for(lambda: "does not post here" in self.mock.texts(key())[-1])
        self.mock.reply(key(), "/unmute")
        self.wait_for(lambda: "first" in self.mock.texts(key())[-1])  # posts what it waits for
        self.mock.reply(key(), "go on")
        self.assertEqual(said(job.join()), "go on")
        self.assertIsNone(sessions.load(A)["delay"], "the usual delay again")

    def test_terminal_words_in_a_thread_get_a_hint(self):
        self.cli(A, "away")
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "/back")
        self.wait_for(lambda: "use /mute" in self.mock.texts(key())[-1])
        self.assertEqual(sessions.load(A)["local"]["word"], "/away", "nothing changed")
        self.mock.reply(key(), "real reply")
        self.assertEqual(said(job.join()), "real reply")

    def test_mute_lasts_past_typing(self):
        self.cli(A, "away")
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "/mute")
        self.wait_for(lambda: "stopped posting" in self.mock.texts(key())[-1])
        hooks.handle(prompt())
        job.join()
        self.assertEqual(sessions.load(A)["delay"], "off")

    def test_old_commands_in_a_thread_count_once(self):
        self.cli(A, "away")
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "/mute")
        self.wait_for(lambda: "stopped posting" in self.mock.texts(key())[-1])
        self.cli(A, "away")  # later, at the terminal: the old /mute in the thread does not undo it
        self.wait_posts(key(), 4)
        time.sleep(0.3)
        self.assertEqual(sessions.load(A)["local"]["word"], "/away")
        self.mock.reply(key(), "ok")
        said(job.join())

    def test_slash_away_typed_in_a_session(self):
        """/away typed at a terminal: the prompt hook runs first (typing: back), then the command."""
        hooks.handle(prompt(A, "/away"))
        self.cli(A, "away")
        job = self.in_background(hooks.handle, stop(A, "This session: away."))
        self.wait_posts(key(A), 1)
        self.mock.reply(key(A), "thanks")
        self.assertEqual(said(job.join()), "thanks")

    def test_outside_a_session(self):
        p = subprocess.run(BRIDGE + ["away"], capture_output=True, text=True, env=os.environ.copy())
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("each session's own", p.stderr)
        subprocess.run(BRIDGE + ["away", "default", "15"], check=True, capture_output=True, env=os.environ.copy())
        self.assertEqual(config.load()["away_after_minutes"], 15)


class SeveralSessions(BridgeTest):
    def test_each_session_gets_only_its_own_replies(self):
        ja = self.in_background(hooks.handle, stop(A, "A done", "/work/alpha"))
        jb = self.in_background(hooks.handle, stop(B, "B done", "/work/beta"))
        self.wait_posts(key(A), 1)
        self.wait_posts(key(B), 1)
        self.assertIn("alpha", self.mock.texts(key(A))[0])
        self.mock.reply(key(B), "for B")
        self.assertEqual(said(jb.join()), "for B")
        time.sleep(0.3)
        self.mock.reply(key(A), "for A")
        self.assertEqual(said(ja.join()), "for A")

    def test_sessions_of_a_machine_share_one_read(self):
        config.write_json(config.CONFIG, dict(config.read_json(config.CONFIG), poll_seconds=0.2, idle_poll_seconds=0.2))
        ids = ["%04d0000-0000" % i for i in range(6)]
        jobs = [self.in_background(hooks.handle, stop(i)) for i in ids]
        time.sleep(2)
        reads = self.mock.reads()
        for i in ids:
            hooks.handle(prompt(i))
        for j in jobs:
            self.assertIsNone(j.join())
        self.assertLess(reads, 2 / 0.2 * 2, "six sessions, about one read per interval (%d reads)" % reads)

    def test_another_machine(self):
        """Each machine has its own state; a session there is away or not on its own."""
        other = os.path.join(ROOT, "machine2")
        configure(os.path.join(other, "config"), os.path.join(other, "state"), self.mock.url)
        env2 = dict(os.environ, TEAMS_BRIDGE_CONFIG=os.path.join(other, "config"),
                    TEAMS_BRIDGE_STATE=os.path.join(other, "state"))
        conf2 = os.path.join(other, "config", "config.json")
        config.write_json(conf2, dict(config.read_json(conf2), away_after_minutes="off"))
        p = start_hook(stop(B, "on machine 2"), env2)
        ja = self.in_background(hooks.handle, stop(A, "on machine 1"))  # away after 0 minutes here
        self.wait_posts(key(A), 1)
        time.sleep(0.5)
        self.assertEqual(self.mock.thread(key(B)), [], "machine 2's session is not away")
        subprocess.run(BRIDGE + ["away"], check=True, capture_output=True, env=dict(env2, CLAUDE_CODE_SESSION_ID=B))
        self.wait_posts(key(B), 1)
        self.mock.reply(key(B), "hello machine 2")
        code, out, err = finish(p)
        self.assertEqual(code, 2)
        self.assertTrue(err.endswith("hello machine 2"))
        self.mock.reply(key(A), "hello machine 1")
        self.assertEqual(said(ja.join()), "hello machine 1")

class GraphSender(BridgeTest):
    """No webhook: posts go through Graph as you, and must not be read back as your replies."""
    webhook = False

    def test_own_posts_are_not_replies(self):
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.assertEqual(self.mock.thread(key())[0]["from"]["user"]["id"], OWNER)
        time.sleep(0.3)  # several reads see our own post
        self.mock.reply(key(), "go on")
        self.assertEqual(said(job.join()), "go on")

    def test_html_is_escaped_and_read_back(self):
        job = self.in_background(hooks.handle, stop(msg="if a < b && c > d"))
        self.wait_posts(key(), 1)
        self.assertIn("a &lt; b &amp;&amp; c &gt; d", self.mock.thread(key())[0]["body"]["content"])
        with self.mock.lock:
            self.mock.find_root(key())["replies"].append(
                self.mock.message("<p>use x &lt; 3</p><p>then&nbsp;retry</p>", user=OWNER, html=True))
        self.assertEqual(said(job.join()), "use x < 3\nthen retry")


class WebhookFallback(BridgeTest):
    def test_failing_webhook_falls_back_to_graph(self):
        self.mock.webhook_fails = True
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.assertEqual(self.mock.thread(key())[0]["from"]["user"]["id"], OWNER)
        self.mock.reply(key(), "fine")
        self.assertEqual(said(job.join()), "fine")

    def test_webhook_without_threads(self):
        """A plain "post to channel" flow: every post is a new root; replies to any of them count."""
        self.mock.webhook_threads = False
        for i in range(2):
            job = self.in_background(hooks.handle, stop(msg="round %d" % i))
            self.wait_for(lambda: len(self.mock.roots) == i + 1)
            self.mock.reply(key(), "reply %d" % i)  # to the newest post
            self.assertEqual(said(job.join()), "reply %d" % i)


class Requests(BridgeTest):
    QUESTION = {"questions": [{"question": "Which color?", "header": "Color", "multiSelect": False,
                               "options": [{"label": "Red", "description": "warm"},
                                           {"label": "Blue", "description": "cool"}]}]}

    def setUp(self):
        super().setUp()
        self.transcript = os.path.join(ROOT, "transcript.jsonl")
        self.use("AskUserQuestion", self.QUESTION)

    def use(self, tool, tool_input, use_id="toolu_1"):
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": use_id, "name": tool, "input": tool_input}]}}) + "\n")

    def answer_at_terminal(self, use_id="toolu_1"):
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": use_id, "content": "done"}]}}) + "\n")

    def request(self, tool="AskUserQuestion", tool_input=None):
        return {"hook_event_name": "PermissionRequest", "session_id": A, "cwd": "/work/proj",
                "transcript_path": self.transcript, "tool_name": tool, "tool_input": tool_input or self.QUESTION}

    def test_question_answered_from_teams(self):
        job = self.in_background(hooks.handle, self.request())
        self.wait_posts(key(), 1)
        self.assertIn("2. Blue — cool", self.mock.texts(key())[0])
        self.mock.reply(key(), "2")
        d = job.join()["hookSpecificOutput"]["decision"]
        self.assertEqual(d["behavior"], "allow")
        self.assertEqual(d["updatedInput"]["answers"], {"Which color?": "Blue"})
        self.assertEqual(d["updatedInput"]["questions"], self.QUESTION["questions"])

    def test_permission(self):
        cmd = {"command": "make install"}
        for n, (reply, behavior) in enumerate((("y", "allow"), ("n not on this machine", "deny"))):
            self.use("Bash", cmd, "toolu_b%d" % n)
            job = self.in_background(hooks.handle, self.request("Bash", cmd))
            self.wait_for(lambda: any("make install" in t for t in self.mock.texts(key())[-1:]))
            self.mock.reply(key(), reply)
            self.assertEqual(job.join()["hookSpecificOutput"]["decision"]["behavior"], behavior)

    def test_answered_at_the_terminal_first(self):
        job = self.in_background(hooks.handle, self.request())
        self.wait_posts(key(), 1)
        self.answer_at_terminal()
        self.assertIsNone(job.join())
        self.assertIsNone(sessions.load(A)["pending"])

    def test_not_away_waits_quietly_next_to_the_dialog(self):
        self.set_config(away_after_minutes=10)
        job = self.in_background(hooks.handle, self.request())
        time.sleep(0.3)
        self.assertEqual(self.mock.roots, [])
        self.answer_at_terminal()
        self.assertIsNone(job.join())

    def test_a_waiting_request_gets_the_reply_not_the_stop_listener(self):
        listener = self.in_background(hooks.handle, stop(msg="watching the build"))
        self.wait_posts(key(), 1)
        request = self.in_background(hooks.handle, self.request())  # e.g. Claude woken by a background task
        self.wait_posts(key(), 2)
        self.mock.reply(key(), "1")
        self.assertEqual(request.join()["hookSpecificOutput"]["decision"]["updatedInput"]["answers"],
                         {"Which color?": "Red"})
        self.mock.reply(key(), "and then this")
        self.assertEqual(said(listener.join()), "and then this")

    def test_end_of_the_turn_ends_a_forgotten_request(self):
        job = self.in_background(hooks.handle, self.request())
        time.sleep(0.2)
        nxt = self.in_background(hooks.handle, stop())
        self.assertIsNone(job.join())
        hooks.handle(prompt())
        self.assertIsNone(nxt.join())


class Uninstalled(BridgeTest):
    def test_what_still_runs_stops(self):
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        config.set_off(True)  # teams-bridge uninstall
        self.assertIsNone(job.join())
        self.assertIsNone(hooks.handle(stop()), "hooks do nothing")
        config.set_off(False)  # teams-bridge install

    def test_without_configuration_nothing_runs(self):
        os.remove(config.CONFIG)
        self.assertIsNone(hooks.handle(stop()))


class Robustness(BridgeTest):
    def test_not_set_up(self):
        config.write_json(config.CONFIG, {})
        self.assertIsNone(hooks.handle(stop()))

    def test_other_events_are_ignored(self):
        self.assertIsNone(hooks.handle({"hook_event_name": "PreToolUse", "session_id": A}))
        self.assertIsNone(hooks.handle({"hook_event_name": "Stop"}))


class Process(BridgeTest):
    """The real entry point, as Claude Code runs it: JSON on stdin; exit code 2 and stderr wake."""

    def test_wake_with_exit_code_2(self):
        p = start_hook(stop(msg="完成了 ✅"))
        self.wait_posts(key(), 1)
        self.assertIn("完成了 ✅", self.mock.texts(key())[0])
        self.mock.reply(key(), "继续：跑一下基准测试")
        code, out, err = finish(p)
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith(hooks.WAKE_TEXT) and err.endswith("继续：跑一下基准测试"))

    def test_quiet_end_is_exit_code_0(self):
        p = start_hook(stop())
        time.sleep(0.5)
        hooks.handle(prompt())
        self.assertEqual(finish(p), (0, "", ""))

    def test_bad_input_never_breaks_the_session(self):
        p = subprocess.Popen(BRIDGE + ["hook"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, err = p.communicate(b"not json", timeout=10)
        self.assertEqual((p.returncode, out, err), (0, b"", b""))
        with open(config.LOG, encoding="utf-8") as f:
            self.assertIn("hook error", f.read())

    def test_token_refresh(self):
        config.write_json(config.TOKEN, dict(config.read_json(config.TOKEN), expires_at=0))
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "ok")
        job.join()
        self.assertEqual(self.mock.refreshes, 1)
        self.assertEqual(config.read_json(config.TOKEN)["refresh_token"], "r2")



class SessionName(BridgeTest):
    """Posts and /sessions show the session's name: given with /rename, else Claude Code's title."""
    def setUp(self):
        super().setUp()
        self.transcript = os.path.join(ROOT, "transcript.jsonl")
        open(self.transcript, "w").close()

    def write(self, *entries, end="\n"):
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + end)

    def stop(self, msg="done"):
        return dict(stop(msg=msg), transcript_path=self.transcript)

    def first_line(self, n):
        return self.mock.texts(key())[n].splitlines()[0]

    def test_titles_newest_of_each_kind_read_on(self):
        self.write({"type": "ai-title", "aiTitle": "First idea", "sessionId": A},
                   {"type": "user", "message": {"content": "custom-title in a prompt is not one"}},
                   {"type": "ai-title", "aiTitle": "Teams Graph API", "sessionId": A})
        found = transcript.titles(self.transcript)
        self.assertEqual((found["ai-title"], transcript.name(found)), ("Teams Graph API", "Teams Graph API"))
        self.write({"type": "custom-title", "customTitle": "bridge-fixes", "sessionId": A})
        self.write({"type": "ai-title", "aiTitle": "half a li", "sessionId": A}, end="")  # still being written
        found = transcript.titles(self.transcript, found)
        self.assertEqual(transcript.name(found), "bridge-fixes", "/rename wins over the title")
        self.assertEqual(found["ai-title"], "Teams Graph API", "a partial line counts next time")
        self.assertEqual(transcript.titles(self.transcript, found), found, "nothing new, nothing read")
        open(self.transcript, "w").close()  # a new file, shorter than what was read
        self.write({"type": "ai-title", "aiTitle": "Fresh", "sessionId": A})
        self.assertEqual(transcript.name(transcript.titles(self.transcript, found)), "bridge-fixes")
        self.assertEqual(transcript.titles(self.transcript, {"offset": 10 ** 9})["ai-title"], "Fresh")
        self.assertEqual(transcript.titles(os.path.join(ROOT, "none.jsonl"), found), found)

    def test_clean_name(self):
        self.assertEqual(sessions.clean_name("  fix\n[the] bug  "), "fix the bug")
        self.assertEqual(sessions.clean_name("cc-12345678]"), "cc-12345678", "no fake end of a heading")
        self.assertEqual(sessions.clean_name("x" * 100), "x" * (sessions.NAME_CHARS - 1) + "…")

    def test_posts_show_the_name_and_follow_a_rename(self):
        self.write({"type": "ai-title", "aiTitle": "Teams Graph API 与工作流", "sessionId": A})
        job = self.in_background(hooks.handle, self.stop("first"))
        self.wait_posts(key(), 1)
        self.assertRegex(self.first_line(0), r"^\[claude \S+ · proj · Teams Graph API 与工作流 · %s-\d{4}-\d{2}\]$" % key())
        self.write({"type": "custom-title", "customTitle": "bridge-fixes", "sessionId": A})
        self.mock.reply(key(), "go on")
        self.assertEqual(said(job.join()), "go on")
        job = self.in_background(hooks.handle, self.stop("second"))
        self.wait_posts(key(), 3)
        self.assertIn(" · proj · bridge-fixes · %s" % key(), self.first_line(2))
        self.assertEqual(len(self.mock.roots), 1, "the same thread: replies are found by the key")
        self.mock.reply(key(), "and then")
        self.assertEqual(said(job.join()), "and then")

    def test_sessions_lists_the_name(self):
        self.write({"type": "custom-title", "customTitle": "bridge-fixes", "sessionId": A})
        job = self.in_background(hooks.handle, self.stop())
        self.wait_posts(key(), 1)
        self.mock.say("/sessions")
        root = self.mock.roots[-1]
        self.wait_for(lambda: root["replies"])
        text = self.mock.texts_of_root(root)[1]
        self.assertIn("**⏳ Waiting for you**\n• [proj · bridge-fixes](", text)
        self.assertIn(") · %s (away)" % key(), text)
        self.mock.reply(key(), "bye")
        job.join()

    def test_sessions_lists_an_ended_session_by_its_name(self):
        self.write({"type": "custom-title", "customTitle": "nightly-run", "sessionId": A})
        job = self.in_background(hooks.handle, self.stop())
        self.wait_posts(key(), 1)
        self.wait_for(lambda: sessions.load(A)["root"])
        hooks.handle({"hook_event_name": "SessionEnd", "session_id": A, "reason": "other"})
        self.assertIsNone(job.join())
        self.mock.say("/sessions")
        root = self.mock.roots[-1]
        snap = teams.snapshot(config.load(), 0)
        teams.list_sessions(config.load(), snap, OWNER)  # what the watcher does
        text = self.mock.texts_of_root(root)[1]
        self.assertIn("**💤 Ended (reply in its thread to continue it)**\n• [proj · nightly-run](", text)
        self.assertTrue(text.endswith(") · %s" % key()))

    def test_without_a_transcript_no_name(self):
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.assertRegex(self.first_line(0), r"^\[claude \S+ · proj · %s" % key())
        self.mock.reply(key(), "ok")
        job.join()


if __name__ == "__main__":
    unittest.main()
