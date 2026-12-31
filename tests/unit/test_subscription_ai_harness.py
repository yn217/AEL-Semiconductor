from pathlib import Path
import os
import sys
import tempfile
import unittest

from ai_task_planner import digest
from ai_provider_adapter import policy_from_dict
import ai_session_exchange as exchange
from sael.ai import subscription_ai_harness as harness


class Launcher:
    """Test-only process launcher; never used for external data."""
    def __init__(self, script):
        self.script, self.calls = script, 0

    def prepare(self, directory):
        self.calls += 1
        return harness.Launch((sys.executable, "-c", self.script), dict(os.environ), "test-fixture")


class HarnessTests(unittest.TestCase):
    def test_invalid_execution_limits_rejected_before_launch(self):
        worker = Launcher("print('unexpected')")
        for limits in (dict(timeout=float('nan')), dict(timeout=float('inf')),
                       dict(max_output=1.5), dict(timeout=True)):
            with self.assertRaisesRegex(ValueError, 'invalid execution limits'):
                self.run_worker(worker, **limits)
        self.assertEqual(worker.calls, 0)

    def setUp(self):
        self.package = dict(attempt="A", generation=1, primary=[{"occurrenceId": "S"}], supplementary=[])
        self.package["packageDigest"] = digest(self.package)
        self.profile = dict(providerId="test", locality="remote", adapterRevision="1",
                            verifiedAt="2026-01-01", documentationRef="test-fixture", authMode="test",
                            capabilities=dict(nonInteractive="SUPPORTED", structuredOutput="SUPPORTED"))
        self.policy = policy_from_dict(dict(id="P", allowedProviderIds=["test"], allowedArtifactIds=["S"],
                                            allowedClassification=["public"], allowExternal=True,
                                            expiresAt="2099-01-01T00:00:00Z", approvalRef="review"))
        self.manifest = [dict(artifactId="S", classification="public")]

    def run_worker(self, launcher, **kwargs):
        return harness.execute(self.package, self.profile, self.policy, self.manifest, launcher,
                               kwargs.pop("lease_current", lambda _: True), **kwargs)

    def test_success_is_raw_pending_review(self):
        worker = Launcher("import sys; text=sys.stdin.read(); print('ok' if 'occurrenceId' in text else 'bad')")
        result = self.run_worker(worker)
        self.assertEqual(result["raw"].strip(), b"ok")
        self.assertEqual(result["semanticReview"], "PENDING")
        self.assertEqual(result["usage"]["visibility"], "UNKNOWN")
        self.assertIsNone(result["failureReason"])

    def test_denied_before_launch(self):
        worker = Launcher("raise Exception()")
        self.profile["capabilities"]["nonInteractive"] = "UNKNOWN"
        with self.assertRaisesRegex(ValueError, "manual"):
            self.run_worker(worker)
        self.profile["capabilities"]["nonInteractive"] = "SUPPORTED"
        self.manifest[0]["classification"] = "secret"
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.run_worker(worker)
        self.assertEqual(worker.calls, 0)

    def test_manifest_and_lease_binding(self):
        worker = Launcher("print('ok')")
        self.manifest.append(dict(artifactId="other", classification="public"))
        with self.assertRaisesRegex(ValueError, "manifest"):
            self.run_worker(worker)
        self.manifest.pop()
        self.manifest.append(dict(artifactId='S', classification='public'))
        with self.assertRaisesRegex(ValueError, 'manifest'):
            self.run_worker(worker)
        self.manifest.pop()
        current = iter([True, False])
        with self.assertRaisesRegex(ValueError, "stale"):
            self.run_worker(worker, lease_current=lambda _: next(current))

    def test_timeout_cancel_and_output_limit(self):
        worker = Launcher("import time; time.sleep(10)")
        self.assertEqual(self.run_worker(worker, timeout=0.08)["failureReason"], "TIMEOUT")

    def test_failure_classification_does_not_confuse_quota_and_rate(self):
        for message, expected in ((b'rate limit: usage limit reached', 'QUOTA_EXHAUSTED'),
                                  (b'authentication: session expired', 'SESSION_EXPIRED'),
                                  (b'too many requests', 'RATE_LIMIT'),
                                  (b'output truncated', 'OUTPUT_TRUNCATED'),
                                  (b'unrecognized failure', 'PROCESS_ERROR')):
            self.assertEqual(harness.failure_reason(message, 1), expected)
        self.assertIsNone(harness.failure_reason(b'rate limit warning', 0))

    def test_revoked_lease_stops_running_worker(self):
        checks = iter([True, True, False])
        worker = Launcher("import time; time.sleep(10)")
        with self.assertRaisesRegex(ValueError, 'stale attempt during execution'):
            self.run_worker(worker, lease_current=lambda _: next(checks), timeout=5)
        self.assertEqual(self.run_worker(worker, cancelled=lambda: True)["failureReason"], "USER_CANCELLED")
        result = self.run_worker(Launcher("print('x'*10000)"), max_output=32)
        self.assertEqual(result["failureReason"], "OUTPUT_TRUNCATED")
        self.assertEqual(len(result["raw"]), 32)

    def test_exchange_rejects_modified_package(self):
        with tempfile.TemporaryDirectory() as root:
            self.package["generation"] = 2
            with self.assertRaisesRegex(ValueError, "digest"):
                exchange.read_result(root, self.package["packageDigest"], self.package)


if __name__ == "__main__":
    unittest.main()
