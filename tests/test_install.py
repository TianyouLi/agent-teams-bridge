import json
import os
import unittest

from support import ROOT, config  # noqa: F401  (must come first)
from teams_bridge.claude import install

MINE = {"model": "opus", "env": {"FOO": "1"},
        "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"},
                                      {"type": "command", "command": "notify-teams.sh"}]}]}}


class Install(unittest.TestCase):
    def setUp(self):
        self.dir = os.path.join(ROOT, "home-%s" % self.id().rsplit(".", 1)[-1])
        os.makedirs(self.dir, exist_ok=True)
        self.settings = os.path.join(self.dir, "settings.json")
        self.commands = os.path.join(self.dir, "commands")
        config.write_json(self.settings, MINE)

    def read(self):
        return config.read_json(self.settings)

    def test_install_keeps_your_settings(self):
        install.install(self.settings, self.commands)
        s = self.read()
        self.assertEqual(s["model"], "opus")
        self.assertEqual(s["env"], {"FOO": "1"})
        self.assertEqual(s["hooks"]["Stop"][0], MINE["hooks"]["Stop"][0])
        ours = s["hooks"]["Stop"][1]["hooks"][0]
        self.assertIn("teams-bridge", ours["command"])
        self.assertTrue(ours["asyncRewake"], "the Stop listener runs in the background")
        self.assertNotIn("PreToolUse", s["hooks"])
        self.assertEqual(config.read_json(self.settings + ".bak"), MINE)
        self.assertTrue(install.installed(self.settings))
        with open(os.path.join(self.commands, "away.md"), encoding="utf-8") as f:
            self.assertIn("away $ARGUMENTS", f.read())

    def test_install_twice_is_install_once(self):
        install.install(self.settings, self.commands)
        once = self.read()
        install.install(self.settings, self.commands)
        self.assertEqual(self.read(), once)

    def test_uninstall_restores(self):
        install.install(self.settings, self.commands)
        install.uninstall(self.settings, self.commands)
        self.assertEqual(self.read(), MINE)
        self.assertEqual(os.listdir(self.commands), [])
        self.assertFalse(install.installed(self.settings))

    def test_install_without_settings_file(self):
        os.remove(self.settings)
        install.install(self.settings, self.commands)
        self.assertEqual(sorted(self.read()["hooks"]), ["PermissionRequest", "SessionEnd", "SessionStart", "Stop", "UserPromptSubmit"])
        install.uninstall(self.settings, self.commands)
        self.assertEqual(self.read(), {})

    def test_backup_is_the_settings_before_the_bridge(self):
        install.install(self.settings, self.commands)
        install.install(self.settings, self.commands)
        self.assertEqual(config.read_json(self.settings + ".bak"), MINE)

    def test_installed_package_form(self):
        old, install.LAUNCHER = install.LAUNCHER, os.path.join(ROOT, "missing")
        try:
            self.assertTrue(install.command("hook").endswith("-I -m teams_bridge hook"))
            install.install(self.settings, self.commands)
            self.assertTrue(install.installed(self.settings))
            install.uninstall(self.settings, self.commands)
            self.assertEqual(self.read(), MINE)
        finally:
            install.LAUNCHER = old

    def test_your_own_slash_command_is_kept(self):
        os.makedirs(self.commands)
        with open(os.path.join(self.commands, "away.md"), "w") as f:
            f.write("my own away")
        self.assertEqual(install.install(self.settings, self.commands)["skipped"], [os.path.join(self.commands, "away.md")])
        install.uninstall(self.settings, self.commands)
        self.assertEqual(os.listdir(self.commands), ["away.md"])
        with open(os.path.join(self.commands, "away.md")) as f:
            self.assertEqual(f.read(), "my own away")

    def test_hook_command_is_quoted(self):
        cmd = install.command("hook")
        self.assertTrue(cmd.startswith('"'))
        self.assertTrue(cmd.endswith('teams-bridge" hook'))
        json.dumps(cmd)


class Again(unittest.TestCase):
    """Installing again, upgrading, moving, uninstalling: what install and uninstall report and keep."""
    def setUp(self):
        self.dir = os.path.join(ROOT, "again-%s" % self.id().rsplit(".", 1)[-1])
        os.makedirs(self.dir, exist_ok=True)
        self.settings = os.path.join(self.dir, "settings.json")
        self.commands = os.path.join(self.dir, "commands")
        config.write_json(self.settings, MINE)

    def read(self):
        return config.read_json(self.settings)

    def test_reports_what_it_found(self):
        self.assertEqual(install.install(self.settings, self.commands)["before"], "none")
        self.assertEqual(install.install(self.settings, self.commands)["before"], "same")
        settings = self.read()  # e.g. installed from another checkout, or before a move
        for groups in settings["hooks"].values():
            for g in groups:
                for x in g["hooks"]:
                    x["command"] = x["command"].replace(install.LAUNCHER, "/old/place/bin/teams-bridge")
        config.write_json(self.settings, settings)
        self.assertEqual(install.problems(self.settings)[0], "missing: /old/place/bin/teams-bridge")
        self.assertEqual(install.install(self.settings, self.commands)["before"], "other")
        self.assertEqual(install.problems(self.settings), [])
        self.assertEqual(len(install.our_commands(self.read())), len(install.HOOKS), "one hook per event, no duplicates")

    def test_package_and_checkout_replace_each_other(self):
        old, install.LAUNCHER = install.LAUNCHER, os.path.join(ROOT, "missing")
        try:
            install.install(self.settings, self.commands)  # pip / pipx: -m teams_bridge
        finally:
            install.LAUNCHER = old
        install.install(self.settings, self.commands)  # the checkout
        self.assertEqual(install.our_commands(self.read()), [install.command("hook")] * len(install.HOOKS))

    def test_settings_with_a_syntax_error_are_left_alone(self):
        with open(self.settings, "w") as f:
            f.write('{"model": "opus",}')
        for step in (install.install, install.uninstall):
            with self.assertRaises(install.SettingsError):
                step(self.settings, self.commands)
            with open(self.settings) as f:
                self.assertEqual(f.read(), '{"model": "opus",}')
        self.assertFalse(os.path.exists(self.settings + ".bak"))

    @unittest.skipIf(os.name == "nt", "links need extra rights on Windows")
    def test_a_linked_settings_file_stays_a_link_with_its_mode(self):
        target = os.path.join(self.dir, "dotfiles-settings.json")
        os.rename(self.settings, target)
        os.symlink(target, self.settings)
        os.chmod(target, 0o644)
        install.install(self.settings, self.commands)
        self.assertTrue(os.path.islink(self.settings))
        self.assertTrue(install.installed(self.settings))
        self.assertEqual(os.stat(target).st_mode & 0o777, 0o644)

    def test_your_hook_that_mentions_teams_bridge_is_yours(self):
        mine = {"type": "command", "command": "echo teams-bridge is great"}
        config.write_json(self.settings, dict(MINE, hooks={"Stop": [{"hooks": [mine]}]}))
        install.install(self.settings, self.commands)
        install.uninstall(self.settings, self.commands)
        self.assertEqual(self.read()["hooks"], {"Stop": [{"hooks": [mine]}]})

    def test_uninstall_without_install_changes_nothing(self):
        before = os.stat(self.settings).st_mtime_ns
        install.uninstall(self.settings, self.commands)
        self.assertEqual(os.stat(self.settings).st_mtime_ns, before)


if __name__ == "__main__":
    unittest.main()
