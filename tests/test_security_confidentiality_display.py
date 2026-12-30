import tests  # checkout bootstrap
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sael.integration.security_display import diagnostic_preview
from sael.integration.security_confidentiality import SendDenied, parse_policy
from sael.ai.providers import ResponsesAdapter, _send_manifest


class DiagnosticPreviewTests(unittest.TestCase):
    def test_structured_and_text_secrets_are_redacted_before_preview(self):
        entries = [{"message": "denied", "headers": {"Authorization": "Basic ABCDEF"},
                    "sourceBody": "private source", "nested": [{"apiKey": "hidden"}]},
                   "Authorization: Basic ABCDEF; token=hidden", "credential literal-secret"]
        preview = diagnostic_preview(entries, secrets=("literal-secret",))
        text = "\n".join(preview["lines"])
        for secret in ("ABCDEF", "private source", "hidden", "literal-secret"):
            self.assertNotIn(secret, text)
        self.assertEqual(preview["redactedLineCount"], 3)
        self.assertFalse(preview["written"])
        self.assertTrue(preview["requiresConfirmation"])
        self.assertEqual(entries[0]["sourceBody"], "private source")

    def test_invalid_entries_are_not_an_empty_success(self):
        with self.assertRaises(ValueError):
            diagnostic_preview(None)
        self.assertEqual(diagnostic_preview([])["lineCount"], 0)

    def test_task_manifest_requires_explicit_classification_for_every_artifact(self):
        assignment = SimpleNamespace(contexts=[(SimpleNamespace(artifact_id="A"), b"text")],
                                     preamble=b'{"artifactId":"B"}')
        policy = parse_policy(dict(id="p", allowedProviderIds=["P"], allowedArtifactIds=["A", "B"],
                                   allowedClassification=["internal"], allowExternal=True,
                                   expiresAt="2099-01-01T00:00:00Z", approvalRef="review"))
        adapter = ResponsesAdapter("P", "model", "https://example.invalid/v1", "KEY", send_policy=policy,
                                   ai_policy_external_send_enabled=True)
        manifest = _send_manifest(assignment)
        self.assertTrue(all(item["classification"] is None for item in manifest))
        with self.assertRaises(SendDenied):
            adapter._guard_send(["A", "B"], "text", {"input":"text"}, required=True, manifest=manifest)
        manifest = _send_manifest(assignment, {"A":"internal", "B":"internal"})
        self.assertEqual(adapter._guard_send(["A", "B"], "text", {"input":"text"}, required=True,
                                             manifest=manifest), {"input":"text"})
        with self.assertRaises(SendDenied):
            adapter._guard_send(["A", "B"], "text", {"input":"text"}, required=True,
                                manifest=_send_manifest(assignment, {"A":"internal"}))


if __name__ == "__main__":
    unittest.main()
