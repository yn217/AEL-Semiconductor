import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_provider_adapter import Policy, check_send, log_record, policy_from_dict, sanitize_request

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
REMOTE = {"providerId": "P1", "locality": "remote"}
MAN = [{"artifactId": "A1", "classification": "internal"}]


def pol(**kw):
    base = dict(id="POL", allowedProviderIds=frozenset({"P1"}), allowedArtifactIds=frozenset({"A1"}),
                allowedClassification=frozenset({"internal"}), allowExternal=True,
                expiresAt="2027-01-01T00:00:00Z", approvalRef="AP-1")
    base.update(kw)
    return Policy(**base)


class SendPolicyTests(unittest.TestCase):
    def test_allow(self):
        self.assertEqual(check_send(pol(), REMOTE, MAN, NOW)["status"], "allow")

    def test_default_external_false_blocks(self):
        d = check_send(policy_from_dict({"id": "X", "allowedProviderIds": ["P1"]}), REMOTE, MAN, NOW)
        self.assertIn("external-send-disabled", d["reasons"])
        self.assertEqual(policy_from_dict({"id": "X"}).allowExternal, False)

    def test_one_disallowed_artifact_blocks(self):
        m = MAN + [{"artifactId": "A2", "classification": "internal"}]
        d = check_send(pol(), REMOTE, m, NOW)
        self.assertEqual(d["status"], "block")
        self.assertEqual(d["counts"]["artifactViolations"], 1)

    def test_classification_and_provider(self):
        d = check_send(pol(), {"providerId": "P2", "locality": "remote"},
                       [{"artifactId": "A1", "classification": "secret"}], NOW)
        self.assertEqual(set(d["reasons"]), {"provider-not-allowed", "classification-not-allowed"})

    def test_expiry_boundary_and_unknown(self):
        self.assertIn("policy-expired", check_send(pol(expiresAt="2026-01-01T00:00:00Z"), REMOTE, MAN, NOW)["reasons"])
        for bad in (None, "garbage", "2027-01-01T00:00:00"):
            self.assertIn("expiry-unknown", check_send(pol(expiresAt=bad), REMOTE, MAN, NOW)["reasons"])

    def test_missing_policy_empty_or_bad_manifest(self):
        self.assertEqual(check_send(None, REMOTE, MAN, NOW)["status"], "block")
        self.assertIn("manifest-empty", check_send(pol(), REMOTE, [], NOW)["reasons"])
        self.assertIn("manifest-invalid", check_send(pol(), REMOTE, None, NOW)["reasons"])

    def test_local_provider_needs_no_external_flag_but_still_allowlist(self):
        local = {"providerId": "P1", "locality": "local"}
        self.assertEqual(check_send(pol(allowExternal=False), local, MAN, NOW)["status"], "allow")
        self.assertEqual(check_send(pol(allowExternal=False), {"providerId": "P1"}, MAN, NOW)["status"], "block")

    def test_forbidden_tools_block_and_sanitize(self):
        p = dict(REMOTE, toolPolicy={"shell": True})
        self.assertIn("forbidden-capability", check_send(pol(), p, MAN, NOW)["reasons"])
        for key in ("tools", "file_ids", "shell"):
            with self.assertRaises(ValueError):
                sanitize_request({key: ["x"]})
        sanitize_request({"input": "x"})

    def test_invalid_policy_rejected(self):
        for bad in ({}, {"id": "x", "extra": 1}, {"id": "x", "allowExternal": "yes"},
                    {"id": "x", "allowedArtifactIds": "A1"}):
            with self.assertRaises(ValueError):
                policy_from_dict(bad)

    def test_log_record_has_no_content(self):
        d = check_send(pol(), REMOTE, MAN, NOW)
        rec = log_record(pol(), "P1", MAN, d, "SECRET-TEXT sk-abc")
        self.assertNotIn("SECRET-TEXT", repr(rec))
        self.assertEqual(len(rec["inputDigest"]), 64)


if __name__ == "__main__":
    unittest.main()
