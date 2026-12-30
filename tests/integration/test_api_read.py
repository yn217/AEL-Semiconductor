"""Focused API-AT-01/02 tests for the read-only FIFO snapshot."""
import json
import shutil
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker, ValidationError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import reviews
from api_read import View
from model_loader import load


class ReadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract = json.loads((ROOT / "contracts/api/openapi.json").read_text("utf8"))
        cls.model = load(ROOT / "examples/sync_fifo")
        cls.view = View(cls.model)

    def get(self, route, status=200, *, view=None, **params):
        view = view or self.view
        path = "/api/v1/" + route
        params.setdefault("profile", view.model.profile)
        if route != "snapshots/current":
            params.setdefault("snapshot", view.snapshot)
        code, result = view.get(path, params)
        self.assertEqual(code, status, result)
        for template, resource in self.contract["paths"].items():
            if template == path or ("{" in template and path.startswith(template.partition("{")[0])):
                response = resource["get"]["responses"][str(code)]
                schema = response["content"]["application/json"]["schema"]
                validator = Draft202012Validator(dict(schema, components=self.contract["components"]),
                                                  format_checker=FormatChecker())
                validator.validate(result)
                return result
        self.fail("Undocumented path")

    def test_snapshot(self):
        current = self.get("snapshots/current")
        self.assertEqual(current["data"]["indexState"], "partial")
        self.assertTrue(current["diagnostics"])
        self.get("entities/REQ-FIFO-003", profile="other", status=409)
        self.get("matrix", snapshot="old", status=409)
        self.get("jobs/unknown", status=404)
        self.get("evidence/REQ-FIFO-003", status=404)
        self.get("entities/REQ-FIFO-003")
        component = self.get("entities/CMP-FIFO")["data"]
        self.assertEqual(component["typedComponent"]["portWidths"]["wr_data"], 32)
        self.assertEqual(component["typedComponent"]["rtlCheck"]["status"], "matched")
        self.get("diagnostics", severity="warning", limit="1")

    def test_cursor(self):
        first = self.get("patterns", limit="1")
        cursor = first["nextCursor"]
        second = self.get("patterns", limit="1", cursor=cursor)
        self.assertNotEqual(first["data"], second["data"])
        self.get("patterns", limit="1", cursor=cursor, requirement="REQ-FIFO-002", status=400)
        self.get("matrix", limit="1", cursor=cursor, status=400)
        self.get("matrix", limit="501", status=400)
        self.get("matrix", state="proposed")

    def test_list_pages_concatenate_to_one_stable_listing(self):
        full = self.get("patterns", limit="500")["data"]
        self.assertTrue(full)
        paged, cursor = [], None
        for _ in range(len(full)):
            page = self.get("patterns", limit="1", **({"cursor": cursor} if cursor else {}))
            paged.extend(page["data"])
            cursor = page["nextCursor"]
            if cursor is None:
                break
        self.assertEqual(paged, full)
        self.assertIsNone(cursor)

    def test_entity_records_match_record_schema(self):
        schema = json.loads((ROOT / "contracts/schemas/record.schema.json").read_text("utf8"))
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        for rid in ("REQ-FIFO-003-A", "VP-FIFO-003-01"):
            with self.subTest(rid):
                validator.validate(self.get("entities/" + rid)["data"])
        record = dict(self.get("entities/REQ-FIFO-003-A")["data"])
        del record["id"]
        with self.assertRaises(ValidationError):
            validator.validate(record)

    def test_reverse(self):
        point = dict(artifact="ART-RTL", line="26", column="3")
        self.get("trace", entity="REQ-FIFO-003", status=400, **point)
        self.get("trace", status=400)
        links = self.get("trace", **point)["data"]["links"]
        self.assertEqual(links[0]["targetId"], "REQ-FIFO-003-A")
        point["column"] = "46"
        self.assertFalse(self.get("trace", **point)["data"]["links"])
        links = self.get("trace", entity="REQ-FIFO-003-B")["data"]["links"]
        self.assertTrue(any(len(t["spans"]) == 2 for t in links))
        self.assertTrue(any(not t["direct"] for t in links))
        self.get("trace", entity="VP-FIFO-003-01", fieldId="CP-01", direction="out")

    def test_fifo_comparison_uses_real_source_and_keeps_candidates_unapproved(self):
        requirement = self.get("entities/REQ-FIFO-003-A")["data"]
        spec = self.get("entities/" + requirement["sourceAnchors"][0])["data"]
        links = self.get("trace", entity=requirement["id"], direction="out")["data"]["links"]
        rtl = next(link for link in links if link["relation"] == "implemented_by")
        pattern = next(link for link in links if link["relation"] == "verified_by")
        checks = self.get("trace", entity=pattern["targetId"], fieldId="CP-01",
                          direction="out")["data"]["links"]
        sva = next(link for link in checks if link["relation"] == "observed_by")
        self.assertEqual(rtl["reviewState"], "proposed")
        self.assertEqual(sva["reviewState"], "proposed")
        self.assertEqual(self.get("entities/" + pattern["targetId"])["data"]["expected"][0]["id"], "CP-01")

        def excerpt(artifact, span):
            self.assertEqual(span["startLine"], span["endLine"])
            row = self.get("source/" + artifact, start=str(span["startLine"]),
                           end=str(span["endLine"]))["data"]["text"]
            return row[span["startColumn"] - 1:span["endColumn"] - 1]

        self.assertIn("full", excerpt(spec["artifact"], spec["snapshot"]["span"]))
        self.assertEqual(excerpt("ART-RTL", rtl["spans"][0]["span"]),
                         "assign wr_accept = rst_n && wr_en && !full;")
        self.assertIn("a_full_reject", excerpt("ART-SVA", sva["spans"][0]["span"]))

    @unittest.skipUnless(find_spec("pyslang"), "Install project requirements.txt")
    def test_trace_uses_relocated_ast_span_and_stops_on_unresolved_edits(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        project = shutil.copytree(ROOT / "examples/sync_fifo", Path(folder.name) / "fifo",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        anchor_id, trace_id = "ANC-RTL-WR-ACCEPT", "TR-RTL-003-A"
        anchor_path = project / ".sael/anchors" / (anchor_id + ".json")
        rtl = project / "rtl/sync_fifo.sv"
        original = rtl.read_bytes()
        model = load(project)
        anchor = json.loads(anchor_path.read_text("utf8"))
        anchor["snapshot"]["contentHash"] = model.sources["ART-RTL"].hash
        reviews._upgrade_sv_anchor(model, anchor)
        self.assertEqual(anchor["anchorKind"], "sv_ast")
        anchor_path.write_text(json.dumps(anchor), "utf8")
        model = load(project)
        reviews.write(project, model, "/api/v1/reviews", {
            "profileId": model.profile, "expectedSnapshotId": model.snapshot_id,
            "targetId": trace_id, "targetDigest": model.target_digest(trace_id),
            "decision": "approved", "reason": "Checked the FIFO write acceptance condition",
        })

        def forward(view):
            links = self.get("trace", view=view, entity="REQ-FIFO-003-A")["data"]["links"]
            return next(link for link in links if link["id"] == trace_id)

        def reverse(view, line):
            return self.get("trace", view=view, artifact="ART-RTL", line=str(line), column="3")["data"]["links"]

        self.assertEqual(forward(View(load(project)))["reviewState"], "approved")
        moved = b"// inserted comment\n" * 10 + original
        rtl.write_bytes(moved)
        view = View(load(project))
        link = forward(view)
        expected = {"startLine": 36, "startColumn": 3, "endLine": 36, "endColumn": 46}
        self.assertEqual(link["spans"][0]["span"], expected)
        # Relocation preserves the source location, while the changed RTL
        # fingerprint requires a fresh human review.
        self.assertEqual(link["reviewState"], "stale")
        self.assertEqual(link["resolutionState"], "resolved")
        self.assertNotIn(trace_id, {item["id"] for item in reverse(view, 26)})
        match = next(item for item in reverse(view, 36) if item["id"] == trace_id)
        self.assertEqual(match["spans"], link["spans"])
        authored = self.get("entities/" + anchor_id, view=view)["data"]["snapshot"]
        self.assertEqual(authored, anchor["snapshot"])

        assignment = moved.splitlines(keepends=True)[35]
        for edit, state in ((assignment.replace(b"!full", b"full"), "missing"),
                            (assignment * 2, "ambiguous")):
            with self.subTest(state=state):
                rtl.write_bytes(moved.replace(assignment, edit))
                view = View(load(project))
                link = forward(view)
                self.assertEqual(link["reviewState"], "stale")
                self.assertEqual(link["resolutionState"], state)
                self.assertNotIn("span", link["spans"][0])
                for line in (26, 36, 37):
                    self.assertNotIn(trace_id, {item["id"] for item in reverse(view, line)})

    def test_source(self):
        doc = self.get("documents/ART-SPEC")["data"]["blocks"][38]
        self.assertIn("REQ-FIFO-003-C", doc["requirementIds"])
        source = self.get("source/ART-SPEC", start="39", end="39")["data"]
        self.assertEqual(doc["text"], source["text"])
        self.assertEqual(doc["sourceSpan"]["endColumn"], len(doc["text"])+1)
        self.get("source/ART-SPEC", start="0", status=400)
        self.get("source/ART-SPEC", end="9999", status=400)

    def test_search(self):
        self.assertFalse(self.get("search", q="zzz no such entity")["data"])
        self.assertTrue(self.get("search", q="禁止", kind="Requirement")["data"])
        self.assertTrue(self.get("search", q="書き込み", kind="Requirement")["data"])
        self.get("search", q='a" OR *')
        exact = self.get("search", q="REQ-FIFO-003")["data"]
        self.assertEqual(exact[0]["entityId"], "REQ-FIFO-003")


if __name__ == "__main__":
    unittest.main()
