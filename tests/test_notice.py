"""teams-bridge send: notices from scripts, through the webhook only, writing nothing."""
import json
import os
import subprocess
import sys
import time
import unittest

from support import OWNER, REPO, BridgeTest, config
from test_hooks import A, B, key, prompt, stop
from test_resume import Ended
from teams_bridge import graph, notice, sessions, teams, watch
from teams_bridge.claude import hooks


def cards(mock):
    with mock.lock:
        return [(json.loads(r["attachments"][0]["content"]), r) for r in mock.roots]


SID = "aaaa1111-0000"  # the session the notices come from: key cc-aaaa1111


class Send(BridgeTest):
    def run_cli(self, *args, session=SID):
        """teams-bridge send, run in the session (CLAUDE_CODE_SESSION_ID), or outside one (session=None)."""
        env = dict(os.environ, CLAUDE_CODE_SESSION_ID=session) if session else os.environ.copy()
        p = subprocess.run([sys.executable, "-I", os.path.join(REPO, "bin", "teams-bridge"), "send"] + list(args),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        return p.returncode, p.stderr.decode()

    def files(self):
        return sorted(os.path.join(d, f) for top in (config.CONFIG_DIR, config.STATE_DIR) for d, _, fs in os.walk(top) for f in fs)

    def test_a_card_like_notify_sh_and_nothing_written(self):
        os.remove(config.TOKEN)  # no login needed
        before = self.files()
        code, err = self.run_cli("--thread", "boot-1", "--status", "attention", "--big", "Boot test", "PASS one", "FAIL two", "")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.files(), before, "send writes nothing")
        (content, root), = cards(self.mock)
        items = content["body"][0]["items"]
        self.assertEqual(content["body"][0]["style"], "attention")
        self.assertEqual([i["text"] for i in items][0:2], ["[boot-1 / cc-aaaa1111]", "Boot test"])
        self.assertEqual((items[1]["size"], items[1]["color"]), ("Large", "Attention"))
        self.assertEqual([i.get("color") for i in items[3:]], ["Good", "Attention"])
        self.assertEqual(content["fallbackText"], "[boot-1 / cc-aaaa1111]\nBoot test\nPASS one\nFAIL two")

    def test_the_same_thread_replies_to_its_post(self):
        self.assertEqual(self.run_cli("--thread", "run-7", "start")[0], 0)
        self.assertEqual(self.run_cli("--thread", "run-7", "done")[0], 0)
        self.assertEqual(self.run_cli("--thread", "run-77", "other")[0], 0)
        with self.mock.lock:
            self.assertEqual([len(r["replies"]) for r in self.mock.roots], [1, 0])

    def test_a_name_does_not_find_a_longer_one(self):
        # the workflow replies to the newest post containing "thread": "build]" was in "[nightly-build]"
        self.assertEqual(self.run_cli("--thread", "nightly-build", "start")[0], 0)
        self.assertEqual(self.run_cli("--thread", "build", "other")[0], 0)
        self.assertEqual(self.run_cli("--thread", "build", "again")[0], 0)
        with self.mock.lock:
            self.assertEqual([len(r["replies"]) for r in self.mock.roots], [0, 1])

    def test_a_session_key_goes_to_the_session_post(self):
        s = {"thread": "claude h · /w · cc-0e025f15", "key": "cc-0e025f15", "part": "1207-15"}
        graph.http(config.load()["webhook"], teams.card(s, "waiting", [], new=True))
        self.assertEqual(self.run_cli("--thread", "build", "other")[0], 0)
        self.assertEqual(self.run_cli("--thread", "cc-0e025f15-1207-15", "to the session")[0], 0)
        with self.mock.lock:
            self.assertEqual([len(r["replies"]) for r in self.mock.roots], [1, 0])

    def test_thread_marks(self):
        self.assertEqual(notice.thread_mark("build", "cc-aaaa1111"), "[build / cc-aaaa1111]")
        self.assertEqual(notice.thread_mark("cc-0e025f15-1207-15"), "cc-0e025f15-1207-15]")
        self.assertEqual(notice.thread_mark("cc-0e025f15"), "cc-0e025f15]")
        self.assertEqual(notice.thread_mark("cc-0e025f15-x", "cc-aaaa1111"), "[cc-0e025f15-x / cc-aaaa1111]")
        self.assertEqual(notice.card("t", [], thread="build", session=SID)["thread"], "[build / cc-aaaa1111]")
        self.assertEqual(notice.card("t", [], thread="build", session="cc-aaaa1111")["thread"], "[build / cc-aaaa1111]")

    def test_without_a_thread_the_first_line_names_the_session(self):
        items = notice.card("t", [], session=SID)["attachments"][0]["content"]["body"]
        self.assertEqual(items[0]["text"], "[cc-aaaa1111]")

    def test_a_notice_comes_from_a_session(self):
        code, err = self.run_cli("t", session=None)
        self.assertEqual(code, 0, "posted all the same")
        self.assertIn("replies to this notice reach no session", err)
        self.assertEqual(cards(self.mock)[0][0]["body"][0]["text"], "t", "no first line: no session")
        self.assertEqual(self.run_cli("--session", "cc-bbbb2222", "t", session=None)[0], 0)
        self.assertEqual(cards(self.mock)[-1][0]["body"][0]["text"], "[cc-bbbb2222]")
        # a session's KEY-HOUR as the thread names the session already
        self.assertEqual(self.run_cli("--thread", "cc-0e025f15-1207-15", "t", session=None)[0], 0)

    def test_report(self):
        msg = notice.card("why slow", ["cause: x"], report=True)
        items = msg["attachments"][0]["content"]["body"][0]["items"]
        self.assertEqual(items[0]["text"], "🔎 Investigation report: why slow")
        self.assertEqual(items[2]["text"], notice.REPORT)
        self.assertNotIn("thread", msg, "no thread: a new post")

    def test_failures_are_told_and_fail(self):
        self.assertNotEqual(self.run_cli("--status", "great", "t")[0], 0)
        self.assertNotEqual(self.run_cli()[0], 0)
        self.set_config(webhook="")
        code, err = self.run_cli("t")
        self.assertEqual(code, 1)
        self.assertIn("no webhook", err)
        self.set_config(webhook="http://127.0.0.1:9/none")
        self.assertIsNotNone(notice.send(config.load(), "t", [], tries=2, pause=0))



