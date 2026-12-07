import io
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout

from support import REPO, BridgeTest, config
from teams_bridge import cli


def run(*args):
    out = io.StringIO()
    with redirect_stdout(out):
        cli.main(list(args))
    return out.getvalue()


class CommandLine(BridgeTest):
    def test_away_default(self):
        self.assertIn("after 25 minutes", run("away", "default", "25"))
        self.assertIn("away:      after 25 minutes of waiting", run("status"))
        self.assertIn("only after /away", run("away", "default", "off"))
        self.assertIn("away:      only after /away", run("status"))

    def test_uninstall_and_install_again(self):
        home = os.path.join(config.STATE_DIR, "fakehome")
        env = dict(os.environ, HOME=home, USERPROFILE=home, PATH="")  # (no crontab: nothing at boot)
        bridge = [sys.executable, "-I", os.path.join(REPO, "bin", "teams-bridge")]
        out = subprocess.run(bridge + ["install"], capture_output=True, text=True, env=env).stdout
        self.assertIn("Installed the hooks", out)
        out = subprocess.run(bridge + ["install"], capture_output=True, text=True, env=env).stdout
        self.assertIn("were up to date", out)
        self.assertNotIn("Restart", out)
        out = subprocess.run(bridge + ["uninstall"], capture_output=True, text=True, env=env).stdout
        self.assertIn("What still runs stops", out)
        self.assertTrue(config.off())
        out = subprocess.run(bridge + ["install"], capture_output=True, text=True, env=env).stdout
        self.assertIn("Installed the hooks", out)
        self.assertFalse(config.off())
        subprocess.run(bridge + ["uninstall", "--purge"], capture_output=True, text=True, env=env, check=True)
        self.assertFalse(os.path.exists(config.CONFIG))
        self.assertFalse(os.path.exists(config.STATE_DIR) and os.listdir(config.STATE_DIR) == ["token.json"])

    def test_status(self):
        out = run("status")
        self.assertIn("posts via webhook", out)
        self.assertIn("login:     ok", out)
        self.assertIn("away:      after 0 minutes of waiting", out)

    def test_status_when_logged_out(self):
        os.remove(config.TOKEN)
        self.assertIn("login:     FAILED", run("status"))

    def test_help(self):
        self.assertIn("teams-bridge setup", run())
        self.assertIn("teams-bridge setup", run("--help"))

    def test_python_dash_m(self):
        out = subprocess.run([sys.executable, "-m", "teams_bridge", "away", "default", "off"], cwd=REPO,
                             capture_output=True, text=True, env=os.environ.copy())
        self.assertEqual((out.returncode, out.stdout), (0, "Sessions of this machine become away only after /away.\n"))

    def test_selftest(self):
        """`teams-bridge test` posts, waits for your reply, and confirms it."""
        job = self.in_background(run, "test")
        self.wait_for(lambda: self.mock.roots)
        key = next(k for k in self.mock.texts_of_root(self.mock.roots[0])[0].split() if k.startswith("cc-"))
        self.mock.reply(key.rstrip("]"), "pong")
        self.assertIn("your reply: pong", job.join())
        self.assertIn("pong", self.mock.texts_of_root(self.mock.roots[0])[-1])


if __name__ == "__main__":
    unittest.main()
