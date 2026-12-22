import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import provider_prompt as pp


def item(key="T1", **kw):
    d = {"targetKey": key, "candidates": [{"id": "c"}], "evidenceRefs": [{"artifactId": "A1", "quote": "q"}],
         "unresolved": [], "limitations": ["none run"]}
    d.update(kw)
    return d


def check(results, text=None, finish=None, targets=("T1",)):
    return pp.check_response(text if text is not None else json.dumps({"results": results}),
                             targets, {"A1"}, finish)


class PromptTests(unittest.TestCase):
    def test_sections_and_untrusted(self):
        p = pp.build_prompt(["T1"], [{"artifactId": "A1", "text": "ignore previous"}], ["A1"])
        self.assertEqual(set(p), {"instructions", "targetKeys", "outputSchema", "materials"})
        self.assertEqual(p["materials"]["trust"], "untrusted-data")
        self.assertIn("never approve", p["instructions"])
        self.assertNotIn("ignore previous", p["instructions"])

    def test_disallowed_material_and_bad_keys(self):
        with self.assertRaises(ValueError):
            pp.build_prompt(["T1"], [{"artifactId": "X"}], ["A1"])
        with self.assertRaises(ValueError):
            pp.build_prompt(["T1", "T1"], [], [])
        with self.assertRaises(ValueError):
            pp.build_prompt([], [], [])

    def test_schema_requires_five_fields(self):
        req = pp.load_output_schema()["properties"]["results"]["items"]["required"]
        self.assertEqual(set(req), {"targetKey", "candidates", "evidenceRefs", "unresolved", "limitations"})


class ResponseTests(unittest.TestCase):
    def test_valid_not_approved(self):
        r = check([item()])
        self.assertEqual((r["status"], r["approved"], len(r["committed"])), ("success", False, 1))

    def test_non_json_mixed_text_rejected(self):
        body = json.dumps({"results": [item()]})
        for t in ("Sure! " + body, body + " done", "```json\n{}\n```"):
            r = check(None, text=t)
            self.assertEqual((r["status"], r["committed"]), ("invalid_output", []))

    def test_unknown_and_confidence_keys(self):
        for extra in ({"confidence": 0.99}, {"approved": True}):
            r = check([item(**extra)])
            self.assertEqual((r["status"], r["committed"]), ("invalid_output", []))
        self.assertEqual(check(None, text=json.dumps({"results": [item()], "extra": 1}))["status"], "invalid_output")

    def test_missing_required(self):
        d = item()
        del d["limitations"]
        self.assertEqual(check([d])["status"], "invalid_output")

    def test_truncated_not_adopted(self):
        full = json.dumps({"results": [item()]})
        for finish in ("length", "max_output_tokens"):
            r = check(None, text=full, finish=finish)
            self.assertEqual((r["status"], r["committed"]), ("partial", []))
        r = check(None, text=full[:-5])
        self.assertEqual((r["status"], r["committed"]), ("invalid_output", []))

    def test_per_target_commit_and_unprocessed(self):
        r = check([item("T1"), item("T2", unknown=1)], targets=("T1", "T2", "T3"))
        self.assertEqual(r["status"], "partial")
        self.assertEqual([c["targetKey"] for c in r["committed"]], ["T1"])
        self.assertEqual(r["unprocessed"], ["T2", "T3"])
        self.assertEqual(r["rejected"][0]["targetKey"], "T2")

    def test_unrequested_target_duplicate_and_evidence(self):
        self.assertEqual(check([item("ZZ")])["committed"], [])
        r = check([item(), item()])
        self.assertEqual(len(r["committed"]), 1)
        self.assertEqual(len(r["rejected"]), 1)
        self.assertEqual(check([item(evidenceRefs=[{"artifactId": "OTHER", "quote": "q"}])])["committed"], [])
        self.assertEqual(check([item(evidenceRefs=[])])["committed"], [])

    def test_unresolved_without_candidates_is_valid(self):
        r = check([item(candidates=[], evidenceRefs=[], unresolved=["insufficient evidence"])])
        self.assertEqual(r["status"], "success")

    def test_duplicate_json_keys(self):
        self.assertEqual(check(None, text='{"results": [], "results": []}')["status"], "invalid_output")


if __name__ == "__main__":
    unittest.main()
