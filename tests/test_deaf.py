"""A session that runs and waits, but whose listener is gone (killed, or its wait ran out): your
reply to it is not lost without a word. The watcher says it did not arrive, and how to fix it."""
import os
import time
import unittest

from support import config
from test_resume import Ended
from test_hooks import A, key, prompt, stop
from teams_bridge import procs, sessions, teams, watch
from teams_bridge.claude import hooks

DEAD = 999999999  # no such pid


class Deaf(Ended):
    def deaf(self, ago=5):
        """A session with its thread, waiting, with no listener left."""
        job = self.waiting()
        self.assertEqual(sessions.load(A)["listener"]["pid"], os.getpid(), "a listener says it is there")
        hooks.handle(prompt(A))
        self.assertIsNone(job.join())
        sessions.update(A, "", lambda s: s.update(state="waiting", listener={"pid": DEAD, "at": time.time() - ago}))
        self.assertTrue(sessions.deaf(sessions.load(A)))

    def test_your_reply_is_told_it_did_not_arrive(self):
        self.deaf()
        w = self.watcher()
        self.mock.reply(key(), "are you there?")
        self.wait_for(lambda: self.has(watch.DEAF))
        self.assertIn("type anything", "\n".join(self.mock.texts(key())))
        time.sleep(0.3)
        self.assertEqual(sum(watch.DEAF in t for t in self.mock.texts(key())), 1, "once")
        self.assertEqual(self.ran(), [], "not continued headless: it runs at its terminal")
        mine = [m for m in self.mock.thread(key()) if teams.plain(m) == "are you there?"]
        self.assertEqual(mine[0]["reactions"], [], "no 👀: it did not arrive")
        sessions.update(A, "", lambda s: s.update(state="working"))  # you typed there
        w.join()

    def test_what_came_before_its_listener_is_not_told(self):
        self.deaf(ago=0)
        self.mock.reply(key(), "old")  # (before the listener started: it had it)
        sessions.update(A, "", lambda s: s.update(listener=dict(s["listener"], at=time.time() + 1)))
        w = self.watcher()
        time.sleep(0.5)
        self.assertFalse(self.has(watch.DEAF))
        sessions.update(A, "", lambda s: s.update(state="working"))
        w.join()

    def test_a_wait_that_runs_out_starts_the_watcher(self):
        self.set_config(max_wait_seconds=0.5, away_after_minutes="off")
        self.assertIsNone(hooks.handle(stop(A)))
        self.assertTrue(sessions.deaf(sessions.load(A)))
        self.assertEqual([argv[-1] for argv in self.detached], ["watch"])

    def test_which_sessions_are_deaf(self):
        s = dict(sessions.new(A, ""), state="waiting")
        self.assertFalse(sessions.deaf(s), "no listener known (before this was recorded)")
        self.assertFalse(sessions.deaf(dict(s, listener={"pid": os.getpid(), "at": time.time()})))
        dead = dict(s, listener={"pid": DEAD, "at": time.time()})
        self.assertTrue(sessions.deaf(dead))
        self.assertFalse(sessions.deaf(dict(dead, state="working")), "working: the next turn's listener gets it")
        self.assertFalse(sessions.deaf(dict(dead, ended=True)), "ended: the watcher continues it")

    def test_a_new_turn_forgets_the_old_listener(self):
        self.deaf()
        job = self.in_background(hooks.handle, stop(A))
        self.wait_for(lambda: (sessions.load(A)["listener"] or {}).get("pid") == os.getpid())
        self.assertFalse(sessions.deaf(sessions.load(A)))
        self.mock.reply(key(), "for the new listener")
        self.assertTrue(job.join().endswith("for the new listener"))


class LookAfterEachOther(Ended):
    """While a session runs, its listener or the watcher is there: each starts the other."""
    def test_a_listener_starts_a_watcher_that_is_gone(self):
        config.write_json(watch.WATCHER, {"pid": DEAD})
        job = self.waiting()
        self.wait_for(lambda: self.detached)
        self.assertEqual(self.detached, [procs.bridge("watch")], "once, not at every read")
        hooks.handle(prompt(A))
        job.join()

    def test_the_watcher_stays_while_a_session_runs_and_reads_nothing(self):
        self.set_config(max_wait_seconds=60)
        job = self.waiting()
        hooks.handle(prompt(A))  # it works: no listener, no read of Teams
        job.join()
        reads = self.mock.reads()
        w = self.watcher()
        time.sleep(0.5)
        self.assertEqual(config.read_json(watch.WATCHER)["pid"], os.getpid(), "it stays")
        self.assertEqual(self.mock.reads(), reads)
        config.write_json(sessions.path(A), dict(sessions.load(A), at=time.time() - 61))  # nothing left
        w.join()

    def test_a_watcher_just_started_is_not_started_again(self):
        self.waiting()
        self.end()
        c = config.load()
        watch.ensure(c)
        watch.ensure(c)
        self.assertEqual(len(self.detached), 1)
        config.write_json(watch.WATCHER, dict(config.read_json(watch.WATCHER), started=time.time() - watch.STARTING))
        watch.ensure(c)
        self.assertEqual(len(self.detached), 2, "it did not come up: started again")


if __name__ == "__main__":
    unittest.main()
