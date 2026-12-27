import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/contracts"))
import check_ext_149_155_traceability as checker

RECORD = ROOT / "tests/contracts/extension-integration-evidence.json"
TRACE = ROOT / "tests/contracts/ext-149-155-traceability.json"
EXPECTED_IDS = ["EXT-149", "EXT-150", "EXT-151", "EXT-152", "EXT-153", "EXT-154", "EXT-155"]
FORMAT_STATUSES = {"supported", "experimental", "partial", "candidate", "not_implemented", "unsupported"}
EVIDENCE_STATUSES = {"implemented", "partial", "not_implemented"}
PRODUCT_STATUSES = {"partial", "candidate"}


def problems(record):
    found = []
    entries = {item.get("extId"): item for item in record.get("integrations", [])}
    for ext_id in EXPECTED_IDS:
        if ext_id not in entries:
            found.append(f"missing {ext_id}")
    for ext_id, item in entries.items():
        for key in ("specDoc", "appliedScope", "productStatus", "reversibleIntroduction",
                    "operationEvidence", "auditEvidence", "unmet", "independentAcceptance"):
            if key not in item:
                found.append(f"{ext_id} missing {key}")
        if item.get("productStatus") not in PRODUCT_STATUSES:
            found.append(f"{ext_id} productStatus must be partial or candidate")
        if item.get("independentAcceptance") != "not_run":
            found.append(f"{ext_id} independentAcceptance must be not_run")
        if not item.get("unmet"):
            found.append(f"{ext_id} unmet must not be empty")
        for key in ("reversibleIntroduction", "operationEvidence", "auditEvidence"):
            status = item.get(key, {}).get("status")
            if status not in EVIDENCE_STATUSES:
                found.append(f"{ext_id} {key} status invalid: {status}")
        if item.get("productStatus") == "candidate" and any(
            item.get(key, {}).get("status") == "implemented"
            for key in ("reversibleIntroduction", "operationEvidence", "auditEvidence")
        ):
            found.append(f"{ext_id} candidate must not claim implemented evidence")
        for rel in item.get("implementedFiles", []) + item.get("tests", []):
            if not (ROOT / rel).is_file():
                found.append(f"{ext_id} missing file {rel}")
        if not item.get("formats") and not item.get("formatsReason"):
            found.append(f"{ext_id} formats empty without formatsReason")
        for fmt in item.get("formats", []):
            if fmt.get("status") not in FORMAT_STATUSES:
                found.append(f"{ext_id} format status invalid: {fmt.get('id')}")
            if fmt.get("status") == "supported":
                found.append(f"{ext_id} format {fmt.get('id')} must not be supported without independent oracle")
    return found


class ExtensionIntegrationEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.record = json.loads(RECORD.read_text(encoding="utf-8"))
        self.trace = json.loads(TRACE.read_text(encoding="utf-8"))

    def test_record_covers_all_seven_integrations_without_problems(self):
        self.assertEqual([item["extId"] for item in self.record["integrations"]], EXPECTED_IDS)
        self.assertEqual(problems(self.record), [])

    def test_eda_formats_are_never_promoted_to_supported(self):
        eda = next(item for item in self.record["integrations"] if item["extId"] == "EXT-152")
        self.assertTrue(eda["formats"])
        self.assertTrue(all(fmt["status"] != "supported" for fmt in eda["formats"]))

    def test_pdf_review_export_is_recorded_as_not_implemented(self):
        review = next(item for item in self.record["integrations"] if item["extId"] == "EXT-153")
        pdf = next(fmt for fmt in review["formats"] if fmt["id"] == "pdf")
        self.assertEqual(pdf["status"], "not_implemented")

    def test_missing_integration_is_reported(self):
        broken = copy.deepcopy(self.record)
        broken["integrations"] = [item for item in broken["integrations"] if item["extId"] != "EXT-154"]
        self.assertIn("missing EXT-154", problems(broken))

    def test_candidate_promoted_to_complete_is_reported(self):
        broken = copy.deepcopy(self.record)
        item = next(item for item in broken["integrations"] if item["extId"] == "EXT-149")
        item["productStatus"] = "complete"
        self.assertIn("EXT-149 productStatus must be partial or candidate", problems(broken))

    def test_accepted_without_independent_run_is_reported(self):
        broken = copy.deepcopy(self.record)
        broken["integrations"][0]["independentAcceptance"] = "passed"
        self.assertIn("EXT-149 independentAcceptance must be not_run", problems(broken))

    def test_candidate_claiming_implemented_evidence_is_reported(self):
        broken = copy.deepcopy(self.record)
        item = next(item for item in broken["integrations"] if item["extId"] == "EXT-154")
        item["auditEvidence"]["status"] = "implemented"
        self.assertIn("EXT-154 candidate must not claim implemented evidence", problems(broken))

    def test_nonexistent_file_reference_is_reported(self):
        broken = copy.deepcopy(self.record)
        broken["integrations"][0]["implementedFiles"].append("no_such_module.py")
        self.assertIn("EXT-149 missing file no_such_module.py", problems(broken))

    def test_eda_supported_format_is_reported(self):
        broken = copy.deepcopy(self.record)
        eda = next(item for item in broken["integrations"] if item["extId"] == "EXT-152")
        eda["formats"][0]["status"] = "supported"
        self.assertTrue(any("must not be supported" in p for p in problems(broken)))

    def test_empty_unmet_is_reported(self):
        broken = copy.deepcopy(self.record)
        broken["integrations"][0]["unmet"] = []
        self.assertIn("EXT-149 unmet must not be empty", problems(broken))

    def test_review_export_json_version_matches_implementation(self):
        review = next(item for item in self.record["integrations"] if item["extId"] == "EXT-153")
        json_format = next(fmt for fmt in review["formats"] if fmt["id"] == "json")
        self.assertEqual(json_format["version"], "1")

    def test_empty_formats_without_reason_is_reported(self):
        broken = copy.deepcopy(self.record)
        item = next(item for item in broken["integrations"] if item["extId"] == "EXT-151")
        del item["formatsReason"]
        self.assertIn("EXT-151 formats empty without formatsReason", problems(broken))

    def test_traceability_matches_record(self):
        self.assertEqual(checker.problems(self.trace, checker.load_roadmap(), self.record), [])

    def test_traceability_mismatch_is_reported(self):
        broken = copy.deepcopy(self.trace)
        item = next(item for item in broken["items"] if item["id"] == "EXT-155")
        item["productCode"] = []
        errors = checker.problems(broken, checker.load_roadmap(), self.record)
        self.assertIn("EXT-155: productCode differs from implementedFiles", errors)
        self.assertIn("EXT-155: implementation claimed without productCode", errors)


if __name__ == "__main__":
    unittest.main()
