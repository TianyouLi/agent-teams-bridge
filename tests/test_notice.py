"""teams-bridge send: notices from scripts, through the webhook only, writing nothing."""
import json
import os
import subprocess
import sys
import unittest

from support import REPO, BridgeTest, config
from teams_bridge import graph, notice, teams


def cards(mock):
    with mock.lock:
        return [(json.loads(r["attachments"][0]["content"]), r) for r in mock.roots]


class Send(BridgeTest):
    def run_cli(self, *args):
        p = subprocess.run([sys.executable, "-I", os.path.join(REPO, "bin", "teams-bridge"), "send"] + list(args),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=os.environ.copy())
        return p.returncode, p.stderr.decode()

    def files(self):
        return sorted(os.path.join(d, f) for top in (config.CONFIG_DIR, config.STATE_DIR) for d, _, fs in os.walk(top) for f in fs)

    def test_a_card_like_notify_sh_and_nothing_written(self):
        os.remove(config.TOKEN)  # no login needed
        before = self.files()
        code, err = self.run_cli("--thread", "boot-1", "--status", "attention", "--big", "Boot test", "PASS one", "FAIL two", "")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.files(), before, "send writes nothing")
        (content, root), = cards(self.mock)
        items = content["body"][0]["items"]
        self.assertEqual(content["body"][0]["style"], "attention")
        self.assertEqual([i["text"] for i in items][0:2], ["[boot-1]", "Boot test"])
        self.assertEqual((items[1]["size"], items[1]["color"]), ("Large", "Attention"))
        self.assertEqual([i.get("color") for i in items[3:]], ["Good", "Attention"])
        self.assertEqual(content["fallbackText"], "[boot-1]\nBoot test\nPASS one\nFAIL two")

    def test_the_same_thread_replies_to_its_post(self):
        self.assertEqual(self.run_cli("--thread", "run-7", "start")[0], 0)
        self.assertEqual(self.run_cli("--thread", "run-7", "done")[0], 0)
        self.assertEqual(self.run_cli("--thread", "run-77", "other")[0], 0)
        with self.mock.lock:
            self.assertEqual([len(r["replies"]) for r in self.mock.roots], [1, 0])

    def test_a_name_does_not_find_a_longer_one(self):
        # the workflow replies to the newest post containing "thread": "build]" was in "[nightly-build]"
        self.assertEqual(self.run_cli("--thread", "nightly-build", "start")[0], 0)
        self.assertEqual(self.run_cli("--thread", "build", "other")[0], 0)
        self.assertEqual(self.run_cli("--thread", "build", "again")[0], 0)
        with self.mock.lock:
            self.assertEqual([len(r["replies"]) for r in self.mock.roots], [0, 1])

    def test_a_session_key_goes_to_the_session_post(self):
        s = {"thread": "claude h · /w · cc-0e025f15", "key": "cc-0e025f15", "part": "1207-15"}
        graph.http(config.load()["webhook"], teams.card(s, "waiting", [], new=True))
        self.assertEqual(self.run_cli("--thread", "build", "other")[0], 0)
        self.assertEqual(self.run_cli("--thread", "cc-0e025f15-1207-15", "to the session")[0], 0)
        with self.mock.lock:
            self.assertEqual([len(r["replies"]) for r in self.mock.roots], [1, 0])

    def test_thread_marks(self):
        self.assertEqual(notice.thread_mark("build"), "[build]")
        self.assertEqual(notice.thread_mark("cc-0e025f15-1207-15"), "cc-0e025f15-1207-15]")
        self.assertEqual(notice.thread_mark("cc-0e025f15"), "cc-0e025f15]")
        self.assertEqual(notice.thread_mark("cc-0e025f15-x"), "[cc-0e025f15-x]")
        self.assertEqual(notice.card("t", [], thread="build")["thread"], "[build]")

    def test_report(self):
        msg = notice.card("why slow", ["cause: x"], report=True)
        items = msg["attachments"][0]["content"]["body"][0]["items"]
        self.assertEqual(items[0]["text"], "🔎 Investigation report: why slow")
        self.assertEqual(items[2]["text"], notice.REPORT)
        self.assertNotIn("thread", msg, "no thread: a new post")

    def test_failures_are_told_and_fail(self):
        self.assertNotEqual(self.run_cli("--status", "great", "t")[0], 0)
        self.assertNotEqual(self.run_cli()[0], 0)
        self.set_config(webhook="")
        code, err = self.run_cli("t")
        self.assertEqual(code, 1)
        self.assertIn("no webhook", err)
        self.set_config(webhook="http://127.0.0.1:9/none")
        self.assertIsNotNone(notice.send(config.load(), "t", [], tries=2, pause=0))


if __name__ == "__main__":
    unittest.main()
