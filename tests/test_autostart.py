"""Starting the watcher at boot: the crontab line, the LaunchAgent, the Startup command."""
import os
import plistlib
import stat
import unittest

import support  # noqa: F401  (temporary state directories)
from support import ROOT
from teams_bridge import autostart, procs

MINE = "3 8 * * * /home/me/bin/backup.sh\n"


class Crontab(unittest.TestCase):
    def test_line_is_added_once_and_removed_again(self):
        line = "@reboot " + autostart.shell_line(procs.bridge("watch"))
        once = autostart.with_line(MINE, line)
        self.assertEqual(once, MINE + line + " # teams-bridge\n")
        self.assertEqual(autostart.with_line(once, line), once)
        self.assertEqual(autostart.without_line(once), MINE)

    def test_empty_crontab(self):
        self.assertEqual(autostart.with_line("", "@reboot x"), "@reboot x # teams-bridge\n")
        self.assertEqual(autostart.without_line(""), "")

    def test_quoting(self):
        self.assertEqual(autostart.shell_line(["/a b/py", "it's"]), "'/a b/py' 'it'\\''s'")


@unittest.skipIf(os.name == "nt", "a shell script stands in for crontab")
class RealCrontab(unittest.TestCase):
    """Against a stand-in `crontab` command on PATH."""
    def setUp(self):
        self.bin = os.path.join(ROOT, "crontab-bin")
        self.table = os.path.join(ROOT, "crontab.txt")
        os.makedirs(self.bin, exist_ok=True)
        self.path = os.environ["PATH"]
        os.environ["PATH"] = self.bin + os.pathsep + self.path
        self.where, autostart.where = autostart.where, lambda: "cron"  # (on macOS too: never a real LaunchAgent)

    def tearDown(self):
        os.environ["PATH"] = self.path
        autostart.where = self.where

    def fake(self, script):
        p = os.path.join(self.bin, "crontab")
        with open(p, "w") as f:
            f.write("#!/bin/sh\n" + script.replace("TABLE", self.table))
        os.chmod(p, stat.S_IRWXU)

    def test_your_lines_are_kept(self):
        self.fake('if [ "$1" = -l ]; then cat TABLE 2>/dev/null || { echo "no crontab for you" >&2; exit 1; }; '
                  'else cat > TABLE; fi\n')
        self.assertEqual(autostart.read_crontab(), "")  # none yet
        autostart.write_crontab(MINE)
        autostart.enable()
        autostart.enable()
        with open(self.table) as f:
            mine = [x for x in f.read().splitlines() if x.endswith("# teams-bridge")]
        self.assertEqual([x.split()[0] for x in mine], ["@reboot", "*/10"], "at boot, and every 10 minutes")
        autostart.disable()
        with open(self.table) as f:
            self.assertEqual(f.read(), MINE)

    def test_an_unreadable_crontab_is_not_overwritten(self):
        self.fake('if [ "$1" = -l ]; then echo "crontab: permission denied" >&2; exit 1; '
                  'else echo written > TABLE; fi\n')
        with self.assertRaises(OSError):
            autostart.enable()
        with self.assertRaises(OSError):
            autostart.disable()
        self.assertFalse(os.path.exists(self.table))


class Files(unittest.TestCase):
    def test_plist(self):
        p = plistlib.loads(autostart.plist(["/usr/bin/python3", "-I", "/x&y/teams-bridge", "watch"]).encode())
        self.assertEqual(p["ProgramArguments"], ["/usr/bin/python3", "-I", "/x&y/teams-bridge", "watch"])
        self.assertTrue(p["RunAtLoad"])
        self.assertEqual(p["StartInterval"], 600)
        self.assertEqual(p["Label"], autostart.LABEL)

    def test_startup_command(self):
        text = autostart.startup_cmd(["C:\\Python\\python.exe", "-I", "-m", "teams_bridge", "watch"])
        self.assertIn('"C:\\Python\\python.exe" "-I" "-m" "teams_bridge" "watch"', text)


if __name__ == "__main__":
    unittest.main()