class RepliesReachTheSession(Ended):
    """A reply to a notice is for the session that started the script, running or ended; its
    answer comes back in the notice's thread."""
    NOTICE = "[boot tests / %s]" % key(A)

    def notice(self, title="Boot test 1 of 4", lines=("PASS boot",)):
        self.assertIsNone(notice.send(config.load(), title, list(lines), thread="boot tests", session=A))

    def in_notice(self, text):
        return any(text in t for t in self.mock.texts(self.NOTICE))

    def test_an_ended_session_that_never_posted_is_continued(self):
        hooks.handle(prompt(A))  # it ran, posted nothing (you were at its terminal), ...
        self.end()  # ... started the boot tests and ended (the machine rebooted)
        self.notice()
        self.assertEqual([s["id"] for s in watch.watched(config.load())], [A], "watched though it never posted")
        w = self.watcher()
        self.mock.reply(key(A), "how did it go?")  # in the newest post carrying its key: the notice
        self.wait_for(lambda: self.in_notice("fixed it"))
        self.assertTrue(self.in_notice("Continuing this session headless"))
        self.assertTrue(self.ran()[0]["prompt"].endswith("how did it go?"))
        self.assertEqual(len(self.mock.roots), 1, "nothing elsewhere")
        w.join()

    def test_what_you_wrote_before_it_last_ran_is_not_for_it(self):
        self.notice("an old notice")  # before the session, e.g. of an earlier run on this machine
        self.mock.reply(key(A), "an old reply")
        time.sleep(0.05)
        hooks.handle(prompt(A))
        self.end()  # never read Teams: no listener ever ran for it
        w = self.watcher()
        time.sleep(0.5)
        self.assertFalse(os.path.exists(self.calls), "the old reply is not taken")
        self.mock.reply(key(A), "a new one")
        self.wait_for(lambda: len(self.ran()) == 1)
        self.assertTrue(self.ran()[0]["prompt"].endswith("a new one"))
        self.assertNotIn("an old reply", self.ran()[0]["prompt"])
        w.join()

    def test_the_answer_goes_where_you_asked(self):
        self.waiting()  # its own thread
        self.end()
        self.notice()
        w = self.watcher()
        self.wait_for(lambda: self.has("This session ended"))
        own = self.mock.roots[0]
        self.mock.reply(self.NOTICE, "results?")
        self.wait_for(lambda: self.in_notice("fixed it"))
        with self.mock.lock:
            self.assertFalse(any("fixed it" in self.mock.blob(m) for m in own["replies"]))
        self.mock.reply("Claude finished its turn", "and now here")  # back in its own thread
        self.wait_for(lambda: len(self.ran()) == 2)
        self.wait_for(lambda: sum("fixed it" in t for t in self.mock.texts_of_root(own)) == 1)
        w.join()

    def test_a_running_session_gets_it_and_answers_in_the_notice(self):
        job = self.waiting()  # waiting for you, away, with its own thread
        self.notice()
        self.mock.reply(self.NOTICE, "results?")
        self.assertTrue(job.join().endswith("results?"))
        job = self.in_background(hooks.handle, dict(stop(A, msg="All 4 boots passed.", cwd=self.proj)))
        self.wait_for(lambda: self.in_notice("All 4 boots passed."))
        hooks.handle({"hook_event_name": "SessionEnd", "session_id": A, "cwd": self.proj, "reason": "other"})
        self.assertIsNone(job.join())

    def test_answer_where(self):
        s = dict(sessions.new(A, ""), root="1")
        reply = {"id": "3", "replyToId": "2"}
        card = lambda text: {"id": "2", "body": {"content": ""}, "attachments": [  # noqa: E731
            {"content": json.dumps({"type": "AdaptiveCard", "body": [{"type": "Container", "items": [{"type": "TextBlock", "text": text}]}]})}]}
        self.assertEqual(teams.answer_where(s, [card("[boot tests / cc-aaaa1111]")], [reply]),
                         {"root": "2", "mark": "[boot tests / cc-aaaa1111]"})
        self.assertIsNone(teams.answer_where(s, [card("[claude h · proj · cc-aaaa1111]")], [reply]), "not ASCII")
        self.assertIsNone(teams.answer_where(s, [], [dict(reply, replyToId="1")]), "its own thread")
        self.assertIsNone(teams.answer_where(s, [], [{"id": "4"}]))



