"""What goes wrong around the bridge: dead lock holders, throttling, an unwritable log, an expired
login, a deleted thread, a failing headless run, the CLI without a login."""
import contextlib
import email.utils
import io
import json
import os
import re
import subprocess
import sys
import time
import unittest
import urllib.error

from support import REPO, BridgeTest, config
from teams_bridge import cli, graph, listener, procs, sessions, teams, watch
from teams_bridge.claude import hooks
import test_hooks
import test_resume

A, B, key, said, stop = test_hooks.A, test_hooks.B, test_hooks.key, test_hooks.said, test_hooks.stop


def dead_pid():
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


class Locks(BridgeTest):
    def test_lock_of_a_killed_hook_is_taken_over_at_once(self):
        path = os.path.join(config.SESSIONS, A + ".json.lock")
        os.makedirs(config.SESSIONS, exist_ok=True)
        with open(path, "w") as f:
            f.write("%d %f" % (dead_pid(), time.time()))
        start = time.time()
        hooks.handle({"hook_event_name": "UserPromptSubmit", "session_id": A, "cwd": "/w", "prompt": "hi"})
        self.assertLess(time.time() - start, 2, "a prompt hook has 10 s; it must not wait for a dead holder")
        self.assertEqual(sessions.load(A)["turn"], 1)

    def test_lock_of_a_live_holder_is_respected(self):
        path = os.path.join(config.STATE_DIR, "x.lock")
        with config.lock(path):
            with open(path) as f:
                self.assertEqual(f.read().split()[0], str(os.getpid()))
        self.assertFalse(os.path.exists(path))


class Reboot(BridgeTest):
    def test_a_pid_from_before_the_last_boot_is_gone_whoever_has_it_now(self):
        boot = procs.boot_time()
        self.assertIsNotNone(boot)
        alive = dict(sessions.new(A, "/w"), agent="python", pid=os.getpid())  # a running process
        self.assertFalse(sessions.gone(dict(alive, pid_at=time.time())))
        self.assertTrue(sessions.gone(dict(alive, pid_at=boot - 3600)), "recorded before the reboot")
        self.assertFalse(sessions.gone(dict(alive, pid_at=0)), "older sessions: the pid alone")


class Headings(BridgeTest):
    def test_a_key_quoted_in_another_post_does_not_count(self):
        s = dict(sessions.new(A, "/w"), part="1207-15")
        mine = {"id": "1", "body": {"content": "<p><i>[%s-1207-15]</i></p>" % s["thread"]}, "replies": []}
        other = {"id": "2", "body": {"content": "<p><i>[claude h · x · cc-bbbbbbbb]</i></p><p>see %s-1207-15]</p>" % s["key"]},
                 "replies": [{"id": "3", "body": {"content": "for the other session"}}]}
        messages, root = teams.thread_messages(config.load(), s, [other, mine])
        self.assertEqual(root, "1")
        self.assertEqual([m["id"] for m in messages], ["1"])

    def test_the_workflow_looks_for_the_end_of_the_first_line(self):
        s = dict(sessions.new(A, "/w"), part="1207-15")
        self.assertEqual(teams.card(s, "t", [])["thread"], s["key"] + "-1207-15]")
        self.assertEqual(teams.card(s, "t", [], new=True)["thread"], "")


class Permissions(BridgeTest):
    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), "POSIX, not root")
    def test_a_lock_in_a_directory_you_cannot_write_fails_at_once(self):
        d = os.path.join(config.STATE_DIR, "ro")
        os.makedirs(d)
        os.chmod(d, 0o500)
        try:
            with self.assertRaises(PermissionError):
                with config.lock(os.path.join(d, "x.lock")):
                    pass
        finally:
            os.chmod(d, 0o700)


class Throttling(unittest.TestCase):
    def error(self, value):
        return urllib.error.HTTPError("u", 429, "Too Many Requests", {"Retry-After": value} if value else {}, None)

    def test_retry_after_in_seconds_or_as_a_date(self):
        self.assertEqual(graph.retry_after(self.error("7")), 7)
        self.assertAlmostEqual(graph.retry_after(self.error(email.utils.formatdate(time.time() + 20, usegmt=True))), 20, delta=2)
        self.assertEqual(graph.retry_after(self.error("soon")), 60)
        self.assertEqual(graph.retry_after(self.error(None)), 60)
        self.assertEqual(graph.retry_after(self.error("100000")), 300)


class Logging(BridgeTest):
    def test_an_unwritable_log_breaks_nothing(self):
        log = config.LOG
        config.LOG = config.STATE_DIR  # a directory: cannot be appended to
        try:
            config.log("anything")
            self.assertIsNone(hooks.handle({"hook_event_name": "Nonsense", "session_id": A}))
        finally:
            config.LOG = log


