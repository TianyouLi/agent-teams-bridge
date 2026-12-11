"""Shared test setup: imported before teams_bridge, so that the bridge's config and state go to
a temporary directory instead of your real ones."""
import os
import shutil
import sys
import tempfile
import threading
import unittest

ROOT = tempfile.mkdtemp(prefix="teams-bridge-test-")
os.environ["TEAMS_BRIDGE_CONFIG"] = os.path.join(ROOT, "config")
os.environ["TEAMS_BRIDGE_STATE"] = os.path.join(ROOT, "state")
# tests may run inside Claude Code: not "in a session", and not in a headless one either
for var in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_PID", "CLAUDE_CODE_ENTRYPOINT", "TEAMS_BRIDGE_RESUMED"):
    os.environ.pop(var, None)
# the hook processes some tests run would start a real watcher, which outlives the test
os.environ["TEAMS_BRIDGE_NO_DETACH"] = "1"
# the mock listens on 127.0.0.1; urllib ignores CIDR entries such as 127.0.0.0/8 in no_proxy
for var in ("no_proxy", "NO_PROXY"):
    os.environ[var] = ",".join(filter(None, [os.environ.get(var), "127.0.0.1"]))
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mock_teams import OWNER, MockTeams, configure  # noqa: E402
from teams_bridge import config, procs  # noqa: E402


class BridgeTest(unittest.TestCase):
    """Each test gets an empty state directory and a fresh mock Teams."""
    webhook = True

    def setUp(self):
        shutil.rmtree(ROOT, ignore_errors=True)
        self.mock = MockTeams().start()
        configure(config.CONFIG_DIR, config.STATE_DIR, self.mock.url, webhook=self.webhook)
        self.detached = []  # what the bridge started in the background (not really started in tests)
        self._start_detached = procs.start_detached
        procs.start_detached = lambda argv, env=None: self.detached.append(argv)

    def tearDown(self):
        procs.start_detached = self._start_detached
        self.mock.stop()

    def set_config(self, **values):
        config.write_json(config.CONFIG, dict(config.read_json(config.CONFIG), **values))

    def in_background(self, fn, *args):
        """Run fn (which waits for a Teams reply) in a thread; .join() returns its result."""
        box = {}
        t = threading.Thread(target=lambda: box.setdefault("out", fn(*args)), daemon=True)
        t.start()

        class Job:
            def join(self, timeout=10):
                t.join(timeout)
                if t.is_alive():
                    raise AssertionError("still waiting after %ss" % timeout)
                return box.get("out")
        return Job()

    def wait_for(self, cond, timeout=10):
        import time
        end = time.time() + timeout
        while time.time() < end:
            if cond():
                return
            time.sleep(0.02)
        raise AssertionError("condition not met in %ss" % timeout)

    def wait_posts(self, thread, n):
        """Wait until the thread has n posts in it."""
        self.wait_for(lambda: len(self.mock.thread(thread)) >= n)


__all__ = ["BridgeTest", "OWNER", "REPO", "ROOT", "config"]
