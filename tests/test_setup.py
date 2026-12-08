"""teams-bridge setup and login against the mock, and how the command line tells what failed."""
import io
import os
import unittest
from contextlib import redirect_stdout
from unittest import mock

from support import BridgeTest, config
from mock_teams import CHANNEL, TEAM
from teams_bridge import cli, graph


def run(*args, answers=()):
    """The command, with answers typed at its prompts. Returns what it printed."""
    out = io.StringIO()
    with redirect_stdout(out), mock.patch("builtins.input", side_effect=list(answers)):
        cli.main(list(args))
    return out.getvalue()


class Fails(BridgeTest):
    def fails(self, *args, answers=()):
        """The command exits with a message: that message."""
        with self.assertRaises(SystemExit) as e:
            run(*args, answers=answers)
        return str(e.exception.code)


class Setup(Fails):
    def test_setup_picks_team_and_channel_and_keeps_the_webhook(self):
        self.set_config(team="", channel="", webhook="")
        # "7": no such team, asked again; then the channel, the webhook, and no install
        out = run("setup", answers=["7", "1", "1", " https://example.invalid/hook ", "n"])
        self.assertIn(" 1. Team One", out)
        self.assertIn(" 1. bridge (private)", out)
        self.assertIn("saved " + config.CONFIG, out)
        c = config.load()
        self.assertEqual((c["team"], c["channel"], c["webhook"]), (TEAM, CHANNEL, "https://example.invalid/hook"))
        self.assertIn("Try it: `teams-bridge test`", out)

    def test_setup_logs_you_in_first(self):
        os.remove(config.TOKEN)
        out = run("setup", answers=["1", "1", "", "n"])
        self.assertIn("enter ABCD", out)
        self.assertIn("logged in", out)
        self.assertEqual(config.read_json(config.TOKEN)["refresh_token"], "r-new")

    def test_nothing_to_choose_from(self):
        with self.assertRaises(SystemExit) as e:
            cli.choose("team", [], str)
        self.assertIn("You have no team here", str(e.exception.code))

    def test_stopped_at_a_prompt(self):
        self.assertEqual(self.fails("setup", answers=[EOFError()]), "\nStopped.")


class Login(Fails):
    def setUp(self):
        super().setUp()
        os.remove(config.TOKEN)

    def test_login_waits_for_you_to_sign_in(self):
        self.mock.pending = 2
        out = run("login")
        self.assertIn("https://microsoft.com/devicelogin", out)
        self.assertTrue(out.rstrip().endswith("logged in"))
        self.assertEqual(self.mock.pending, 0, "asked until you signed in")
        self.assertEqual(graph.my_id(), "00000000-0000-0000-0000-00000000cafe")

    def test_no_such_app(self):
        self.set_config(client_id="bad")
        self.assertIn("login failed: AADSTS700016", self.fails("login"))

    def test_code_expired(self):
        self.mock.login_error = "expired_token"
        self.assertIn("login failed: AADSTS70020", self.fails("login"))
        self.assertFalse(os.path.exists(config.TOKEN))

    def test_a_proxy_page_instead_of_the_login(self):
        self.mock.login_page = True
        self.assertIn("HTTP 502", self.fails("login"))

    def test_no_network(self):
        self.set_config(login="http://127.0.0.1:9/login")
        self.assertIn("cannot reach http://127.0.0.1:9/login", self.fails("login"))


class Errors(Fails):
    def test_not_logged_in(self):
        os.remove(config.TOKEN)
        self.assertIn("not logged in: run `teams-bridge login`", self.fails("test"))

    def test_graph_refuses(self):
        self.mock.graph_error = 403
        self.assertIn("Microsoft Graph refused it: HTTP 403", self.fails("test"))

    def test_no_network(self):
        self.set_config(graph="http://127.0.0.1:9/v1.0")
        self.assertTrue(self.fails("test").startswith("Failed: "))

    def test_unknown_command(self):
        with mock.patch("sys.stderr", io.StringIO()) as err:
            self.assertIn("Unknown command or arguments: frobnicate", self.fails("frobnicate"))
        self.assertIn("teams-bridge setup", err.getvalue(), "with the usage")

    def test_away_outside_a_session(self):
        self.assertIn("Away mode is each session's own", self.fails("away"))

    def test_away_default_before_setup(self):
        os.remove(config.CONFIG)
        self.assertEqual(self.fails("away", "default", "5"), "Run `teams-bridge setup` first.")


if __name__ == "__main__":
    unittest.main()
