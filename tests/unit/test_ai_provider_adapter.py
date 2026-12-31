import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from ai_provider_adapter import Policy, check_send, log_record, policy_from_dict, sanitize_request
from provider_test_policy import work_policy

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
        self.assertEqual(d["status"], "blocked")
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
        self.assertEqual(check_send(None, REMOTE, MAN, NOW)["status"], "blocked")
        self.assertIn("manifest-empty", check_send(pol(), REMOTE, [], NOW)["reasons"])
        self.assertIn("manifest-invalid", check_send(pol(), REMOTE, None, NOW)["reasons"])

    def test_malformed_identifiers_block_without_raising(self):
        decision = check_send(pol(), dict(REMOTE, providerId=["P1"]),
                              [{"artifactId": ["A1"], "classification": "internal"}], NOW)
        self.assertEqual(decision["status"], "blocked")
        self.assertIn("provider-not-allowed", decision["reasons"])
        self.assertIn("artifact-not-allowed", decision["reasons"])

    def test_local_provider_needs_no_external_flag_but_still_allowlist(self):
        local = {"providerId": "P1", "locality": "local"}
        self.assertEqual(check_send(pol(allowExternal=False), local, MAN, NOW)["status"], "allow")
        self.assertEqual(check_send(pol(allowExternal=False), {"providerId": "P1"}, MAN, NOW)["status"], "blocked")

    def test_forbidden_tools_block_and_sanitize(self):
        p = dict(REMOTE, toolPolicy={"shell": True})
        self.assertIn("forbidden-capability", check_send(pol(), p, MAN, NOW)["reasons"])
        for key in ("tools", "file_ids", "shell"):
            with self.assertRaises(ValueError):
                sanitize_request({key: ["x"]})
            with self.assertRaises(ValueError):
                sanitize_request({key: []})
        with self.assertRaises(ValueError):
            sanitize_request({"input": [{"type": "input_file", "file_id": "unapproved"}]})
        sanitize_request({"input": "x"})

    def test_capability_declaration_and_closed_payload(self):
        self.assertEqual(check_send(pol(), dict(REMOTE, toolPolicy="none"), MAN, NOW)["status"], "allow")
        for policy in ("shell", {"toolUse": True}, {"unknown": False}):
            self.assertIn("forbidden-capability", check_send(pol(), dict(REMOTE, toolPolicy=policy), MAN, NOW)["reasons"])
        for payload in ({"input": "x", "previous_response_id": "other"}, {"input": "x", "store": True}):
            with self.assertRaises(ValueError):
                sanitize_request(payload)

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


class UndeterminedTests(unittest.TestCase):
    def test_unknown_locality_and_classification_are_listed_not_allowed(self):
        d = check_send(pol(), {"providerId": "P1"}, [{"artifactId": "A1"}], NOW)
        self.assertEqual(d["status"], "blocked")
        self.assertEqual(d["undetermined"], ["classification-unknown", "locality-unknown"])
        self.assertEqual(d["counts"]["classificationViolations"], 0)

    def test_decided_block_has_no_undetermined(self):
        d = check_send(pol(allowExternal=False), REMOTE, MAN, NOW)
        self.assertEqual(d["undetermined"], [])

    def test_missing_approval_ref_is_undetermined_and_blocks(self):
        d = check_send(pol(approvalRef=None), REMOTE, MAN, NOW)
        self.assertEqual(d["undetermined"], ["approval-unknown"])
        self.assertEqual(d["status"], "blocked")

    def test_expiry_unknown_is_undetermined(self):
        self.assertEqual(check_send(pol(expiresAt="x"), REMOTE, MAN, NOW)["undetermined"], ["expiry-unknown"])


class SecretDetectionIndependenceTests(unittest.TestCase):
    def test_clean_text_but_disallowed_artifact_still_blocks(self):
        import security_confidentiality as sc
        text = "plain fifo depth 8, no secrets"
        self.assertEqual(sc.redact(text), text)
        d = check_send(pol(), REMOTE, [{"artifactId": "NOT-LISTED", "classification": "internal"}], NOW)
        self.assertEqual(d["status"], "blocked")

    def test_disallowed_classification_blocks_even_without_secret_pattern(self):
        d = check_send(pol(), REMOTE, [{"artifactId": "A1", "classification": "confidential"}], NOW)
        self.assertIn("classification-not-allowed", d["reasons"])


class VersionProfileTests(unittest.TestCase):
    def test_policy_has_no_version_or_profile_field(self):
        for key in ("version", "profileId", "snapshotId"):
            with self.assertRaises(ValueError):
                policy_from_dict({"id": "x", key: "v1"})

    def test_decision_does_not_depend_on_manifest_version_or_profile(self):
        a = check_send(pol(), REMOTE, [dict(MAN[0], snapshotId="S1", profileId="P-A")], NOW)
        b = check_send(pol(), REMOTE, [dict(MAN[0], snapshotId="S2", profileId="P-B")], NOW)
        self.assertEqual(a, b)


