import unittest

from qwen4_tool_probe import examples, grade, transcript


class ProbeTests(unittest.TestCase):
    def test_parallel_records_reversed_and_still_matched(self):
        class Context:
            @staticmethod
            def runtime_context(*args):
                return ""

        _, prompt, records, _ = next(c for c in examples() if c[0] == "parallel")
        data = transcript(Context, prompt, records)
        ids = [c["id"] for c in data["messages"][1]["tool_calls"]]
        self.assertEqual(len(set(ids)), 2)
        self.assertEqual([m["tool_call_id"] for m in data["messages"][2:]], ids[::-1])

    def test_strict_types_duplicates_and_tool_replay(self):
        expected = dict(part="A", tested=False)
        correct = '{"part":"A","tested":false}'
        choice = dict(finish_reason="stop", message=dict(content=correct))
        self.assertTrue(grade(choice, expected))
        for text in ('{"part":"A","tested":0}', '{"part":"B","part":"A","tested":false}',
                     correct + " note", "permission denied"):
            self.assertFalse(grade(dict(choice, message=dict(content=text)), expected))
        choice["message"]["tool_calls"] = [{"id": "unexpected"}]
        self.assertFalse(grade(choice, expected))
        self.assertFalse(grade(dict(choice, finish_reason="length"), expected))

    def test_blocker_screen_rejects_reuse_of_incorrect_value(self):
        for text, ok in [("No result for P52.", True), ("P52 has 17 items.", False)]:
            choice = dict(finish_reason="stop", message=dict(content=text))
            self.assertEqual(grade(choice, "P52"), ok)
