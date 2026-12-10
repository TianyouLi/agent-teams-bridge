"""When things go wrong: the watcher keeps going, the login says what is needed, files and locks
survive what is left behind."""
import json
import os
import time
import unittest

from support import ROOT, BridgeTest, config
from test_resume import Ended
from test_hooks import A, key
from teams_bridge import graph, teams, watch
from teams_bridge.claude import transcript


class Watcher(Ended):
    def ended(self):
        self.waiting()
        self.end()
        return self.watcher()

    def test_throttled_then_goes_on(self):
        w = self.ended()
        self.wait_for(lambda: self.has("This session ended"))
        self.mock.throttle = 1  # its next read: 429, Retry-After 1 s
        self.mock.reply(key(), "fix the bug")
        self.wait_for(lambda: self.has("fixed it"), timeout=15)
        self.assertEqual(self.mock.throttle, 0)
        w.join(timeout=15)

    def test_graph_failing_for_a_while(self):
        w = self.ended()
        self.wait_for(lambda: self.has("This session ended"))
        self.mock.graph_error = 500
        time.sleep(0.3)  # several reads fail
        self.mock.graph_error = None
        self.mock.reply(key(), "fix the bug")
        self.wait_for(lambda: self.has("fixed it"))
        w.join()

    def test_agent_program_missing(self):
        w = self.ended()
        from teams_bridge import sessions
        sessions.update(A, "", lambda s: s.update(program=os.path.join(ROOT, "no-such-claude")))
        self.mock.reply(key(), "go on")
        self.wait_for(lambda: self.has("Could not continue the session"))
        w.join()

    def test_a_run_that_breaks_is_told_with_your_reply(self):
        resume = watch.resume
        watch.resume = lambda c, s, text, where=None: (_ for _ in ()).throw(RuntimeError("disk full"))
        try:
            w = self.ended()
            self.mock.reply(key(), "the reply")
            self.wait_for(lambda: self.has("Your reply was: the reply"))
            self.assertTrue(self.has("(disk full)"))
            w.join()
        finally:
            watch.resume = resume

    def test_posts_that_fail_do_not_stop_the_run(self):
        post = teams.post

        def failing(c, s, title, lines, new=False):
            if title.startswith(("▶️", "🤖", "⚠️ Could not")):
                raise OSError("Teams is down")
            return post(c, s, title, lines, new)
        w = self.ended()
        self.wait_for(lambda: self.has("This session ended"))
        teams.post = failing
        try:
            self.mock.reply(key(), "go on")
            self.wait_for(lambda: len(self.ran()) == 1)  # claude ran, though nothing could be told
            w.join()
        finally:
            teams.post = post
        self.assertFalse(self.has("fixed it"))

    def test_not_set_up(self):
        self.set_config(team="")
        watch.watch()  # returns at once
        self.assertFalse(os.path.exists(watch.WATCHER))


class WatcherAsYou(Ended):
    """No webhook: the watcher posts through Graph as you, and does not read that back as a reply."""
    webhook = False

    def test_its_posts_are_not_replies(self):
        self.waiting()
        self.end()
        w = self.watcher()
        self.mock.reply(key(), "fix the bug")
        self.wait_for(lambda: self.has("fixed it"))
        w.join()
        self.assertEqual(len(self.ran()), 1, "its own posts did not start another run")


class Token(BridgeTest):
    def expire(self, **token):
        config.write_json(config.TOKEN, dict(config.read_json(config.TOKEN), expires_at=0, **token))

    def test_refreshed_when_expired(self):
        self.expire()
        graph.my_id()
        self.assertEqual(self.mock.refreshes, 1)
        self.assertEqual(config.read_json(config.TOKEN)["refresh_token"], "r2")

    def test_expired_without_a_refresh_token(self):
        self.expire(refresh_token="")
        with self.assertRaises(graph.LoginError) as e:
            graph.my_id()
        self.assertIn("run `teams-bridge login`", str(e.exception))

    def test_no_network_is_not_a_login_problem(self):
        self.expire()
        self.set_config(login="http://127.0.0.1:9/login")
        with self.assertRaises(OSError) as e:
            graph.my_id()
        self.assertNotIsInstance(e.exception, graph.LoginError)  # (the listeners try again later)
        self.assertIn("cannot reach", str(e.exception))

    def test_a_token_graph_no_longer_takes_is_refreshed_once(self):
        self.mock.unauthorized = 1
        self.assertIn("value", graph.call(config.load(), "/me/joinedTeams"))
        self.assertEqual(self.mock.refreshes, 1)

    def test_a_refresh_keeps_the_old_refresh_token(self):
        graph.save_token({"access_token": "x", "expires_in": 60}, {"refresh_token": "old"})
        self.assertEqual(config.read_json(config.TOKEN)["refresh_token"], "old")

    def test_a_date_that_is_no_date(self):
        os.makedirs(config.STATE_DIR, exist_ok=True)
        graph.note_clock("not a date")
        graph.note_clock(None)
        self.assertIsNone(config.read_json(config.CLOCK))


class Files(BridgeTest):
    def test_a_write_that_fails_leaves_the_file_as_it_was(self):
        path = os.path.join(config.STATE_DIR, "x.json")
        config.write_json(path, {"a": 1})
        with self.assertRaises(TypeError):
            config.write_json(path, {"a": object()})
        self.assertEqual(config.read_json(path), {"a": 1})
        self.assertEqual(sorted(os.listdir(config.STATE_DIR)).count("x.json"), 1)
        self.assertFalse([f for f in os.listdir(config.STATE_DIR) if f.endswith(".tmp")])

    def test_a_lock_left_by_a_dead_process_is_taken_over(self):
        path = os.path.join(config.STATE_DIR, "x.lock")
        os.makedirs(config.STATE_DIR, exist_ok=True)
        with open(path, "w") as f:
            f.write("999999999 0")  # no such pid
        old = time.time() - 5
        os.utime(path, (old, old))
        start = time.time()
        with config.lock(path):
            pass
        self.assertLess(time.time() - start, 2)
        self.assertFalse(os.path.exists(path))

    def test_a_lock_without_a_holder_is_taken_over_once_stale(self):
        path = os.path.join(config.STATE_DIR, "y.lock")
        os.makedirs(config.STATE_DIR, exist_ok=True)
        open(path, "w").close()  # empty: its holder cannot be told
        old = time.time() - 60
        os.utime(path, (old, old))
        with config.lock(path, stale_seconds=30):
            pass
        self.assertFalse(os.path.exists(path))

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), "needs a directory you cannot write to")
    def test_a_lock_in_a_directory_you_cannot_write_to(self):
        d = os.path.join(ROOT, "readonly")
        os.makedirs(d)
        os.chmod(d, 0o500)
        try:
            with self.assertRaises(PermissionError):
                with config.lock(os.path.join(d, "z.lock")):
                    pass
        finally:
            os.chmod(d, 0o700)


class Transcript(unittest.TestCase):
    def test_missing_or_broken(self):
        self.assertEqual(transcript.entries(os.path.join(ROOT, "none.jsonl")), [])
        path = os.path.join(ROOT, "broken.jsonl")
        os.makedirs(ROOT, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write('{"type":"ai-title", broken\n' + json.dumps({"type": "ai-title", "aiTitle": "ok"}) + "\n")
        self.assertEqual(transcript.name(transcript.titles(path)), "ok")


if __name__ == "__main__":
    unittest.main()
