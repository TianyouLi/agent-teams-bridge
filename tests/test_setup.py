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
    def hook(self):
        return self.mock.url.replace("http://", "https://") + "/webhook"  # (what you paste: a link)

    def test_setup_with_one_team_and_channel_asks_only_for_the_webhook(self):
        self.set_config(team="", channel="", webhook="")
        with mock.patch.object(cli.notice, "send", return_value=None) as send:
            out = run("setup", answers=[" " + self.hook() + " ", "n", "n"])  # the webhook; no install, no test
        self.assertIn("team: Team One", out)
        self.assertIn("channel: bridge (private)", out)
        self.assertIn("make.powerautomate.com", out, "how to get the webhook")
        self.assertIn("Team One / bridge", out, "the channel to set in the flow")
        self.assertIn("Posted a test card", out)
        self.assertEqual(send.call_args[0][0]["webhook"], self.hook(), "checked with a test card")
        c = config.load()
        self.assertEqual((c["team"], c["channel"], c["webhook"]), (TEAM, CHANNEL, self.hook()))
        self.assertIn("teams-bridge invite", out)

    def test_a_webhook_that_fails_is_asked_again(self):
        self.set_config(webhook="")
        with mock.patch.object(cli.notice, "send", side_effect=["HTTPError 404", None]):
            out = run("setup", answers=["not a link", self.hook() + "x", self.hook(), "n", "n"])
        self.assertIn("That is not a link", out)
        self.assertIn("Posting through it failed (HTTPError 404)", out)
        self.assertEqual(config.load()["webhook"], self.hook())

    def test_the_webhook_check_posts_a_card(self):
        self.set_config(webhook="")
        run("setup", answers=["", "n", "n"])  # skipped
        self.assertEqual(config.load()["webhook"], "")
        self.assertIsNone(cli.notice.send(dict(config.load(), webhook=self.mock.url + "/webhook"), "✅ x", [], tries=1))
        self.assertIn("✅ x", "\n".join(t for r in self.mock.roots for t in self.mock.texts_of_root(r)))

    def test_setup_installs_and_tests_by_default(self):
        with mock.patch.object(cli, "do_install") as install, mock.patch.object(cli, "selftest") as test:
            run("setup", answers=["", "", ""])  # no webhook; Enter, Enter
        install.assert_called_once()
        test.assert_called_once()

    def test_only_the_webhook(self):
        with mock.patch.object(cli.notice, "send", return_value=None):
            out = run("setup", "--webhook", answers=[self.hook()])
        self.assertEqual(config.load()["webhook"], self.hook())
        self.assertNotIn("team:", out)
        os.remove(config.CONFIG)
        self.assertEqual(self.fails("setup", "--webhook"), "Run `teams-bridge setup` first.")

    def test_setup_logs_you_in_first(self):
        os.remove(config.TOKEN)
        out = run("setup", answers=["", "n", "n"])
        self.assertIn("enter ABCD", out)
        self.assertIn("logged in", out)
        self.assertEqual(config.read_json(config.TOKEN)["refresh_token"], "r-new")

    def test_several_teams_are_listed(self):
        teams_list = {"value": [{"id": "t1", "displayName": "Team One"}, {"id": TEAM, "displayName": "Team Two"}]}
        call = cli.graph.call
        with mock.patch.object(cli.graph, "call", side_effect=lambda c, p, *a: teams_list if p == "/me/joinedTeams" else call(c, p, *a)):
            out = run("setup", answers=["7", "2", "", "n", "n"])  # "7": no such team, asked again
        self.assertIn(" 2. Team Two", out)
        self.assertEqual(config.load()["team"], TEAM)

    def test_nothing_to_choose_from(self):
        with self.assertRaises(SystemExit) as e:
            cli.choose("team", [], str)
        self.assertIn("You have no team here", str(e.exception.code))

    def test_stopped_at_a_prompt(self):
        self.assertEqual(self.fails("setup", answers=[EOFError()]), "\nStopped.")


class Invite(Fails):
    def test_another_machine_joins_with_the_code(self):
        self.set_config(webhook="https://example.invalid/hook", client_id="mine")
        out = run("invite")
        code = next(w for w in out.split() if w.startswith(cli.CODE))
        self.assertIn("give it only to\nyour own machines", out)
        # the other machine: nothing set up yet (only the endpoints of the mock)
        c = config.read_json(config.CONFIG)
        config.write_json(config.CONFIG, {"graph": c["graph"], "login": c["login"]})
        os.remove(config.TOKEN)
        out = run("setup", "--join", code, answers=["n", "n"])
        self.assertIn("Joined the team, channel and webhook", out)
        self.assertNotIn("make.powerautomate.com", out, "no webhook to ask for")
        c = config.load()
        self.assertEqual((c["team"], c["channel"], c["webhook"], c["client_id"]),
                         (TEAM, CHANNEL, "https://example.invalid/hook", "mine"))

    def test_the_default_app_is_not_in_the_code(self):
        out = run("invite")
        self.assertNotIn("client_id", str(cli.join_code(next(w for w in out.split() if w.startswith(cli.CODE)))))

    def test_codes_that_are_not(self):
        self.assertIn("not a code", self.fails("setup", "--join", "hello"))
        self.assertIn("broken", self.fails("setup", "--join", cli.CODE + "!!!"))
        self.assertIn("broken", self.fails("setup", "--join", cli.CODE + "e30"))  # {}
        self.assertIn("Unknown arguments", self.fails("setup", "--frobnicate"))

    def test_before_setup(self):
        os.remove(config.CONFIG)
        self.assertEqual(self.fails("invite"), "Run `teams-bridge setup` first.")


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
