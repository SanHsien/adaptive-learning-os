import io
import json
import unittest
from unittest.mock import Mock

from tutor_provider import configured_providers, request_tutor, TutorError, MAX_RESPONSE


class TutorProviderTests(unittest.TestCase):
    def setUp(self):
        self.env = {"LEARNFORGE_TUTOR_ENABLED": "1"}
        for prefix in ("OPENAI", "ANTHROPIC", "GEMINI"):
            self.env[prefix + "_API_KEY"] = "synthetic-key"
            self.env[prefix + "_MODEL"] = "synthetic-model"

    def test_opt_in_and_fixed_destinations(self):
        self.assertEqual(configured_providers({}), [])
        cases = [
            ("openai", "https://api.openai.com/v1/chat/completions", {"choices": [{"message": {"content": "answer"}}]}),
            ("anthropic", "https://api.anthropic.com/v1/messages", {"content": [{"type": "text", "text": "answer"}]}),
            ("google", "https://generativelanguage.googleapis.com/v1beta/models/synthetic-model:generateContent", {"candidates": [{"content": {"parts": [{"text": "answer"}]}}]}),
        ]
        for name, url, payload in cases:
            with self.subTest(name=name):
                opener = Mock()
                opener.open.return_value = io.BytesIO(json.dumps(payload).encode())
                self.assertEqual(request_tutor(name, "synthetic question", env=self.env, opener=opener), "answer")
                req = opener.open.call_args.args[0]
                self.assertEqual(req.full_url, url)
                self.assertIn(b"synthetic question", req.data)
                self.assertNotIn("synthetic-key", req.full_url)
                self.assertNotIn(b"synthetic-key", req.data)

    def test_rejects_unconfigured_invalid_and_oversize(self):
        opener = Mock()
        for provider, prompt in [("unknown", "question"), ("openai", ""), ("openai", "x" * 24001)]:
            with self.assertRaises(TutorError):
                request_tutor(provider, prompt, env=self.env, opener=opener)
        opener.open.assert_not_called()
        opener.open.return_value = io.BytesIO(b"x" * (MAX_RESPONSE + 1))
        with self.assertRaisesRegex(TutorError, "request failed"):
            request_tutor("openai", "question", env=self.env, opener=opener)

    def test_errors_do_not_disclose_credentials(self):
        opener = Mock()
        opener.open.side_effect = OSError("synthetic-key private question")
        with self.assertRaisesRegex(TutorError, "^Tutor provider request failed\\.$"):
            request_tutor("openai", "question", env=self.env, opener=opener)


if __name__ == "__main__":
    unittest.main()
