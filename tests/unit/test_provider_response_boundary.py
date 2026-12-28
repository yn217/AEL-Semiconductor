import unittest

from sael.ai.providers import _output_text, _response_envelope


def message(text="{}", **fields):
    return dict(type="message", role="assistant", status="completed",
                content=[dict(type="output_text", text=text)], **fields)


class ProviderResponseBoundaryTests(unittest.TestCase):
    def test_ambiguous_and_non_json_envelopes_are_rejected(self):
        for raw in (b'{"status":"failed","status":"completed"}',
                    b'{"usage":{"x":NaN}}', b'[]', b'\xff'):
            with self.subTest(raw=raw), self.assertRaises((ValueError, UnicodeError)):
                _response_envelope(raw)
        self.assertEqual(_response_envelope(b'{"status":"completed"}')["status"], "completed")

    def test_only_one_completed_assistant_message_is_accepted(self):
        self.assertEqual(_output_text({"output": [{"type": "reasoning"}, message()]}), "{}")
        for messages in ([message("{"), message("}")],
                         [dict(message(), role="user")],
                         [dict(message(), status="incomplete")],
                         [{"type": "function_call", "name": "shell"}]):
            with self.subTest(messages=messages), self.assertRaises(ValueError):
                _output_text({"output": messages})


if __name__ == "__main__":
    unittest.main()