class OwnPosts(BridgeTest):
    webhook = False  # posts made as you, through Graph

    def test_confirmations_in_the_thread_are_not_your_replies(self):
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "/mute")
        self.wait_for(lambda: "stopped posting" in self.mock.texts(key())[-1])
        self.mock.reply(key(), "/away")  # a hint
        self.wait_for(lambda: "/mute" in self.mock.texts(key())[-1] and "terminal" in self.mock.texts(key())[-1])
        self.mock.reply(key(), "/mute")  # a confirmation
        self.wait_for(lambda: "does not post here" in self.mock.texts(key())[-1])
        time.sleep(0.3)  # several reads see those posts
        self.mock.reply(key(), "go on")
        self.assertEqual(said(job.join()), "go on")


class BecomingAway(BridgeTest):
    def test_the_first_post_after_becoming_away_says_what_it_means(self):
        job = self.in_background(hooks.handle, stop(msg="first"))
        self.wait_posts(key(), 1)
        self.assertIn("This session is away now", self.mock.texts(key())[0])
        self.mock.reply(key(), "go on")
        self.assertEqual(said(job.join()), "go on")
        job = self.in_background(hooks.handle, stop(msg="second"))  # still away: no note again
        self.wait_posts(key(), 3)
        self.assertIn("second", self.mock.texts(key())[2])
        self.assertNotIn("This session is away now", self.mock.texts(key())[2])
        hooks.handle({"hook_event_name": "SessionEnd", "session_id": A})
        self.assertIsNone(job.join())


class NewPostWhenAway(BridgeTest):
    """Each time a session becomes away from the terminal, it starts a new post (which notifies you)."""
    def roots(self):
        with self.mock.lock:
            return [r for r in self.mock.roots if key() in self.mock.blob(r)]

    def setUp(self):
        super().setUp()
        self.hour, self.now = listener.hour, "1207-15"
        listener.hour = lambda: self.now

    def tearDown(self):
        listener.hour = self.hour
        super().tearDown()

    def away_twice(self, second_hour):
        job = self.in_background(hooks.handle, stop(msg="first"))
        self.wait_posts(key(), 1)
        hooks.handle(test_hooks.prompt())  # you typed: back
        self.assertIsNone(job.join())
        self.now = second_hour
        job = self.in_background(hooks.handle, stop(msg="second"))  # waits again: away again
        self.wait_for(lambda: "second" in self.mock.texts(key())[-1])
        return job

    def test_at_most_one_new_post_an_hour(self):
        job = self.away_twice("1207-15")
        self.assertEqual(len(self.roots()), 1)
        self.assertIn("This session is away now", self.mock.texts(key())[-1], "still told")
        hooks.handle({"hook_event_name": "SessionEnd", "session_id": A})
        self.assertIsNone(job.join())

    def test_staying_away_past_the_hour_stays_in_its_post(self):
        job = self.in_background(hooks.handle, stop(msg="first"))
        self.wait_posts(key(), 1)
        self.now = "1207-16"  # an hour later, still away (never back)
        self.mock.reply(key(), "go on")
        self.assertEqual(said(job.join()), "go on")
        job = self.in_background(hooks.handle, stop(msg="second"))
        self.wait_for(lambda: "second" in self.mock.texts(key())[-1])
        self.assertEqual(len(self.roots()), 1)
        self.assertNotIn("This session is away now", self.mock.texts(key())[-1])
        hooks.handle({"hook_event_name": "SessionEnd", "session_id": A})
        self.assertIsNone(job.join())

    def test_each_away_starts_a_new_post_and_replies_follow_it(self):
        self.now = "1207-14"
        job = self.in_background(hooks.handle, stop(msg="first"))
        self.wait_posts(key(), 1)
        self.assertEqual(len(self.roots()), 1)
        hooks.handle(test_hooks.prompt())  # you typed: back
        self.assertIsNone(job.join())
        self.now = "1207-15"  # an hour later
        job = self.in_background(hooks.handle, stop(msg="second"))  # waits again: away again
        self.wait_for(lambda: len(self.roots()) == 2)
        self.assertIn("This session is away now", self.mock.texts(key())[-1])
        titles = [json.loads(r["attachments"][0]["content"])["body"][0]["text"] if r["attachments"]
                  else r["body"]["content"] for r in self.roots()]
        marks = [re.search(r"%s-(\d{4}-\d{2})\]" % key(), t).group(1) for t in titles]
        self.assertEqual(marks, ["1207-14", "1207-15"], "each new post has a title of its own")
        self.mock.reply(key(), "/away")  # a hint, in the newest post's thread
        self.wait_for(lambda: len(self.roots()[-1]["replies"]) == 2)
        self.assertEqual(len(self.roots()), 2, "later posts of the period reply to its post")
        with self.mock.lock:  # a reply in the older post still reaches the session
            self.mock.roots[0]["replies"].append(self.mock.message("from the old thread", user=test_hooks.OWNER))
        self.assertEqual(said(job.join()), "from the old thread")

    def test_unmute_while_away_changes_nothing_and_is_told_once(self):
        job = self.in_background(hooks.handle, stop(msg="first"))
        self.wait_posts(key(), 1)
        self.mock.reply(key(), "/unmute")
        self.wait_for(lambda: "posts here when it waits" in self.mock.texts(key())[-1])
        self.mock.reply(key(), "go on")
        self.assertEqual(said(job.join()), "go on")
        job = self.in_background(hooks.handle, stop(msg="second"))
        self.wait_for(lambda: "second" in self.mock.texts(key())[-1])
        self.assertNotIn("This session is away now", self.mock.texts(key())[-1])
        hooks.handle({"hook_event_name": "SessionEnd", "session_id": A})
        self.assertIsNone(job.join())

    def test_unmute_in_a_thread_stays_in_that_thread(self):
        self.set_config(away_after_minutes="off")
        job = self.in_background(hooks.handle, stop(msg="first"))
        self.wait_for(lambda: sessions.load(A)["last"])
        with self.mock.lock:  # an earlier post of the session, as after an earlier away
            self.mock.roots.append(dict(self.mock.message("[%s]" % sessions.load(A)["thread"], app="Workflows"), replies=[]))
        self.mock.reply(key(), "/unmute")
        self.wait_for(lambda: "first" in self.mock.texts(key())[-1])
        self.assertEqual(len(self.roots()), 1)
        hooks.handle({"hook_event_name": "SessionEnd", "session_id": A})
        self.assertIsNone(job.join())


