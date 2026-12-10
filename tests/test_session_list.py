"""The answer to /sessions: by state, newest first, each with a link to its thread; of the ended
sessions the newest 3, the others folded (still with links) behind a button."""
import time
import unittest

from support import BridgeTest, config
from teams_bridge import sessions, teams


class SessionList(BridgeTest):
    def session(self, n, ago, state="waiting", ended=False, root=True):
        s = sessions.new("%04d0000-0000" % n, "/work/p%d" % n)
        return dict(s, at=time.time() - ago, state=state, ended=ended, root=str(1000 + n) if root else None)

    def card(self, found, snap=()):
        return teams.session_list(config.load(), list(snap), found)

    def lines(self, card):
        return [b["text"] for b in card["body"] if b.get("text")]

    def test_groups_newest_first_with_links(self):
        found = [self.session(1, 50), self.session(2, 10, root=False), self.session(3, 30, "working"),
                 self.session(4, 99, ended=True)]
        lines = self.lines(self.card(found))
        heads = [x for x in lines if x.startswith("**")]
        self.assertEqual(heads, ["**⏳ Waiting for you**", "**⚙️ Working**", "**💤 Ended (reply in its thread to continue it)**"])
        order = [x for x in lines if x.startswith("•")]
        self.assertEqual([n for x in order for n in "1234" if "p%s" % n in x], list("2134"))
        self.assertTrue(order[0].startswith("• p2 · "), "no thread yet: no link")
        self.assertIn("• [p1](https://teams.microsoft.com/l/message/", order[1])
        self.assertIn("/1001?groupId=", order[1])

    def test_the_link_teams_gave_is_used(self):
        url = "https://teams.microsoft.com/l/message/x/1001?tenantId=t"
        lines = self.lines(self.card([self.session(1, 5)], [{"id": "1001", "webUrl": url}]))
        self.assertIn("[p1](%s)" % url, lines[-1])

    def test_the_link_opens_the_newest_message_of_the_thread(self):
        snap = [{"id": "1001", "replies": [{"id": "1003"}, {"id": "1005"}, {"id": "1009", "deletedDateTime": "x"}]}]
        line = self.lines(self.card([self.session(1, 5)], snap))[-1]
        self.assertIn("/1005?groupId=", line)
        self.assertIn("&parentMessageId=1001)", line)
        url = "https://teams.microsoft.com/l/message/x/1005?parentMessageId=1001"
        snap[0]["replies"][1]["webUrl"] = url
        self.assertIn("(%s)" % url, self.lines(self.card([self.session(1, 5)], snap))[-1])

    def test_old_ended_sessions_are_folded(self):
        found = [self.session(n, n * 10, ended=True) for n in range(1, 7)]
        body = self.card(found)["body"]
        shown = [b["text"] for b in body if b.get("text", "").startswith("•")]
        self.assertEqual(len(shown), 3)
        self.assertIn("p1", shown[0])
        more = next(b for b in body if b["type"] == "Container")
        self.assertFalse(more["isVisible"])
        self.assertEqual(len(more["items"]), 3)
        self.assertIn("[p4](", more["items"][0]["text"], "newest of the folded first, with its link")
        toggle = next(b for b in body if b["type"] == "ActionSet")["actions"][0]
        self.assertEqual((toggle["type"], toggle["title"], toggle["targetElements"]),
                         ("Action.ToggleVisibility", "3 more ended", [more["id"]]))

    def test_three_ended_fold_nothing(self):
        body = self.card([self.session(n, n, ended=True) for n in range(3)])["body"]
        self.assertFalse([b for b in body if b["type"] != "TextBlock"])

    def test_none(self):
        self.assertIn("(none)", self.lines(self.card([])))

    def test_brackets_in_a_name_do_not_break_the_link(self):
        s = dict(self.session(1, 5), name="fix [x]")
        line = self.lines(self.card([s]))[-1]
        self.assertIn("[p1 · fix (x)](", line)


if __name__ == "__main__":
    unittest.main()