class NoSession(BridgeTest):
    """A reply that no session will take gets an answer saying so, once, in its thread."""
    def strays(self):
        teams.answer_strays(config.load(), teams.snapshot(config.load(), 0), OWNER)

    def old_notice(self, name="boot tests 11:21 #wc7f"):
        graph.http(config.load()["webhook"], notice.card("Boot test", ["PASS"], thread=name))  # (no session)
        return "[%s]" % name

    def answers(self, thread):
        return [t for t in self.mock.texts(thread) if teams.STRAY in t]

    def test_a_notice_that_names_no_session(self):
        thread = self.old_notice()
        self.mock.reply(thread, "how did it go?")
        self.strays()
        self.strays()  # once only
        (answer,) = self.answers(thread)
        self.assertIn("names no session", answer)
        self.assertIn("“how did it go?”", answer)
        self.assertEqual(len(self.mock.roots), 1, "in the notice's thread")

    def test_a_session_unknown_here(self):
        s = sessions.new(A, "/w")
        graph.http(config.load()["webhook"], teams.card(s, "waiting", [], new=True))
        self.mock.reply(key(A), "still there?")
        self.strays()
        self.assertIn("not known on %s" % teams.host(), self.answers(key(A))[0])

    def test_a_session_ended_too_long_ago(self):
        hooks.handle(prompt(A))
        hooks.handle({"hook_event_name": "SessionEnd", "session_id": A, "cwd": "/work/proj", "reason": "other"})
        graph.http(config.load()["webhook"], teams.card(sessions.load(A), "waiting", [], new=True))
        self.set_config(max_wait_seconds=1)
        path = sessions.path(A)
        config.write_json(path, dict(config.read_json(path), at=time.time() - 10))
        self.mock.reply(key(A), "go on")
        self.strays()
        (answer,) = self.answers(key(A))
        self.assertIn("ended more than 0 days ago", answer)
        self.assertIn("claude --resume %s" % A, answer)

    def test_a_session_that_exists_takes_it(self):
        hooks.handle(prompt(A))  # running, working: it gets the reply when it waits again
        graph.http(config.load()["webhook"], teams.card(sessions.load(A), "waiting", [], new=True))
        self.mock.reply(key(A), "later")
        self.strays()
        self.assertEqual(self.answers(key(A)), [])

    def test_not_for_another_machine_or_old_replies(self):
        with self.mock.lock:  # another machine's notice
            self.mock.roots.append(dict(self.mock.message("[x] from othermachine", app="Workflows"), replies=[]))
        self.mock.reply("othermachine", "?")
        thread = self.old_notice()
        self.mock.reply(thread, "an hour ago")
        with self.mock.lock:
            reply = self.mock.find_root(thread)["replies"][-1]
            reply["id"] = str(graph.teams_now() - teams.HOUR - 1000)
        self.strays()
        self.assertEqual(self.answers(thread) + self.answers("othermachine"), [])

    def test_a_running_listener_answers_it(self):
        thread = self.old_notice()
        job = self.in_background(hooks.handle, stop(B))  # some other session waiting on this machine
        self.wait_posts(key(B), 1)
        self.mock.reply(thread, "how did it go?")
        self.wait_for(lambda: self.answers(thread))
        self.mock.reply(key(B), "bye")
        job.join()