class NewPostWithoutWebhook(NewPostWhenAway):
    webhook = False

    def test_unmute_in_a_thread_stays_in_that_thread(self):
        pass  # (the same as with the webhook)


class ExpiredLogin(BridgeTest):
    def test_told_when_already_expired_as_the_wait_begins(self):
        config.write_json(config.TOKEN, dict(config.read_json(config.TOKEN), expires_at=0, refresh_token="revoked"))
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        self.assertIn("teams-bridge login", self.mock.texts(key())[0])
        hooks.handle({"hook_event_name": "SessionEnd", "session_id": A})
        self.assertIsNone(job.join())


class Watcher(test_resume.Ended):
    def test_a_deleted_thread_does_not_block_the_others(self):
        self.waiting(A)
        self.waiting(B)
        self.end(A)
        self.end(B)
        sessions.update(A, "", lambda s: s.update(root="999"))  # its thread was deleted
        w = self.watcher()
        self.mock.reply(key(B), "fix the bug")
        self.wait_for(lambda: self.has("fixed it", B))
        self.assertNotEqual(sessions.load(A)["root"], "999", "forgotten (its other post, still there, is used)")
        w.join()

    def test_a_failing_run_says_so_and_keeps_your_text(self):
        self.waiting()
        self.end()
        resume = watch.resume
        watch.resume = lambda c, s, text, where=None: 1 / 0
        try:
            watch.run(config.load(), sessions.load(A), "my important reply")
        finally:
            watch.resume = resume
        self.assertTrue(self.has("Could not continue"))
        self.assertTrue(self.has("my important reply"))


class Cli(BridgeTest):
    def run_cli(self, *args, env=None):
        p = subprocess.run([sys.executable, "-I", os.path.join(REPO, "bin", "teams-bridge")] + list(args),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env or os.environ.copy())
        return p.returncode, p.stdout.decode(), p.stderr.decode()

    def test_unknown_command_fails(self):
        code, out, err = self.run_cli("nonsense")
        self.assertNotEqual(code, 0)
        self.assertIn("Unknown command", err)
        self.assertEqual(self.run_cli("help")[0], 0)

    def test_no_traceback_without_a_login(self):
        os.remove(config.TOKEN)
        code, out, err = self.run_cli("test")
        self.assertNotEqual(code, 0)
        self.assertIn("teams-bridge login", err)
        self.assertNotIn("Traceback", err)

    def test_away_needs_no_teams(self):
        os.remove(config.TOKEN)
        with test_resume.Env(CLAUDE_CODE_SESSION_ID=A), contextlib.redirect_stdout(io.StringIO()):
            cli.main(["away"])
        self.assertEqual(sessions.load(A)["local"]["word"], "/away")


if __name__ == "__main__":
    unittest.main()