class AdapterIntegrationTests(unittest.TestCase):
    def setUp(self):
        import security_confidentiality as sc
        self.sc = sc
        self.task = SimpleNamespace(task_id="T", snapshot_id="s", profile_id="d", kind="propose_rtl_links",
                                    sensitivity="internal")
        ref = SimpleNamespace(artifact_id="ART-RTL", range_id="R", start_byte=0, end_byte=3,
                              start_line=1, end_line=1, digest="a" * 64)
        self.assignment = SimpleNamespace(preamble=b'{"requirements": []}', contexts=((ref, b"rtl-text"),),
                                          input_digest="b" * 64)

    def assignment_with_preamble(self, preamble):
        return SimpleNamespace(preamble=preamble, contexts=self.assignment.contexts,
                               input_digest=self.assignment.input_digest)

    def send_policy(self, **kw):
        data = {"id": "POL", "allowedProviderIds": ["ASTRA"], "allowedArtifactIds": ["ART-RTL"],
                "allowedClassification": ["internal"], "allowExternal": True,
                "expiresAt": "2099-01-01T00:00:00Z", "approvalRef": "AP"}
        data.update(kw)
        return self.sc.parse_policy(data)

    def adapter(self, **kw):
        import providers
        kw.setdefault("ai_policy", work_policy())
        kw.setdefault("ai_policy_external_send_enabled", True)
        kw.setdefault("artifact_classifications", {"ART-RTL":"internal", "ART-SPEC":"internal"})
        return providers.ResponsesAdapter("ASTRA", "m", "https://api.openai.com/v1", "K_TEST", **kw)

    def test_allowed_send_logs_digest_and_counts_only_and_sanitizes(self):
        import providers
        logs = []
        ad = self.adapter(send_policy=self.send_policy(), enforce_send_policy=True, send_logger=logs.append)
        with patch.dict("os.environ", {"K_TEST": "sk-SECRETKEY123"}), \
                patch("providers._open_provider", side_effect=OSError("stop")) as opened, \
                patch("providers.ai_provider_adapter.sanitize_request", wraps=sanitize_request) as san:
            with self.assertRaises(RuntimeError):
                ad.generate(self.task, self.assignment)
        san.assert_called_once()
        opened.assert_called_once()
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["status"], "allow")
        self.assertEqual(logs[0]["manifestCount"], 1)
        self.assertEqual(len(logs[0]["inputDigest"]), 64)
        text = repr(logs[0])
        self.assertNotIn("rtl-text", text)
        self.assertNotIn("sk-SECRETKEY123", text)

    def test_local_adapter_with_unlisted_provider_is_blocked_before_network(self):
        ad = self.adapter(send_policy=self.send_policy(allowedProviderIds=["OTHER"]), enforce_send_policy=True)
        with patch.dict("os.environ", {"K_TEST": "sk-SECRETKEY123"}), patch("providers._open_provider") as opened:
            with self.assertRaises(self.sc.SendDenied):
                ad.generate(self.task, self.assignment)
        opened.assert_not_called()

    def test_forbidden_capability_in_payload_blocks_before_network(self):
        ad = self.adapter()
        real = sanitize_request

        def inject(payload):
            return real(dict(payload, tools=[{"type": "shell"}]))

        with patch.dict("os.environ", {"K_TEST": "sk-SECRETKEY123"}), patch("providers._open_provider") as opened, \
                patch("providers.ai_provider_adapter.sanitize_request", side_effect=inject):
            with self.assertRaises(ValueError):
                ad.generate(self.task, self.assignment)
        opened.assert_not_called()

    def test_spec_anchor_artifact_outside_policy_blocks_before_network(self):
        ad = self.adapter(send_policy=self.send_policy(), enforce_send_policy=True)
        assignment = self.assignment_with_preamble(
            b'{"requirements": [{"sourceAnchors": [{"artifactId": "ART-SPEC"}]}]}')
        with patch.dict("os.environ", {"K_TEST": "sk-SECRETKEY123"}), patch("providers._open_provider") as opened:
            with self.assertRaises(self.sc.SendDenied) as caught:
                ad.generate(self.task, assignment)
        self.assertIn("artifact-not-allowed", caught.exception.reasons)
        opened.assert_not_called()

    def test_spec_anchor_inside_policy_is_checked_and_sent(self):
        ad = self.adapter(send_policy=self.send_policy(allowedArtifactIds=["ART-RTL", "ART-SPEC"]),
                          enforce_send_policy=True)
        assignment = self.assignment_with_preamble(
            b'{"requirements": [{"sourceAnchors": [{"artifactId": "ART-SPEC"}]}]}')
        with patch.dict("os.environ", {"K_TEST": "sk-SECRETKEY123"}), \
                patch("providers._open_provider", side_effect=OSError("stop")) as opened:
            with self.assertRaises(RuntimeError):
                ad.generate(self.task, assignment)
        opened.assert_called_once()

    def test_missing_send_policy_blocks_before_network(self):
        ad = self.adapter()
        with patch.dict("os.environ", {"K_TEST": "sk-SECRETKEY123"}), patch("providers._open_provider") as opened:
            with self.assertRaises(self.sc.SendDenied) as caught:
                ad.generate(self.task, self.assignment)
        self.assertEqual(caught.exception.reasons, ("no-policy",))
        opened.assert_not_called()


if __name__ == "__main__":
    unittest.main()
