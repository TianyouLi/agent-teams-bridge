"""Sessions that end (on purpose, by a closed terminal, a crash) and are continued from Teams;
headless runs of Claude; /sessions; an expired login."""
import json
import os
import subprocess
import sys
import time
import unittest

from support import ROOT, BridgeTest, config
from teams_bridge import claude, procs, sessions, teams, watch
from teams_bridge.claude import hooks
from test_hooks import A, B, key, stop

FAKE_CLAUDE = '''
import json, os, sys
calls = os.path.join(os.path.dirname(os.path.abspath(__file__)), "calls.json")
seen = json.load(open(calls)) if os.path.exists(calls) else []
prompt = sys.stdin.read()
seen.append({"argv": sys.argv[1:], "prompt": prompt, "cwd": os.getcwd(), "resumed": os.environ.get("TEAMS_BRIDGE_RESUMED"),
             "claudecode": os.environ.get("CLAUDECODE")})
json.dump(seen, open(calls, "w"))
print("a line from a shell start-up file")
if "please fail" in prompt:
    print(json.dumps({"type": "result", "is_error": True, "result": "API Error: overloaded"}))
    sys.exit(1)
print(json.dumps({"type": "result", "is_error": False, "result": "fixed it"}))
'''


class Env:
    """Set environment variables for a while (the hooks run in this process in the tests)."""
    def __init__(self, **values):
        self.values, self.old = values, {}

    def __enter__(self):
        for k, v in self.values.items():
            self.old[k] = os.environ.get(k)
            os.environ[k] = v

    def __exit__(self, *exc):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class Ended(BridgeTest):
    """A project directory, a fake claude, and helpers for sessions that end (no tests here)."""
    def setUp(self):
        super().setUp()
        self.proj = os.path.join(ROOT, "proj")
        bin_dir = os.path.join(ROOT, "bin")
        os.makedirs(self.proj)
        os.makedirs(bin_dir)
        with open(os.path.join(bin_dir, "fake_claude.py"), "w") as f:
            f.write(FAKE_CLAUDE)
        if os.name == "nt":
            self.claude = os.path.join(bin_dir, "claude.bat")
            with open(self.claude, "w") as f:
                f.write('@"%s" "%s" %%*\n' % (sys.executable, os.path.join(bin_dir, "fake_claude.py")))
        else:
            self.claude = os.path.join(bin_dir, "claude")
            with open(self.claude, "w") as f:
                f.write("#!%s\n%s" % (sys.executable, FAKE_CLAUDE))
            os.chmod(self.claude, 0o755)
        self.calls = os.path.join(bin_dir, "calls.json")
        self.set_config(max_wait_seconds=3, shell="none")  # the watcher stops 3 s after the last activity

    def set_config(self, **values):
        config.write_json(config.CONFIG, dict(config.read_json(config.CONFIG), **values))

    def waiting(self, sid=A):
        """A session waiting while you are away, with its thread in Teams."""
        job = self.in_background(hooks.handle, dict(stop(sid, cwd=self.proj), permission_mode="auto"))
        self.wait_posts(key(sid), 1)
        self.wait_for(lambda: sessions.load(sid)["root"])
        return job

    def end(self, sid=A, reason="other"):
        hooks.handle({"hook_event_name": "SessionEnd", "session_id": sid, "cwd": self.proj, "reason": reason})
        sessions.update(sid, "", lambda s: s.update(program=self.claude))

    def watcher(self):
        return self.in_background(watch.watch)

    def ran(self):
        """The calls of the fake claude."""
        return config.read_json(self.calls, [])

    def has(self, text, sid=A):
        return any(text in t for t in self.mock.texts(key(sid)))