class NoSessionAsYou(BridgeTest):
    """Without a webhook the answer is posted as you: it is not taken for another reply to answer."""
    webhook = False

    def test_answered_once_through_graph(self):
        with self.mock.lock:
            card = notice.card("Boot test", ["PASS"], thread="boot tests")["attachments"][0]["content"]
            self.mock.roots.append(dict(self.mock.message("", app="Workflows", card=card), replies=[]))
        self.mock.reply("[boot tests]", "how did it go?")
        for _ in range(3):
            teams.answer_strays(config.load(), teams.snapshot(config.load(), 0), OWNER)
        replies = self.mock.thread("[boot tests]")[1:]
        self.assertEqual(len(replies), 2, "your reply and one answer")
        self.assertEqual(replies[1]["from"]["user"]["id"], OWNER)
        self.assertIn(teams.STRAY, replies[1]["body"]["content"])



class Help(BridgeTest):
    """A new post of yours that no session gets (or /help) is answered with what you can write."""
    def help(self):
        teams.answer_help(config.load(), teams.snapshot(config.load(), 0), OWNER)

    def helps(self, root):
        return [r for r in root["replies"] if teams.HELP in r["body"]["content"]]

    def test_a_new_post_gets_the_list_once(self):
        self.mock.say("hello, anyone?")
        root = self.mock.roots[-1]
        self.help()
        self.help()
        (answer,) = self.helps(root)
        self.assertIn("/sessions as a new post", answer["body"]["content"])
        self.assertIn("/mute or /unmute", answer["body"]["content"])

    def test_help_and_not_sessions(self):
        self.mock.say("/help")
        self.mock.say("/sessions")
        self.help()
        self.assertEqual([len(self.helps(r)) for r in self.mock.roots], [1, 0], "/sessions has its own answer")

    def test_not_twice_when_another_machine_answered(self):
        self.mock.say("what now?")
        root = self.mock.roots[-1]
        with self.mock.lock:  # another machine was first
            root["replies"].append(self.mock.message("<p><b>%s</b></p>" % teams.HELP, user=OWNER, html=True))
        self.help()
        self.assertEqual(len(self.helps(root)), 1)

    def test_old_posts_and_a_sessions_posts_are_left_alone(self):
        self.mock.say("an old post")
        with self.mock.lock:
            self.mock.roots[-1]["id"] = str(graph.teams_now() - teams.HOUR - 1000)
        s = sessions.new(A, "/w")
        with self.mock.lock:  # a session's post, made as you (no webhook)
            self.mock.roots.append(dict(self.mock.message("<p><i>%s</i></p>" % teams.heading(s), user=OWNER, html=True), replies=[]))
        self.help()
        self.assertEqual([len(self.helps(r)) for r in self.mock.roots], [0, 0])

    def test_help_in_a_session_thread_is_answered_not_passed_on(self):
        job = self.in_background(hooks.handle, stop(A))
        self.wait_posts(key(A), 1)
        self.mock.reply(key(A), "/help")
        self.wait_for(lambda: any(teams.HELP in t for t in self.mock.texts(key(A))))
        self.mock.reply(key(A), "go on")
        self.assertTrue(job.join().endswith("go on"), "/help was not the session's")
        self.assertNotIn("/help", job.join())


class HelpAsYou(Help):
    """Without a webhook every answer is posted as you: a session does not take it for your reply."""
    webhook = False


if __name__ == "__main__":
    unittest.main()
