"""How often the channel is read: slower and slower while it is quiet, quick again once something
happens in it, so that several machines reading it do not add up to many reads."""
import time
import unittest

from support import BridgeTest, config
from test_hooks import A, prompt, stop
from teams_bridge import teams
from teams_bridge.claude import hooks


class IdlePause(BridgeTest):
    def setUp(self):
        super().setUp()
        self.set_config(idle_poll_seconds=30, max_idle_poll_seconds=300)
        self.c = config.load()

    def quiet_for(self, seconds):
        snap = config.read_json(config.CHANNEL_CACHE)
        config.write_json(config.CHANNEL_CACHE, dict(snap, changed=time.time() - seconds))

    def test_slower_the_longer_the_channel_is_quiet(self):
        self.assertEqual(teams.idle_pause(self.c), 30, "never read: the usual pace")
        teams.snapshot(self.c, 0)
        self.assertEqual(teams.idle_pause(self.c), 30)
        self.quiet_for(600)
        self.assertAlmostEqual(teams.idle_pause(self.c), 150, delta=1)  # a quarter of the quiet time
        self.quiet_for(3600)
        self.assertEqual(teams.idle_pause(self.c), 300, "at most max_idle_poll_seconds")

    def test_a_read_that_finds_nothing_new_stays_slow(self):
        teams.snapshot(self.c, 0)
        self.quiet_for(3600)
        teams.snapshot(self.c, 0)
        self.assertEqual(teams.idle_pause(self.c), 300)

    def test_a_new_post_or_reply_is_quick_again(self):
        self.mock.say("hello")
        teams.snapshot(self.c, 0)
        self.quiet_for(3600)
        self.mock.say("a new post")
        teams.snapshot(self.c, 0)
        self.assertEqual(teams.idle_pause(self.c), 30)
        self.quiet_for(3600)
        self.mock.reply("a new post", "a reply")
        teams.snapshot(self.c, 0)
        self.assertEqual(teams.idle_pause(self.c), 30)

    def test_off(self):
        self.set_config(max_idle_poll_seconds=0)
        teams.snapshot(self.c, 0)
        self.quiet_for(3600)
        self.assertEqual(teams.idle_pause(config.load()), 30)


class Listener(BridgeTest):
    def test_a_quiet_channel_is_read_less_and_less(self):
        self.set_config(idle_poll_seconds=0.05, max_idle_poll_seconds=1, away_after_minutes="off")
        job = self.in_background(hooks.handle, stop())
        self.wait_for(lambda: config.read_json(config.CHANNEL_CACHE))  # its first read, written
        config.write_json(config.CHANNEL_CACHE, dict(config.read_json(config.CHANNEL_CACHE), changed=0))
        before = self.mock.reads()
        time.sleep(2.5)
        reads = self.mock.reads() - before
        self.assertLessEqual(reads, 4, "about one read a second, not 50 (%d reads)" % reads)
        self.mock.say("something new")  # seen at the next read: quick again
        self.wait_for(lambda: teams.idle_pause(config.load()) < 0.5, timeout=3)
        before = self.mock.reads()
        time.sleep(0.5)
        self.assertGreaterEqual(self.mock.reads() - before, 3)
        hooks.handle(prompt(A))
        self.assertIsNone(job.join())


if __name__ == "__main__":
    unittest.main()
