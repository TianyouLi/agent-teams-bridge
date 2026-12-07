import unittest

import support  # noqa: F401  (must come first)
from teams_bridge import replies

COLOR = {"question": "Which color?", "options": [{"label": "Red", "description": "warm"},
                                                 {"label": "Blue", "description": "cool"}]}
TOOLS = {"question": "Which tools?", "multiSelect": True,
         "options": [{"label": "gcc"}, {"label": "clang"}, {"label": "icx"}]}


class Answers(unittest.TestCase):
    def test_number_picks_option(self):
        self.assertEqual(replies.parse_answers([COLOR], " 2 "), {"Which color?": "Blue"})

    def test_own_words(self):
        self.assertEqual(replies.parse_answers([COLOR], "green, please"), {"Which color?": "green, please"})

    def test_number_out_of_range_is_text(self):
        self.assertEqual(replies.parse_answers([COLOR], "3"), {"Which color?": "3"})

    def test_multiselect(self):
        self.assertEqual(replies.parse_answers([TOOLS], "1,3"), {"Which tools?": "gcc, icx"})
        self.assertEqual(replies.parse_answers([TOOLS], "1， 2"), {"Which tools?": "gcc, clang"})

    def test_several_questions_one_line_each(self):
        self.assertEqual(replies.parse_answers([COLOR, TOOLS], "1\n2 3"),
                         {"Which color?": "Red", "Which tools?": "clang, icx"})

    def test_missing_line_is_empty(self):
        self.assertEqual(replies.parse_answers([COLOR, TOOLS], "1"), {"Which color?": "Red", "Which tools?": ""})

    def test_question_lines(self):
        lines = replies.question_lines([COLOR])
        self.assertEqual(lines[:3], ["Which color?", "1. Red — warm", "2. Blue — cool"])
        self.assertIn("one line per question", replies.question_lines([COLOR, TOOLS])[-1])


class Permission(unittest.TestCase):
    def test_allow(self):
        for t in ("y", "Yes", "ok", "allow it", "好的", "可以"):
            self.assertEqual(replies.parse_permission(t), {"behavior": "allow"}, t)

    def test_deny_with_reason(self):
        d = replies.parse_permission("n use a temp dir instead")
        self.assertEqual(d["behavior"], "deny")
        self.assertTrue(d["message"].endswith("use a temp dir instead"))
        self.assertTrue(replies.parse_permission("不行，太危险")["message"].endswith("行，太危险"))

    def test_anything_else_denies(self):
        self.assertEqual(replies.parse_permission("yesterday's build?")["behavior"], "deny")
        self.assertEqual(replies.parse_permission("wait")["behavior"], "deny")


class Text(unittest.TestCase):
    def test_clip(self):
        self.assertEqual(replies.clip("a\n\nb", 100), ["a", "b"])
        self.assertEqual(replies.clip("", 100), ["(no text)"])
        lines = replies.clip("x" * 50, 10)
        self.assertEqual(lines[0], "x" * 10)
        self.assertIn("40 more characters", lines[1])


class Trailer(unittest.TestCase):
    def test_question_or_not(self):
        self.assertEqual(replies.trailer("Tests pass. Shall I open the PR?"), "— reply here to answer")
        self.assertEqual(replies.trailer("要我提交吗？"), "— reply here to answer")
        self.assertEqual(replies.trailer("**Shall I?**"), "— reply here to answer")
        self.assertIn("nothing is needed", replies.trailer("Done. All 88 tests pass."))
        self.assertIn("nothing is needed", replies.trailer(None))


if __name__ == "__main__":
    unittest.main()
