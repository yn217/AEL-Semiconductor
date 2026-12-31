"""EXT-150-C: isolated host response (EXT-150-B) -> candidate validation -> run record."""
import hashlib
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import plugin_candidate as pc  # noqa: E402
import plugin_host as h  # noqa: E402

FIX = ROOT / "tests/fixtures/fake_plugin"
ENTRY = FIX / "fake_candidate_plugin.py"
CAP = "fake.analyze"
M = h.fixture_manifest(ENTRY, (CAP,))
INDEX = pc.pin_reference_index('SNAPSHOT-FIXTURE-1', 'default', {"rtl": {"SIG-1"}})
TARGET = {"snapshotId": "SNAPSHOT-FIXTURE-1", "profileId": "default", "indexDigest": INDEX['digest']}


def go(mode="ok", manifest=M, target=TARGET, root=FIX):
    return pc.run_fixture_and_record(manifest, root, CAP, target, {"mode": mode},
                                     entity_index=INDEX, ledger=set())


class T(unittest.TestCase):
    def test_other_snapshot_index_with_same_ids_cannot_run(self):
        other = pc.pin_reference_index('OTHER', 'default', {'rtl': {'SIG-1'}})
        with mock.patch.object(h, 'run_plugin') as run:
            result = pc.run_fixture_and_record(M, FIX, CAP, TARGET, entity_index=other, ledger=set())
        self.assertEqual(result['rejection']['code'], 'REFERENCE_INDEX_MISMATCH')
        run.assert_not_called()

    def test_normal_records_fixture_version_command_result(self):
        r = go()
        self.assertEqual(r["outcome"], "candidate")
        self.assertEqual(r["hostStatus"], "ok")
        self.assertEqual(r["fixture"], {"id": "ael.fixture.fake", "entry": "fake_candidate_plugin.py",
                                        "sha256": hashlib.sha256(ENTRY.read_bytes()).hexdigest()})
        self.assertEqual(r["targetVersion"], "1.0.0")
        self.assertEqual(r["command"]["method"], CAP)
        self.assertIn("isolated", r["scope"])
        c = r["candidate"]
        self.assertEqual((c["state"], c["approval"], c["pluginId"], c["pluginVersion"]),
                         ("candidate", None, "ael.fixture.fake", "1.0.0"))
        self.assertIsNone(r["rejection"])

    def test_bad_responses_rejected_with_code(self):
        for mode, code in {"wrong_version": "VERSION_MISMATCH", "wrong_snapshot": "SNAPSHOT_MISMATCH",
                           "bad_severity": "INVALID_VALUE", "direct_write": "UNKNOWN_FIELD",
                           "other_capability": "UNDECLARED_CAPABILITY"}.items():
            r = go(mode)
            self.assertEqual(r["outcome"], "rejected", mode)
            self.assertEqual(r["rejection"]["code"], code, mode)
            self.assertIsNone(r["candidate"])
            self.assertEqual(r["fixture"]["id"], "ael.fixture.fake")

    def test_host_failure_yields_no_candidate(self):
        r = go(manifest=dict(M, digest="0" * 64))
        self.assertEqual((r["outcome"], r["hostStatus"], r["rejection"]["code"]),
                         ("host_rejected", "rejected", "HOST_REJECTED"))
        self.assertIsNone(r["candidate"])

    def test_only_trusted_fixture_root_runs(self):
        outside = ROOT / "plugin_host.py"
        r = go(manifest=h.fixture_manifest(outside, (CAP,)))
        self.assertEqual(r["outcome"], "host_rejected")
        r = go(manifest=dict(M, entry="../plugin_host.py"))
        self.assertEqual(r["outcome"], "host_rejected")
        r = pc.run_fixture_and_record(M, FIX, "undeclared.cap", TARGET, entity_index=INDEX, ledger=set())
        self.assertEqual(r["outcome"], "host_rejected")
        self.assertIsNone(r["candidate"])

    def test_record_does_not_approve(self):
        r = go()
        self.assertIsNone(r["candidate"]["approval"])
        self.assertNotIn("approvedLinks", r)

    def test_host_passes_result_member_bytes_to_candidate(self):
        host = h.run_plugin(M, FIX, CAP, {"mode": "ok"})
        self.assertEqual(host["status"], "ok")
        expected = json.dumps(host["result"])
        self.assertEqual(host["raw"], expected.encode("utf-8"))
        c = go()["candidate"]
        self.assertEqual(c["rawResponse"], expected)
        self.assertEqual(c["rawDigest"], "sha256-" + hashlib.sha256(expected.encode("utf-8")).hexdigest())

    def test_lone_surrogate_from_host_is_rejected_not_crashed(self):
        r = go("lone_surrogate")
        self.assertEqual((r["outcome"], r["rejection"]["code"]), ("rejected", "INVALID_TEXT"))
        self.assertIsNone(r["candidate"])

    def test_reference_checked_against_snapshot_index(self):
        r = pc.run_fixture_and_record(M, FIX, CAP, TARGET, {"mode": "ok"}, entity_index=INDEX, ledger=set())
        self.assertEqual((r["outcome"], r["referenceCheck"]), ("candidate", "performed"))
        r = pc.run_fixture_and_record(M, FIX, CAP, TARGET, {"mode": "missing_reference"},
                                      entity_index=INDEX, ledger=set())
        self.assertEqual((r["outcome"], r["rejection"]["code"]), ("rejected", "UNKNOWN_REFERENCE"))
        self.assertEqual(go("missing_reference")["rejection"]["code"], "UNKNOWN_REFERENCE")

    def test_missing_snapshot_index_runs_nothing(self):
        with mock.patch.object(h, "run_plugin") as run:
            r = pc.run_fixture_and_record(M, FIX, CAP, TARGET, {"mode": "ok"}, entity_index=None, ledger=set())
        run.assert_not_called()
        self.assertEqual((r["outcome"], r["rejection"]["code"]), ("rejected", "REFERENCE_INDEX_MISSING"))
        self.assertEqual((r["hostStatus"], r["executionState"], r["referenceCheck"]),
                         ("not_run", "Failed", "not_performed"))
        self.assertIsNone(r["candidate"])

    def test_run_record_has_host_fields(self):
        r = go()
        self.assertEqual(len(r["runId"]), 32)
        self.assertEqual(r["tool"]["name"], "plugin_host")
        self.assertEqual(r["config"], {"mode": "ok"})
        self.assertTrue(r["inputDigest"].startswith("sha256-"))
        self.assertEqual(r["executionState"], "Completed")
        self.assertEqual(r["evidenceRef"]["rawDigest"], r["candidate"]["rawDigest"])
        self.assertNotEqual(go()["runId"], r["runId"])
        bad = go("wrong_version")
        self.assertEqual(bad["executionState"], "Completed")
        self.assertIsNotNone(bad["evidenceRef"])
        h_fail = go(manifest=dict(M, digest="0" * 64))
        self.assertEqual((h_fail["executionState"], h_fail["evidenceRef"]), ("Failed", None))

    def test_committed_evidence_matches_rerun(self):
        rec = json.loads((ROOT / "tests/evidence/plugin-candidate-282.json").read_text(encoding="utf-8"))
        self.assertEqual(rec["fixture"]["sha256"], hashlib.sha256(ENTRY.read_bytes()).hexdigest())
        self.assertEqual(rec["outcome"], "PASS")
        for run in rec["runs"]:
            r = pc.run_fixture_and_record(M, FIX, CAP, TARGET, {"mode": run["mode"]},
                                          entity_index=INDEX, ledger=set())
            got = {"outcome": r["outcome"], "hostStatus": r["hostStatus"], "executionState": r["executionState"],
                   "referenceCheck": r["referenceCheck"], "inputDigest": r["inputDigest"],
                   "code": r["rejection"]["code"] if r["rejection"] else None,
                   "rawDigest": r["candidate"]["rawDigest"] if r["candidate"] else None}
            self.assertEqual(got, {k: v for k, v in run.items() if k != "mode"}, run["mode"])
        self.assertEqual(rec["duplicateSubmission"], "DUPLICATE_SUBMISSION")
        r = pc.run_fixture_and_record(M, FIX, CAP, TARGET, {"mode": "ok"}, entity_index=None, ledger=set())
        self.assertEqual(r["rejection"]["code"], rec["missingIndexRun"]["code"])

    def test_same_host_submission_repeated_is_rejected(self):
        ledger = set()
        pc.admit(ledger, go()["candidate"])
        with self.assertRaises(pc.Rejected) as e:
            pc.admit(ledger, go()["candidate"])
        self.assertEqual(e.exception.code, "DUPLICATE_SUBMISSION")

    def test_repeated_host_submission_rejected_by_receiving_path(self):
        ledger = set()
        first = pc.run_fixture_and_record(M, FIX, CAP, TARGET, {"mode": "ok"}, entity_index=INDEX, ledger=ledger)
        second = pc.run_fixture_and_record(M, FIX, CAP, TARGET, {"mode": "ok"}, entity_index=INDEX, ledger=ledger)
        self.assertEqual(first["outcome"], "candidate")
        self.assertEqual((second["outcome"], second["rejection"]["code"]), ("rejected", "DUPLICATE_SUBMISSION"))
        self.assertIsNone(second["candidate"])
        self.assertEqual(len(ledger), 1)

    def test_rejected_host_responses_leave_ledger_unchanged(self):
        ledger = set()
        for mode in ("wrong_version", "missing_reference", "lone_surrogate", "direct_write"):
            r = pc.run_fixture_and_record(M, FIX, CAP, TARGET, {"mode": mode}, entity_index=INDEX, ledger=ledger)
            self.assertEqual(r["outcome"], "rejected", mode)
        self.assertEqual(ledger, set())

    def test_host_response_with_overflowing_number_rejected(self):
        raw = ('{"pluginId":"ael.fixture.fake","pluginVersion":"1.0.0","snapshotId":"SNAPSHOT-FIXTURE-1",'
               '"capability":"fake.analyze","results":[{"resultId":"R-1","ruleId":"CDC-001","severity":"error",'
               '"message":"m","references":[],"evidence":{"stages":1e999}}]}')
        stub = {"status": "ok", "result": None, "raw": raw.encode("utf-8"), "detail": "", "exitCode": 0, "stderr": ""}
        with mock.patch.object(h, "run_plugin", return_value=stub):
            r = pc.run_fixture_and_record(M, FIX, CAP, TARGET, {"mode": "ok"}, entity_index=INDEX, ledger=set())
        self.assertEqual((r["outcome"], r["rejection"]["code"]), ("rejected", "INVALID_JSON"))
        self.assertIsNone(r["candidate"])

    def test_host_response_too_deeply_nested_rejected(self):
        raw = '{"x":' + "[" * 200000 + "]" * 200000 + "}"
        stub = {"status": "ok", "result": None, "raw": raw.encode("utf-8"), "detail": "", "exitCode": 0, "stderr": ""}
        with mock.patch.object(h, "run_plugin", return_value=stub):
            r = pc.run_fixture_and_record(M, FIX, CAP, TARGET, {"mode": "ok"}, entity_index=INDEX, ledger=set())
        self.assertEqual((r["outcome"], r["rejection"]["code"]), ("rejected", "INVALID_JSON"))


if __name__ == "__main__":
    unittest.main()
