"""Doc 97 8.3 / 87 7.3: pre-send check, redaction, export preview (SEC-D04, SEC-D05)."""
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import os
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import security_confidentiality as sc
from providers import ResponsesAdapter

NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)
BASE = {"id": "POL-1", "allowedProviderIds": ["ASTRA"], "allowedArtifactIds": ["ART-RTL"],
        "allowedClassification": ["internal"], "allowExternal": True,
        "expiresAt": "2027-01-01T00:00:00Z", "approvalRef": "APPROVAL-1"}


def policy(**over):
    return sc.parse_policy({**BASE, **over})


class PolicyTests(unittest.TestCase):
    def test_allowed(self):
        self.assertEqual(sc.check_send(policy(), "ASTRA", ["ART-RTL"], "internal", NOW), [])

    def test_default_deny_without_policy_or_external(self):
        self.assertEqual(sc.check_send(None, "ASTRA", ["ART-RTL"], "internal", NOW), ["no-policy"])
        self.assertIn("external-off", sc.check_send(policy(allowExternal=False), "ASTRA", ["ART-RTL"], "internal", NOW))

    def test_one_unlisted_artifact_blocks_all(self):
        self.assertIn("artifact-not-allowed", sc.check_send(policy(), "ASTRA", ["ART-RTL", "ART-X"], "internal", NOW))

    def test_provider_classification_and_empty_manifest(self):
        self.assertIn("provider-not-allowed", sc.check_send(policy(), "OTHER", ["ART-RTL"], "internal", NOW))
        self.assertIn("classification-not-allowed", sc.check_send(policy(), "ASTRA", ["ART-RTL"], "secret", NOW))
        self.assertIn("manifest-empty", sc.check_send(policy(), "ASTRA", [], "internal", NOW))

    def test_expiry_boundary_and_unknown(self):
        self.assertIn("policy-expired", sc.check_send(policy(expiresAt="2026-12-22T00:00:00Z"), "ASTRA", ["ART-RTL"], "internal", NOW))
        for bad in ("tomorrow", "2027-01-01T00:00:00"):
            self.assertIn("expiry-unknown", sc.check_send(policy(expiresAt=bad), "ASTRA", ["ART-RTL"], "internal", NOW))

    def test_malformed_policy_rejected(self):
        for over in ({"allowExternal": "true"}, {"allowedProviderIds": "ASTRA"}, {"extra": 1}):
            with self.assertRaises(ValueError):
                policy(**over)
        with self.assertRaises(ValueError):
            sc.parse_policy({"id": "P"})


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.task = SimpleNamespace(task_id="T", snapshot_id="s", profile_id="d", kind="propose_rtl_links")
        ref = SimpleNamespace(artifact_id="ART-RTL", range_id="R", start_byte=0, end_byte=3,
                              start_line=1, end_line=1, digest="a" * 64)
        self.assignment = SimpleNamespace(preamble=b'{"requirements": []}', contexts=((ref, b"rtl"),), input_digest="b" * 64)

    def test_denied_send_does_not_touch_network(self):
        adapter = ResponsesAdapter("ASTRA", "m", "https://api.openai.com/v1", "K_TEST",
                                   send_policy=policy(allowedArtifactIds=["ART-OTHER"]), enforce_send_policy=True)
        with patch.dict(os.environ, {"K_TEST": "secret-value-1"}), patch("providers._open_provider") as call:
            with self.assertRaises(sc.SendDenied) as ctx:
                adapter.generate(self.task, self.assignment)
        call.assert_not_called()
        self.assertEqual(ctx.exception.reasons, ("artifact-not-allowed",))
        self.assertNotIn("secret-value-1", str(ctx.exception))

    def test_enforced_without_policy_denies(self):
        adapter = ResponsesAdapter("ASTRA", "m", "https://api.openai.com/v1", "K_TEST", enforce_send_policy=True)
        with patch.dict(os.environ, {"K_TEST": "secret-value-1"}), patch("providers._open_provider") as call:
            with self.assertRaises(sc.SendDenied):
                adapter.generate(self.task, self.assignment)
        call.assert_not_called()


class RedactionTests(unittest.TestCase):
    def test_redacts_tokens_and_known_secrets(self):
        text = ("Authorization: Bearer abcdef123456 X-SAEL-Session: tok123456 "
                "GET /api?token=zzzz1234&a=1 key sk-abcdefgh12345 env=hunter2pass")
        out = sc.redact(text, secrets=("hunter2pass",))
        for leaked in ("abcdef123456", "tok123456", "zzzz1234", "sk-abcdefgh12345", "hunter2pass"):
            self.assertNotIn(leaked, out)
        self.assertIn("a=1", out)

    def test_plain_text_unchanged(self):
        self.assertEqual(sc.redact("fifo depth 8"), "fifo depth 8")

    def test_export_preview_is_not_written_and_counts(self):
        preview = sc.export_preview(["ok", "Bearer abcdef123456"])
        self.assertFalse(preview["written"])
        self.assertTrue(preview["requiresConfirmation"])
        self.assertEqual((preview["lineCount"], preview["redactedLineCount"]), (2, 1))
        self.assertNotIn("abcdef123456", str(preview))

    def test_secret_values_from_env_only(self):
        with patch.dict(os.environ, {"K_A": "longsecret", "K_B": "ab"}):
            self.assertEqual(sc.secret_values(["K_A", "K_B", "K_MISSING"]), ("longsecret",))


if __name__ == "__main__":
    unittest.main()