class Ending(Ended):
    def test_closed_terminal_then_continued_from_teams(self):
        job = self.waiting()
        self.end()
        self.assertIsNone(job.join())
        self.assertEqual(self.detached, [procs.bridge("watch")])  # the hook started the watcher
        w = self.watcher()
        self.wait_for(lambda: self.has("This session ended"))
        self.assertTrue(self.has("terminal was closed"))
        self.mock.reply(key(), "fix the bug")
        self.wait_for(lambda: self.has("fixed it"))
        self.assertTrue(self.has("Continuing this session headless"))
        mine = [m for m in self.mock.thread(key()) if teams.plain(m) == "fix the bug"]
        self.assertEqual([r["reactionType"] for r in mine[0]["reactions"]], [teams.SEEN], "👀, as from a listener")
        call = self.ran()[0]
        self.assertEqual(call["argv"][:7], ["-p", "--output-format", "json", "--resume", A, "--permission-mode", "auto"])
        self.assertTrue(call["prompt"].endswith("fix the bug"))
        self.assertEqual(os.path.realpath(call["cwd"]), os.path.realpath(self.proj))
        self.assertEqual(call["resumed"], A)
        self.assertIsNone(call["claudecode"])  # not taken for a Claude inside a Claude
        w.join()  # stops once nothing is left to watch
        self.assertFalse(os.path.exists(watch.WATCHER))

    def test_continued_again_and_again(self):
        self.waiting()
        self.end()
        w = self.watcher()
        for i, text in enumerate(["one", "two"], 1):
            self.mock.reply(key(), text)
            self.wait_for(lambda: len(self.ran()) == i)
        self.assertTrue(self.ran()[1]["prompt"].endswith("two"))
        w.join()

    def test_crash_is_noticed(self):
        fake = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "claude"])
        try:
            with Env(CLAUDE_PID=str(fake.pid)):
                job = self.waiting()
                fake.kill()
                fake.wait()
                self.assertIsNone(job.join())
        finally:
            fake.kill()
        self.assertEqual(self.detached, [procs.bridge("watch")])
        self.assertTrue(sessions.gone(sessions.load(A)))
        sessions.update(A, "", lambda s: s.update(program=self.claude))
        w = self.watcher()
        self.wait_for(lambda: self.has("crashed"))
        self.mock.reply(key(), "go on")
        self.wait_for(lambda: self.has("fixed it"))
        w.join()

    def test_ended_on_purpose_is_not_announced_but_can_be_continued(self):
        self.waiting()
        self.end(reason="prompt_input_exit")  # /exit at the terminal: you were there
        w = self.watcher()
        time.sleep(0.5)
        self.assertFalse(self.has("This session ended"))
        self.mock.reply(key(), "one more thing")
        self.wait_for(lambda: self.has("fixed it"))
        w.join()

    def test_not_announced_when_not_away(self):
        self.waiting()
        self.mock.reply(key(), "/mute")
        self.wait_for(lambda: self.has("stopped posting"))
        self.end()
        w = self.watcher()
        time.sleep(0.5)
        self.assertFalse(self.has("This session ended"))
        w.join()

    def test_failure_is_reported(self):
        self.waiting()
        self.end()
        w = self.watcher()
        self.mock.reply(key(), "please fail")
        self.wait_for(lambda: self.has("Could not continue"))
        self.assertTrue(self.has("API Error: overloaded"))
        w.join()

    def test_resumed_at_a_terminal_is_left_alone(self):
        self.waiting()
        self.end()
        hooks.handle({"hook_event_name": "UserPromptSubmit", "session_id": A, "cwd": self.proj, "prompt": "hi"})
        self.assertFalse(sessions.gone(sessions.load(A)))
        watch.watch()  # nothing to continue (it stays while the session runs: 3 s here)
        self.assertFalse(os.path.exists(self.calls))

    def test_one_watcher_per_machine(self):
        self.waiting()
        self.end()
        w = self.watcher()
        self.wait_for(lambda: config.read_json(watch.WATCHER, {}).get("pid"))
        self.assertFalse(watch.take_over())
        watch.ensure(config.load())
        self.assertEqual(self.detached, [procs.bridge("watch")])  # only the one from SessionEnd
        w.join()

    def test_permission_request_of_a_headless_run_comes_to_teams(self):
        self.waiting()
        self.end()
        sessions.update(A, "", lambda d: sessions.set_local(d, "/back", d["local"]["id"] + 1, "test"))
        # even then: the run was started from Teams
        request = {"hook_event_name": "PermissionRequest", "session_id": A, "cwd": self.proj,
                   "tool_name": "Bash", "tool_input": {"command": "make test"}}
        with Env(CLAUDE_CODE_ENTRYPOINT="sdk-cli", TEAMS_BRIDGE_RESUMED=A):
            job = self.in_background(hooks.handle, request)
            self.wait_for(lambda: self.has("Allow Bash?"))
            self.mock.reply(key(), "y")
            out = job.join()
        self.assertEqual(out["hookSpecificOutput"]["decision"]["behavior"], "allow")


class OpenAgain(Ended):
    """SessionStart: a session resumed at a terminal (e.g. by a script after a reboot) runs again,
    so the watcher leaves it alone, and it listens for your reply while it waits for its first prompt."""
    def start(self, source="resume", sid=A):
        return {"hook_event_name": "SessionStart", "session_id": sid, "cwd": self.proj, "source": source,
                "permission_mode": "default"}

    def live_claude(self):
        """A process that looks like Claude Code running (its command line mentions claude)."""
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "claude"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)  # (cleanups run last first: kill, then wait)
        return p

    def test_resumed_after_a_reboot_is_not_continued_headless_and_hears_you(self):
        self.waiting()
        self.end()  # (as at a reboot: it is gone)
        self.assertEqual([s["id"] for s in watch.watched(config.load())], [A])
        with Env(CLAUDE_PID=str(self.live_claude().pid)):
            job = self.in_background(hooks.handle, self.start())
            self.wait_for(lambda: not sessions.load(A)["ended"])
            self.assertEqual(watch.watched(config.load()), [], "running again: not the watcher's")
            self.wait_for(lambda: self.has("is open again"))  # (it is away: it says so)
            self.mock.reply(key(), "how did the boots go?")
            out = job.join()
        self.assertTrue(out.endswith("how did the boots go?"), "wakes the session, as Stop does")
        self.assertFalse(os.path.exists(self.calls), "no headless run")

    def test_typing_ends_its_wait(self):
        with Env(CLAUDE_PID=str(self.live_claude().pid)):
            job = self.in_background(hooks.handle, self.start("startup"))
            self.wait_for(lambda: sessions.load(A)["turn"] == 1)
            hooks.handle({"hook_event_name": "UserPromptSubmit", "session_id": A, "cwd": self.proj, "prompt": "hi"})
            self.assertIsNone(job.join())

    def test_not_while_claude_works(self):
        before = sessions.load(A)
        self.assertIsNone(hooks.handle(self.start("compact")))  # (during a turn: nothing to listen for)
        self.assertEqual(sessions.load(A)["turn"], before["turn"])
        self.assertFalse(os.path.exists(sessions.path(A)))

    def test_not_headless(self):
        with Env(CLAUDE_CODE_ENTRYPOINT="sdk-cli"):
            self.assertIsNone(hooks.handle(self.start("startup")))
        self.assertFalse(os.path.exists(sessions.path(A)))


class Command(unittest.TestCase):
    def test_through_the_login_shell(self):
        s = dict(sessions.new(A, "/p"), mode="default", program="/opt/claude")
        argv = claude.resume_command({}, s, "/bin/zsh")
        self.assertEqual(argv[:4], ["/bin/zsh", "-lic", 'claude "$@"', "claude"])
        self.assertEqual(argv[4:], ["-p", "--output-format", "json", "--resume", A, "--permission-mode", "default"])
        self.assertEqual(claude.resume_command({}, s, "")[0], "/opt/claude")
        self.assertEqual(claude.resume_prompt("a\nb"), claude.RESUMED_TEXT + "a\nb")

    def test_result_after_other_output(self):
        self.assertEqual(claude.result('Welcome!\n{"result": "done", "is_error": false}\n'), ("done", False))
        self.assertIsNone(claude.result("bash: claude: command not found"))


class Headless(BridgeTest):
    def test_claude_p_is_left_alone(self):
        with Env(CLAUDE_CODE_ENTRYPOINT="sdk-cli"):
            start = time.time()
            self.assertIsNone(hooks.handle(stop()))
            self.assertIsNone(hooks.handle({"hook_event_name": "PermissionRequest", "session_id": A,
                                            "tool_name": "Bash", "tool_input": {"command": "ls"}}))
            self.assertLess(time.time() - start, 1)
        self.assertEqual(self.mock.thread(key()), [])


class SessionList(BridgeTest):
    def test_sessions_lists_this_machine_once(self):
        job = self.in_background(hooks.handle, stop(A))
        self.wait_posts(key(A), 1)
        job_b = self.in_background(hooks.handle, stop(B))
        self.wait_posts(key(B), 1)
        self.wait_for(lambda: sessions.load(B)["root"])
        hooks.handle({"hook_event_name": "SessionEnd", "session_id": B, "reason": "other"})
        job_b.join()
        self.mock.say("/sessions")
        root = self.mock.roots[-1]
        self.wait_for(lambda: root["replies"])
        time.sleep(0.3)
        self.assertEqual(len(root["replies"]), 1)
        text = self.mock.texts_of_root(root)[1]
        waiting, ended = text.split("💤 Ended")
        self.assertIn("Waiting for you**\n• [proj](", waiting)
        self.assertIn(" · %s (away)" % key(A), waiting)
        self.assertIn(" · %s" % key(B), ended)
        self.mock.reply(key(A), "/sessions")  # in a thread: not a message for the session
        time.sleep(0.3)
        self.mock.reply(key(A), "real reply")
        self.assertTrue(job.join().endswith("real reply"))


class Login(BridgeTest):
    def test_expired_login_is_told_through_the_webhook_once(self):
        job = self.in_background(hooks.handle, stop())
        self.wait_posts(key(), 1)
        config.write_json(config.TOKEN, dict(config.read_json(config.TOKEN), expires_at=0, refresh_token="revoked"))
        self.wait_posts(key(), 2)
        time.sleep(0.3)
        texts = self.mock.texts(key())
        self.assertEqual(len(texts), 2)
        self.assertIn("teams-bridge login", texts[1])
        hooks.handle({"hook_event_name": "SessionEnd", "session_id": A})
        self.assertIsNone(job.join())


if __name__ == "__main__":
    unittest.main()
